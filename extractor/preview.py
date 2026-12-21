import json
import time
import re
import uuid

import oracledb

from .checkpoint import ContinueDocument, DocumentProgress, save_page
from .documents import MAX_DOCUMENT, MAX_PDF
from .worker import DocumentError


def preview(connection, worker, test_id, *, revision=None, read_original=None, enqueue=None, budget=200):
    if not isinstance(test_id, str) or not re.fullmatch(r"[0-9a-f]{32}", test_id):
        return {"status": "invalid"}
    claim_id = uuid.uuid4().hex
    with connection.cursor() as cursor:
        def call(name, *args):
            cursor.callproc("inv_data.inv_test_worker." + name, [test_id, claim_id, *args])
            connection.commit()

        def process(data, definition):
            if definition.get("direct_mode") != "segments":
                if len(data) > MAX_PDF:
                    raise DocumentError("pdf_limit")
                return worker.extract(data, definition, on_stage=lambda stage: call("stage", stage))
            progress = DocumentProgress(cursor, (test_id, claim_id), worker.vision, time.monotonic() + budget)
            worker.segment(data, progress, budget)
            return [], []

        try:
            if revision is None:
                source = cursor.var(oracledb.DB_TYPE_BLOB)
                template = cursor.var(oracledb.DB_TYPE_CLOB)
                call("claim", source, template)
                file = source.getvalue()
                if file is None:
                    return {"status": "ignored"}
                definition = json.loads(template.getvalue().read())
                if not 0 < file.size() <= (MAX_DOCUMENT if definition.get("direct_mode") == "segments" else MAX_PDF):
                    raise DocumentError("pdf_limit")
                data = file.read()
            else:
                template = cursor.var(oracledb.DB_TYPE_CLOB)
                call("claim_object", *revision, template)
                # Only a row registered by APEX for this exact key exposes a template.
                if template.getvalue() is None:
                    return {"status": "ignored"}
                definition = json.loads(template.getvalue().read())
                data = read_original()
            if not 0 < len(data) <= MAX_DOCUMENT:
                raise DocumentError("pdf_limit")
            fields, pages = process(data, definition)
        except ContinueDocument:
            # Keep the row locked until OCI accepts the continuation. A racing
            # delivery must wait for the transition to QUEUED to commit.
            cursor.callproc("inv_data.inv_test_worker.pause_document", [test_id, claim_id])
            try:
                enqueue()
            except Exception:
                connection.rollback()
                call("finish", None, "continuation_failed")
                return {"status": "invalid"}
            connection.commit()
            return {"status": "continued"}
        except DocumentError as exc:
            call("finish", None, str(exc)[:80])
            return {"status": "invalid"}
        for page in pages:
            save_page(cursor, (test_id, claim_id), page)
        result = cursor.var(oracledb.DB_TYPE_CLOB)
        result.setvalue(0, json.dumps(fields, ensure_ascii=False))
        call("finish", result, None)
    return {"status": "processed"}
