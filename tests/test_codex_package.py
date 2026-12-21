"""Packaging checks for the declarative Oracle MCP download."""
from pathlib import Path
import re
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "apex/app/pages/p00019-mcp-server.apx").read_text("utf8")
PACKAGE = PAGE.split("if apex_application.g_x01 = 'package' then", 1)[1].split("apex_zip.finish", 1)[0]
DB = (ROOT / "database/device_session.sql").read_text("utf8")
BASE = "https://dataaccess.adb.us-ashburn-1.oraclecloudapps.com/adb/mcp/v1/databases/ocid1.autonomousdatabase.oc1.iad.example"


class DesktopPackage(unittest.TestCase):
    def test_archive_has_only_native_settings_and_guide(self):
        self.assertEqual(re.findall(r"apex_zip.add_file\(archive, '([^']+)'", PACKAGE),
                         ["document_team.toml", "README.md"])
        export = (ROOT / "apex/f100.sql").read_text("utf8")
        for text in (PAGE, export):
            self.assertNotIn("document_team.py", text)
            self.assertNotIn("OracleDocumentTeam", text)
            self.assertIn("[mcp_servers.document_team]", text)
        self.assertNotIn("pair_code", PACKAGE)
        self.assertNotIn("apex_application_static_files", PACKAGE)

    def test_exact_native_config_preserves_existing_servers(self):
        template = PACKAGE.split("config_text := ", 1)[1].split(";", 1)[0]
        url = BASE + "/r/" + "Aa0" * 20
        values = {"chr(10)": "\n", "oauth_url": url}
        config = ""
        for part in template.split("||"):
            part = part.strip()
            if part.startswith("'"):
                self.assertRegex(part, r"^'[^']*'$")
                config += part[1:-1]
            else:
                config += values[part]
        previous = '[mcp_servers.other]\nurl = "https://example.org"\n'
        merged = tomllib.loads(previous + config)
        self.assertEqual(merged["mcp_servers"].pop("document_team"), {"url": url})
        self.assertEqual(merged, tomllib.loads(previous))

    def test_oauth_upgrade_keeps_plsql_terminator(self):
        from deploy.hooks.post_apply import units
        migration, = [s for s in units(DB) if "alter table inv_data.inv_mcp_endpoint add" in s]
        self.assertTrue(migration.endswith("end;"))

    def test_rejects_non_oracle_destinations_and_injected_settings(self):
        pattern = re.search(r"regexp_like\(oauth_url,\s*'([^']+)'", PACKAGE)[1]
        valid = BASE + "/r/Ab12_-"
        self.assertIn(f"'{pattern}', 'i'", PACKAGE)
        pattern = re.compile(pattern, re.IGNORECASE)
        self.assertRegex(valid, pattern)
        self.assertRegex(valid.replace("ashburn", "ASHBURN"), pattern)
        for url in (BASE, valid.replace("https:", "http:"), valid + "?key=bad",
                    valid.replace(".com/", ".com.example/"), valid + '"\ncommand="bad',
                    valid.replace("dataaccess.", "user@dataaccess."), valid + "/more"):
            with self.subTest(url=url):
                self.assertNotRegex(url, pattern)

    def test_one_download_is_bound_to_issuing_account_and_shared_team(self):
        issue = DB.split("function inv_data.inv_mcp_install(", 1)[1].split("end;\n/", 1)[0]
        for check in ("d.device_id=p_device_id", "d.owner_username=v_owner", "d.revoked_at is null",
                      "d.apex_user_id=apex_util.get_user_id(v_owner)", "t.agent_team_name=p_team",
                      "systimestamp-interval '5' minute", "dup_val_on_index",
                      "lower(substr(oauth_url,1,length(server_url)))=lower(server_url)"):
            self.assertIn(check, issue)
        self.assertIn("inv_data.inv_mcp_install(:device,:team)", PACKAGE)
        self.assertIn("using out oauth_url, apex_application.g_x03, apex_application.g_x02", PACKAGE)
