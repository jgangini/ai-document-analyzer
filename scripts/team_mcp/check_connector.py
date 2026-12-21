"""Run with the connector environment from this directory. No network or secrets."""
import asyncio
import unittest
from unittest.mock import patch

import oracledb

import server


class TeamConnectorTest(unittest.TestCase):
    def test_exposes_only_the_team(self):
        tools = asyncio.run(server.server.list_tools())
        self.assertEqual([t.name for t in tools], ["ask_team"])
        self.assertEqual(set(tools[0].inputSchema["properties"]), {"question", "conversation_id", "team"})

    @patch("server.connect")
    @patch("server.load", return_value="device")
    def test_fresh_connection_per_question(self, load, connect):
        cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cursor.callfunc.return_value.read.return_value = '{"status":"sources"}'
        for thread in (None, "A" * 32):
            self.assertEqual(server.ask_team("Count files", thread, team="SHARED_TEAM"), '{"status":"sources"}')
            cursor.callfunc.assert_called_with("inv_data.inv_device_query", oracledb.DB_TYPE_CLOB,
                                               ["device", "Count files", thread, "SHARED_TEAM"])
        self.assertEqual(connect.call_count, 2)
        self.assertEqual(load.call_count, 2)

    @patch("server.load")
    def test_reject_invalid_requests_before_reading_the_credential(self, load):
        for question, thread in [(" ", None), ("\U0001f680" * 501, None), ("Count", "bad")]:
            with self.assertRaises(ValueError):
                server.ask_team(question, thread)
        load.assert_not_called()

    @patch("server.load", side_effect=RuntimeError("private diagnostic"))
    def test_does_not_send_driver_details_to_codex(self, load):
        with self.assertRaisesRegex(RuntimeError, "^Check the local connection and pairing.$"):
            server.ask_team("Count")

    @patch("server.store")
    @patch("server.connect")
    def test_failed_claim_commit_does_not_replace_a_pairing(self, connect, store):
        connect.return_value.__enter__.return_value.commit.side_effect = RuntimeError("rollback")
        with self.assertRaises(RuntimeError):
            server.pair("temporary")
        store.assert_not_called()


if __name__ == "__main__":
    unittest.main()
