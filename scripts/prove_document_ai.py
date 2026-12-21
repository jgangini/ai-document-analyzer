"""Opt-in OCI acceptance probes. Use an idle, dedicated INV_DATA connection."""
from contextlib import ExitStack
import json
import secrets
from time import perf_counter

import oracledb

from scripts.load_document_model import MODELS


GRAPH_ROWS = """select * from graph_table(inv_document_graph
    match (d is visible_pdf)-[e is extracted_with]->(t is template_version)
    columns (d.document_ref as document_ref, d.generation as generation, t.version_id as version_id))"""


def require_owner(cur):
    cur.execute("select user,sys_context('USERENV','CURRENT_SCHEMA'),sys_context('APEX$SESSION','APP_SESSION') from dual")
    if cur.fetchone() != ("INV_DATA", "INV_DATA", None):
        raise ValueError("An isolated INV_DATA session is required")


def prove_embeddings(connection, variant):
    """Cross-language retrieval against unrelated synthetic passages. No model service calls."""
    model = MODELS[variant]
    examples = [
        ("How long is the warranty?", "La garantía del equipo dura dos años."),
        ("¿Cuándo vence la póliza?", "The insurance policy expires in December."),
        ("Which services appear on the bill?", "La factura incluye fisioterapia y consulta médica."),
        ("¿Cómo reinicio el dispositivo?", "Hold down the power button to restart the device."),
    ]
    started = perf_counter()
    with connection.cursor() as cur:
        require_owner(cur)
        def embed(text):
            cur.execute(f"select vector_embedding({model.name} using :txt as data) from dual", txt=text)
            vector, = cur.fetchone()
            if len(vector) != model.dimensions:
                raise RuntimeError("Embedding dimension mismatch")
            return vector

        passages = [embed("passage: " + passage) for _, passage in examples]
        missed = []
        for expected, (question, _) in enumerate(examples):
            query = embed("query: " + question)
            distances = []
            for passage in passages:
                cur.execute("select vector_distance(:q,:p,cosine) from dual", q=query, p=passage)
                distances.append(cur.fetchone()[0])
            if not all(distances[expected] < d for i, d in enumerate(distances) if i != expected):
                missed.append((expected + 1, [round(d, 6) for d in distances]))
    if missed:
        raise RuntimeError(f"Cross-language top-1 matches: {len(examples)-len(missed)}/{len(examples)}. "
                           f"Misses (case, cosine distances in corpus order): {missed}")
    return {"model": model.name, "dimensions": model.dimensions, "top1": len(examples),
            "examples": len(examples), "elapsed_seconds": round(perf_counter() - started, 2)}


def prove_team(connection):
    """Use a synthetic challenge to prove the team ran the read-only PL/SQL tool."""
    prefix = "INV_QA_" + secrets.token_hex(5).upper()
    challenge = secrets.token_hex(8).upper()
    function = prefix + "_CHECK"
    tool = prefix + "_TOOL"
    agent = prefix + "_AGENT"
    task = prefix + "_TASK"
    team = prefix + "_TEAM"
    with connection.cursor() as cur, ExitStack() as cleanup:
        require_owner(cur)
        cur.execute("select count(*) from (" + GRAPH_ROWS + ")")
        if cur.fetchone() != (0,):
            raise RuntimeError("Graph returned documents without an APEX identity")
        cur.execute(f"""create function {function} return varchar2 authid current_user as
            n number;
            begin
              select count(*) into n from ({GRAPH_ROWS});
              if n<>0 then raise_application_error(-20003,'Unexpected document access'); end if;
              return '{challenge}';
            end;""")
        cleanup.callback(cur.execute, f"drop function {function}")
        cur.execute("select status from user_objects where object_name=:n", n=function)
        if cur.fetchone() != ("VALID",):
            raise RuntimeError("Graph tool failed to compile")

        def create(kind, name, attributes):
            cur.execute(f"begin dbms_cloud_ai_agent.create_{kind}({kind}_name=>:n,attributes=>:attrs); end;",
                        n=name, attrs=json.dumps(attributes))
            cleanup.callback(cur.execute, f"begin dbms_cloud_ai_agent.drop_{kind}({kind}_name=>:n); end;", n=name)

        create("tool", tool, {"function": function, "instruction": "Comprueba el grafo y devuelve el código de control. Sin parámetros."})
        create("agent", agent, {"profile_name": "INV_QUERY_AGENT", "role": "Verifica el grafo mediante la herramienta disponible y responde en español."})
        create("task", task, {"tools": [tool], "instruction": "Solicitud: {query}. Llama a " + tool +
                               " una vez. Devuelve solo el código exacto recibido, sin inventar información."})
        create("team", team, {"agents": [{"name": agent, "task": task}], "process": "sequential"})
        conversation = cur.callfunc("dbms_cloud_ai.create_conversation", str, ['{}'])
        cleanup.callback(cur.callproc, "dbms_cloud_ai.drop_conversation", [conversation])
        result = cur.callfunc("dbms_cloud_ai_agent.run_team", oracledb.DB_TYPE_CLOB,
                              [team, "Comprueba el grafo y dime el código de control", json.dumps({"conversation_id": conversation})])
        if not result or challenge not in result.read().upper():
            raise RuntimeError("Agent did not return the tool-generated verification code")
    return "Team called the graph tool and returned its unique result"
