import io
from html import unescape
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from textwrap import dedent
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, call, patch

from deploy.hooks import post_apply, preflight


def apex_export_literals(source):
    def decode_unicode(match):
        decoded = re.sub(r"\\([0-9a-fA-F]{4})", lambda code: chr(int(code[1], 16)), match[1])
        return f"'{decoded}'"

    source = re.sub(r"(?i)\bunistr\('((?:''|[^'])*)'\)", decode_unicode, source)
    return re.sub(r"'\n[ \t]*\|\|[ \t]*'", "", source)


class DeploymentTests(unittest.TestCase):
    def test_installed_agent_matches_documented_prompts(self):
        root = preflight.ROOT
        script = (root / "database/register_chat_team.sql").read_text(encoding="utf8")
        for variable, name in (("role_", "rol-invocacion"), ("instruction_", "task-seleccion")):
            with self.subTest(name=name):
                markdown = (root / f"docs/modelo/{name}.md").read_text(encoding="utf8")
                match = re.search(rf"{variable} constant varchar2[(]4000[)]:=q'~(.*?)~';", script, re.S)
                self.assertIsNotNone(match)
                self.assertEqual(match[1], markdown)
                self.assertLessEqual(len(markdown.encode()), 4000)

    def test_global_regions_fit_apex_import(self):
        page = preflight.ROOT / "apex/app/pages/p00000-global-page.apx"
        regions = re.findall(r"```html\n([\s\S]*?)\n\s*```", page.read_text(encoding="utf8"))
        self.assertTrue(any("data-dashboard-save-status" in region for region in regions))
        for region in regions:
            # Oversize HTML can import successfully with the final dialog controls missing.
            self.assertLessEqual(len(dedent(region).encode("utf8")), 32767)

    def test_apex_timeouts_start_a_new_login_session(self):
        apex = preflight.ROOT / "apex"
        source = (apex / "app/application.apx").read_text(encoding="utf8")
        export = (apex / "f100.sql").read_text(encoding="utf8")
        for attribute, parameter in (("sessionTimeoutUrl", "p_on_max_session_timeout_url"),
                                     ("sessionIdleTimeoutUrl", "p_on_max_idle_timeout_url")):
            self.assertIn(f"{attribute}: f?p=&APP_ID.:LOGIN:0\n", source)
            self.assertIn(f",{parameter}=>'f?p=&APP_ID.:LOGIN:0'", export)

    def test_apex_login_branding_matches_the_editable_source(self):
        apex = preflight.ROOT / "apex"
        export = (apex / "f100.sql").read_text(encoding="utf-8")
        login = (apex / "app/pages/p09999-login.apx").read_text(encoding="utf-8")
        page_sql = export.split("prompt --application/pages/page_09999\n", 1)[1].split("\nprompt ", 1)[0]
        title = "AI Document Analyzer"
        image_path = "icons/invoice-scanner.png"
        self.assertIn(f"title: Sign in to {title}\n", login)
        self.assertIn(f"name: {title}\n", login)
        self.assertIn(f"fileUrl: #APP_FILES#{image_path}\n", login)
        self.assertIn(f",p_step_title=>'Sign in to {title}'", page_sql)
        self.assertIn(f",p_plug_name=>'{title}'", page_sql)
        self.assertIn(f",p_region_image=>'#APP_FILES#{image_path}'", page_sql)
        css = dedent(re.search(r"(?ms)^\s*```css\n(.*?)^\s*```", login)[1]).strip()
        self.assertIn(",p_inline_css=>wwv_flow_string.join(wwv_flow_t_varchar2(\n"
                      + ",\n".join(f"'{line}'" for line in css.splitlines()) + "))", page_sql)
        footer_pattern = r'(?ms)^ +<div class="inv-credits">\n.*?^ +</div>'
        global_page = (apex / "app/pages/p00000-global-page.apx").read_text(encoding="utf-8")
        footer = dedent(re.search(footer_pattern, login)[0])
        self.assertEqual(footer, dedent(re.search(footer_pattern, global_page)[0]))
        self.assertIn(",p_plug_display_point=>'REGION_POSITION_02'", page_sql)
        self.assertIn(",\n".join(f"'{line}'" for line in footer.splitlines()), page_sql)

        app = (apex / "app/application.apx").read_text(encoding="utf-8")
        self.assertIn(f"    name: {title}\n", app)
        self.assertIn(f"staticValue: {title}\n", app)
        self.assertIn(f"get_application_name,'{title}')", export)
        self.assertIn(f",p_substitution_value_01=>'{title}'", export)
        self.assertIn(f"logo {{\n        type: text\n        text: {title}\n", app)
        self.assertIn(f",p_logo_type=>'T'\n,p_logo_text=>'{title}'", export)

        shared = apex / "app/shared-components"
        self.assertIn(f'file "{image_path}" (\n    mimeType: image/png',
                      (shared / "static-files.apx").read_text(encoding="utf-8"))
        asset_sql = export.split("prompt --application/shared_components/files/icons_invoice_scanner_png\n", 1)[1]
        asset_sql = asset_sql.split("\nprompt ", 1)[0]
        encoded = re.findall(r"wwv_flow_imp\.g_varchar2_table\(\d+\) := '([0-9A-F]+)';", asset_sql)
        self.assertIn(f",p_file_name=>'{image_path}'", asset_sql)
        self.assertEqual(bytes.fromhex("".join(encoded)), (shared / "static-files" / image_path).read_bytes())

    def test_query_profile_uses_only_the_pinned_model_and_operational_views(self):
        manifest = json.loads((preflight.ROOT / "terraform/deploy-studio.json").read_text(encoding="utf-8"))
        self.assertIn("deployment_compartment_id", manifest["outputs"])
        self.assertFalse(preflight.validate_query_profile({}, "sa-saopaulo-1"))
        self.assertTrue(preflight.validate_query_profile({"query_agent_profile": "prepare"}, "us-ashburn-1"))
        with self.assertRaises(preflight.InputError):
            preflight.validate_query_profile({"query_agent_profile": "prepare"}, "sa-saopaulo-1")
        owner = MagicMock()
        post_apply.install_query_profile(owner, "us-ashburn-1", "test-compartment")
        statement = owner.cursor.return_value.__enter__.return_value.execute
        attributes = json.loads(statement.call_args.kwargs["attributes"])
        self.assertEqual(attributes["model"], "xai.grok-4.7")
        self.assertEqual(attributes["credential_name"], "OCI$RESOURCE_PRINCIPAL")
        self.assertTrue(attributes["enforce_object_list"])
        self.assertEqual({view["name"] for view in attributes["object_list"]},
                         {"INV_AI_MONITORING", "INV_AI_TEMPLATES", "INV_AI_AMOUNTS"})

    def test_profile_installers_create_only_missing_profiles(self):
        owner = MagicMock()
        post_apply.install_query_profile(owner, "us-ashburn-1", "test-compartment")
        statement = owner.cursor.return_value.__enter__.return_value.execute.call_args.args[0]
        database = preflight.ROOT / "database"
        sql = (database / "register_native_agent.sql").read_text(encoding="utf8")
        rag = (database / "register_native_rag.sql").read_text(encoding="utf8")
        for script, key in ((statement, "'INV_QUERY_AGENT'"), (sql, "'INV_NATIVE_SQL'"), (rag, "name_")):
            with self.subTest(profile=key):
                self.assertRegex(script, rf"(?is)select count\(\*\) into (\w+) from user_cloud_ai_profiles "
                                         rf"where profile_name={key};\s*if \1=0 then\s*"
                                         rf"dbms_cloud_ai\.create_profile\((?:profile_name=>)?{key},")
                self.assertNotRegex(script, r"(?i)dbms_cloud_ai\.(set_attributes?|drop_profile)\b")
        for profile in ("INV_NATIVE_EMBED", "INV_NATIVE_RAG"):
            self.assertIn(f"configure('{profile}');", rag)

    def test_graph_read_uses_private_rows_and_rechecks_scope_after_inference(self):
        sql = (preflight.ROOT / "database/native_rag.sql").read_text(encoding="utf8").lower()
        graph = sql.split("function graph_answer(")[-1].split("end;")[0]
        self.assertIn("pragma autonomous_transaction", graph)
        self.assertIn("set transaction isolation level read committed;", graph)
        self.assertNotIn("commit;", graph)
        before, after = graph.split("dbms_cloud_ai_agent.rag_tool(")
        self.assertIn("authorize;", before)
        self.assertIn("graph_key:=rawtohex(sys_guid());", before)
        self.assertIn("stage(p_pages);", before)
        success, failure = after.split("exception when others then")
        self.assertLess(success.index("if active_key() is null"), success.index("graph_key:=null;"))
        self.assertLess(success.index("rollback;"), success.index("return result_;"))
        self.assertIn("graph_key:=null; rollback; raise;", failure)

    def test_vector_guide_contains_the_installer_and_policy(self):
        root = preflight.ROOT
        page = (root / "apex/app/pages/p00016-select-ai-rag.apx").read_text(encoding="utf8")
        setup = (root / "database/register_native_rag.sql").read_text(encoding="utf8")
        blocks = {key: unescape(body.replace("\n            ", "\n"))
                  for key, body in re.findall(r'<pre data-setup="(\w+)">(.*?)</pre>', page, re.S)}
        self.assertEqual(blocks["policy"], (root / "database/rag_policy.sql").read_text(encoding="utf8").strip())

        def fragment(start, stop):
            return setup[setup.index(start):setup.index(stop, setup.index(start))].strip()

        for key in ("profile", "index"):
            self.assertIn(fragment("execute immediate q'~select vector_dimension_count", "for a in"), blocks[key])
            self.assertTrue(blocks[key].endswith("end;\n/"))
        self.assertIn(fragment("procedure configure(", "if p_step is null"), blocks["profile"])
        self.assertIn(fragment("for a in", "if p_step in"), blocks["profile"])
        self.assertIn("configure('INV_NATIVE_EMBED');", blocks["profile"])
        self.assertIn(fragment("select count(*) into n from user_cloud_ai_profiles p join",
                               "else\n  dbms_cloud_ai.update_vector_index"), blocks["index"])
        self.assertIn(fragment("select count(*) into n from user_cloud_pipelines",
                               "if p_step='index' then return;"), blocks["index"])

    def test_passage_guide_matches_the_installation_scripts(self):
        root = preflight.ROOT
        page = (root / "apex/app/pages/p00016-select-ai-rag.apx").read_text(encoding="utf8")
        evidence = (root / "database/document_evidence.sql").read_text(encoding="utf8").strip()
        scripts = re.findall(r"String\.raw`(.*?)`;", page, re.S)
        self.assertEqual("\n".join(scripts).replace("\n        ", "\n"), evidence)
        blocks = {key: unescape(body.replace("\n            ", "\n"))
                  for key, body in re.findall(r'<pre data-setup="(\w+)">(.*?)</pre>', page, re.S)}
        for key, name in (("trigger", "queue_evidence.sql"), ("job", "index_job.sql")):
            self.assertEqual(blocks[key], (root / "database" / name).read_text(encoding="utf8").strip())
        self.assertIn(" ".join(blocks["worker"].split()), " ".join(evidence.split()))
        save = page.split("if apex_application.g_x01='save' then")[1].split("elsif")[0]
        self.assertIn(" ".join(save.split()), " ".join(blocks["save"].split()))
        self.assertIn("inv_data.inv_ui.require_permission('ADMIN')", blocks["save"])

    def test_model_guide_uses_the_pinned_artifact_and_never_overwrites_objects(self):
        from scripts.load_document_model import MODELS

        page = preflight.ROOT / "apex/app/pages/p00016-select-ai-rag.apx"
        markup = dedent(page.read_text(encoding="utf8").split("```html\n")[1].split("```")[0])
        scripts = re.findall(r'<pre data-language="Python">(.*?)</pre>', markup, re.S)
        download, extract, upload = map(unescape, scripts)
        for script in (download, extract, upload):
            compile(script, "<Vector Search>", "exec")
        self.assertIn("getpass(", download)
        model = MODELS["small"]
        for script in (extract, upload):
            for value in (model.member, str(model.size), model.sha256):
                self.assertIn(value, script)
        self.assertIn("if_none_match='*'", upload)
        self.assertIn("opc_content_sha256=", upload)
        self.assertIn("if_match=result.headers['etag']", upload)

    def test_guide_checks_only_run_the_displayed_statements(self):
        root = preflight.ROOT
        package = (root / "database/ai_console.sql").read_text(encoding="utf8")
        checks = dict(re.findall(r"when '(\w+)' then v_query:=q'~(.*?)~';", package, re.S))
        self.assertIn("inv_ui.require_permission('ADMIN');", package.split("case p_check")[0])
        self.assertIn("else raise_application_error(-20003,'Unknown check.')", package)
        self.assertEqual(package.count("p_check"), 3)
        shown = {}
        for number in (12, 16, 17):
            source = next((root / "apex/app/pages").glob(f"p{number:05d}-*.apx")).read_text(encoding="utf8")
            for step in source.split('<div id="inv-query-steps"')[1].split("</details>")[:-1]:
                snippets = re.findall(r'<pre data-check="(\w+)">(?:<code>)?(select .*?)(?:</code>)?</pre>', step, re.S)
                self.assertTrue(snippets)
                for key, query in snippets:
                    self.assertNotIn(key, shown)
                    shown[key] = unescape(query.replace("\n            ", "\n"))
            if number == 16:
                body = source.split("<pre data-install>declare\n", 1)[1].split("</pre>", 1)[0]
                model = "declare\n" + dedent(unescape(body)).rstrip().removesuffix("/").rstrip()
                self.assertIn("execute immediate q'~" + model + "~';", package)
        self.assertEqual(checks, shown)
        for tool in ("INV_DOCUMENT_SQL", "INV_NATIVE_RAG_TOOL"):
            self.assertIn(tool, checks["tools"])
        self.assertIn("INV_NATIVE_RAG_IDX", checks["vector_index"])
        self.assertIn("INV_NATIVE_EMBED", checks["embedding_profile"])
        for name in ("activity", "trace"):
            query = checks[name]
            self.assertIn("from inv_query_turn", query)
            self.assertNotRegex(query, r"(?i)\b(question|owner_username|user_prompt)\b")
            self.assertNotIn("answer", re.sub(r"json_value\(answer, '\$\.(route|status|elapsedMs)'", "", query))
        export = (root / "apex/f100.sql").read_text(encoding="utf8")
        process = export.split(",p_process_name=>'RUN_GUIDE_CHECK'", 1)[1].split("end;\n/\n", 1)[0]
        self.assertIn("inv_data.inv_ai_console.guide_result(apex_application.g_x01)", process)
        self.assertIn("p_security_scheme=>wwv_flow_imp.id(6403434533332343)", process)

    def test_apex_settings_and_query_export_matches_the_editable_blocks(self):
        export = (preflight.ROOT / "apex/f100.sql").read_text(encoding="utf-8")
        pages = preflight.ROOT / "apex/app/pages"
        self.assertIn(",p_runtime_api_usage=>'W'", export)
        self.assertNotIn(",p_static_id=>'query-settings'", export)
        self.assertEqual(export.count(",p_static_id=>'select-ai-agent'"), 1)
        self.assertNotIn('class="inv-framework-nav"', export)
        for element in ("inv-profile-toggle", "inv-profile-dialog"):
            self.assertEqual(export.count(f'id="{element}"'), 1)
        self.assertNotIn("inv_data.inv_ai_console.test_team(", export)
        self.assertNotIn('id="inv-test-step"', export)
        self.assertIn('href="f?p=&APP_ID.:12:&APP_SESSION.">Chat controls</a>', export)
        item = export.split(",p_name=>'P13_TEMP_PASSWORD'", 1)[1].split("\n);", 1)[0]
        self.assertIn(",p_item_display_point=>'BODY'", item)
        self.assertIn(",p_display_as=>'NATIVE_PASSWORD'", item)
        self.assertIn(",p_is_persistent=>'N'", item)
        self.assertNotIn("prompt --application/pages/page_00014\n", export)
        self.assertNotIn(",p_static_id=>'query-agent'", export)
        self.assertIn(",p_static_id=>'dashboards'", export)
        files = pages.parent / "shared-components/static-files"
        urls = []
        for name in ("invoice-graph.js", "invoice-assistant.js", "invoice.css", "invoice-transcript.js"):
            key = re.sub(r"[.-]", "_", name)
            block = export.split(f"prompt --application/shared_components/files/{key}\n", 1)[1]
            block = block.split("wwv_flow_imp_shared.create_app_static_file(", 1)[0]
            encoded = re.findall(r"wwv_flow_imp\.g_varchar2_table\(\d+\) := '([0-9A-F]+)';", block)
            payload = (files / name).read_text(encoding="utf8").encode("utf8")
            self.assertEqual(bytes.fromhex("".join(encoded)), payload)
            urls.append(f"#APP_FILES#{name}?v={sha256(payload).hexdigest()[:12]}")
        self.assertIn("wwv_flow_string.join(wwv_flow_t_varchar2(\n" +
                      ",\n".join(f"'{url}'" for url in urls[:2]) + "))", export)
        self.assertIn(f",p_css_file_urls=>'{urls[2]}'", export)
        document_page = (pages / "p00002-documentos.apx").read_text(encoding="utf-8")
        self.assertIn(f"fileUrls: {urls[3]}", document_page)
        self.assertIn(f",p_javascript_file_urls=>'{urls[3]}'", export)
        for page_id in (0, 10, 12, 13, 15, 16, 17, 18, 19):
            source = next(pages.glob(f"p{page_id:05d}-*.apx")).read_text(encoding="utf-8")
            label = f"prompt --application/pages/page_{page_id:05d}\n"
            self.assertEqual(export.count(label), 1)
            page_sql = export.split(label, 1)[1].split("prompt --application/pages/", 1)[0]
            page_sql = apex_export_literals(page_sql)
            if page_id == 16:
                self.assertIn("    alias: VECTOR-SEARCH\n", source)
                self.assertIn(",p_alias=>'VECTOR-SEARCH'", page_sql)
                self.assertEqual(export.count(",p_alias=>'VECTOR-SEARCH'"), 1)
            blocks = re.findall(r"(?m)^[ \t]*```\w+\n([\s\S]*?)^[ \t]*```", source)
            self.assertTrue(blocks)
            for block in blocks:
                quoted = ",\n".join("'" + line.replace("'", "''") + "'" for line in dedent(block).rstrip("\n").splitlines())
                self.assertIn(quoted, page_sql)
        launcher = export.split(",p_static_id=>'query_launcher'", 1)[1].split("end;\n/\n", 1)[0]
        self.assertIn(",p_plug_required_role=>wwv_flow_imp.id(6403543974332343)", launcher)
        processes = (pages.parent / "shared-components/app-processes.apx").read_text(encoding="utf-8")
        self.assertNotIn("CLEAR_QUERY_MEMORY", processes)
        self.assertNotIn("CLEAR_QUERY_MEMORY", export)
        for name in ("ASK_QUERY_AGENT", "RESTORE_QUERY_CONVERSATION", "GRAPH_FRAGMENT",
                     "MANAGE_INV_DASHBOARDS",
                     "MANAGE_INV_CONVERSATIONS"):
            label = f",p_process_name=>'{name}'"
            self.assertEqual(export.count(label), 1)
            process_sql = export.split(label, 1)[1].split("end;\n/\n", 1)[0]
            self.assertIn(",p_security_scheme=>wwv_flow_imp.id(6403543974332343)", process_sql)
            process = processes.split(f"    name: {name}", 1)[1]
            plsql = re.search(r"(?m)^[ \t]*```plsql\n([\s\S]*?)^[ \t]*```", process)[1]
            if name == "ASK_QUERY_AGENT":
                self.assertIn("in ('unclear','sources') then\n            commit;", plsql)
            if name == "MANAGE_INV_CONVERSATIONS":
                # PL/SQL rejects RETURNING CLOB in a direct JSON_OBJECT assignment (PLS-00684).
                self.assertNotRegex(plsql, r"(?is):=\s*json_object\([^;]*returning\s+clob")
            self.assertIn(",\n".join("'" + line.replace("'", "''") + "'" for line in dedent(plsql).rstrip("\n").splitlines()),
                          process_sql)

    def test_public_ipv4_requires_an_explicit_cidr_prefix(self):
        for value in ("0.0.0.0/0", "8.8.8.8/32, 1.1.1.0/24", "8.8.8.8/32,1.1.1.1/32"):
            with self.subTest(value=value):
                preflight.check_cidrs(value)

    def test_batch_report_submits_the_rendered_filter_items(self):
        export = (preflight.ROOT / "apex/f100.sql").read_text(encoding="utf-8")
        page = export.split("prompt --application/pages/page_00002\n", 1)[1].split("\nprompt ", 1)[0]
        self.assertIn(",p_ajax_items_to_submit=>'P2_SEARCH,P2_STATUS'", page)
        dialogs = page.split(",p_plug_name=>'Document field dialogs'", 1)[1].split("\n);", 1)[0]
        self.assertIn(",p_plug_item_display_point=>'ABOVE'", dialogs)
        for name in ("P2_SEARCH", "P2_STATUS"):
            item = page.split(f",p_name=>'{name}'", 1)[1].split("\n);", 1)[0]
            self.assertIn(",p_item_plug_id=>wwv_flow_imp.id(6407500000000193)", item)
            self.assertIn(",p_is_persistent=>'N'", item)
        for value in ("", "8.8.8.8", "1.1.1.0/255.255.255.0", "8.8.8.8/24", "10.0.0.0/24",
                      "1.1.0.0/16", "0.0.0.0/0,1.1.1.1/32", "256.1.1.1/32", "8.8.8.8/32,"):
            with self.subTest(value=value), self.assertRaises(preflight.InputError):
                preflight.check_cidrs(value)

    def test_new_function_network_uses_ipv4_networks_with_a_contained_subnet(self):
        inputs = {"new_vcn_cidr": "10.80.0.0/24", "new_subnet_cidr": "10.80.0.0/25"}
        preflight.check_new_network(inputs)
        for value in ("10.80.0.32/26", "10.81.0.0/25", "10.80.0.0/31", "2001:db8::/24"):
            with self.subTest(value=value), self.assertRaises(preflight.InputError):
                preflight.check_new_network({**inputs, "new_subnet_cidr": value})

    def test_existing_function_network_checks_vcn_compartment_and_private_subnet(self):
        client = Mock()
        inputs = {"existing_network_compartment_id": "ocid1.compartment.oc1..network",
                  "existing_vcn_id": "ocid1.vcn.oc1.iad.network", "existing_subnet_id": "ocid1.subnet.oc1.iad.private"}
        vcn = client.get_vcn.return_value.data
        vcn.id = inputs["existing_vcn_id"]
        vcn.compartment_id = inputs["existing_network_compartment_id"]
        vcn.lifecycle_state = "AVAILABLE"
        subnet = client.get_subnet.return_value.data
        subnet.vcn_id = vcn.id
        subnet.compartment_id = "ocid1.compartment.oc1..other"
        subnet.lifecycle_state = "AVAILABLE"
        subnet.prohibit_public_ip_on_vnic = True
        preflight.check_existing_network(client, inputs, "ocid1.tenancy.oc1..test")
        self.assertEqual(client.mock_calls[:2], [call.get_vcn(inputs["existing_vcn_id"]), call.get_subnet(inputs["existing_subnet_id"])])
        for resource, attribute, value in ((vcn, "compartment_id", "other"), (vcn, "lifecycle_state", "TERMINATED"),
                                           (subnet, "vcn_id", "other"), (subnet, "prohibit_public_ip_on_vnic", False)):
            with self.subTest(attribute=attribute), patch.object(resource, attribute, value), self.assertRaises(preflight.InputError):
                preflight.check_existing_network(client, inputs, "ocid1.tenancy.oc1..test")

    def test_bucket_reuse_requires_readable_private_event_source(self):
        client = Mock()
        bucket = client.get_bucket.return_value.data
        bucket.compartment_id = "target"
        bucket.public_access_type = "NoPublicAccess"
        bucket.storage_tier = "Standard"
        bucket.is_read_only = False
        bucket.object_events_enabled = True
        context = {"compartment": "target", "compartment_mode": "existing",
                   "inputs": {"bucket_mode": "existing", "existing_bucket_name": "uploads"}}
        preflight.check_bucket(client, context)
        for name, value in [("public_access_type", "ObjectRead"), ("object_events_enabled", False),
                            ("is_read_only", True), ("storage_tier", "Archive"), ("compartment_id", "other")]:
            with self.subTest(name=name), patch.object(bucket, name, value), self.assertRaises(preflight.InputError):
                preflight.check_bucket(client, context)
        client.update_bucket.assert_not_called()
        context["inputs"] = {"bucket_mode": "new", "new_bucket_name": "uploads"}
        with self.assertRaisesRegex(preflight.InputError, "already in use"):
            preflight.check_bucket(client, context)

    def test_existing_functions_application_checks_scope_subnet_image_and_read_permissions(self):
        from oci.exceptions import ServiceError

        app_id = "ocid1.fnapp.oc1.iad.shared"
        subnet_id = "ocid1.subnet.oc1.iad.private"
        context = {"compartment_mode": "existing", "compartment": "ocid1.compartment.oc1..deployment",
                   "inputs": {"network_mode": "existing", "existing_subnet_id": subnet_id,
                              "existing_function_application_id": app_id}}
        client = Mock()
        application = SimpleNamespace(compartment_id=context["compartment"], lifecycle_state="ACTIVE",
                                      subnet_ids=[subnet_id], shape="GENERIC_X86", image_policy_config=None)
        client.get_application.return_value.data = application
        client.list_functions.return_value.data = []
        preflight.check_existing_application(client, context)
        self.assertEqual(client.mock_calls, [call.get_application(app_id), call.list_functions(app_id, display_name="extract", limit=1)])
        for field, value, message in (
            ("compartment_id", "other", "deployment compartment"),
            ("lifecycle_state", "INACTIVE", "active Functions"),
            ("subnet_ids", ["other"], "only subnet"),
            ("subnet_ids", [subnet_id, "other"], "only subnet"),
            ("shape", "GENERIC_X86_ARM", "x86 Functions"),
            ("image_policy_config", SimpleNamespace(is_policy_enabled=True), "unsigned"),
        ):
            with self.subTest(field=field, value=value), patch.object(application, field, value), self.assertRaisesRegex(preflight.InputError, message):
                preflight.check_existing_application(client, context)
        for method, permission in ((client.get_application, "FN_APP_READ"), (client.list_functions, "FN_FUNCTION_LIST")):
            method.side_effect = ServiceError(404, "NotAuthorizedOrNotFound", {}, "synthetic error")
            with self.assertRaisesRegex(preflight.InputError, permission):
                preflight.check_existing_application(client, context)
            method.side_effect = None
        client.list_functions.return_value.data = [object()]
        with self.assertRaisesRegex(preflight.InputError, "already contains"):
            preflight.check_existing_application(client, context)
        client.get_application.reset_mock()
        with self.assertRaisesRegex(preflight.InputError, "existing deployment compartment and private subnet"):
            preflight.check_existing_application(client, {**context, "compartment_mode": "new"})
        client.get_application.assert_not_called()

    def test_deployment_form_supports_creation_and_reuse_by_name(self):
        manifest = json.loads((Path(__file__).resolve().parents[1] / "terraform/deploy-studio.json").read_text())
        fields = {field["name"]: field for field in manifest["form"]["fields"]}
        for mode, create, existing, source in [
            ("bucket_mode", "new_bucket_name", "existing_bucket_name", "oci_active_buckets"),
            ("autonomous_database_mode", "autonomous_database_version", "existing_autonomous_database_id",
             "oci_autonomous_oltp_databases"),
        ]:
            self.assertEqual(fields[mode]["default"], "new")
            self.assertEqual(fields[create]["visible_when"], {"field": mode, "equals": "new"})
            self.assertEqual(fields[existing]["visible_when"], {"field": mode, "equals": "existing"})
            self.assertEqual(fields[existing]["options_source"], source)
        self.assertTrue({"function_image_ocid", "function_image_digest", "admin_secret_ocid",
                         "runtime_secret_ocid"}.isdisjoint(fields))
        self.assertEqual(fields["access_cidrs"]["visible_when"], {"field": "autonomous_database_mode", "equals": "new"})
        self.assertEqual(manifest["form"]["email_access_fields"], ["apex_operator", "apex_operator_password"])
        self.assertEqual(fields["new_bucket_name"]["default"], manifest["project_id"])
        self.assertEqual(fields["function_application_mode"]["default"], "new")
        application = fields["existing_function_application_id"]
        self.assertEqual(application["visible_when"], {"field": "function_application_mode", "equals": "existing"})
        self.assertEqual(application["options_source"], "oci_active_functions_applications")
        email_fields = [field for service in manifest["email"]["services"] for field in service["fields"]]
        self.assertEqual([field["input"] for field in email_fields if "input" in field],
                         manifest["form"]["email_access_fields"])
        self.assertEqual(
            [(service["title"], [(field["label"], field.get("output", field.get("input")))
                                 for field in service["fields"]]) for service in manifest["email"]["services"]],
            [
                ("Oracle APEX", [("Access URL", "application_url"), ("Username", "apex_operator"),
                                 ("Password", "apex_operator_password")]),
            ],
        )
        self.assertTrue(all(field["output"] in manifest["outputs"] for field in email_fields if "output" in field))
        self.assertTrue(fields["apex_operator_password"]["secret"])
        self.assertEqual(fields["source_prefix"]["visible_when"], {"field": "bucket_mode", "equals": "existing"})
        self.assertEqual(fields["source_prefix"]["default"], "source/")
        admin = fields["autonomous_database_admin_password"]
        self.assertNotIn("visible_when", admin)
        self.assertEqual(admin["generate_password_when"], {"field": "autonomous_database_mode", "equals": "new"})
        self.assertEqual(fields["autonomous_database_version"]["default"], "26ai:OLTP")
        for name, source in [("existing_vault_id", "oci_active_vaults"), ("existing_key_id", "oci_vault_aes_keys")]:
            self.assertEqual(fields[name]["options_source"], source)
            self.assertEqual(fields[name]["visible_when"], {"field": "vault_mode", "equals": "existing"})
        self.assertEqual(manifest["pre_destroy"]["when"], {"field": "autonomous_database_mode", "equals": "existing"})

    def test_iam_mode_is_selectable_and_preflight_does_not_certify_existing_grants(self):
        manifest = json.loads((Path(__file__).resolve().parents[1] / "terraform/deploy-studio.json").read_text())
        field = next(field for field in manifest["form"]["fields"] if field["name"] == "iam_policy_mode")
        self.assertEqual(field["default"], "create")
        self.assertEqual({option["value"] for option in field["options"]}, {"create", "existing"})
        with self.assertRaisesRegex(preflight.InputError, "Use existing IAM policies"):
            preflight.check_inputs({"inputs": {"network_mode": "new", "iam_policy_mode": "invalid"}})
        with patch.object(preflight, "context_file", return_value={"inputs": {"iam_policy_mode": "existing"}}), \
                patch.object(preflight, "check_inputs"), patch.dict(os.environ, {"DEPLOY_STUDIO_RESULT": "result.json"}), \
                patch.object(Path, "write_text") as write:
            self.assertEqual(preflight.main(), 0)
            events = json.loads(write.call_args.args[0])["events"]
            self.assertEqual([(event["name"], event["status"]) for event in events],
                             [("AI Document Analyzer", "passed"), ("Existing IAM policies", "warning")])
            self.assertIn("Validate does not verify these grants", events[1]["message"])

    def test_networking_form_defaults_inventory_and_public_ipv4(self):
        manifest = json.loads((Path(__file__).resolve().parents[1] / "terraform/deploy-studio.json").read_text())
        fields = {field["name"]: field for field in manifest["form"]["fields"]}
        groups = manifest["form"]["groups"]
        networking = next(group for group in groups if group["id"] == "network")
        self.assertEqual(networking["title"], "Networking")
        self.assertEqual(networking["items"][-1], {"kind": "field", "name": "access_cidrs"})
        self.assertEqual([group["id"] for group in groups if any(
            item["name"] == "access_cidrs" for item in group["items"]
        )], ["network"])
        access = fields["access_cidrs"]
        self.assertEqual(access["default"], "0.0.0.0/0")
        self.assertTrue(access["required"])
        self.assertNotIn("help_text", access)
        mask = re.compile(access["pattern"])
        for value in (access["default"], "8.8.8.8/32", "8.8.8.8/32, 1.1.1.1/32, 1.1.1.0/24"):
            with self.subTest(value=value):
                self.assertIsNotNone(mask.fullmatch(value))
        for value in ("8.8.8.8", "256.1.1.1/32", "8.8.8.8/33", "8.8.8.8/32,", "0.0.0.0/0,1.1.1.1/32"):
            with self.subTest(value=value):
                self.assertIsNone(mask.fullmatch(value))
        self.assertEqual(fields["network_mode"]["default"], "new")
        self.assertEqual(fields["new_vcn_cidr"]["default"], "10.80.0.0/24")
        self.assertEqual(fields["new_subnet_cidr"]["default"], "10.80.0.0/25")
        for name in ("new_vcn_cidr", "new_subnet_cidr"):
            self.assertEqual(fields[name]["visible_when"], {"field": "network_mode", "equals": "new"})
        for name, source, parent in (("existing_network_compartment_id", "oci_network_compartments", None),
                                      ("existing_vcn_id", "oci_active_vcns", "existing_network_compartment_id"),
                                      ("existing_subnet_id", "oci_private_subnets", "existing_vcn_id")):
            self.assertEqual(fields[name]["options_source"], source)
            self.assertEqual(fields[name].get("options_parent"), parent)
            self.assertEqual(fields[name]["visible_when"], {"field": "network_mode", "equals": "existing"})

    def test_oracle_statement_delimiters(self):
        script = "create table t (id number);\n/\nbegin\n null;\nend;\n/\n"
        self.assertEqual(list(post_apply.units(script)), ["create table t (id number)", "begin\n null;\nend;"])
        with self.assertRaises(ValueError):
            list(post_apply.units("create table t(id number);"))

    def test_mcp_guide_provisions_only_the_team_entry_points(self):
        page = preflight.ROOT / "apex/app/pages/p00019-mcp-server.apx"
        markup = dedent(page.read_text(encoding="utf8").split("```html\n")[1].split("```")[0])
        scripts = re.findall(r'<pre(?: data-language="SQL")?>(.*?)</pre>', markup, re.S)
        endpoint, grants, register, check, pair = map(unescape, scripts)
        self.assertNotIn("SQLcl", markup)
        for script, name in ((endpoint, "verified"), (grants, "principal"), (pair, "pairing")):
            self.assertIn("set define on", script)
            self.assertIn(f"accept {name} char prompt ", script)
            self.assertIn(f"'&{name}'", script)
            self.assertTrue(script.endswith(f"undefine {name}"))
        for script in (grants, register, pair):
            self.assertIn("end;\n/", script)
        self.assertIn("and '&verified' = 'YES'", endpoint)
        self.assertIn("and not exists (select 1 from inv_data.inv_mcp_endpoint)", endpoint)
        self.assertEqual(endpoint.count("from v$pdbs"), 2)
        self.assertIn("accept pairing char prompt 'One-time code: ' hide", pair)
        for setting in ("set echo off", "set verify off", "set serveroutput on"):
            self.assertLess(pair.index(setting), pair.index("accept pairing"))
        self.assertIn("dbms_output.put_line('Fingerprint: ' || fingerprint)", pair)
        self.assertEqual(pair.count("&pairing"), 1)
        self.assertIn("from user_ai_agent_tools", check)
        source = preflight.ROOT / "database/register_mcp_account.sql"
        self.assertEqual(grants, source.read_text(encoding="utf8").strip())
        self.assertEqual(re.findall(r"'grant (.*?)'", grants.lower()), [
            "create session to ", "execute on dbms_cloud_ai_agent to ",
            "execute on inv_data.inv_mcp_pair to ", "execute on inv_data.inv_mcp_dispatch to ",
            "execute on inv_data.inv_ask_team to ", "inherit privileges on user ",
        ])
        self.assertIn("'function' value 'INV_DATA.INV_ASK_TEAM'", register)
        self.assertIn("inv_data.inv_mcp_pair", pair.lower())

    def test_mcp_and_apex_use_document_policy_at_the_server_boundary(self):
        root = preflight.ROOT
        apex = (root / "apex/app/shared-components/app-processes.apx").read_text("utf8")
        export = (root / "apex/f100.sql").read_text("utf8").replace("''", "'")
        for source in (apex, export):
            self.assertIn("inv_query_history.ask(apex_application.g_x01,apex_application.g_x02,p_consent=>'Y')", source)
        cursor = Mock()
        post_apply.execute_script(cursor, "device_session")
        dispatch, = [call.args[0] for call in cursor.execute.call_args_list
                     if "create or replace function inv_data.inv_mcp_dispatch(" in call.args[0]]
        query = "inv_query_history.ask(p_question,v_thread,p_consent=>'Y',p_mcp_grant=>v_grant)"
        self.assertIn(query, dispatch)
        before, after = dispatch.split(query)
        self.assertIn("v_grant:=team_grant()", before)
        self.assertIn("verify_device;", after)

    def test_mcp_dispatch_keeps_its_plsql_terminator(self):
        cursor = Mock()
        post_apply.execute_script(cursor, "device_session")
        dispatch, = [call.args[0] for call in cursor.execute.call_args_list
                     if "create or replace function inv_data.inv_mcp_dispatch(" in call.args[0]]
        self.assertTrue(dispatch.endswith("end;"))

    def test_mcp_install_preserves_package_terminators_and_limits_grants(self):
        self.assertLess(preflight.SQL_FILES.index("mcp_devices"), preflight.SQL_FILES.index("grants"))
        cursor = Mock()
        post_apply.execute_script(cursor, "mcp_devices")
        units = [args[0][0] for args in cursor.execute.call_args_list]
        self.assertEqual(len(units), 4)
        for sql in units:
            self.assertTrue(sql.endswith(";"), sql.splitlines()[0])
        cursor.reset_mock()
        post_apply.execute_script(cursor, "grants")
        grants = [args[0][0].lower() for args in cursor.execute.call_args_list if "inv_mcp" in args[0][0].lower()]
        self.assertEqual(grants, ["grant execute on inv_mcp_devices_ui to inv_apex"])

    def test_delivery_is_conditional_and_bound_to_stack(self):
        client = Mock()
        outputs = {"event_rule_id": "rule", "function_id": "function"}
        rule = SimpleNamespace(id="rule", compartment_id="scope", is_enabled=False,
                               actions=SimpleNamespace(actions=[SimpleNamespace(function_id="function")]))
        client.get_rule.return_value = SimpleNamespace(headers={"etag": "first"}, data=rule)
        sdk = SimpleNamespace(events=SimpleNamespace(models=SimpleNamespace(UpdateRuleDetails=SimpleNamespace)))
        with patch.dict(sys.modules, {"oci": sdk}):
            with self.assertRaises(ValueError):
                post_apply.delivery(client, outputs, "other", True)
            post_apply.delivery(client, outputs, "scope", False)
            client.update_rule.assert_not_called()
            post_apply.delivery(client, outputs, "scope", True)
            client.update_rule.assert_called_once_with("rule", SimpleNamespace(is_enabled=True), if_match="first")

    def test_function_probe_retries_propagation_and_requires_the_read_only_response(self):
        from oci.exceptions import ServiceError

        host = "test1.functions.us-chicago-1.oci.oraclecloud.com"
        outputs = self.endpoint_outputs(host)
        config = {"region": "us-chicago-1"}
        unavailable = ServiceError(404, "NotAuthorizedOrNotFound", {}, "not ready")
        with patch("oci.functions.FunctionsInvokeClient") as factory, patch.object(post_apply.time, "sleep") as sleep:
            invoke = factory.return_value.invoke_function
            for content, passes in ((b'{"status":"superseded"}', True), (b'{"status":"ignored"}', False)):
                with self.subTest(content=content):
                    body = Mock(raw=io.BytesIO(content))
                    invoke.side_effect = [unavailable, SimpleNamespace(status=200, data=body)]
                    if passes:
                        post_apply.verify_function(config, outputs)
                    else:
                        with self.assertRaisesRegex(RuntimeError, "read-only result"):
                            post_apply.verify_function(config, outputs)
                    body.close.assert_called_once()
                    self.assertEqual(invoke.call_args.args, (outputs["function_id"],))
                    self.assertEqual(invoke.call_args.kwargs["fn_invoke_type"], "sync")
                    self.assertEqual(json.loads(invoke.call_args.kwargs["invoke_function_body"]),
                                     {"batch_id": -1, "generation": -1})
            factory.assert_called_with(config, service_endpoint=f"https://{host}", timeout=(5, 40))
            self.assertEqual(sleep.call_args_list, [call(5), call(5)])

    def test_delivery_activates_only_after_the_function_probe(self):
        outputs = {**self.endpoint_outputs("test1.functions.us-chicago-1.oci.oraclecloud.com"),
                   "db_dsn": "fixture", "bucket_compartment_id": "target", "runtime_secret_ocid": "secret",
                   "apex_base_url": "https://db.example/ords/apex", "deployment_compartment_id": "deployment"}
        context = {"region": "us-chicago-1", "deployment_id": "fixture", "terraform_outputs": outputs,
                   "inputs": {"apex_operator": "invoice_admin", "autonomous_database_mode": "existing", "bucket_mode": "existing"}}
        secrets = {"inputs": {"apex_operator_password": "synthetic", "autonomous_database_admin_password": "synthetic"}}
        flow = Mock()
        with (patch("oci.events.EventsClient") as events, patch("oci.secrets.SecretsClient"),
              patch("oci.object_storage.ObjectStorageClient"), patch("oracledb.connect"),
              patch("deploy.hooks.admin_password.configure_admin_password"), patch("deploy.hooks.database_target.check_install_target"),
              patch.multiple(post_apply, context_file=Mock(side_effect=[context, secrets] * 2), config_for=Mock(),
                             read_password=Mock(), prepare_users=Mock(), enable_retry=Mock(), schema_session=MagicMock(),
                             install_data=Mock(), record_vision_inventory=Mock(),
                             create_workspace=Mock(), install_apex=Mock(),
                             delivery=flow.delivery, verify_function=flow.verify_function)):
            flow.verify_function.side_effect = RuntimeError("Function unavailable")
            with self.assertRaisesRegex(RuntimeError, "Function unavailable"):
                post_apply.install([])
            flow.delivery.assert_called_once_with(events.return_value, outputs, "target", False)
            flow.reset_mock(side_effect=True)
            self.assertEqual(post_apply.install([]), {"application_url": "https://db.example/ords/f?p=100:1"})
            self.assertEqual(flow.mock_calls, [call.delivery(events.return_value, outputs, "target", False),
                                               call.verify_function(post_apply.config_for.return_value, outputs),
                                               call.delivery(events.return_value, outputs, "target", True)])

    def test_inventory_records_only_visual_on_demand_models_in_the_deployment_region(self):
        region = "us-ashburn-1"
        image = [SimpleNamespace(input="IMAGE", output="TEXT")]
        text = [SimpleNamespace(input="TEXT", output="TEXT")]

        def model(key, access, inputs, mode, placement=region):
            return SimpleNamespace(model_id=key, model_access=access, modality_support=inputs,
                                   availability=[SimpleNamespace(region=placement, serving_modes=[mode])])

        records = [model("google.gemini-test", "PROXY", image, "ON_DEMAND"),
                   model("meta.vision-test", "HOSTED", image, "ON_DEMAND"),
                   model("meta.text-test", "HOSTED", text, "ON_DEMAND"),
                   model("meta.dedicated-test", "HOSTED", image, "DEDICATED"),
                   model("meta.other", "HOSTED", image, "ON_DEMAND", "us-chicago-1")]
        session = MagicMock()
        with (patch("oci.generative_ai.GenerativeAiClient"),
              patch("oci.pagination.list_call_get_all_results", return_value=SimpleNamespace(data=records)) as list_all):
            post_apply.record_vision_inventory(session, {"region": region}, "deployment")
        self.assertEqual(list_all.call_args.args[1], "deployment")
        self.assertEqual(list_all.call_args.kwargs["serving_mode"], ["ON_DEMAND"])
        bindings = session.cursor.return_value.__enter__.return_value.execute.call_args.kwargs
        self.assertEqual(bindings["compartment"], "deployment")
        self.assertEqual(json.loads(bindings["inventory"]), [{"id":"google.gemini-test","access":"PROXY"},
                                                             {"id":"meta.vision-test","access":"HOSTED"}])

    def test_hook_returns_phase_and_safe_code_only_on_failure(self):
        with patch.dict(os.environ, {"DEPLOY_STUDIO_OUTPUT": "result.json"}), patch.object(
                post_apply, "install", side_effect=RuntimeError("ORA-01017 sensitive message")), patch.object(
                Path, "write_text") as result:
            self.assertEqual(post_apply.main(), 1)
            data = json.loads(result.call_args.args[0])
        self.assertEqual(data["events"][0]["level"], "error")
        self.assertIn("ORA-01017", data["events"][0]["message"])
        self.assertNotIn("sensitive", data["events"][0]["message"])

    def test_apex_deployment_url(self):
        self.assertEqual(post_apply.application_url("https://db.example/ords/apex"),
                         "https://db.example/ords/f?p=100:1")
        with self.assertRaises(ValueError):
            post_apply.application_url("http://db.example/ords/apex")

    def test_runtime_password_does_not_break_quoted_ddl(self):
        self.assertTrue(preflight.password_valid("Good!1234_test", "INV_FN"))
        self.assertFalse(preflight.password_valid('Bad"1234_test', "INV_FN"))
        self.assertFalse(preflight.password_valid("xInv_Fn1234_safe", "INV_FN"))

    @staticmethod
    def endpoint_outputs(host, function="ocid1.fnfunc.oc1.ord.test123"):
        return {"function_id": function, "function_invoke_url": f"https://{host}/20181201/functions/{function}/actions/invoke",
                "object_namespace": "testns", "bucket_name": "invoice-test"}

    def test_resource_principal_install_can_resume_after_grant(self):
        for present in (0, 1):
            with self.subTest(schema_grant_present=present):
                host = ("test1.functions.us-chicago-1.oci.oraclecloud.com",
                        "test1.us-chicago-1.functions.oci.oraclecloud.com")[present]
                admin = MagicMock()
                cur = admin.cursor.return_value.__enter__.return_value
                cur.fetchone.side_effect = [(1,), (present,)]
                base = post_apply.enable_retry(admin, "us-chicago-1", self.endpoint_outputs(host + ":443"))
                self.assertEqual(base, "https://objectstorage.us-chicago-1.oraclecloud.com/n/testns/b/invoice-test/o/")
                statements = [call.args[0].lower() for call in cur.execute.call_args_list]
                self.assertEqual(sum("enable_resource_principal(" in sql for sql in statements), 1 - present)
                grants = [call.kwargs["host"] for call in cur.execute.call_args_list if "append_host_ace" in call.args[0]]
                self.assertEqual(grants, [host, "objectstorage.us-chicago-1.oraclecloud.com"])

    def test_endpoints_follow_the_sdk_region_realm(self):
        host = "test1.functions.us-gov-ashburn-1.oci.oraclegovcloud.com"
        outputs = self.endpoint_outputs(host, "ocid1.fnfunc.oc3.us-gov-ashburn-1.test123")
        outputs["bucket_name"] = "invoice fixture"
        hosts, base = post_apply.regional_endpoints("us-gov-ashburn-1", outputs)
        self.assertEqual(hosts, (host, "objectstorage.us-gov-ashburn-1.oraclegovcloud.com"))
        self.assertEqual(base, "https://objectstorage.us-gov-ashburn-1.oraclegovcloud.com/n/testns/b/invoice%20fixture/o/")
        with self.assertRaisesRegex(ValueError, "region"):
            post_apply.regional_endpoints("unregistered-1", outputs)
        with patch("oci.regions.endpoint_for", return_value="https://example.test"), self.assertRaisesRegex(
            ValueError, "Object Storage endpoint"
        ):
            post_apply.regional_endpoints("us-gov-ashburn-1", outputs)

    def test_invalid_invocation_authorities_and_paths_never_reach_database(self):
        host = "test1.functions.us-chicago-1.oci.oraclecloud.com"
        outputs = self.endpoint_outputs(host)
        real = outputs["function_invoke_url"]
        for invalid in (
            real.replace("https:", "http:"), real.replace(host, host + ":1443"),
            real.replace(host, "user@" + host), real.replace(host, host + "@example.test"),
            real.replace(host, host + ".example.test"), real.replace(host, "extra." + host),
            real.replace("us-chicago-1", "us-phoenix-1"), real.replace("oraclecloud.com", "oraclegovcloud.com"),
            real.replace("test123", "other"), real + "?q=1", real + "#fragment", real + "/",
        ):
            with self.subTest(url=invalid):
                admin = MagicMock()
                with self.assertRaisesRegex(ValueError, "invocation URL"):
                    post_apply.enable_retry(admin, "us-chicago-1", {**outputs, "function_invoke_url": invalid})
                admin.cursor.assert_not_called()

    def test_catalog_upload_does_not_replace_an_existing_object(self):
        from oci.exceptions import ServiceError

        storage = Mock()
        outputs = {"object_namespace": "tenant", "bucket_name": "new", "source_prefix": "source/"}
        catalog = '{"name":"Invoice Catalog"}'
        post_apply.put_initial_catalog(storage, outputs, catalog)
        storage.put_object.assert_called_once_with("tenant", "new", "source/invoice-catalog.json",
                                                   catalog.encode(), content_type="application/json", if_none_match="*")
        storage.put_object.side_effect = ServiceError(412, "PreconditionFailed", {}, "exists")
        existing = storage.get_object.return_value.data
        existing.content = catalog.encode()
        post_apply.put_initial_catalog(storage, outputs, catalog)
        existing.content += b"!"
        with self.assertRaisesRegex(ValueError, "different content"):
            post_apply.put_initial_catalog(storage, outputs, catalog)
        self.assertEqual(existing.close.call_count, 2)


if __name__ == "__main__":
    unittest.main()
