"""Exercise the exact JavaScript embedded in the restricted Oracle function."""
import json
from pathlib import Path
import sqlite3
import subprocess
import unittest

from scripts.document_passages import definition


class DocumentPassagesTest(unittest.TestCase):
    def passages(self, lines, size=800, overlap=80):
        script = """
        const input = JSON.parse(require('fs').readFileSync(0,'utf8'));
        const build = new Function('P_LINES','P_CHARS','P_OVERLAP',input.source);
        process.stdout.write(JSON.stringify(build(input.lines,input.size,input.overlap)));
        """
        source = definition().split("{{\n", 1)[1].rsplit("}};", 1)[0]
        result = subprocess.run(["node", "-e", script], check=True, capture_output=True,
                                input=json.dumps(dict(source=source, lines=lines, size=size, overlap=overlap)).encode())
        return json.loads(result.stdout)

    def test_discovery_requires_one_supported_document_in_the_leading_template(self):
        sql = (Path(__file__).resolve().parents[1] / "database/document_evidence.sql").read_text("utf8")
        selection = sql.split("  ), leading_template as (", 1)[1].split("  ), fused as (", 1)[0]
        query = "with leading_template as (" + selection + ") select document_ref from anchored"
        query = query.replace("p_single=", ":single_mode=").replace("p_file is", ":filename is")
        with sqlite3.connect(":memory:") as db:
            db.create_function("regexp_like", 2, lambda word, pattern: int(any(c.isdigit() for c in word)))
            db.executescript("""
                create table peers(document_ref,version_id,page_no,fragment_no,copies,best_pos,best_score,score,lexical);
                create table matches(document_ref,page_no,fragment_no,word);
                create table docs(document_ref,matched_terms);
                create table terms(word);
                insert into peers values
                  ('a',1,1,1,2,1,.83,.83,1.7), ('b',1,1,1,2,1,.85,.85,1.2),
                  ('c',2,1,1,2,1,.86,.86,1.1), ('d',2,1,1,2,1,.70,.70,.8);
                insert into matches values ('a',1,1,'topic'),('a',1,1,'subject'),('b',1,1,'topic');
                insert into docs values ('a',2),('b',1);
                insert into terms values ('topic'),('subject');
            """)

            def candidates(single=1, filename=None):
                return db.execute(query, dict(single_mode=single, filename=filename)).fetchall()

            self.assertEqual(candidates(), [('a',)])
            self.assertEqual(candidates(0), [])
            self.assertEqual(candidates(filename='file.pdf'), [])
            db.execute("insert into terms values ('X-1')")
            self.assertEqual(candidates(), [])
            db.execute("delete from terms where word='X-1'")
            db.execute("update peers set lexical=2 where document_ref='c'")
            self.assertEqual(candidates(), [])
            db.execute("update peers set lexical=1 where document_ref='c'")
            db.execute("insert into matches values ('b',1,1,'subject')")
            db.execute("update docs set matched_terms=2 where document_ref='b'")
            self.assertEqual(candidates(), [])

    def test_index_uses_the_execution_template_after_edits(self):
        sql = (Path(__file__).resolve().parents[1] / "database/document_evidence.sql").read_text("utf8")
        inputs = sql.split("create or replace view inv_index_inputs as")[1].split("\n/")[0]
        with sqlite3.connect(":memory:") as db:
            db.create_function("nvl", 2, lambda a, b: b if a is None else a)
            db.create_function("json_value", 2, lambda value, path: json.loads(value).get(path[2:]))
            db.executescript("""
                create table inv_templates(version_id,definition);
                create table inv_processing(test_id,version_id,template_input,state,history_hidden_at);
                insert into inv_templates values (1,'{"direct_mode":"segments"}'),(2,'{"direct_mode":"fields"}');
                insert into inv_processing values ('old extract',1,'{}','DONE',null),
                   ('new document',1,null,'DONE',null),('old document',2,'{"direct_mode":"segments"}','DONE',null),
                   ('new extract',2,null,'DONE',null),('hidden',1,null,'DONE',1),('running',1,null,'RUNNING',null);
            """)
            self.assertEqual(dict(db.execute(inputs)), {"old extract": "fields", "new document": "segments",
                                                        "old document": "segments", "new extract": "fields"})

    def test_list_across_pages(self):
        result = self.passages([dict(PAGE_NO=1, TEXT_VALUE="1. Prueba\n  - Subnivel"),
                                dict(PAGE_NO=2, TEXT_VALUE="  - Otra\n2. Fin")])
        self.assertEqual(result, [dict(page=1, endPage=2, text="1. Prueba\n    - Subnivel\n    - Otra\n2. Fin")])

    def test_box_order_and_markdown(self):
        def cell(x, y, text):
            return dict(PAGE_NO=1, TEXT_VALUE=text, EVIDENCE_BOX=[x, y, x+.21, y+.015])
        rows = [cell(.46, .31, "42"), cell(.1, .31, "NÚMERO"),
                cell(.46, .36, "Paz"), cell(.1, .36, "NOMBRE")]
        text = "\n".join(p["text"] for p in self.passages(rows))
        self.assertIn("| NÚMERO | 42 |", text)
        self.assertIn("| NOMBRE | Paz |", text)

    def test_standalone_title_keeps_source_page(self):
        result = self.passages([dict(PAGE_NO=1, TEXT_VALUE="CONTRATO DE SERVICIOS", EVIDENCE_BOX=[.1,.11,.55,.15]),
                                dict(PAGE_NO=2, TEXT_VALUE="Texto del contrato.", EVIDENCE_BOX=[.1,.11,.65,.15])])
        self.assertEqual([(p["page"], p["endPage"]) for p in result], [(1, 1), (2, 2)])
        self.assertIn("CONTRATO", result[0]["text"])
        self.assertNotIn("CONTRATO", result[1]["text"])

    def test_limit_overlap_and_unicode(self):
        lines = [dict(PAGE_NO=3, TEXT_VALUE=" ".join(f"palabra{n}\U0001f600" for n in range(90)))]
        result = self.passages(lines, 200, 40)
        self.assertGreater(len(result), 3)
        self.assertTrue(all(len(p["text"]) <= 200 and p["page"] == p["endPage"] == 3 for p in result))
        self.assertIn(result[0]["text"].split()[-1], result[1]["text"].split())
        self.assertEqual(set(" ".join(p["text"] for p in result).split()), set(lines[0]["TEXT_VALUE"].split()))
