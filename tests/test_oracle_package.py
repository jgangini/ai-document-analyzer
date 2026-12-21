from io import BytesIO
import json
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch
import zipfile

from scripts.team_mcp import oracle_package as package

URL = "https://dataaccess.adb.us-ashburn-1.oraclecloudapps.com/adb/mcp/v1/databases/ocid1.autonomousdatabase.oc1.iad.example"


class OraclePackageTest(unittest.TestCase):
    @patch("urllib.request.build_opener")
    def test_only_static_authorization_and_exact_endpoint(self, opener):
        fake = {"access_token": "fake.token_value-1", "expires_in": 3600}
        opener.return_value.open.return_value = BytesIO(json.dumps(fake).encode())
        data, expiry = package.issue(URL, "MCP_DEMO", "sample-password")
        request = opener.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, URL.replace("/mcp/", "/auth/") + "/token")
        self.assertEqual(request.get_method(), "POST")
        self.assertIsInstance(opener.call_args.args[0], package.NoRedirect)
        self.assertIsNone(package.NoRedirect().redirect_request(None, None, 302, "", {}, URL))
        with zipfile.ZipFile(BytesIO(data)) as z:
            self.assertEqual(sorted(z.namelist()), ["README.md", "document_team.toml"])
            guide = z.read("README.md").decode()
            self.assertIn(expiry, guide)
            self.assertNotIn(fake["access_token"], guide)
            for name in z.namelist():
                self.assertNotIn(b"sample-password", z.read(name))
            self.assertEqual(tomllib.loads(z.read("document_team.toml").decode()),
                             {"mcp_servers": {"document_team": {"url": URL, "http_headers":
                              {"Authorization": "Bearer " + fake["access_token"]}}}})
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "private.zip"
            package.save(dest, data)
            with self.assertRaises(FileExistsError):
                package.save(dest, b"other")
            self.assertEqual(dest.read_bytes(), data)

    @patch("urllib.request.build_opener")
    def test_invalid_endpoint_or_wrong_identity_never_sends_password(self, opener):
        for url in (URL + "/r/registration", URL.replace(".com/", ".com.example/"),
                    URL.replace("https:", "http:"), URL + "?x", URL + "\n"):
            with self.assertRaises(ValueError):
                package.issue(url, "MCP_DEMO", "example")
        with self.assertRaises(ValueError):
            package.issue(URL, "ADMIN", "example")
        opener.assert_not_called()

    @patch("urllib.request.build_opener")
    def test_bad_token_response(self, opener):
        for token, lifetime in (("value", 0), ("", 20), ('a"\ncommand="x', 30)):
            opener.return_value.open.return_value = BytesIO(json.dumps(
                {"access_token": token, "expires_in": lifetime}).encode())
            with self.assertRaises(ValueError):
                package.issue(URL, "MCP_DEMO", "example")
