import io
import unittest
from hashlib import sha256
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

from deploy.hooks.post_apply import execute_script
from scripts.load_document_model import MODELS, Model, checked_member, install


class DocumentCapabilityTests(unittest.TestCase):
    def test_optional_grants_only_target_the_owner(self):
        cur = MagicMock()
        execute_script(cur, "document_capabilities")
        self.assertEqual([call.args[0].lower() for call in cur.execute.call_args_list], [
            "grant execute on dbms_cloud_ai_agent to inv_data",
            "grant create property graph to inv_data",
            "grant create mining model to inv_data",
        ])

    def test_native_deployment_preserves_plsql_terminators(self):
        for name, expected in [("native_agent", 2),
                               ("queue_evidence", 1), ("index_job", 1), ("register_native_agent", 1)]:
            with self.subTest(script=name):
                cur = MagicMock()
                execute_script(cur, name)
                statements = [call.args[0] for call in cur.execute.call_args_list]
                if name == "native_agent":
                    for view_name in ("inv_chat_choices", "inv_mcp_available_teams"):
                        view = statements.pop(0)
                        self.assertIn(f"create or replace view {view_name} as", view)
                        self.assertFalse(view.endswith(";"))
                    binding = statements.pop(0)
                    self.assertIn("merge into inv_query_thread", binding)
                    self.assertIn("where h.agent_team_name is null", binding)
                self.assertEqual(len(statements), expected)
                for statement in statements:
                    self.assertTrue(statement.endswith("end;"))

    def test_onnx_requires_expected_member_size_and_hash(self):
        model = Model("QA", "qa.onnx", 3, 384, sha256(b"abc").hexdigest())
        for contents in ({"qa.onnx": b"abc"}, {"qa.onnx": b"abd"}, {"qa.onnx": b"ab"},
                         {"../qa.onnx": b"abc"}, {"qa.onnx": b"abc", "other.onnx": b"abc"}):
            with self.subTest(files=contents), ZipFile(io.BytesIO(), "w") as archive:
                for name, data in contents.items():
                    archive.writestr(name, data)
                if contents == {"qa.onnx": b"abc"}:
                    self.assertEqual(checked_member(archive, model).filename, model.member)
                else:
                    with self.assertRaises(ValueError):
                        checked_member(archive, model)

    def test_no_upload_on_wrong_owner_or_existing_revision(self):
        for identity in [("ADMIN", "INV_DATA"), ("INV_DATA", "OTHER"), ("INV_DATA", "INV_DATA")]:
            with self.subTest(identity=identity):
                db = MagicMock()
                cur = db.cursor.return_value.__enter__.return_value
                cur.fetchone.side_effect = [identity, (1,)]
                stream = io.BytesIO()
                with ZipFile(stream, "w"):
                    pass
                with self.assertRaisesRegex(ValueError, "already exists" if identity[0] == identity[1] else "Connect as"):
                    install(db, stream, "small")
                db.createlob.assert_not_called()

    def test_temporary_lob_uses_driver_managed_writes(self):
        model = Model("QA", "qa.onnx", 3, 384, sha256(b"abc").hexdigest())
        stream = io.BytesIO()
        with ZipFile(stream, "w") as archive:
            archive.writestr(model.member, b"abc")
        db = MagicMock()
        cur = db.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect = [("INV_DATA", "INV_DATA"), (0,), (384,)]
        blob = db.createlob.return_value
        events = []
        blob.write.side_effect = lambda data, offset: events.append((data, offset))

        def execute(sql, **params):
            if "load_onnx_model" in sql:
                self.assertIs(params["payload"], blob)
                self.assertEqual(params["digest"], model.sha256)
                events.append("load")

        cur.execute.side_effect = execute
        with patch.dict(MODELS, qa=model):
            self.assertEqual(install(db, stream, "qa"), "QA")
        self.assertEqual(events, [(b"abc", 1), "load"])
        blob.open.assert_not_called()
        blob.close.assert_not_called()
