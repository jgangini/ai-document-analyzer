"""Run the shipped APEX markup and scripts with deterministic AJAX responses in Chromium."""

import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "apex/app"
FILES = APP / "shared-components/static-files"
BROWSER = shutil.which("chromium") or shutil.which("google-chrome") or next(
    (str(p) for var in ("ProgramFiles", "ProgramFiles(x86)") if os.environ.get(var)
     for p in [Path(os.environ[var]) / "Microsoft/Edge/Application/msedge.exe"] if p.is_file()), None)


def global_markup():
    page = (APP / "pages/p00000-global-page.apx").read_text(encoding="utf8")
    return re.search(r"```html\n(.*?)\n\s*```", page, re.S)[1]


def query_launcher_markup():
    page = (APP / "pages/p00000-global-page.apx").read_text(encoding="utf8")
    launcher = page.split("    region query_launcher (", 1)[1]
    return re.search(r"```html\n(.*?)\n\s*```", launcher, re.S)[1]


class ProcessingHistoryTest(unittest.TestCase):
    def test_history_preserves_pdf_owner_and_keeps_durable_originals_after_24_hours(self):
        page = (APP / "pages/p00001-lotes.apx").read_text(encoding="utf8")
        # APEX column defaults can override the SQL order after a refresh.
        self.assertNotIn("defaultSequence:", page)
        initial = page.split("process newest_first (", 1)[1].split("process hide_execution", 1)[0]
        self.assertIn("apex_region.reset(", initial)
        self.assertIn("point: beforeHeader", initial)
        query = page.split("```sql\n", 1)[1].split("```", 1)[0].strip()
        query = query.replace(
            "apex_page.get_url(p_page => 2, p_clear_cache => '2', p_items => 'P2_BATCH', p_values => to_char(batch_id))",
            "batch_url(batch_id)",
        ).replace(
            "apex_page.get_url(p_page => 2, p_clear_cache => '2', p_items => 'P2_TEST', p_values => pdf_id)",
            "fields_url(pdf_id)",
        ).replace(
            "apex_page.get_url(p_page => 8, p_request => 'DOWNLOAD', p_items => 'P8_TEST_ID', p_values => pdf_id)",
            "pdf_url(pdf_id)",
        ).replace(
            "apex_page.get_url(p_page => 8, p_request => 'DOWNLOAD_ZIP', p_items => 'P8_BATCH_ID', p_values => to_char(batch_id))",
            "zip_url(batch_id)",
        ).replace("inv_data.inv_ui.permitted('ADMIN')", "is_admin()")
        views = (ROOT / "database/uploads.sql").read_text(encoding="utf8")
        pdf_view = views.split("create or replace view inv_v_tests as\n", 1)[1].split("\n/", 1)[0]
        pdf_view = (pdf_view.replace("inv_ui.permitted('REVIEW')", "permitted()")
                    .replace("systimestamp-interval '10' minute", "'2026-12-11 11:50:00'")
                    .replace("systimestamp-interval '1' day", "'2026-12-10 12:00:00'"))
        pdf_view = re.sub(r"json_table\(p\.result_json,.*?\)\) j", "json_each(p.result_json) j", pdf_view, flags=re.S)
        for column, key in (("field_key", "key"), ("method", "method"), ("status", "status")):
            pdf_view = pdf_view.replace(f"j.{column}", f"json_extract(j.value, '$.{key}')")

        with sqlite3.connect(":memory:") as db:
            actor = "Alice"
            allowed = True
            admin = True
            db.create_function("sys_context", 2, lambda *_: actor)
            db.create_function("permitted", 0, lambda: int(allowed))
            db.create_function("is_admin", 0, lambda: int(admin))
            db.create_function("nvl", 2, lambda value, default: default if value is None else value)
            db.create_function("to_char", 1, lambda value: str(value) if value is not None else None)
            db.create_function("initcap", 1, str.title)
            db.create_function("instr", 3, lambda value, token, _: value.rfind(token) + 1)
            db.create_function("batch_url", 1, lambda batch_id: f"batch:{batch_id}")
            db.create_function("fields_url", 1, lambda pdf_id: f"fields:{pdf_id}")
            db.create_function("pdf_url", 1, lambda pdf_id: f"pdf:{pdf_id}")
            db.create_function("zip_url", 1, lambda batch_id: f"zip:{batch_id}")
            db.executescript("""
                create table apex_collections(collection_name, seq_id, c001, blob001);
                insert into apex_collections values ('INV_UI_TEST', 1, 'f', x'25504446');
                attach ':memory:' as inv_data;
                create table inv_data.inv_monitoring(batch_id, object_key, target_key, version_id, state, processed_docs, expected_docs, created_at);
                create table inv_data.inv_processing(test_id, version_id, filename, state, stage, created_at, updated_at, error_code, actor, file_data, object_key, object_etag);
                create table inv_data.inv_templates(version_id, name);
                create table inv_data.inv_template_fields(version_id, field_key);
                create view inv_data.inv_execution_fields as
                    select p.test_id,f.field_key from inv_processing p join inv_template_fields f on f.version_id=p.version_id;
                create table inv_data.inv_direct_review(test_id, field_key);
                insert into inv_data.inv_template_fields values(1, 'qa_ref');
                create view inv_data.inv_v_batches as
                    select b.*, t.name as template_name, 1 as can_download, 1 as is_owner from inv_monitoring b
                      join inv_templates t on t.version_id = b.version_id where permitted()=1;
                insert into inv_data.inv_templates values (1, 'Invoice Catalog'), (2, 'Archived Billing');
                insert into inv_data.inv_monitoring values
                    (8, 'source/invoices.zip', 'FACTURAS', 2, 'DONE', 4, 4, '2026-12-11 11:00:00');
                insert into inv_data.inv_processing values
                    ('a',1,'invoice.pdf','DONE','DONE','2026-12-11 11:46:00','2026-12-11 11:49:00',NULL,'ALICE',x'25504446',NULL,NULL),
                    ('b',1,'other-user.pdf','DONE','DONE','2026-12-11 11:47:00','2026-12-11 11:49:00',NULL,'BOB',x'25504446',NULL,NULL),
                    ('c',1,'expired.pdf','DONE','DONE','2026-12-10 11:59:00','2026-12-10 12:00:00',NULL,'ALICE',x'25504446',NULL,NULL),
                    ('d',1,'timeout.pdf','RUNNING','RUNNING','2026-12-11 11:35:00','2026-12-11 11:40:00',NULL,'ALICE',x'25504446',NULL,NULL),
                    ('e',1,'removed.pdf','DONE','DONE','2026-12-11 11:34:00','2026-12-11 11:38:00',NULL,'ALICE',NULL,NULL,NULL),
                    ('f',1,'session.pdf','DONE','DONE','2026-12-11 11:33:00','2026-12-11 11:37:00',NULL,'ALICE',NULL,NULL,NULL),
                    ('g',1,'persistent.pdf','DONE','DONE','2026-12-01 12:00:00','2026-12-01 12:10:00',NULL,'ALICE',NULL,
                     'source/persistent.pdf/receipt/original/persistent.pdf','etag-1');
                create table inv_data.inv_test_page(test_id, page_no, corrected_lines, pending_lines);
                alter table inv_data.inv_processing add pages_total integer;
                alter table inv_data.inv_processing add result_json text;
                alter table inv_data.inv_processing add history_hidden_at text;
                alter table inv_data.inv_monitoring add history_hidden_at text;
                update inv_data.inv_processing set result_json='[{"key":"qa_ref","method":"genai"}]' where test_id='f';
            """)
            access = (ROOT / "database/document_access.sql").read_text(encoding="utf8")
            direct = access.split("create or replace view inv_access_direct as\n", 1)[1].split("\n/", 1)[0]
            db.executescript("""
                create view inv_data.inv_access_actor as select upper(sys_context('APEX$SESSION','APP_USER')) username where permitted()=1;
                create table inv_data.inv_read_grantees(username,group_id,test_id,version_id,folder,template_until);
            """)
            paths = access.split("create or replace view inv_direct_paths as\n", 1)[1].split("\n/", 1)[0]
            db.execute("create view inv_data.inv_direct_paths as " + paths)
            db.execute("create view inv_data.inv_access_direct as " + direct)
            db.execute("create view inv_data.inv_v_tests as " + pdf_view)
            def history(search=None, status=None):
                return db.execute(query, {"P1_SEARCH": search, "P1_STATUS": status}).fetchall()

            self.assertEqual([row[:12] for row in history()], [
                ("invoice.pdf", "Direct", "Complete", "1 / 1", "Invoice Catalog", "2026-12-11 11:46:00", "DONE", 1, 1,
                 "fields:a", "pdf:a", "invoice.pdf"),
                ("timeout.pdf", "Direct", "Error", "0 / 1", "Invoice Catalog", "2026-12-11 11:35:00", "ERROR", 2, 1,
                 None, None, "timeout.pdf"),
                ("removed.pdf", "Direct", "Complete", "1 / 1", "Invoice Catalog", "2026-12-11 11:34:00", "DONE", 3, 1,
                 "fields:e", None, "removed.pdf"),
                ("session.pdf", "Direct", "Needs review", "1 / 1", "Invoice Catalog", "2026-12-11 11:33:00", "REVIEW", 4, 1,
                 "fields:f", "pdf:f", "session.pdf"),
                ("source/invoices.zip", "Batch", "Complete", "4 / 4", "Archived Billing", "2026-12-11 11:00:00", "DONE", 5, 1,
                 "batch:8", "zip:8", "invoices.zip"),
                ("expired.pdf", "Direct", "Complete", "1 / 1", "Invoice Catalog", "2026-12-10 11:59:00", "DONE", 6, 1,
                 "fields:c", None, "expired.pdf"),
                ("source/persistent.pdf/receipt/original/persistent.pdf", "Direct", "Complete", "1 / 1", "Invoice Catalog",
                 "2026-12-01 12:00:00", "DONE", 7, 1, "fields:g", "pdf:g", "persistent.pdf"),
            ])
            self.assertEqual([row[0] for row in history("  billing  ", "DONE")], ["source/invoices.zip"])
            self.assertEqual([row[0] for row in history("error", "ERROR")], ["timeout.pdf"])
            self.assertEqual([row[0] for row in history("session", "REVIEW")], ["session.pdf"])
            self.assertEqual([row[0] for row in history("source/persistent.pdf", "DONE")],
                             ["source/persistent.pdf/receipt/original/persistent.pdf"])
            self.assertEqual(history("billing", "ERROR"), [])
            self.assertEqual(history("%"), [])
            for field_status in ("ambiguous", "invalid"):
                db.execute("update inv_data.inv_processing set result_json=? where test_id='e'",
                           (json.dumps([{"key": "qa_ref", "status": field_status, "method": "native"}]),))
                self.assertEqual(history("removed.pdf", "REVIEW")[0][2], "Needs review")
            db.execute("insert into inv_data.inv_direct_review values ('f', 'qa_ref')")
            self.assertEqual(history("session.pdf", "DONE")[0][2], "Complete")
            self.assertEqual(history("billing", "DONE")[0][-1], "Batch:8")
            self.assertEqual(history("invoice.pdf", "DONE")[0][-1], "Direct:a")
            db.execute("update inv_data.inv_processing set pages_total=100, state='RUNNING', "
                       "updated_at='2026-12-11 11:59:00' where test_id='a'")
            self.assertEqual(history("invoice.pdf", "RUNNING")[0][12:14], (0, 100))
            db.executemany("insert into inv_data.inv_test_page values ('a', ?, 2, ?)",
                           [(i, int(i == 1)) for i in range(1, 35)])
            self.assertEqual(history("invoice.pdf", "RUNNING")[0][12:14], (34, 100))
            db.executemany("insert into inv_data.inv_test_page values ('a', ?, 1, 0)", [(i,) for i in range(35, 101)])
            db.execute("update inv_data.inv_processing set state='DONE' where test_id='a'")
            self.assertEqual(history("invoice.pdf", "REVIEW")[0][12:14], (100, None))
            db.execute("update inv_data.inv_test_page set pending_lines=0 where test_id='a'")
            self.assertEqual(history("invoice.pdf", "DONE")[0][12:14], (100, None))
            self.assertEqual(db.execute(
                "select pages_total,corrected_lines,pending_lines from inv_data.inv_v_tests where test_id='a'").fetchone(), (100, 134, 0))
            db.execute("update inv_data.inv_processing set state='ERROR' where test_id='a'")
            self.assertEqual(history("invoice.pdf", "ERROR")[0][12:14], (100, None))
            db.execute("update inv_data.inv_processing set state='DONE' where test_id='a'")
            admin = False
            self.assertTrue(all(row[-1] is None for row in history()))
            db.execute("update inv_data.inv_processing set history_hidden_at='2026-12-12' where test_id='a'")
            self.assertEqual(history("invoice.pdf", "DONE"), [])
            self.assertEqual(db.execute("select file_data from inv_data.inv_processing where test_id='a'").fetchone()[0], b"%PDF")
            actor = "Bob"
            self.assertEqual([row[0] for row in history()], ["other-user.pdf", "source/invoices.zip"])
            self.assertEqual(history("persistent.pdf"), [])
            db.execute("insert into inv_data.inv_read_grantees(username,test_id) values ('BOB','g')")
            admin = True
            self.assertEqual(history("persistent.pdf")[0][10], "pdf:g")
            self.assertIsNone(history("persistent.pdf")[0][-1])
            db.execute("delete from inv_data.inv_read_grantees")
            self.assertEqual(history("persistent.pdf"), [])
            allowed = False
            self.assertEqual(history(), [])

    @unittest.skipUnless(BROWSER, "A local Chromium browser is required for the history layout test")
    def test_history_scrolls_only_rows_and_marks_literal_matches(self):
        page = (APP / "pages/p00001-lotes.apx").read_text(encoding="utf8")
        css = re.search(r"```css\n(.*?)\n\s*```", page, re.S)[1]
        script = re.search(r"```javascript\n(.*?)\n\s*```", page, re.S)[1]
        toolbar = re.search(r"```html\n(.*?)\n\s*```", page, re.S)[1]
        status_cell = page.split("column STATUS_LABEL (", 1)[1].split("```html", 1)[1].split("```", 1)[0]
        self.assertNotIn("#SOURCE_TYPE", status_cell)  # APEX substitutes the rendered badge here.
        review_cell = status_cell.split("{if PAGES_TOTAL/}")[0].replace("#STATE_CODE!ATTR#", "REVIEW").replace("#STATUS_LABEL!HTML#", "Needs review")
        status_cell = status_cell.replace("{if PAGES_TOTAL/}", "").replace("{endif/}", "")
        for key, value in {"STATE_CODE":"RUNNING", "STATUS_LABEL":"Processing",
                           "PAGES_DONE":"34", "PAGES_TOTAL":"100"}.items():
            status_cell = re.sub(fr"#{key}!(ATTR|HTML)#", value, status_cell)
        fixture = """
        <style>
          body { margin: 0; font: 16px sans-serif; }
          .t-Body-contentInner { padding: 16px; }
          .t-Body-main { padding-block-end: 44px; }
          .a-Icon { width: 12px; height: 12px; font: 12px/16px sans-serif; }
          .a-Icon::before { content: "▸"; }
          .inv-processing-history { margin-bottom: 16px; padding: 16px; }
          #t_Footer { position: fixed; inset: auto 0 0; height: 40px; }
        </style>
        <div class="t-Body-main"><main class="t-Body-contentInner">
        """ + toolbar + """
        <section id="R6405577465332370" class="inv-processing-history">
          <div class="t-Region-header"><h2>Executions</h2><div class="t-Region-headerItems--buttons"></div></div>
          <div class="t-Report-wrap">
            <div class="t-Report-tableWrap">
              <table class="t-Report-report">
                <thead><tr><th id="FILE_NAME">File</th><th id="TEMPLATE_NAME">Template</th><th>Actions</th></tr></thead>
                <tbody><tr><td headers="FILE_NAME"><span class="inv-history-path"
                  data-path="source/Group[1]/invoice&lt;draft&gt;.pdf">source/Group[1]/invoice&lt;draft&gt;.pdf</span></td>
                  <td headers="TEMPLATE_NAME">Billing</td><td><a class="inv-history-action" href="?p2_test=abcdef&amp;cs=fixture">Open</a>
                  <button type="button" data-delete-execution="Direct:abcdef" data-filename="demo.pdf">Delete</button></td></tr></tbody>
              </table>
            </div>
            <table class="t-Report-pagination"><tbody><tr><td><table><tr>
              <td></td><td class="pagination"><a class="t-Report-paginationLink" href="#prev"><span class="a-Icon"></span>Previous</a></td><td>21 - 40</td>
              <td class="pagination"><a class="t-Report-paginationLink" href="#next">Next<span class="a-Icon"></span></a></td><td></td>
            </tr></table></td></tr></tbody></table>
          </div>
        </section></main></div><footer id="t_Footer">Footer</footer>
        """
        setup = """
        const initialFilters = document.querySelector(".inv-execution-filters");
        const hiddenOnLoad = getComputedStyle(initialFilters).display === "none";
        const report = document.querySelector(".inv-processing-history");
        const scroller = report.querySelector(".t-Report-tableWrap");
        const pagination = report.querySelector(".t-Report-pagination");
        const heading = report.querySelector("#TEMPLATE_NAME");
        const file = report.querySelector(".inv-history-path");
        const values = { P1_SEARCH:"", P1_STATUS: "" };
        let refreshes = 0, removals = [], notices = [];
        const apex = {
          item: id => ({ getValue: () => values[id], setValue: value => values[id] = value }),
          region: id => id === report.id ? {
            refresh: () => { refreshes++; report.dispatchEvent(new Event("apexafterrefresh")); }
          } : null,
          jQuery: element => ({ on: (event, handler) => element.addEventListener(event, handler) }),
          server: { process: async (name, args) => {
            removals.push([name, args]); return {removed: true};
          } },
          message: {showPageSuccess: text => notices.push(text)},
        };
        """
        checks = r"""
        (async () => { try {
          const check = (passed, description) => { if (!passed) throw Error(description); };
          const [prev, next] = pagination.querySelectorAll("a");
          for (const [link, label] of [[prev,"Previous"], [next,"Next"]]) {
            const icon = link.querySelector(".a-Icon");
            const center = el => el.getBoundingClientRect().top + el.getBoundingClientRect().height / 2;
            check(Math.abs(center(icon) - center(link)) < 1 && getComputedStyle(icon).lineHeight === "12px", "center arrow " + label);
            check(link.tabIndex === 0 && link.textContent.trim() === label && !link.querySelector("svg"), "native link " + label);
          }
          check(prev.hash === "#prev" && next.hash === "#next","preserve pagination targets");
          const controls = report.querySelector(".t-Region-headerItems--buttons [role=search]");
          check(hiddenOnLoad && controls === initialFilters && controls.offsetHeight > 0,
                "filters first appear in the header without a separate row");
          const searchIcon = controls.querySelector(".inv-search-icon");
          const clear = controls.querySelector("#inv-execution-clear");
          check(searchIcon.tagName === "SPAN" && searchIcon.getAttribute("aria-hidden") === "true" &&
                controls.querySelectorAll("button").length === 1 &&
                searchIcon.parentElement.previousElementSibling.id === "inv-execution-status",
                "status appears before the search input and its decorative icon");
          const query = controls.querySelector("#inv-execution-search");
          check(getComputedStyle(query).fontWeight === "400" &&
                getComputedStyle(query, "::placeholder").fontWeight === "400", "regular search text and hint");
          check(scroller.scrollHeight === scroller.clientHeight, "one row should fit without vertical overflow");
          check(file.textContent === "source/\nGroup[1]/\ninvoice<draft>.pdf", "preserve the path with breaks after slashes");
          check(getComputedStyle(report.querySelector(".inv-history-action")).color === "rgb(41, 39, 36)", "dark gray actions");
          const tbody = report.querySelector("tbody");
          for (let i = 0; i < 25; i++) tbody.append(tbody.firstElementChild.cloneNode(true));
          check(scroller.scrollHeight > scroller.clientHeight, "many rows should scroll");
          const trackStart = getComputedStyle(scroller, "::-webkit-scrollbar-track").marginTop;
          check(Math.abs(parseFloat(trackStart) - heading.getBoundingClientRect().height) <= 1,
            "vertical scroll track starts below the header: " + trackStart);
          check(getComputedStyle(scroller).borderBlockEndWidth === "1px", "visible division at bottom of table");
          scroller.style.inlineSize = "620px";
          scroller.scrollLeft = 100;
          check(scroller.scrollWidth > scroller.clientWidth && scroller.scrollLeft === 100,
            "horizontal scroll when the columns exceed the table width");
          scroller.style.removeProperty("inline-size");
          check(document.scrollingElement.scrollHeight === innerHeight, "the fixed footer must not cause document overflow");
          const headerTop = heading.getBoundingClientRect().top;
          const paginationTop = pagination.getBoundingClientRect().top;
          scroller.scrollTop = 150;
          check(scroller.scrollTop === 150 && heading.getBoundingClientRect().top === headerTop, "sticky column heading");
          check(pagination.getBoundingClientRect().top === paginationTop &&
            pagination.getBoundingClientRect().bottom < document.querySelector("footer").getBoundingClientRect().top,
            "pagination is outside the rows and above the footer");
          document.querySelector("#inv-execution-search").value = "Group[1]/";
          document.querySelector("#inv-execution-search").dispatchEvent(new Event("input"));
          check(!clear.hidden && clear.querySelector("svg"), "clear button appears while typing");
          await new Promise(resolve => setTimeout(resolve, 240));
          check(refreshes === 1 && values.P1_SEARCH === "Group[1]/", "search updates the report");
          const match = file.querySelector("mark");
          check(match?.textContent === "Group[1]/\n" && getComputedStyle(match).backgroundColor === "rgb(255, 226, 107)",
            "literal matches appear on yellow");
          check(!file.querySelector("draft"), "path names are plain text");
          const status = document.querySelector("#inv-execution-status");
          status.value = "DONE";
          status.dispatchEvent(new Event("change"));
          check(refreshes === 2 && values.P1_STATUS === "DONE", "status change updates the report");
          const search = document.querySelector("#inv-execution-search");
          search.value = "Billing";
          search.dispatchEvent(new KeyboardEvent("keydown", {key:"Enter", cancelable:true}));
          check(refreshes === 3 && report.querySelector("td[headers='TEMPLATE_NAME'] mark")?.textContent === "Billing",
            "Enter submits the search and matches the template");
          search.focus();
          const searchStyle = getComputedStyle(search);
          check(searchStyle.outlineStyle === "none" || (searchStyle.outlineOffset === "-2px" &&
            searchStyle.outlineColor === "rgb(138, 117, 100)"), "search has no outside focus ring");
          status.focus();
          check(getComputedStyle(status).outlineOffset === "-2px" || getComputedStyle(status).outlineStyle === "none",
            "status has no outside focus ring");
          const link = report.querySelector(".inv-history-action");
          check(link.tagName === "A" && new URL(link.href).searchParams.get("p2_test") === "abcdef" &&
                !document.querySelector("#inv-fields-dialog"), "Direct fields open a page from Monitoring");
          clear.click();
          check(refreshes === 4 && values.P1_SEARCH === "" && search.value === "" && values.P1_STATUS === "DONE" &&
            !report.querySelector("mark") && clear.hidden && document.activeElement === search,
            "clearing search removes highlights, preserves status and returns focus");
          const removal = document.querySelector("#inv-delete-execution");
          const deleteButton = report.querySelector("[data-delete-execution]");
          deleteButton.click();
          check(removal.open && removal.querySelector("[data-delete-name]").textContent === "demo.pdf" &&
            removal.querySelector("[data-confirm-delete]").textContent === "Delete", "confirm the selected file with Delete");
          const cancel = removal.querySelector("[data-cancel-delete]");
          check(getComputedStyle(cancel).borderTopWidth==="0px" && getComputedStyle(cancel).boxShadow==="none",
            "no button border on cancel");
          cancel.click();
          check(!removal.open && !removals.length && !notices.length, "cancel does not remove the execution");
          deleteButton.click();
          removal.querySelector("[data-confirm-delete]").click();
          await Promise.resolve();
          check(!removal.open && refreshes === 5 && removals.length === 1 && removals[0][0] === "HIDE_EXECUTION" &&
            removals[0][1].x01 === "Direct" && removals[0][1].x02 === "abcdef", "refresh after confirming explicit removal");
          check(notices.length===1 && notices[0]==="Deleted successfully.", "generic deletion confirmation");
          const progressCell = tbody.querySelector("tr").insertCell();
          progressCell.innerHTML = STATUS_MARKUP;
          const later = window.setTimeout;
          let poll;
          window.setTimeout = (callback, ms) => {
            if (ms === 5000) { poll = callback; return; }
            return later(callback, ms);
          };
          report.dispatchEvent(new Event("apexafterrefresh"));
          const progress = progressCell.querySelector("progress");
          const bar = progress.getBoundingClientRect();
          const pages = progress.parentNode.querySelector("span");
          const percent = progress.parentNode.querySelector("strong");
          const left = pages.getBoundingClientRect(), right = percent.getBoundingClientRect();
          check(progress.value === 34 && progress.max === 100 &&
                progress.getAttribute("aria-valuetext") === "34 of 100 pages" &&
                pages.textContent === "34 / 100 pages" && percent.textContent === "34%" &&
                Math.abs(left.left - bar.left) < 1 && Math.abs(right.right - bar.right) < 1 &&
                Math.abs(left.top - right.top) < 1 && left.right < right.left &&
                bar.height > 0 && bar.height < left.height && bar.top > Math.max(left.bottom, right.bottom),
                "pages on the left, percentage on the right, progress below");
          for (const [done, total, expected] of [[0, 100, "0%"], [1, 3, "33%"], [90, 100, "90%"], [999, 1000, "99%"], [100, 100, "100%"]]) {
            progress.max = total;
            progress.value = done;
            report.dispatchEvent(new Event("apexafterrefresh"));
            check(percent.textContent === expected, "updated progress " + expected);
          }
          check(typeof poll === "function", "processing schedules refresh");
          progressCell.innerHTML = REVIEW_MARKUP;
          const tick = poll; poll = null;
          tick();
          check(refreshes === 6 && !poll && !progressCell.querySelector("progress") &&
                progressCell.textContent.trim() === "Needs review", "terminal status replaces progress and stops polling");
          document.body.dataset.outcome = "pass";
        } catch (e) {
          document.body.dataset.outcome = e.message;
        } })();
        """.replace("STATUS_MARKUP", json.dumps(status_cell)).replace("REVIEW_MARKUP", json.dumps(review_cell))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "history.html"
            path.write_text("<!doctype html><meta charset=utf-8><style>" + (FILES / "invoice.css").read_text(encoding="utf8") + css + "</style><body>" +
                            global_markup() + fixture + "<script>" + setup + script + checks + "</script>", encoding="utf8")
            result = subprocess.run([BROWSER, "--headless", "--disable-gpu", "--disable-background-networking",
                                     "--no-first-run", "--force-prefers-reduced-motion", "--window-size=1100,700", "--virtual-time-budget=1500",
                                     "--user-data-dir=" + str(Path(temp) / "profile"), "--dump-dom", path.as_uri()],
                                    capture_output=True, timeout=45, check=True)
            outcome = re.search(rb'<body data-outcome="([^"]+)"', result.stdout)
            self.assertEqual(outcome[1] if outcome else None, b"pass")


@unittest.skipUnless(BROWSER, "A local Chromium browser is required for the APEX controls test")
class ApexControlsTest(unittest.TestCase):
    def test_navigation_keeps_document_width_and_inner_scrolling(self):
        markup = """
        <style>body {margin:0}</style>
        <footer id="t_Footer"></footer>
        <main class="t-Body-main" style="padding-bottom:2.75rem">
          <div style="height:4rem"></div>
          <div class="t-Body-contentInner" style="padding-block:1rem">
            <div class="inv-select-layout">
              <div class="inv-scroll-frame"><div style="height:200vh"></div></div>
            </div>
          </div>
        </main>
        """
        checks = """
        document.getElementById("t_Footer").append(document.querySelector(".inv-credits"));
        const root = document.documentElement, panel = document.querySelector(".inv-scroll-frame");
        const initial = getComputedStyle(root).scrollbarWidth;
        panel.scrollTop = 60;
        const fits = document.scrollingElement.scrollHeight <= innerHeight;
        document.querySelector("main").style.minHeight = "150vh";
        const stable = root.clientWidth === innerWidth;
        window.addEventListener("pageshow", () => {
          document.body.dataset.outcome = initial === "none" && fits && stable &&
            panel.scrollTop === 60 && getComputedStyle(panel).overflowY === "auto" &&
            getComputedStyle(root).scrollbarWidth === "auto" && root.scrollHeight > innerHeight
            ? "pass" : [initial, fits, stable, panel.scrollTop, getComputedStyle(panel).overflowY,
                          getComputedStyle(root).scrollbarWidth, root.scrollHeight, innerHeight].join(",");
        }, {once:true});
        """
        for reduced in (False, True):
            with self.subTest(reduced_motion=reduced):
                self.run_controls((), checks, markup, reduced_motion=reduced)

    def test_header_focus_has_a_keyboard_outline_and_no_extra_border(self):
        markup = """
        <style>
          html { --ut-focus-outline-color: #00688c; }
          .t-Button { border: 1px solid transparent; }
          .t-Button:focus { border-color: var(--a-button-focus-border-color, var(--ut-focus-outline-color)); }
        </style>
        <header id="t_Header">
          <button id="t_Button_navControl" class="t-Button t-Button--header">Main Navigation</button>
        </header>
        <button id="other-action" class="t-Button">Action</button>
        """
        checks = """
        window.addEventListener("load", async () => {
          // Edge may parse the fixture before the window receives keyboard focus.
          window.focus();
          if (!document.hasFocus()) {
            await new Promise(resolve => window.addEventListener("focus", resolve, {once: true}));
          }
          const nav = document.querySelector("#t_Button_navControl");
          nav.focus();
          const focused = getComputedStyle(nav);
          if (focused.borderTopColor !== "rgba(0, 0, 0, 0)" || focused.outlineStyle !== "solid" ||
              focused.outlineColor !== "rgb(236, 228, 220)") {
            document.body.dataset.outcome = "Header focus should only show the light keyboard outline";
          } else {
            const action = document.querySelector("#other-action");
            action.focus();
            document.body.dataset.outcome = getComputedStyle(action).borderTopColor === "rgb(138, 117, 100)"
              ? "pass" : "APEX buttons should use the neutral focus color";
          }
        }, {once: true});
        """
        self.run_controls((), checks, markup)

    def test_sidebar_hides_the_branch_line_and_retains_navigation_feedback(self):
        menu = (APP / "shared-components/lists.apx").read_text(encoding="utf8")
        entry = menu.split("entry dashboards (", 1)[1].split("layout {", 1)[0]
        self.assertIn("imageIconCssClasses: inv-dashboard-icon", entry)
        entries = dict(re.findall(r"    entry ([\w-]+) \((.*?)\n    \)", menu.split("list navigation-menu (")[1], re.S))
        ordered = sorted(entries, key=lambda k: int(re.search(r"sequence: (\d+)", entries[k])[1]))
        self.assertEqual([k for k in ordered if "parentEntry:" not in entries[k]],
                         ["home", "probar-pdf", "knowledge-graph", "dashboards", "settings"])
        self.assertEqual([k for k in ordered if "parentEntry: @settings" in entries[k]][:2],
                         ["plantillas", "extraction-settings"])
        self.assertNotIn("page: 18", entries["settings"])
        self.assertIn("authorizationScheme: @review", entries["knowledge-graph"])
        self.assertIn("authorizationScheme: @admin", entries["plantillas"])
        markup = """
        <style>
          html { --ut-palette-primary: #00688c; }
          .a-TreeView-row { box-shadow: inset 4px 0 var(--ut-palette-primary); }
          .a-TreeView-row.is-focused { box-shadow: inset 0 0 0 1px var(--ut-palette-primary); }
        </style>
        <nav id="t_Body_nav"><div id="t_TreeNav">
          <div class="a-TreeView-row is-selected">Settings</div>
          <div class="a-TreeView-row">Extraction</div>
          <div class="a-TreeView-row is-focused">AI Assistant</div>
          <div class="a-TreeView-content"><span class="inv-dashboard-icon"></span><a class="a-TreeView-label" href="#">Dashboards</a></div>
        </div></nav>
        """
        checks = """
        const [selected, child, focused] = [...document.querySelectorAll(".a-TreeView-row")]
          .map(row => getComputedStyle(row).boxShadow);
        const link = document.querySelector(".a-TreeView-label");
        const icon = getComputedStyle(link.previousElementSibling, "::before");
        link.focus();
        const style = getComputedStyle(link);
        document.body.dataset.outcome = style.outlineStyle !== "none" ? "label still has a focus rectangle" :
          !icon.maskImage.includes("image/svg+xml") || !(parseFloat(icon.width)>0) ? "dashboard icon missing" :
          style.textDecorationLine !== "underline" ? "keyboard focus should underline the label" :
          !selected.includes("199, 70, 52") ? "lost the red selected marker" :
          !child.includes("0, 0, 0, 0") ? "the submenu branch line remains visible" :
          !focused.includes("236, 228, 220") ? "lost the neutral focus indicator" : "pass";
        """
        self.run_controls((), checks, markup)

    def test_navigation_branches_expand_independently(self):
        # Run the global navigation initializer against APEX's expansion event contract.
        init = global_markup().split("<script>", 1)[1].split("})();", 1)[0] + "})();"
        markup = """
        <div id="t_TreeNav"><ul>
          <li data-icon="inv-settings-icon"><div>Settings</div><ul><li>Templates</li></ul></li>
          <li data-icon="inv-dashboard-icon"><div>Dashboards</div><ul><li>Report</li></ul></li>
        </ul></div>
        """
        checks = """
        let change, autoCollapse = true;
        const nav = {
          one(name, callback) {callback();},
          treeView(action, name, value) {if(action==="option" && name==="autoCollapse") autoCollapse=value;},
          find() {return {closest:()=>({length:0})};},
          on(name, callback) {if(name==="treeviewexpansionstatechange") change=callback;}
        };
        window.apex = {jQuery:()=>nav};
        """ + init + """
        document.addEventListener("DOMContentLoaded", () => {
          const [a,b]=document.querySelectorAll("#t_TreeNav li[data-icon]");
          const toggle=(li,expanded)=>{
            const list=li.lastElementChild;
            list.style.display=expanded?"block":"none";
            change(null,{nodeContent$:[li.firstElementChild],expanded});
            const effects=list.getAnimations();
            if(effects.length !== (matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 1))
              throw Error("animation");
            for(const effect of effects) effect.finish();
          };
          toggle(a,true);
          toggle(b,true);
          const both=a.offsetHeight>20 && b.offsetHeight>20;
          toggle(a,false);
          document.body.dataset.outcome = !autoCollapse && both && a.lastElementChild.inert &&
            !b.lastElementChild.inert && b.lastElementChild.offsetHeight>0 ? "pass" : "navigation failed";
        });
        """
        for reduced in (False, True):
            self.run_controls((), checks, markup, reduced_motion=reduced)

    def test_inset_control_focus_uses_the_label_instead_of_an_inner_border(self):
        harness = """
        setTimeout(()=>{try {
          const controls=document.querySelectorAll(".inv-review-controls select, .inv-inset-label input");
          if (controls.length!==2) throw Error("fixture covers the preview selector and shared input");
          for (const control of controls) {
            const wrapper=control.closest("label"), label=wrapper.querySelector("span");
            const border=getComputedStyle(wrapper).borderTopColor;
            control.focus();
            const style=getComputedStyle(control);
            if (document.activeElement!==control || style.outlineStyle!=="none" || style.borderTopWidth!=="0px" ||
                style.boxShadow!=="none" || getComputedStyle(wrapper).borderTopColor!==border ||
                getComputedStyle(label).textDecorationLine!=="underline") {
              throw Error(`${control.tagName} focused=${document.activeElement===control}, outline=${style.outlineStyle}, `+
                `border=${style.borderTopWidth}, shadow=${style.boxShadow}, outer=${getComputedStyle(wrapper).borderTopColor}, `+
                `expected outer=${border}, label=${getComputedStyle(label).textDecorationLine}`);
            }
            control.blur();
            if (getComputedStyle(label).textDecorationLine!=="none") throw Error("the label only indicates active focus");
          }
          document.body.dataset.outcome="pass";
        } catch (error) { document.body.dataset.outcome=error.message; }},20);
        """
        self.run_controls((), harness, """
          <div class="inv-console">
            <div class="inv-review-controls"><label><span>Overlay</span><select><option>Recognized text</option></select></label></div>
            <label class="inv-inset-label"><span>Template name</span><input value="Billing"></label>
          </div>
        """)

    def test_document_settings(self):
        cases = {
            "16": """
              answer = {model:"Local",expectedModel:"Local",localModel:null,cloudModel:"Cohere",score:.85,limit:8,passageChars:800,overlapChars:80,pending:0,failed:0,
                stageReady:1,accessCheck:{PIPELINE:null,ACCESS_POLICIES:0},
                nativeIndex:{profile:"MY_PROFILE",name:"MY_INDEX",managed:1,version:"initial"}};
              check = async () => {
                const provider = get("#rag-provider"), save = get("#rag-save");
                expect(!get("#rag-find") && save.disabled && get("#rag-score").value==="0.85", "configuration only");
                const run=get('pre[data-check="registration"]').previousElementSibling.querySelector(".inv-check-run");
                expect(run.classList.contains("t-Button--hot") && save.classList.contains("t-Button--hot") &&
                  run.previousElementSibling.textContent==="Copy" && !run.previousElementSibling.classList.contains("t-Button--hot") &&
                  run.getAttribute("aria-controls")==="inv-result-registration", "Run uses Save styling and Copy stays secondary");
                const first=get('pre[data-check="model_storage"]').closest("details");
                expect(!get("#inv-guide-search") && first.querySelectorAll("h3").length===4 &&
                  first.querySelectorAll(".inv-check-run").length===1 && first.querySelectorAll('pre[data-language="Python"]').length===3 &&
                  [...first.querySelectorAll('pre[data-language]')].every(p=>p.previousElementSibling.textContent==="PythonCopy"),
                  "model scripts are copy-only and storage is the only runnable check");
                const python=first.querySelectorAll('pre[data-language="Python"]');
                let clipboard;
                Object.defineProperty(navigator,"clipboard",{value:{writeText:async value=>clipboard=value}});
                for (const snippet of python) {
                  const lines=snippet.querySelectorAll(".inv-sql-line");
                  expect(lines.length===snippet.textContent.split("\\n").length &&
                    snippet.querySelector(".inv-sql-keyword").textContent==="from" &&
                    snippet.querySelector(".inv-sql-function") && snippet.querySelector(".inv-sql-string") &&
                    snippet.querySelector(".inv-sql-value"), "Python shows syntax and line numbers");
                  snippet.previousElementSibling.querySelector("button").click();
                  await tick();
                  expect(clipboard===snippet.textContent && clipboard.startsWith("from ") &&
                    clipboard.includes("\\n\\n") && clipboard.includes("\\n    "), "copy raw Python, including indentation");
                }
                const install=get("pre[data-install]");
                expect(install.textContent.includes("dbms_cloud.get_object") &&
                  install.textContent.includes("dbms_crypto.hash") && install.textContent.includes("dbms_vector.load_onnx_model") &&
                  !get("#rag-summary") && !get(".inv-query-guide").textContent.includes("load_document_model.py"),
                  "verified installation from Object Storage");
                const step = install.closest("details");
                const headings = [...step.querySelectorAll("h3")];
                expect(headings.length===4 && headings.every((h,i)=>h.textContent.startsWith("2."+(i+1)+" ") &&
                  h.nextElementSibling.matches("p")), "each numbered subheading precedes a separate explanation");
                const scripts = step.querySelectorAll("pre");
                expect(!get("#rag-search-title") && get("#rag-fields").getAttribute("aria-label")==="Search settings",
                  "search controls have an accessible group name without an extra heading");
                expect(["INV_APEX","INV_DATA","ADMIN","database resource principal"].every(name=>step.textContent.includes(name)),
                  "registration distinguishes the application permission, database schemas and storage identity");
                expect(scripts.length===4 && scripts[0].textContent.includes("inv_data.inv_ai_console.load_local_model;") &&
                  scripts[1]===install && scripts[2].dataset.check==="registration" && scripts[3].dataset.check==="dimensions" &&
                  Array.from(scripts, pre=>!!pre.previousElementSibling.querySelector(".inv-check-run")).join() === "false,false,true,true",
                  "registration call and implementation are copy-only before the two runnable checks");
                for (const [key,num,count,actions] of [["profile",3,3,2],["index",4,7,5],["schema",5,4,3],["trigger",6,7,3]]) {
                  const group=get('pre[data-setup="'+key+'"]').closest("details");
                  const titles=[...group.querySelectorAll("h3")];
                  const code=[...group.querySelectorAll("pre")];
                  expect(titles.length===count && titles.every((h,i)=>h.textContent.startsWith(num+"."+(i+1)+" ") &&
                    h.nextElementSibling.matches("p")), key+" setup subheadings");
                  expect(code.length===count && code.every((pre,i)=>pre.textContent.trim() && pre.previousElementSibling.textContent.includes("Copy") &&
                    !!pre.previousElementSibling.querySelector(".inv-check-run")===(i>=actions)),
                    key+" shows copy-only scripts before runnable checks");
                  expect(["ADMIN","INV_APEX","INV_DATA"].every(name=>group.textContent.includes(name)),
                    key+" explains caller and owner");
                }
                const bar=install.previousElementSibling;
                expect(bar.textContent==="PL/SQLCopy" && install.querySelector(".inv-sql-keyword").textContent==="declare" &&
                  install.querySelector(".inv-sql-string").textContent==="'USERENV'" &&
                  install.querySelectorAll(".inv-sql-line").length===install.textContent.split("\\n").length,
                  "SQL toolbar, syntax and original line breaks");
                const mock=apex.server.process;
                let request;
                apex.server.process=async (name,args)=>{request=[name,args]; return structuredClone(answer);};
                expect(get("#rag-profile").disabled && get("#rag-index").disabled &&
                  !get("#rag-dimensions").textContent && !get("#rag-load").hidden &&
                  get("#rag-registry #rag-load") && !get(".inv-query-guide #rag-load"), "single registration action");
                expect(get(".inv-settings-heading #rag-refresh svg") && get(".inv-settings-heading #rag-save") &&
                  !get("#rag-registry input") && get("pre[data-check='model_storage']") &&
                  get(".inv-query-guide a[href^='https://docs.oracle.com/']"), "header actions and download instructions");
                answer={...answer,localModel:"Local",inference:{DIMENSIONS:384}};
                get("#rag-load").click();
                expect(get("#rag-load").disabled,"registration lock");
                await tick();
                expect(JSON.stringify(request)==='["AI_ACTION",{"x01":"load"}]' &&
                  get("#rag-load").hidden && get("#rag-local").textContent==="Local","only the fixed registration action");
                const setup = get("#rag-profile"), state = get("#rag-state"), index = get("#rag-index");
                expect(get("#rag-title").textContent==="Vector Search" && !setup.disabled && index.disabled &&
                  get("#rag-profile-name").textContent==="—" && get("#rag-index-name").textContent==="—" &&
                  get("#rag-dimensions").textContent==="384 dimensions" && get("#rag-index-status").textContent==="Missing",
                  "application names and measured output are distinct from registered objects");
                answer.nativeIndex={...answer.nativeIndex,status:"ENABLED",version:"profile1",model:"database:Local"};
                setup.click();
                expect(get("#rag-confirm-title").textContent.includes("MY_PROFILE"), "profile name before creation");
                get("#rag-approve").click();
                await tick();
                expect(request[1].x01==="profile" && request[1].x02==="initial" && state.dataset.state==="ENABLED" && get("#rag-profile-name").textContent==="MY_PROFILE" &&
                  index.disabled && get("#rag-access").textContent.includes("staging"), "profile before staging");
                answer.stageReady=2;
                get("#rag-refresh").click();
                await tick();
                index.click();
                expect(get("#rag-confirm").open && request[1].x01==="list", "index requires confirmation");
                answer.nativeIndex={...answer.nativeIndex,indexStatus:"ENABLED",dimensions:"384",version:"index1"};
                get("#rag-approve").click();
                await tick();
                expect(request[1].x01==="index" && request[1].x02==="profile1" && index.textContent==="Disable" &&
                  get("#rag-access").textContent.includes("Access setup required"), "index requires policy");
                setup.click();
                get("#rag-cancel").click();
                expect(request[1].x01==="index" && !setup.disabled, "suspension can be cancelled");
                setup.click();
                answer.nativeIndex={...answer.nativeIndex,status:"DISABLED",version:"disabled"};
                get("#rag-approve").click();
                await tick();
                expect(request[1].x01==="disable" && request[1].x02==="index1" && state.dataset.state==="DISABLED" &&
                  get("#rag-index-name").textContent==="MY_INDEX" && setup.textContent==="Enable", "disable retains index and reactivation control");
                answer.nativeIndex={...answer.nativeIndex,status:"ENABLED",version:"restored"};
                answer.accessCheck={PIPELINE:"STOPPED",ACCESS_POLICIES:1};
                setup.click();
                get("#rag-approve").click();
                await tick();
                expect(request[1].x01==="enable" && request[1].x02==="disabled" && setup.textContent==="Disable" &&
                  !get("#rag-access").textContent, "restored status and protected index");
                index.click();
                get("#rag-cancel").click();
                expect(request[1].x01==="enable", "cancel index suspension");
                index.click();
                answer.nativeIndex={...answer.nativeIndex,indexStatus:"DISABLED",version:"index2"};
                get("#rag-approve").click();
                await tick();
                expect(request[1].x01==="disable_index" && request[1].x02==="restored" && index.textContent==="Enable",
                  "disable original binding");
                index.click();
                answer.nativeIndex={...answer.nativeIndex,indexStatus:"ENABLED",version:"index3"};
                get("#rag-approve").click();
                await tick();
                expect(request[1].x01==="enable_index" && request[1].x02==="index2" && index.textContent==="Disable",
                  "restore original binding");
                request=null;
                const rect = id => get("#rag-" + id).labels[0].getBoundingClientRect();
                const left=get(".inv-settings-block"), right=get(".inv-query-guide");
                expect(Math.abs(left.offsetWidth/(left.offsetWidth+right.offsetWidth)-.6)<.005 &&
                  rect("provider").width>rect("score").width && rect("score").top>=rect("provider").bottom &&
                  rect("score").top===rect("limit").top && rect("score").left===rect("provider").left,
                  "RAG uses Select AI widths with retrieval limits on the second row");
                const toggle=get("#inv-toggle-steps");
                toggle.click();
                expect(right.querySelectorAll("details[open]").length===6,"expand all RAG steps");
                toggle.click();
                expect(!right.querySelector("details[open]"),"collapse all RAG steps");
                provider.value="cloud";
                provider.dispatchEvent(new Event("change"));
                const confirm=get("#rag-confirm");
                expect(provider.selectedOptions[0].textContent.includes("Cohere") && !save.disabled && !get("#rag-consent") && !request &&
                  get("#rag-local").textContent==="Local", "provider preview preserves native model");
                save.click();
                expect(confirm.open && !request && document.activeElement===get("#rag-cancel"), "confirm before cloud");
                get("#rag-cancel").click();
                expect(!confirm.open && !request && !save.disabled, "cancel preserves selection without saving");
                save.click();
                answer={...answer,model:"Cohere"};
                get("#rag-approve").click();
                await tick();
                expect(!confirm.open && request[1].x01==="save" && request[1].x05==="Y" && request[1].x02==="Cohere" &&
                  save.disabled, "explicit cloud save");
                get("#rag-limit").value=26;
                get("#rag-limit").dispatchEvent(new Event("input",{bubbles:true}));
                expect(save.disabled, "limit enforced");
                provider.value="local";
                provider.dispatchEvent(new Event("change"));
                expect(provider.selectedOptions[0].textContent.includes("Multilingual E5 Small") && !confirm.open, "local reset");
                get("#rag-limit").value=4;
                get("#rag-limit").dispatchEvent(new Event("input",{bubbles:true}));
                get("#rag-chars").value=300;
                get("#rag-chars").dispatchEvent(new Event("input",{bubbles:true}));
                expect(save.disabled && get("#rag-overlap").validity.rangeOverflow,"reject overlap above a quarter");
                get("#rag-overlap").value=30;
                get("#rag-overlap").dispatchEvent(new Event("input",{bubbles:true}));
                answer={...answer,model:"Local",limit:4,passageChars:300,overlapChars:30,nativeIndex:{...answer.nativeIndex,managed:0,profile:"OTHER"}};
                save.click();
                await tick();
                expect(request[1].x06==="300" && request[1].x07==="30" && request[1].x05==="N" && request[1].x02==="Local" && save.disabled && get("#rag-status").textContent.includes("saved"), "local save");
                expect(index.disabled && setup.disabled && get("#rag-profile-name").textContent==="OTHER" &&
                  get("#rag-access").textContent.includes("different profile"), "unmanaged profile protected");
                apex.server.process=mock;
              };
            """,
            "17": """
              answer = {enabled:"Y",model:"m",activeTeam:"EDITOR",eligibleTeams:["EDITOR"],
                models:["model-a","model-b"],
                profiles:["INV_NATIVE_SQL","INV_NATIVE_RAG","INV_NATIVE_EMBED","INV_QUERY_AGENT"].map((name,i)=>({
                  name,state:"ENABLED",purpose:["SQL","RAG",null,"Agent"][i],model:"model-a",version:"v1",consumers:[]})),
                functions:["INV_NATIVE_AGENT.QUERY_DATA","INV_NATIVE_AGENT.READ_DOCUMENTS"],inventory:[
                {kind:"Tool",name:"INV_DOCUMENT_SQL",state:"ENABLED",attrs:{tool_type:"SQL",tool_params:'{"profile_name":"INV_NATIVE_SQL"}'}},
                {kind:"Tool",name:"INV_NATIVE_RAG_TOOL",state:"ENABLED",attrs:{tool_type:"RAG",tool_params:'{"profile_name":"INV_NATIVE_RAG"}'}}],components:[
                {TOOL_NAME:"INV_DOCUMENT_SQL",TOOL_STATUS:"ENABLED",PROFILE_NAME:"INV_NATIVE_SQL",PROFILE_STATUS:"ENABLED"},
                {TOOL_NAME:"INV_NATIVE_RAG_TOOL",TOOL_STATUS:"ENABLED",PROFILE_NAME:"INV_NATIVE_RAG",PROFILE_STATUS:null}],
                runs:[{TURN_SEQ:13,ROUTE:"sql+graph_rag",STATUS:"<img>",ELAPSED_MS:251}]};
              check = async () => {
                const tools=get("#agent-flow");
                expect(!tools.querySelector(".agent-node") && !tools.textContent.includes("Unassigned components"),
                  "internal tools do not create loose cards");
                answer.inventory.push({kind:"Task",name:"NATIVE_TASK",state:"ENABLED",attrs:{
                  instruction:"Look up {query}",tools:'["INV_DOCUMENT_SQL","INV_NATIVE_RAG_TOOL"]'}});
                get("#agent-refresh").click(); await tick();
                const [node,rag]=tools.querySelectorAll('.agent-node[data-kind="Tool"]');
                expect(!get("#agent-components") && tools.querySelectorAll('.agent-node[data-kind="Tool"]').length===2 &&
                       node.textContent.includes("INV_DOCUMENT_SQL") && node.textContent.includes("INV_NATIVE_SQL"),
                       "one tree with native SQL tool and profile");
                for (const [card,type] of [[node,"Select AI"],[rag,"Select AI RAG"]]) {
                  const tags=card.querySelectorAll(".node-heading .node-tag");
                  expect(tags.length===2 && tags[0].textContent==="Tool" && tags[1].textContent===type &&
                    ![...card.querySelectorAll(":scope > small")].some(s=>s.textContent===type),"native type tag beside Tool");
                }
                expect(rag.textContent.includes("INV_NATIVE_RAG_TOOL") &&
                       rag.querySelector(".profile-warning").textContent==="Profile · INV_NATIVE_RAG · Missing",
                       "missing retrieval profile flagged on its node");
                const activity=get("#agent-runs");
                expect(!activity.querySelector("img") && [...activity.querySelectorAll("td")].map(td=>td.textContent)
                       .join("|")==="13|sql+graph_rag|<img>|251|Private" && !activity.querySelector("td button"),
                       "activity as literal text without private access");
                const recent=get("#agent-registry");
                expect(recent.querySelector("h2").textContent==="Recent Activity" &&
                  recent.previousElementSibling===get("#agent-profiles") && get("#agent-profiles").inert &&
                  recent.previousElementSibling.previousElementSibling.contains(tools) && recent.contains(activity) &&
                  recent.inert && !get("#agent-activity-restore").hidden &&
                  get("#agent-activity-restore").ariaLabel==="Restore Recent Activity" &&
                  get("#agent-activity-minimize").ariaLabel==="Minimize Recent Activity","activity minimized by default");
                expect(get("#agent-title").textContent==="Select AI Agent Framework" &&
                  !tools.textContent.includes("Agent teams"),"one framework heading");
                const mock=apex.server.process;
                const firstRuns=answer.runs;
                answer.runs=Array.from({length:51},(_,i)=>({TURN_SEQ:String(51-i),ROUTE:"team",STATUS:"unclear",CAN_VIEW:i===0?"Y":"N"}));
                get("#agent-refresh").click(); await tick();
                expect(recent.inert && !get("#agent-activity-restore").hidden,"refresh keeps activity minimized");
                get("#agent-activity-restore").click();
                expect(!recent.inert && get("#agent-activity-restore").hidden,"restore activity after refresh");
                const view=activity.querySelector("td button"), detail=get("#agent-turn-dialog");
                expect(view.ariaLabel.includes("51") && activity.querySelector(".inv-history-status").dataset.state==="UNCLEAR",
                  "activity status and accessible detail");
                let selected={question:"hola",result:{status:"unclear",reason:"intent"}};
                apex.server.process=async (name,args)=>{
                  expect(name==="AI_ACTION" && args.x01==="turn" && args.x02==="51","fetch just the requested turn");
                  return selected;
                };
                view.click(); await tick();
                expect(detail.open && detail.textContent.includes("hola") && detail.textContent.includes("¡Hola!"),"same reply as chat");
                detail.querySelector("button").click();
                selected={question:"<img src=x>",result:{status:"sources",metric:"sql",title:"Totals",rows:[{total:23}]}};
                await tick(); view.click(); await tick();
                expect(!detail.querySelector("img") && detail.textContent.includes("<img src=x>") &&
                  detail.querySelector(".inv-query-total").textContent==="23","literal question and saved SQL result");
                detail.close(); await tick();
                selected={question:"Summary",result:{status:"sources",metric:"evidence",claims:[{text:"<b>Answer</b>"}],
                  rows:[{filename:"test.pdf",page:2}]}};
                view.click(); await tick();
                expect(detail.textContent.includes("<b>Answer</b>") && detail.textContent.includes("test.pdf") &&
                  !detail.querySelector("b"),"evidence and sources as text");
                detail.close(); await tick();
                selected={};
                view.click(); await tick();
                expect(detail.textContent.includes("no longer available") && !detail.textContent.includes("test.pdf"),"access rechecked");
                detail.close(); await tick();
                const more=get("#agent-runs-more");
                expect(more.textContent==="Load more" && activity.querySelectorAll("tbody tr").length===50 &&
                  !recent.textContent.includes("Last 10"), "show the first activity page without a ten-turn cap");
                let requests=0;
                apex.server.process=async (name,args)=>{
                  expect(name==="AI_ACTION" && args.x01==="runs" && args.x02==="2","page from last visible turn");
                  if (!requests++) throw Error("offline");
                  return [{TURN_SEQ:"1",ROUTE:"sql",STATUS:"<img>",ELAPSED_MS:100}];
                };
                more.click(); await tick();
                expect(more.isConnected && !more.disabled && more.textContent.includes("Retry"),"retry without losing rows");
                more.click(); more.click(); await tick();
                const turns=[...activity.querySelectorAll("tbody tr")];
                expect(requests===2 && more.hidden && turns.length===51 && !activity.querySelector("img") &&
                  turns.every((row,i)=>row.cells[0].textContent===String(51-i)), "all saved turns in order, no duplicates");
                apex.server.process=mock;
                answer.runs=firstRuns;
                get("#agent-refresh").click(); await tick();
                expect(activity.querySelectorAll("tbody tr").length===1,"refresh resets the history");
                let calls=0;
                apex.server.process=async (name,args)=>{
                  expect(name==="RUN_GUIDE_CHECK" && JSON.stringify(args)==='{"x01":"tools"}',"check key only");
                  return [[{NAME:"<img>",STATE:"ok"}],[{COUNT:0}],[],{error:true}][calls++];
                };
                const run=get('button[aria-controls="inv-result-tools"]'), output=get("#inv-result-tools");
                run.click();
                expect(run.title==="Run" && run.querySelector("svg") && run.disabled,"Run tooltip, icon and busy state");
                await tick();
                expect(!output.hidden && output.querySelector("td").textContent==="<img>" && !output.querySelector("img"),"safe rows");
                expect(getComputedStyle(output.querySelector("caption")).captionSide==="bottom","row count after rows");
                run.click(); await tick();
                expect(output.querySelector("strong").textContent==="0" && !output.querySelector("table"),"zero replaces table");
                run.click(); await tick();
                expect(output.textContent==="No rows returned.","empty query");
                run.click(); await tick();
                expect(!run.disabled && output.textContent.includes("unavailable"),"retry after error");
                apex.server.process=mock;
                const steps=get("#inv-query-steps"), button=get("#inv-toggle-steps");
                const tree=get("section.inv-settings-block"), guide=get(".inv-query-guide");
                const minimize=get("#agent-guide-minimize"), restore=get("#agent-guide-restore");
                expect(minimize.previousElementSibling===button && restore.hidden,"minimize after expand");
                steps.querySelector("details").open=true;
                minimize.click();
                expect(guide.inert && document.activeElement===restore && !restore.hidden &&
                  get("#inv-query-layout").classList.contains("is-minimized"),"minimize to the Query launcher");
                restore.click();
                expect(!guide.inert && restore.hidden && document.activeElement===minimize &&
                  steps.querySelector("details").open,"restore the guide and return focus");
                steps.querySelector("details").open=false;
                expect(tree.contains(tools.querySelector(".agent-node")) && tree.contains(get("#agent-refresh")) && guide.contains(button) &&
                  Math.abs(tree.offsetWidth/(tree.offsetWidth+guide.offsetWidth)-.60)<.005,"shared Agent panel layout");
                expect(steps.querySelectorAll("pre code").length===6 &&
                  steps.querySelector("p code").textContent==="INV_DATA","read-only SQL checks and inline tags");
                button.click();
                expect(steps.querySelectorAll("details[open]").length===6 && !recent.inert,"only expand the guide");
                button.click();
                expect(!steps.querySelector("details[open]") && !recent.inert,"only collapse the guide");
                get("#agent-refresh").click();
                await tick();
                expect(!get("#agent-profile") && get("#agent-refresh svg") &&
                       get("#agent-refresh").getAttribute("aria-label")==="Refresh" &&
                       get("#agent-refresh").offsetWidth===get("#agent-refresh").offsetHeight &&
                       !steps.querySelector("details[open]") && !recent.inert,
                       "refresh leaves the guide state intact");
                const flow=get("#agent-flow"), modal=get("#agent-dialog");
                const stage=document.createElement("div");
                stage.className="inv-graph-stage";
                stage.innerHTML='<div class="inv-graph-viewport"></div>';
                document.body.append(stage);
                const background=getComputedStyle(stage.firstElementChild).backgroundImage;
                expect(background.startsWith("radial-gradient") && getComputedStyle(flow).backgroundImage==="none" &&
                  getComputedStyle(flow).backgroundColor==="rgb(255, 255, 255)", "white builder leaves the graph gradient intact");
                stage.remove();
                const controls=[...flow.querySelectorAll("nav button[data-kind]")];
                expect(controls.length===4 && controls.every((el,i) => el.querySelector('svg[aria-hidden="true"]') &&
                  el.getAttribute("aria-label")==="Add "+el.dataset.kind.toLowerCase() &&
                  el.offsetWidth===el.offsetHeight && el.offsetWidth>=32 &&
                  el.getBoundingClientRect().right<=flow.querySelector(".agent-trees").getBoundingClientRect().left &&
                  (!i || el.getBoundingClientRect().top>=controls[i-1].getBoundingClientRect().bottom)),
                  "four accessible square SVG controls down the left of the diagram");
                const create=kind=>flow.querySelector('nav button[data-kind="'+kind+'"]').click();
                const input=()=>modal.querySelector("#agent-fields input");
                const saveDraft=()=>get("#agent-save").click();
                const sql=()=>get("#agent-script pre").textContent;
                answer.inventory.pop();
                get("#agent-refresh").click(); await tick();
                expect(!flow.querySelector(".agent-node") && !get("#agent-script"),"internal tools stay in the task selector only");
                for (const control of controls) {
                  control.click();
                  expect(modal.open && modal.closedBy==="any","all component dialogs accept outside dismissal");
                  const originalName=input().value;
                  input().value="TEMP";
                  modal.requestClose();
                  expect(modal.open,"keep unsaved values");
                  input().value=originalName;
                  modal.requestClose();
                  expect(!modal.open,"outside dismissal after reverting");
                  control.click();
                  const close=get("#agent-close"), discard=get("#agent-unassign");
                  expect(close.previousElementSibling===get("#agent-expand") && close.ariaLabel==="Close dialog" &&
                    close.offsetLeft>get("#agent-expand").offsetLeft,"close next to maximize");
                  close.click();
                  expect(!modal.open && !discard.open,"clean editor closes immediately");
                  control.click(); input().value="TEMP"; close.click();
                  expect(discard.open && modal.open && discard.querySelector("[data-confirm]").textContent==="Discard",
                    "confirm before discarding an edit");
                  discard.querySelector("[data-cancel]").click();
                  expect(modal.open && input().value==="TEMP","cancel preserves changes");
                  close.click(); discard.querySelector("[data-confirm]").click();
                  expect(!discard.open && !modal.open,"explicit discard closes both dialogs");
                }
                create("Tool");
                const typeOptions=[...modal.querySelector("select").options];
                expect(!input().readOnly && typeOptions[0].text==="Select AI" && typeOptions[0].value==="SQL" &&
                  typeOptions[1].text==="Select AI RAG" && typeOptions[1].value==="RAG",
                  "Tool type displays product names and submits Oracle values");
                for (const [raw,masked] of [["12 nómbre de-prueba!", "NOMBRE_DE_PRUEBA_"],["a".repeat(129),"A".repeat(128)],["abc$1#","ABC$1#"]]) {
                  input().value=raw;
                  input().dispatchEvent(new Event("input"));
                  expect(input().value===masked && input().checkValidity(),"mask pasted object names");
                }
                input().value="bad:name";
                saveDraft();
                expect(modal.open && !get("#agent-script"),"reject invalid names");
                input().value="my_lookup";
                modal.querySelectorAll("#agent-fields input")[1].value="Client's <img> & data";
                saveDraft();
                expect(!modal.open && sql().includes("create_tool(") && sql().includes("Client''s <img>") &&
                  !sql().includes("& data") && !get("#agent-script img") && !get("#agent-script .inv-check-run"),
                  "literal script preview without execution");
                create("Task");
                input().value="lookup_task";
                saveDraft();
                expect(modal.open && modal.querySelector("[role=alert]").textContent.includes("{query}"),"task validation");
                const prompt=modal.querySelector("textarea");
                prompt.value="Answer";
                prompt.dispatchEvent(new Event("input"));
                expect(prompt.maxLength===3000 && prompt.getAttribute("aria-invalid")==="true" &&
                  get("#agent-length").textContent.includes("{query}"),"inline task requirement");
                prompt.value="Answer {query}";
                prompt.dispatchEvent(new Event("input"));
                expect(get("#agent-length").textContent==="14 / 3000" && prompt.getAttribute("aria-invalid")==="false","task counter");
                modal.querySelector("fieldset label:last-of-type input").click();
                saveDraft();
                create("Agent");
                input().value="analyst";
                modal.querySelector("textarea").value="Research analyst";
                saveDraft();
                create("Team");
                input().value="research";
                const onlyAdd=modal.querySelector("fieldset > button");
                onlyAdd.click();
                expect(onlyAdd.disabled && modal.querySelectorAll(".assignment").length===1,
                  "a single available pair cannot be added twice");
                saveDraft();
                expect(sql().includes("create_team(") && sql().includes('"task": "LOOKUP_TASK"') &&
                  sql().includes('"name": "ANALYST"') && flow.querySelector('[aria-label="RESEARCH"] li li li li strong')?.textContent==="MY_LOOKUP",
                  "show linked tool, task, agent and team in execution order");
                flow.querySelector('[title="Edit MY_LOOKUP"]').click();
                get("#agent-remove").click();
                expect(modal.open && modal.querySelector("[role=alert]").textContent.includes("LOOKUP_TASK"),
                  "reject deleting a referenced tool");
                input().value="NEW_LOOKUP";
                saveDraft();
                expect(!sql().includes("MY_LOOKUP") && sql().includes('"NEW_LOOKUP"') &&
                  !sql().includes("drop_") && !sql().includes("INV_DOCUMENT_SQL"),"rename updates references");
                expect(!get("#inv-guide-search") && !get("#agent-script").hidden &&
                  !get("#inv-query-steps details:last-of-type").hidden, "generated code and checks remain accessible");
                flow.querySelector('[title="Edit RESEARCH"]').click();
                get("#agent-remove").click();
                get("#agent-remove").click();
                expect(!modal.open && !sql().includes("create_team("),"remove unused component");
                const actions=[];
                apex.server.process=async (name,args)=>{
                  if (name==="PREVIEW_TASK_MARKDOWN") return {html:"<h2>"+args.x01+"</h2>"};
                  if (args.x01==="list") return answer;
                  const data=JSON.parse(args.x02);
                  expect(name==="AI_ACTION" && args.x01==="apply" && !data.sql && !data.script,"structured action only");
                  actions.push(data);
                  const row={kind:data.kind,name:data.name,state:"ENABLED",version:String(actions.length),
                    attrs:{role:data.attributes.role,profile_name:data.attributes.profile_name,enable_human_tool:"false"}};
                  answer.inventory=answer.inventory.filter(n=>n.name!==data.name).concat(row);
                  return {ok:true};
                };
                const execute=()=>get("#agent-execute").hidden ? get("#agent-apply").click() : get("#agent-execute").click();
                flow.querySelector('[title="Edit LOOKUP_TASK"]').click();
                execute();
                expect(modal.open && modal.textContent.includes("Create NEW_LOOKUP in Oracle first.") && !actions.length,
                  "do not run before dependencies exist");
                get("#agent-cancel").click();
                flow.querySelector('[title="Edit ANALYST"]').click();
                execute();
                expect(get("#agent-review").textContent.includes("create_agent(") && !actions.length,"review before submit");
                const toolbar=get("#agent-review .inv-sql-toolbar");
                expect(toolbar.querySelector("strong").textContent==="PL/SQL" &&
                  toolbar.querySelector("button").textContent==="Copy" &&
                  toolbar.querySelector('#agent-apply[aria-label="Run in Oracle"] svg') &&
                  get("#agent-apply").offsetWidth===get("#agent-apply").offsetHeight &&
                  get("#agent-review .inv-sql-line .inv-sql-keyword") && get("#agent-execute").hidden &&
                  get("#agent-cancel").textContent==="Cancel","highlighted PL/SQL with Copy and square run control");
                execute(); execute(); await tick();
                expect(!modal.open && actions.length===1 && actions[0].name==="ANALYST" &&
                  actions[0].attributes.role==="Research analyst" && !actions[0].version,"create once");
                flow.querySelector('[title="Edit ANALYST"]').click();
                expect(input().readOnly && !get("#agent-save").hidden && modal.querySelector("textarea").value==="Research analyst",
                  "edit a registered agent using Oracle attributes");
                const profiles=modal.querySelector("select");
                expect(profiles.options.length===3 && !profiles.textContent.includes("INV_NATIVE_EMBED") && profiles.value==="INV_QUERY_AGENT" &&
                  [...profiles.options].filter(o=>!o.disabled).length===1,"list registered profiles with availability");
                expect(get("#agent-execute").textContent==="SQL" && get("#agent-save").textContent==="Save" &&
                  get("#agent-execute").getBoundingClientRect().right<get("#agent-cancel").getBoundingClientRect().left &&
                  get("#agent-cancel").getBoundingClientRect().right<get("#agent-save").getBoundingClientRect().left,"SQL left, Cancel and Save right");
                await tick();
                expect(get("#agent-task-label").textContent==="Role" && get("#agent-task-preview h2").textContent==="Research analyst" &&
                  modal.querySelector("textarea").hidden && !get("#agent-length").textContent.includes("{query}"),"Markdown role without task placeholder");
                get("#agent-task-edit").click();
                expect(!modal.querySelector("textarea").hidden,"edit role from preview");
                const resize=get("#agent-expand"), roleBox=modal.querySelector("textarea");
                const initialWidth=modal.offsetWidth, initialHeight=roleBox.offsetHeight;
                expect(get("#agent-dialog-title").textContent==="Edit Agent" && resize.ariaLabel==="Maximize dialog" &&
                  resize.offsetWidth===resize.offsetHeight && resize.offsetWidth>=32,"agent dialog header");
                roleBox.value="Analyst's role";
                roleBox.setSelectionRange(3,7);
                function toggleSize() {
                  resize.click();
                  modal.getAnimations().forEach(animation=>animation.finish());
                }
                toggleSize();
                expect(resize.ariaLabel==="Restore dialog" && modal.offsetWidth>initialWidth &&
                  roleBox.offsetHeight>initialHeight && modal.scrollWidth<=modal.clientWidth &&
                  get("#agent-save").getBoundingClientRect().bottom<=innerHeight,"maximize gives the editor extra space");
                toggleSize();
                expect(resize.ariaLabel==="Maximize dialog" && initialWidth===modal.offsetWidth &&
                  roleBox.value==="Analyst's role" && roleBox.selectionStart===3 && roleBox.selectionEnd===7 &&
                  !roleBox.hidden,"restore keeps unsaved text and selection");
                execute();
                expect(get("#agent-review").textContent.includes("set_attributes(") &&
                  get("#agent-review").textContent.includes("Analyst''s role"),"bound edit preview");
                expect(!get("#agent-apply") && actions.length===1,"registered SQL review cannot submit");
                get("#agent-cancel").click(); get("#agent-save").click(); await tick();
                expect(actions.length===2 && actions[1].version==="1" && actions[1].attributes.role==="Analyst's role" &&
                  !sql().includes("create_agent("),"versioned update and consumed draft");
                answer.activeTeam="INV_DOCUMENT_INTELLIGENCE";
                answer.eligibleTeams=[answer.activeTeam];
                answer.inventory.find(n=>n.name==="ANALYST").name="INV_DOCUMENT_ANALYST";
                answer.inventory.push({kind:"Task",name:"INV_QUERY_DATA_AND_DOCUMENTS",version:"3",state:"ENABLED",attrs:{instruction:"Responde a {query}",tools:'["INV_CHAT_SQL","INV_CHAT_GRAPH_RAG"]'}},
                  {kind:"Tool",name:"INV_CHAT_SQL",state:"ENABLED",version:"s1",attrs:{function:"INV_NATIVE_AGENT.QUERY_DATA",instruction:"Consulta los datos"}},
                  {kind:"Tool",name:"INV_CHAT_GRAPH_RAG",state:"ENABLED",version:"s2",attrs:{function:"INV_NATIVE_AGENT.READ_DOCUMENTS",instruction:"Lee los documentos"}},
                  {kind:"Team",name:answer.activeTeam,state:"ENABLED",attrs:{process:"sequential",agents:'[{"name":"INV_DOCUMENT_ANALYST","task":"INV_QUERY_DATA_AND_DOCUMENTS"}]'}});
                const teamAttrs=answer.inventory.at(-1).attrs;
                const single=teamAttrs.agents;
                const pair=JSON.parse(single)[0];
                teamAttrs.agents=JSON.stringify([pair,pair]);
                get("#agent-refresh").click(); await tick();
                const order=[...flow.querySelectorAll('[aria-label="INV_DOCUMENT_INTELLIGENCE"] [data-kind="Agent"] .node-heading span:nth-child(2)')];
                expect(order.map(n=>n.textContent).join("/")==="#1/#2","number multiple assignments in order");
                teamAttrs.agents=single;
                answer.inventory.push({kind:"Task",name:"ANOTHER_TASK",state:"ENABLED",version:"4",
                  attrs:{instruction:"Revisa {query}",tools:'[]'}});
                get("#agent-refresh").click(); await tick();
                const branch=flow.querySelector('[aria-label="INV_DOCUMENT_INTELLIGENCE"]');
                expect(getComputedStyle(branch).backgroundColor==="rgba(0, 0, 0, 0)" && getComputedStyle(branch).borderWidth==="0px" && getComputedStyle(branch).overflow==="auto",
                  "the team tree scrolls without an inner frame");
                const sharingProcess=apex.server.process;
                let shareSave;
                apex.server.process=async (_,args)=>{
                  if(args.x01==="team_access" && args.x02===answer.activeTeam) return {
                    version:"r1",eligible:"Y",groupId:"5",groups:[{id:"0",name:"Administrators"},{id:"5",name:"Audit"}]};
                  if(args.x01==="share_team") {shareSave=JSON.parse(args.x02);return {ok:true};}
                  throw Error("Unexpected chat activation");
                };
                expect(!flow.querySelector(".agent-share"),"no separate permission button on team cards");
                branch.querySelector(".agent-node").click(); await tick();
                const groupChoice = get("#agent-share-group");
                expect(get("#agent-dialog").open && !get("#agent-share-help").getClientRects().length && groupChoice.value==="5" && groupChoice.options.length===3 &&
                  !groupChoice.closest("fieldset") && groupChoice.closest("label").previousElementSibling.querySelector("legend").textContent==="Assignments" &&
                  !get("#agent-share").querySelector("input"),"one group selector after assignments");
                groupChoice.value="0";
                get("#agent-cancel").click();
                expect(!shareSave && !get("#agent-dialog").open,"cancel makes no changes");
                branch.querySelector(".agent-node").click(); await tick();
                get("#agent-share-group").value="0";
                get("#agent-save").click(); await tick();
                expect(!get("#agent-dialog").open && shareSave.team===answer.activeTeam &&
                  shareSave.groupId==="0" && !shareSave.users && shareSave.version==="r1",
                  "save administrators without changing assignments or active team");
                branch.querySelector(".agent-node").click(); await tick();
                get("#agent-share-group").value="";
                get("#agent-save").click(); await tick();
                expect(shareSave.groupId===null && !get("#agent-dialog").open,"stop sharing explicitly");
                apex.server.process=sharingProcess;
                const nodes=[...branch.querySelectorAll(".agent-node")];
                expect(nodes.slice(0,3).map(n=>n.querySelector("strong").textContent).join("/")==="INV_DOCUMENT_INTELLIGENCE/INV_DOCUMENT_ANALYST/INV_QUERY_DATA_AND_DOCUMENTS" &&
                  nodes[0].textContent.includes(answer.activeTeam),"registry names are the card titles");
                expect(flow.querySelectorAll('[data-kind="Tool"].agent-node:not([data-draft])').length===2 &&
                  nodes[3].querySelector("strong").textContent==="INV_CHAT_SQL" && nodes[3].textContent.includes("INV_NATIVE_AGENT.QUERY_DATA") &&
                  nodes[4].querySelector("strong").textContent==="INV_CHAT_GRAPH_RAG" && nodes[4].textContent.includes("INV_NATIVE_AGENT.READ_DOCUMENTS") &&
                  !nodes[3].querySelector(".profile-warning") && !nodes[4].querySelector(".profile-warning") &&
                  !flow.textContent.includes("INV_NATIVE_RAG_TOOL") && !flow.textContent.includes("INV_DOCUMENT_SQL"),
                  "custom tools do not inherit native profile warnings");
                const taskName=nodes[2].querySelector("strong"), nameRange=document.createRange();
                nameRange.selectNodeContents(taskName);
                expect(nameRange.getClientRects().length===1,"fit the registered task name on one line");
                for (const node of nodes) {
                  const tag=node.querySelector(".node-tag"), card=node.getBoundingClientRect();
                  const label=node.querySelector(".node-heading small");
                  const custom=node.querySelector(".node-tag + .node-tag");
                  expect(tag.textContent===node.dataset.kind && tag.getBoundingClientRect().left<card.left+15 &&
                    tag.getBoundingClientRect().top<card.top+15 && label.textContent==="ENABLED" &&
                    label.getBoundingClientRect().right>card.right-15 &&
                    label.getBoundingClientRect().left>=(custom||tag).getBoundingClientRect().right &&
                    (node.dataset.kind==="Tool" ? custom?.textContent==="Custom" : !custom),"type at left and status at right");
                }
                expect(nodes[0].getAttribute("aria-current")==="true" &&
                  getComputedStyle(nodes[0]).backgroundColor===getComputedStyle(nodes[1]).backgroundColor &&
                  getComputedStyle(nodes[0]).borderTopColor==="rgb(199, 70, 52)" &&
                  !nodes[0].textContent.includes("Active chat") &&
                  !flow.textContent.includes("Agent teams") &&
                  nodes.map(n=>n.dataset.kind).join("/")==="Team/Agent/Task/Tool/Tool" &&
                  nodes[3].textContent.includes("INV_CHAT_SQL") && nodes[4].textContent.includes("INV_CHAT_GRAPH_RAG") &&
                  nodes.every(n=>{
                    const parent=n.closest("ul").parentElement.closest("li")?.querySelector(".agent-node");
                    return !parent || n.getBoundingClientRect().top>=parent.getBoundingClientRect().bottom;
                  }),"refresh restores the active native team and both scoped tools in top-down order");
                for (const [card,service,detail] of [[nodes[3],"INV_DOCUMENT_SQL","Consulta los datos"],
                                                     [nodes[4],"INV_NATIVE_RAG_TOOL","Lee los documentos"]]) {
                  expect(card.tagName==="BUTTON" && card.getAttribute("aria-haspopup")==="dialog","tool opens a dialog");
                  card.focus();
                  card.click();
                  const [type,fn,profile,state]=modal.querySelectorAll("#agent-fields select");
                  const instruction=modal.querySelector("textarea");
                  await tick();
                  expect(card.querySelector(":scope > small + .purpose")?.textContent===detail &&
                    instruction.hidden && get("#agent-task-preview h2")?.textContent===detail &&
                    !get("#agent-length").textContent.includes("{query}"),"custom tool Markdown preview");
                  get("#agent-task-edit").click();
                  expect(!instruction.hidden && instruction.value===detail,"edit custom instruction");
                  expect(modal.open && get("#agent-dialog-title").textContent==="Edit Tool" && input().value===card.querySelector("strong").textContent &&
                    input().readOnly && type.value==="CUSTOM" && profile.parentElement.hidden && fn.options.length===2 && !modal.textContent.includes(service) &&
                    instruction.value===detail && !instruction.readOnly && state.value==="ENABLED" &&
                    (instruction.compareDocumentPosition(state)&Node.DOCUMENT_POSITION_FOLLOWING) &&
                    !get("#agent-execute").hidden && !get("#agent-save").hidden && !get("#agent-remove").hidden && get("#agent-remove").textContent==="Delete",
                    "registered function, instruction and trailing status");
                  get("#agent-remove").click();
                  const blocked=get("#agent-unassign");
                  expect(blocked.open && blocked.textContent.includes("Remove the reference") &&
                    blocked.querySelector("[data-confirm]").hidden,"in-use tool protected");
                  blocked.querySelector("[data-cancel]").click();
                  state.value="DISABLED";state.onchange();
                  expect(modal.textContent.includes("chat unavailable"),"warn before disabling an assigned tool");
                  execute();
                  expect(!get("#agent-apply") && get("#agent-review").textContent.includes("disable_tool(") &&
                    get("#agent-review").textContent.includes("set_attributes("),"review the status change");
                  get("#agent-cancel").click();
                  state.value="ENABLED";fn.selectedIndex=1-fn.selectedIndex;fn.onchange();
                  expect(input().readOnly && input().value===card.querySelector("strong").textContent &&
                    !type.options[0].disabled && !type.options[1].disabled,"both native types available under the same name");
                  execute();
                  expect(get("#agent-review").textContent.includes("set_attributes(") &&
                    get("#agent-review").textContent.includes(fn.value) &&
                    !get("#agent-review").textContent.includes("create_tool("),"change function in place");
                  get("#agent-cancel").click();
                  type.value="SQL";type.onchange();
                  expect(modal.textContent.includes("new ID") && !modal.textContent.includes("chat unavailable") &&
                    instruction.closest(".inv-query-editor").hidden && !instruction.getClientRects().length,"native tools remain eligible for chat");
                  execute();
                  const change=get("#agent-review").textContent;
                  expect(change.includes("inv_data.inv_ai_console.apply_component(") && change.includes("INV_NATIVE_SQL") &&
                    change.includes(input().value) && !change.includes("drop_tool(") && !change.includes("_COPY"),
                    "replacement preview invokes the guarded operation");
                  get("#agent-cancel").click();
                  get("#agent-cancel").click();
                  expect(!modal.open && document.activeElement===card && actions.length===2,"return without writing");
                }
                nodes[0].click();
                const teamFields=[...modal.querySelectorAll("label.inv-inset-label:not([hidden])")];
                expect(input().readOnly && teamFields.map(label=>label.firstElementChild.textContent).join("/")==="Name/Agent/Task/Share MCP access with a group" &&
                  teamFields.every(label=>label.control && getComputedStyle(label.control).borderTopWidth==="0px" &&
                    label.control.getBoundingClientRect().top>=label.firstElementChild.getBoundingClientRect().bottom) &&
                  modal.scrollWidth<=modal.clientWidth, "inset team fields fit the dialog and preserve the registered name");
                const trash=modal.querySelector('fieldset button[aria-label="Remove assignment"]');
                const popup=get("#agent-unassign");
                expect(trash.querySelector("svg") && trash.offsetWidth===trash.offsetHeight && trash.offsetWidth>=48 &&
                  Math.abs(trash.offsetHeight-teamFields[2].offsetHeight)<=1,"square remove control aligned to task");
                const assignments=trash.closest("fieldset"), addRow=assignments.lastElementChild;
                const sequence=()=>[...assignments.querySelectorAll(".assignment-order")].map(n=>n.textContent).join("/");
                const firstOrder=assignments.querySelector(".assignment-order").getBoundingClientRect();
                const firstAgent=teamFields[1].getBoundingClientRect();
                expect(sequence()==="#1" && firstOrder.width===firstOrder.height && Math.abs(firstOrder.height-firstAgent.height)<1 &&
                  getComputedStyle(assignments.querySelector(".assignment-order")).backgroundColor==="rgb(237, 237, 237)" && firstOrder.right<=firstAgent.left &&
                  Math.abs(firstOrder.top+firstOrder.height/2-firstAgent.top-firstAgent.height/2)<2,
                  "the execution order precedes the Agent selector and is centered");
                expect(get("#agent-dialog-title").textContent==="Edit Team" && assignments.querySelector("legend").textContent==="Assignments" &&
                  addRow.textContent==="Add assignment","short team heading and add control inside assignments");
                addRow.click();
                expect(assignments.lastElementChild===addRow && assignments.querySelectorAll("select").length===4,
                  "new row inserted above the add button");
                addRow.click();
                expect(sequence()==="#1/#2/#3","new assignments follow execution order");
                const taskSelects=()=>[...assignments.querySelectorAll(".assignment")].map(row=>row.querySelectorAll("select")[1]);
                const assignedTasks=taskSelects();
                expect(addRow.disabled && new Set(assignedTasks.map(t=>t.value)).size===3 &&
                  assignedTasks.every(t=>[...t.options].filter(o=>!o.disabled).length===1),
                  "one agent can take distinct tasks, each existing pair is reserved");
                const third=addRow.previousElementSibling;
                third.previousElementSibling.querySelector("button").click();
                popup.querySelector("[data-confirm]").click();
                expect(!addRow.disabled && taskSelects().every(t=>[...t.options].some(o=>o.value===assignedTasks[1].value && !o.disabled)),
                  "removed pair becomes available again");
                const other=taskSelects()[1], released=other.value;
                other.value=assignedTasks[1].value;
                other.dispatchEvent(new Event("change",{bubbles:true}));
                expect([...taskSelects()[0].options].some(o=>o.value===released && !o.disabled) &&
                  [...taskSelects()[0].options].some(o=>o.value===other.value && o.disabled),
                  "changing a selection reserves the new pair and releases the old one");
                expect(sequence()==="#1/#2" && third.getAttribute("aria-label")==="Assignment 2",
                  "removing the middle assignment renumbers the remaining rows");
                addRow.previousElementSibling.querySelector("button").click();
                popup.querySelector("[data-confirm]").click();
                trash.click();
                expect(popup.open && popup.textContent.includes("INV_DOCUMENT_ANALYST") && popup.textContent.includes("INV_QUERY_DATA_AND_DOCUMENTS"),
                  "confirm the selected assignment");
                popup.querySelector("[data-cancel]").click();
                expect(!popup.open && trash.isConnected && modal.open,"cancel preserves the assignment");
                trash.click();
                popup.querySelector("[data-confirm]").click();
                execute();
                modal.requestClose();
                expect(!trash.isConnected && !popup.open && modal.open && get("#agent-review").hidden &&
                  modal.textContent.includes("Assign at least one task") && actions.length===2,"remove only changes the draft");
                get("#agent-cancel").click();
                const originalProcess=apex.server.process;
                apex.server.process=async(name,args)=>{
                  expect(name==="PREVIEW_TASK_MARKDOWN" && args.x01.includes("{query}"),"task Markdown preview");
                  return {html:"<h2>Objetivo</h2><p>Responde a {query} con <code>business_rules</code>.</p><ul><li><code>FILENAME</code></li></ul><pre><code>SELECT</code></pre><img src=x>"};
                };
                nodes[2].click(); await tick();
                const taskBox=modal.querySelector("textarea"), md=get("#agent-task-preview");
                expect(get("#agent-dialog-title").textContent==="Edit Task" && taskBox.value==="Responde a {query}" && taskBox.hidden && !md.hidden &&
                  md.querySelector("p .inv-query-token")?.textContent==="{query}" && !md.querySelector("img") && !modal.textContent.includes("Registered names are fixed"),
                  "safe Markdown preview replaces the task plain text field");
                const tagStyle=getComputedStyle(md.querySelector(".inv-query-token"));
                expect(getComputedStyle(md.querySelector("p")).fontSize==="14px" &&
                  getComputedStyle(md.querySelector("h2")).fontSize==="17px" && tagStyle.fontSize==="14px" &&
                  tagStyle.color===getComputedStyle(nodes[2].querySelector(".node-tag")).color &&
                  [...md.querySelectorAll("p code, li code")].every(code=>
                    getComputedStyle(code).backgroundColor!==tagStyle.backgroundColor &&
                    getComputedStyle(code).color==="rgb(23, 96, 68)" && getComputedStyle(code).fontSize===tagStyle.fontSize) &&
                  getComputedStyle(md.querySelector("pre code")).backgroundColor!==tagStyle.backgroundColor,
                  "the query uses task blue and identifiers use tool green at text size, excluding code blocks");
                get("#agent-task-edit").click();
                expect(!taskBox.hidden && document.activeElement===taskBox && taskBox.maxLength===3000,"edit the same task instruction");
                get("#agent-task-preview-button").click(); await tick();
                expect(taskBox.hidden && !md.hidden && taskBox.value==="Responde a {query}","preview retains draft");
                apex.server.process=originalProcess;
                const choices=[...modal.querySelectorAll("fieldset:first-of-type label")].filter(label=>label.control.value.startsWith("Tool:"));
                const selectedTools=choices.filter(label=>label.control.checked);
                expect(choices.length===4 && selectedTools.map(label=>label.textContent).sort().join("/")==="INV_CHAT_GRAPH_RAG/INV_CHAT_SQL" &&
                  choices.filter(label=>!label.control.checked).map(label=>label.textContent).sort().join("/")==="INV_DOCUMENT_SQL/INV_NATIVE_RAG_TOOL",
                  "compatible native services are available without changing the two custom assignments");
                selectedTools[0].control.checked=false;
                modal.requestClose();
                expect(modal.open,"keep changed tool assignments");
                selectedTools[0].control.checked=true;
                execute();
                expect(!get("#agent-apply") && get("#agent-review").textContent.includes('"input": []'),"explicitly clear removed input dependencies");
                get("#agent-cancel").click();
                get("#agent-cancel").click();
                nodes[3].click();
                const newFn=modal.querySelectorAll("select")[1];
                newFn.selectedIndex=1;
                newFn.onchange();
                let saved;
                const mockApply=apex.server.process;
                apex.server.process=async(name,args)=>{
                  if (args.x01==="list") return answer;
                  saved=JSON.parse(args.x02);
                  return {ok:true};
                };
                get("#agent-save").click();await tick();
                expect(!modal.open && saved.name==="INV_CHAT_SQL" && saved.version==="s1" &&
                  saved.attributes.function==="INV_NATIVE_AGENT.READ_DOCUMENTS","Save targets the existing function tool");
                apex.server.process=mockApply;
                answer.inventory.push({kind:"Tool",name:"EXTRA_SQL",state:"ENABLED",version:"extra",
                  attrs:{tool_type:"SQL",tool_params:'{"profile_name":"INV_NATIVE_SQL"}'}});
                answer.inventory.find(n=>n.name==="INV_NATIVE_RAG_TOOL").attrs.instruction="Native RAG instruction";
                get("#agent-refresh").click();await tick();
                flow.querySelector('[title="Edit EXTRA_SQL"]').click();
                get("#agent-remove").click();
                expect(getComputedStyle(get("#agent-remove")).color===getComputedStyle(get("#agent-cancel")).color &&
                  popup.open && !popup.querySelector("[data-confirm]").hidden && popup.textContent.includes("EXTRA_SQL") && popup.querySelector("[data-confirm]").textContent==="Delete",
                  "confirm exact registered tool");
                expect(popup.closedBy==="any","allow outside cancellation of confirmation");
                popup.requestClose();
                expect(!popup.open && modal.open,"cancel deletion");
                const native=modal.querySelector("#agent-fields select");
                native.value="RAG";native.onchange();
                execute();
                const preview=get("#agent-review").textContent;
                expect(input().readOnly && input().value==="EXTRA_SQL" && preview.includes("apply_component(") &&
                  preview.includes("INV_NATIVE_RAG") && preview.includes('"version": "extra"') &&
                  !preview.includes("set_attributes("),"native type changes recreate with the new profile");
                get("#agent-cancel").click();
                native.value="CUSTOM";native.onchange();
                expect(!native.selectedOptions[0].disabled && !modal.querySelector("textarea").value,
                  "converting to a function requires its own instruction");
                modal.querySelector("textarea").value="Consulta los datos";
                apex.server.process=async(name,args)=>{
                  saved=JSON.parse(args.x02);
                  return {ok:false,message:"Replacement failed. The previous tool was restored."};
                };
                get("#agent-save").click();await tick();
                expect(saved.name==="EXTRA_SQL" && saved.version==="extra" && !saved.attributes.tool_params &&
                  saved.attributes.function && saved.attributes.instruction==="Consulta los datos" &&
                  modal.open && modal.querySelector("[role=alert]").textContent.includes("restored"),
                  "report failed native to custom replacement and preserve form");
                get("#agent-remove").click();
                popup.querySelector("[data-confirm]").click();await tick();
                expect(saved.action==="delete" && saved.name==="EXTRA_SQL" && saved.version==="extra" && modal.open,
                  "deletion uses the original registry name and version, preserves the dialog on failure");
                apex.server.process=mockApply;
                get("#agent-cancel").click();
                flow.querySelector('[title="Edit INV_DOCUMENT_ANALYST"]').click();
                expect(modal.querySelector("textarea").value==="Analyst's role" &&
                  get("#agent-length").textContent==="14 / 3000","read back role and count");
                execute();
                apex.server.process=async()=>({ok:false,message:"Name or version conflict."});
                get("#agent-cancel").click(); get("#agent-save").click(); await tick();
                expect(modal.open && modal.querySelector("[role=alert]").textContent.includes("conflict") &&
                  !get("#agent-save").disabled,"failed update preserves the form");

              };
            """,
            "18": """
              let centered;
              apex.server.process = async (_, args, options) => {
                centered = options.loadingIndicator===get(".inv-graph-page") &&
                  options.loadingIndicatorPosition==="centered" &&
                  get("[data-graph-document-status]").classList.contains("u-VisuallyHidden");
                return [{id:"d",name:"Book",template:"<img>",version:3,pages:[{page:3,method:"ocr",fragments:[1,2]}]}];
              };
              check = async () => {
                const status = get("[data-graph-document-status]");
                expect(centered,"center the APEX spinner and keep loading text for screen readers");
                expect(status.textContent==="1 document" && get(".inv-graph-legend button").textContent==="<img>" && !get(".inv-graph-legend img") &&
                       !status.querySelector("img") && !get("#graph-doc, #graph-path"),
                       "standalone graph announces authorized documents without duplicate controls");
              };
            """,
            "19": """
              const managed={oauthReady:1,teams:["TEST_TEAM","OTHER_TEAM"],url:"https://dataaccess.adb.us-ashburn-1.oraclecloudapps.com/adb/mcp/v1/databases/ocid1.autonomousdatabase.oc1.iad.example",accounts:{abc:"MCP_TEST"}};
              answer = {devices:[],managed};
              check = async () => {
                const guide=get("#inv-query-steps"), download=get("#mcp-download");
                expect(guide.querySelectorAll("details").length===6 && !guide.querySelector("details[open]") &&
                  !get("#mcp-ask") && !guide.textContent.includes("Ask in Codex") && !get("#mcp-tool") &&
                  !guide.querySelector(".inv-check-run") && !get("#inv-guide-search"), "six MCP steps without a second prompt");
                const team=get("select#mcp-team");
                expect(!team.disabled && [...team.options].map(o=>o.value).join()===managed.teams.join() &&
                  team.value==="TEST_TEAM" && download.disabled &&
                  get("#mcp-url").value===managed.url && !get("#mcp-copy").disabled &&
                  guide.textContent.includes("INV_DATA.INV_ASK_TEAM") &&
                  guide.textContent.includes("--bearer-token-env-var") && !guide.textContent.includes("server.py"),
                  "Oracle HTTP endpoint and setup match the managed tool");
                get("#inv-toggle-steps").click();
                expect(guide.querySelectorAll("details[open]").length===6,"expand MCP instructions");
                expect(["team","url","name","code"].every(id=>get("#mcp-"+id).closest(".inv-inset-label")) &&
                  get("#mcp-name").closest("label").nextElementSibling.contains(team) &&
                  !get("#mcp-install") && !get("#mcp-copy-install") && !get("#mcp-prompt p"),
                  "MCP setup has only the download control");
                function icon(id,label,field) {
                  const b=get("#mcp-"+id), r=b.getBoundingClientRect();
                  expect(b.ariaLabel===label && b.title===label && b.querySelector("svg[aria-hidden=true]") &&
                    !b.textContent.trim() && r.width>0 && r.height===r.width &&
                    (!field || Math.abs(get("#mcp-"+field).closest("label").getBoundingClientRect().height-r.height)<1),
                    "square icon and field alignment "+id+" "+r.height+" "+(field && get("#mcp-"+field).closest("label").offsetHeight));
                }
                icon("copy","Copy URL","url");
                icon("issue","Generate code","name");
                team.value="OTHER_TEAM";
                team.dispatchEvent(new Event("change"));
                expect(get("#mcp-url").value===managed.url && download.disabled,
                  "team selected for installation without changing the URL");
                const devices=get("#mcp-devices-panel");
                expect(!get("#mcp-devices-minimize") && !get("#mcp-devices-restore") &&
                  !devices.inert && devices.contains(get("#mcp-list")), "devices always visible");
                expect([...guide.querySelectorAll("pre")].slice(0,5).map(pre =>
                  pre.previousElementSibling.querySelector("strong").textContent).join() === "SQL,SQL,PL/SQL,SQL,SQL" &&
                  guide.textContent.includes("SQL Developer") && guide.textContent.includes("F5") &&
                  !guide.textContent.includes("SQLcl"), "SQL Developer guide distinguishes SQL and PL/SQL");
                expect([...guide.querySelectorAll("pre")].slice(0,5).every(pre =>
                  pre.querySelector(".inv-sql-keyword") && pre.querySelectorAll(".inv-sql-line").length===pre.textContent.split("\\n").length),
                  "MCP SQL scripts have the same highlighted and numbered lines as Agent");
                const minimize=get("#mcp-guide-minimize"), restore=get("#mcp-guide-restore");
                minimize.click();
                expect(get("#mcp-guide-panel").inert && get("#inv-query-layout").classList.contains("is-minimized")
                  && !restore.hidden && document.activeElement===restore, "close Query and focus the launcher");
                restore.click();
                expect(!get("#mcp-guide-panel").inert && restore.hidden && document.activeElement===minimize
                  && guide.querySelectorAll("details[open]").length===6, "restore Query with the same steps");
                expect(!devices.inert && devices.offsetHeight>0, "Query leaves devices visible");
                const refresh=get("#mcp-refresh");
                expect(refresh.querySelector("svg") && refresh.getAttribute("aria-label")==="Refresh" &&
                  !refresh.textContent.trim(), "icon-only refresh with accessible name");
                refresh.click();
                expect(get("#mcp-workspace").getAttribute("aria-busy")==="true" &&
                  !get("#mcp-settings").textContent.includes("Loading"), "busy state without the loading label");
                await tick();
                get("#mcp-name").value = "Device";
                answer = {managed,code:"temporary",issuedDevice:"device-1",devices:[{name:"Device",state:"issued",lastActivity:"2026-12-16T14:55:00Z",expiresAt:"2026-12-16T15:00:00Z"}]};
                get("#mcp-issue").click();
                await tick();
                expect(get("#mcp-list").textContent.includes("2026-12-16 14:55:00"), "activity visible");
                expect(get("#mcp-code").value==="temporary" && get("#mcp-code").readOnly &&
                  get("#mcp-code").type==="password", "new pairing code starts masked");
                icon("copy-code","Copy pairing code","code");
                icon("hide","Show code","code");
                const layout=get("#inv-query-layout"), workspace=get("#mcp-workspace");
                for (const width of [1500,1100,768,390]) {
                  layout.style.width=width+"px";
                  layout.getAnimations({subtree:true}).forEach(a=>a.finish());
                  const frame=get("#mcp-list .inv-ai-table.inv-scroll-frame");
                  const list=get("#mcp-list");
                  expect(frame.clientHeight>0 && list.scrollWidth<=list.clientWidth+1 &&
                    list.clientHeight-frame.offsetHeight<=2*parseFloat(getComputedStyle(list).paddingTop)+1 &&
                    devices.offsetHeight>=workspace.offsetHeight*.24, "full device frame with internal scroll "+width);
                  expect(get("#mcp-settings").scrollWidth<=get("#mcp-settings").clientWidth+1 &&
                    download.offsetWidth>0 && download.offsetWidth<=get("#mcp-prompt").clientWidth, "download fits "+width);
                  const left=get("#mcp-name").closest("label").getBoundingClientRect(), right=team.closest("label").getBoundingClientRect();
                  const url=get("#mcp-url").closest("label").getBoundingClientRect();
                  expect(get("#mcp-pairing").textContent==="Device Pairing" && get("#mcp-pairing").getBoundingClientRect().bottom<=url.top &&
                    url.bottom<=left.top && get("#mcp-secret").getBoundingClientRect().bottom<=get("#mcp-prompt").getBoundingClientRect().top,
                    "pairing, URL, device, code and installation prompt order "+width);
                  expect(width===390 ? right.top>=left.bottom : right.left>=left.right && left.top===right.top,
                    "device and team positions "+width);
                }
                layout.style.width="1955px";
                layout.style.height="1000px";
                layout.getAnimations({subtree:true}).forEach(a=>a.finish());
                expect(devices.offsetHeight>workspace.offsetHeight*.32 &&
                  get("#mcp-settings").scrollHeight<=get("#mcp-settings").clientHeight+1,
                  "device panel takes spare height without clipping the form");
                layout.style.width="";
                layout.style.height="";
                const revoke=get("#mcp-list td button");
                expect(revoke.ariaLabel==="Revoke Device" && revoke.querySelector("svg") &&
                  revoke.offsetWidth===revoke.offsetHeight && !revoke.textContent, "square revoke action");
                const modal=get("#mcp-revoke");
                const cancel=modal.querySelector("[data-cancel]");
                revoke.focus();
                revoke.click(); await tick();
                expect(modal.open && modal.querySelector("strong").textContent==="Device" &&
                  document.activeElement===cancel && modal.classList.contains("inv-form-dialog"), "safe revoke confirmation");
                cancel.click(); await tick();
                expect(!modal.open && document.activeElement===revoke,"return focus after cancelling");
                expect(revoke.isConnected && !get("#mcp-secret").hidden, "cancel keeps device and code");
                let copied, success;
                apex.message={showPageSuccess:message=>{success=message;}};
                Object.defineProperty(navigator,"clipboard",{value:{writeText:async value=>copied=value}});
                for (const [index,param] of [[0,"verified"],[1,"principal"],[4,"pairing"]]) {
                  const script=guide.querySelectorAll("pre")[index];
                  script.previousElementSibling.querySelector("button").click();
                  await tick();
                  expect(copied===script.textContent && copied.includes("'&"+param+"'") &&
                    copied.endsWith("undefine "+param),"Copy preserves the F5 script and substitution variable");
                }
                expect(!get("#mcp-prompt").hidden && !download.disabled && team.value==="OTHER_TEAM",
                  "issuing a code enables the selected team download");
                const server=apex.server.process;
                const packages=[];
                let filename;
                apex.server.process=async (_,args)=>{packages.push(args); return {archive:btoa("PK")};};
                const click=HTMLAnchorElement.prototype.click;
                HTMLAnchorElement.prototype.click=function(){filename=this.download;};
                try { download.click(); await tick(); download.click(); await tick(); }
                finally { HTMLAnchorElement.prototype.click=click; apex.server.process=server; }
                expect(download.disabled && packages.length===1 && packages[0].x01==="package" &&
                  packages[0].x02==="OTHER_TEAM" && packages[0].x03==="device-1" &&
                  filename==="oracle-document-mcp.zip","one download bound to this issuance");
                get("#mcp-copy-code").click();
                await tick();
                const code=get("#mcp-code");
                expect(copied==="temporary" && !download.textContent.includes(copied) && code.type==="password",
                  "copy pairing code without revealing it");
                get("#mcp-hide").click();
                expect(code.type==="text" && code.value==="temporary","reveal current code");
                icon("hide","Hide code","code");
                get("#mcp-hide").click();
                expect(!get("#mcp-secret").hidden && code.type==="password" &&
                  code.value==="temporary","mask the code without discarding the row");
                icon("hide","Show code","code");
                get("#mcp-hide").click();
                get("#mcp-name").value="Second";
                answer={managed:{...managed,oauthReady:0},code:"pending",issuedDevice:"pending",devices:[]};
                get("#mcp-issue").click();
                await tick();
                expect(download.disabled && !get("#mcp-setup-help").hidden,
                  "missing OAuth URL blocks downloads even after issue");
                get("#mcp-name").value="Second";
                answer={managed,code:"replacement",issuedDevice:"device-2",devices:[]};
                get("#mcp-issue").click();
                await tick();
                expect(!download.disabled,"a new code allows a new download");
                team.value="TEST_TEAM";
                team.dispatchEvent(new Event("change"));
                expect(download.disabled,"changing teams invalidates the download");
                expect(code.value==="replacement" && code.type==="password","mask again after a previous reveal");
                icon("hide","Show code","code");
                answer = {managed,devices:[{name:"Device",id:"abc",state:"claimed",expiresAt:"2026-12-16T15:00:00Z"}]};
                get("#mcp-refresh").click();
                await tick();
                expect(get("#mcp-list small").textContent==="MCP_TEST" && get("#mcp-list input").required, "confirm database identity");
                get("#mcp-copy").click();
                await tick();
                expect(copied===managed.url, "separate copy for the server address");
                const expired={name:"Old",id:"old",state:"expired",expiresAt:"2026-12-16T15:00:00Z"};
                answer={managed,devices:[expired,{...expired,id:"done",state:"revoked"}]};
                refresh.click(); await tick();
                const actions=get("#mcp-list").querySelectorAll("td button");
                expect(actions.length===1 && actions[0].ariaLabel==="Revoke Old", "only unrevoked devices have an action");
                expect(get("#mcp-secret").hidden && !get("#mcp-code").value, "refresh still clears masked code");
                expect(download.disabled,"refresh invalidates the download");
                let revoked;
                apex.server.process=async (_,args)=>{ revoked=args; return {managed,devices:[]}; };
                actions[0].click(); await tick();
                expect(!revoked && modal.open && modal.querySelector("strong").textContent==="Old","fresh target before approval");
                modal.querySelector("[data-confirm]").click(); await tick();
                expect(!modal.open && success==="Device access revoked.","successful revoke notification");
                expect(revoked.x01==="revoke" && revoked.x02==="old" && !get("#mcp-list table"), "confirmed revoke by device ID");
                apex.server.process=server;
                answer = {devices:[],managed:{...managed,teams:[],team:"ACTIVE_CHAT_TEAM"}};
                refresh.click();
                await tick();
                expect(download.disabled && team.disabled && !team.value && !get("#mcp-team-help").hidden &&
                  !get("#mcp-issue").disabled && !get("#mcp-copy").disabled,
                  "no shared team clears the selection without blocking setup and pairing");
                answer = {devices:[],managed:{...managed,teams:["TEST_TEAM","BAD NAME",["FAKE_TEAM"]],url:managed.url+"?token=private"}};
                get("#mcp-refresh").click();
                await tick();
                expect(team.options.length===1 && team.value==="TEST_TEAM", "only valid shared names return");
                expect(download.disabled && get("#mcp-prompt").hidden &&
                  !get("#mcp-setup-help").hidden, "reject an endpoint with additional input");
                answer = {devices:[],managed:null};
                get("#mcp-refresh").click();
                await tick();
                expect(get("#mcp-copy").disabled && !get("#mcp-url").value && download.disabled && team.disabled &&
                  get("#mcp-prompt").hidden, "missing endpoint never retains stale address");
                expect(!get("#mcp-code").value && get("#mcp-secret").hidden,"clear code");
              };
            """
        }
        for number, case in cases.items():
            with self.subTest(page=number):
                source = next((APP / "pages").glob(f"p000{number}-*.apx")).read_text(encoding="utf8")
                script = re.search(r"```javascript\n(.*?)\n\s*```", source, re.S)[1]
                harness = """
                  let answer, check;
                  const get = selector => document.querySelector(selector);
                  const tick = () => new Promise(resolve => setTimeout(resolve, 0));
                  const expect = (ok, message) => { if (!ok) throw Error(message); };
                  window.apex = {server:{process:async (_, args) =>
                    args.x01 === "pages" ? [{page:3,method:"ocr",count:2}] : answer}};
                """ + case + script + """
                  tick().then(check).then(() => document.body.dataset.outcome="pass")
                    .catch(error => document.body.dataset.outcome=error.message);
                """
                css = re.search(r"\x60{3}css\n(.*?)\n\s*\x60{3}", source, re.S)
                markup = f"<style>{css[1]}</style>" if css else ""
                if number == "17":
                    markup += query_launcher_markup()
                self.run_controls(["000" + number], harness, markup)

    def test_select_ai_requires_a_ready_profile_and_first_confirmation(self):
        source = (APP / "pages/p00012-query-settings.apx").read_text(encoding="utf8")
        self.assertIn("inv_data.inv_query.save('Y',json_value(settings_,'$.instructions' returning varchar2(8000)),apex_application.g_x03,", source)
        script = re.search(r"```javascript\n(.*?)\n\s*```", source, re.S)[1]
        for ready in (0, 1):
            with self.subTest(ready=ready):
                setup = f"const ready={ready};" + """
                let saves=0;
                window.apex={server:{process:async (name,args)=>{
                  if(name==="READ_QUERY_SETTINGS") return {model:"a",models:["a"],enabled:"N",
                    instructions:null,ready,maxQuestionChars:500};
                  saves++;
                }}};
                """
                checks = """
                setTimeout(()=>{
                  const button=document.querySelector(".inv-query-save");
                  const dialog=document.querySelector("dialog[data-review]");
                  button.click();
                  document.body.dataset.outcome=button.disabled===!ready && saves===0 &&
                    dialog.open===!!ready && (!ready || dialog.textContent.includes("xAI")) ? "pass" : "bad consent";
                },40);
                """
                self.run_controls(("00012",), setup + script + checks)

    def test_agent_query_launcher_above_chat(self):
        source = (APP / "pages/p00017-select-ai-agent.apx").read_text(encoding="utf8")
        css = re.search(r"```css\n(.*?)\n\s*```", source, re.S)[1]
        script = re.search(r"```javascript\n(.*?)\n\s*```", source, re.S)[1]
        harness = """
        window.apex={server:{process:async()=>({inventory:[],eligibleTeams:[],
          profiles:Array.from({length:15},(_,i)=>({name:"MODEL_"+i,state:"ENABLED",purpose:"SQL",model:"first"})),
          runs:Array.from({length:15},(_,i)=>({TURN_SEQ:String(20-i),STATUS:"sources",ROUTE:"sql",CAN_VIEW:"Y"}))})}};
        const earlyGuide=document.querySelector("#agent-guide-panel").getBoundingClientRect();
        const earlyFlow=document.querySelector(".agent-workspace").getBoundingClientRect();
        const initialLayout=earlyGuide.top===earlyFlow.top && earlyGuide.left>=earlyFlow.right &&
          [...document.querySelectorAll(".inv-guide-launcher")].every(b=>!b.getClientRects().length);
        setTimeout(() => {
        """ + script + """
        }, 20);
        setTimeout(() => {
          try {
            const get = s => document.querySelector(s);
            if (!initialLayout) throw Error("launchers occupied the Query column before initialization");
            const layout = get("#inv-query-layout"), guide = get("#agent-guide-panel");
            const editor = get("#agent-flow").closest("section"), restore = get("#agent-guide-restore");
            const canvas=get("#agent-flow"), viewport=canvas.parentElement;
            function checkCanvas() {
              const rect=canvas.getBoundingClientRect(), panel=viewport.getBoundingClientRect();
              const style=getComputedStyle(canvas);
              if (Math.abs(rect.left-panel.left)>1 || Math.abs(rect.width-viewport.clientWidth)>1 ||
                  rect.bottom<panel.bottom-1 || parseFloat(style.borderBottomLeftRadius)<10 ||
                  style.borderBottomLeftRadius!==style.borderBottomRightRadius) throw Error("full rounded canvas");
              if ([...document.querySelectorAll(".inv-guide-launcher[hidden]")].some(b=>b.getClientRects().length))
                throw Error("APEX hidden launchers extend the page");
            }
            const recent=get("#agent-registry"), activity=get("#agent-activity-restore");
            const floating=get("#inv-profile-toggle");
            function checkLaunchers() {
              const shown=[floating,activity,restore,get(".inv-query-launcher")].filter(b=>!b.hidden);
              for (const button of shown) button.getAnimations().forEach(a=>a.finish());
              const rects=shown.map(b=>b.getBoundingClientRect());
              if(rects.some((r,i)=>r.right!==rects[0].right || r.width!==rects[0].width ||
                (i && Math.abs(r.top-rects[i-1].bottom-10)>1))) throw Error("aligned profile, activity, query and chat launchers");
            }
            checkLaunchers();
            if (!recent.inert || recent.offsetHeight || !activity.offsetWidth || document.activeElement===activity ||
                editor.offsetHeight!==layout.clientHeight || guide.inert || !restore.hidden)
              throw Error("only activity starts minimized without stealing focus");
            activity.click();
            layout.getAnimations({subtree:true}).forEach(a=>a.finish());
            const minimize = get("#agent-guide-minimize"), close = get("[data-query-close]");
            const header = getComputedStyle(guide.querySelector("header"));
            const reference = getComputedStyle(close.closest("header"));
            if (!minimize.querySelector(".fa-times") || minimize.offsetWidth!==minimize.offsetHeight ||
                getComputedStyle(minimize).backgroundColor!==getComputedStyle(close).backgroundColor ||
                header.backgroundColor!==reference.backgroundColor || header.padding!==reference.padding)
              throw Error("Query header and close control should match the assistant");
            if (get("#inv-guide-search")) throw Error("unexpected Agent guide search");
            for (const width of ["1100px", "440px"]) {
              layout.style.width = width;
              layout.getAnimations({subtree:true}).forEach(a=>a.finish());
              checkLaunchers();
              floating.click();
              layout.getAnimations({subtree:true}).forEach(a=>a.finish());
              if (Math.abs(get("#agent-profiles").offsetHeight-recent.offsetHeight)>1)
                throw Error("Profiles and activity should have equal height");
              for (const panel of [get("#agent-profiles"), recent]) {
                const frame=panel.querySelector(".inv-ai-table.inv-scroll-frame"), outer=frame.parentElement;
                if (frame.clientHeight<=0 || frame.scrollHeight<=frame.clientHeight || outer.scrollHeight>outer.clientHeight+1 ||
                    getComputedStyle(outer).overflowY==="auto") throw Error("scroll inside "+panel.id+" at "+width);
                const top=frame.querySelector("th").getBoundingClientRect().top;
                frame.scrollTop=60;
                if (!frame.scrollTop || Math.abs(frame.querySelector("th").getBoundingClientRect().top-top)>1)
                  throw Error("sticky table header "+panel.id);
              }
              get("#inv-profile-close").click();
              layout.getAnimations({subtree:true}).forEach(a=>a.finish());
              const height = editor.offsetHeight, size = editor.offsetWidth;
              checkCanvas();
              if (recent.getBoundingClientRect().top<=editor.getBoundingClientRect().bottom ||
                  recent.offsetWidth!==size || !recent.offsetHeight) throw Error("activity below editor");
              get("#agent-activity-minimize").click();
              const motion = layout.getAnimations({subtree:true});
              if (motion.some(a => a.effect.target===recent && a.transitionProperty==="transform") ===
                  matchMedia("(prefers-reduced-motion: reduce)").matches) throw Error("activity motion preference");
              for (const a of [...motion,...activity.getAnimations()]) a.finish();
              if (!recent.inert || activity.hidden || editor.offsetHeight<=height || guide.inert ||
                  document.activeElement!==activity) throw Error("independent activity minimization");
              const profiles = get("#agent-profiles"), toggle = get("#inv-profile-toggle");
              const workspace = editor.parentElement, fullHeight = editor.offsetHeight;
              toggle.click();
              const reveal=layout.getAnimations({subtree:true});
              if (reveal.some(a=>a.effect.target===profiles && a.transitionProperty==="transform") ===
                  matchMedia("(prefers-reduced-motion: reduce)").matches) throw Error("Profiles motion preference");
              reveal.forEach(a=>a.finish());
              if (!toggle.hidden || toggle.offsetWidth || document.activeElement!==get("#inv-profile-close") ||
                  profiles.inert || !profiles.offsetHeight || !recent.inert || editor.offsetHeight>=fullHeight ||
                  workspace.scrollWidth>workspace.clientWidth+1 || workspace.scrollHeight>workspace.clientHeight+1 ||
                  profiles.getBoundingClientRect().bottom>workspace.getBoundingClientRect().bottom+1)
                throw Error("Profiles must fit without a second scrollbar at "+width);
              get("#inv-profile-close").click();
              layout.getAnimations({subtree:true}).forEach(a=>a.finish());
              if (!profiles.inert || profiles.offsetHeight || toggle.hidden || toggle.getAttribute("aria-expanded")!=="false" || document.activeElement!==toggle ||
                  !recent.inert || editor.offsetHeight!==fullHeight) throw Error("close profiles and reclaim flow");
              get("#agent-guide-minimize").click();
              const animations = layout.getAnimations({subtree:true});
              const moving = animations.some(a => a.transitionProperty==="transform" && a.effect.target===guide);
              if (moving === matchMedia("(prefers-reduced-motion: reduce)").matches) throw Error("motion preference");
              for (const a of [...animations,...restore.getAnimations(),...activity.getAnimations()]) a.finish();
              const icon = restore.getBoundingClientRect(), chat = get(".inv-query-launcher").getBoundingClientRect();
              checkLaunchers();
              const history=activity.getBoundingClientRect();
              if (history.right!==icon.right || history.bottom>=icon.top || history.width!==icon.width)
                throw Error("activity must float above Query");
              if (!icon.width || icon.right!==chat.right || icon.bottom>=chat.top || icon.width!==chat.width)
                throw Error("Query must float above chat");
              if (editor.offsetWidth!==layout.clientWidth || editor.offsetHeight!==layout.clientHeight)
                throw Error("editor did not fill "+width);
              checkCanvas();
              restore.click();
              layout.getAnimations({subtree:true}).forEach(a=>a.finish());
              checkLaunchers();
              if (!recent.inert || activity.hidden) throw Error("Query restored activity unexpectedly");
              activity.click();
              layout.getAnimations({subtree:true}).forEach(a=>a.finish());
              if (recent.inert || !activity.hidden || document.activeElement!==get("#agent-activity-minimize"))
                throw Error("restore activity and focus");
              if (editor.offsetHeight!==height || editor.offsetWidth!==size)
                throw Error("restore dimensions at "+width);
              checkCanvas();
            }
            const assistant=get("#inv-query-dialog"), form=get("#agent-dialog");
            get(".inv-query-launcher").click();
            assistant.getAnimations().forEach(a=>a.finish());
            get("[data-query-expand]").click();
            assistant.getAnimations().forEach(a=>a.finish());
            const target=assistant.getBoundingClientRect();
            if(target.left<196 || target.top<64 || target.bottom>innerHeight-50)
              throw Error("assistant must fit inside the application chrome");
            assistant.close();
            get('#agent-flow nav [data-kind="Agent"]').click();
            const original=form.getBoundingClientRect();
            for(const expected of [target,original]){
              get("#agent-expand").click();
              form.getAnimations().forEach(a=>a.finish());
              const rect=form.getBoundingClientRect();
              for(const edge of ["left","right","top","bottom"]){
                if(Math.abs(rect[edge]-expected[edge])>1)
                  throw Error("agent dialog "+edge+" "+rect[edge]+" expected "+expected[edge]);
              }
            }
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        }, 40);
        """
        for reduced in (False, True):
            with self.subTest(reduced_motion=reduced):
                theme = ".t-Button { display:inline-block; position:relative }"
                chrome = ('<header id="t_Header" style="position:fixed;inset:0 0 auto;height:64px"></header>'
                          '<main id="t_Body_main" style="margin-left:196px"></main>'
                          '<footer id="t_Footer" style="position:fixed;inset:auto 0 0;height:50px"></footer>')
                self.run_controls(("00017",), harness, f"<style>{theme} {css}</style>" + chrome + query_launcher_markup(),
                                  reduced_motion=reduced)

    def test_query_guide_remembers_only_the_open_steps_on_return(self):
        self.run_controls(("00012",), """
        (async () => {
          try {
            const region = document.querySelector("#inv-query-layout");
            const original = region.cloneNode(true);
            const steps = () => [...document.querySelectorAll("#inv-query-steps details")];
            const open = () => steps().map(s => +s.open).join("");
            const tick = () => new Promise(resolve => setTimeout(resolve, 30));
            InvoiceEditor.queryGuide();
            if(open()!=="00000000") throw Error("initial state");
            steps()[1].querySelector("summary").click();
            steps()[6].querySelector("summary").click();
            await tick();
            region.replaceWith(original.cloneNode(true));
            InvoiceEditor.queryGuide();
            if(open()!=="01000010") throw Error("restore only selected steps");
            const search=document.querySelector("#inv-guide-search");
            const header=search.closest("header");
            header.style.width="350px";
            header.style.fontFamily="system-ui";
            const heading=header.querySelector("h2");
            if(heading.offsetHeight>32 || header.scrollWidth>header.clientWidth || search.offsetWidth<120)
              throw Error("Query header should fit in one row");
            const filter=value=>{ search.value=value; search.dispatchEvent(new Event("input")); };
            filter("user_cloud_ai_profiles");
            if(!steps()[0].open || !steps()[0].querySelector("pre mark") || !steps()[1].hidden)
              throw Error("search in SQL and expand only matches");
            filter("bad"+String.fromCharCode(92)+"[");
            if(!steps().every(s=>s.hidden) || !document.querySelector("#inv-toggle-steps").disabled)
              throw Error("literal no-match state");
            document.querySelector(".inv-query-guide .inv-execution-clear").click();
            await tick();
            if(open()!=="01000010" || steps().some(s=>s.hidden)) throw Error("restore after search");
            document.querySelector("#inv-toggle-steps").click();
            document.querySelector("#inv-toggle-steps").click();
            await tick();
            document.querySelector("#inv-query-layout").replaceWith(original);
            InvoiceEditor.queryGuide();
            if(open()!=="00000000") throw Error("remember collapse all");
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        })();
        """)

    def test_query_settings_save_only_after_confirmation(self):
        source = (APP / "pages/p00012-query-settings.apx").read_text(encoding="utf8")
        script = re.search(r"```javascript\n(.*?)\n\s*```", source, re.S)[1]
        setup = """
        const model="xai.grok-4.7";
        const alternative="xai.grok-4.3", models=[model,alternative];
        let saves=[], prompts=[], successes=0;
        window.apex={server:{process:async (name,args)=>{
          if(name==="READ_QUERY_SETTINGS") return {model,models,enabled:"Y",ready:1,maxQuestionChars:500};
          if(name==="TEST_QUERY_PROMPT") {
            prompts.push(args);
            return {answer:"<b>Raw response</b>"};
          }
          saves.push(args);
          return {saved:true,settings:{model:args.x05,models,enabled:"Y",ready:1,maxQuestionChars:Number(args.x04)}};
        }},message:{showPageSuccess:()=>successes++}};
        """
        checks = """
        setTimeout(async ()=>{
          try {
            const check=(condition,message)=>{if(!condition) throw Error(message);};
            const instructions=document.querySelector("#inv-query-instructions");
            const save=document.querySelector(".inv-query-save");
            const dialog=document.querySelector("dialog[data-review]");
            check(save.disabled && !document.querySelector(".inv-query-settings [type=checkbox]"),"clean settings have no activation switch");
            const modelSelect=document.querySelector(".inv-inset-label > select#inv-query-model");
            const maximum=document.querySelector("#inv-query-maximum");
            check(modelSelect && !modelSelect.disabled && modelSelect.options.length===2 &&
                  modelSelect.value===model && modelSelect.labels[0].querySelector("span").textContent==="Model",
                  "the configured Query Agent model is selected in the shared dropdown");
            check(!document.querySelector(".inv-query-settings #inv-query-profile") && !document.querySelector("#inv-query-status").textContent,
                  "a ready profile does not add a status message to the settings form");
            check(maximum.valueAsNumber===500 &&
                  maximum.labels[0].getBoundingClientRect().left>=modelSelect.labels[0].getBoundingClientRect().right,
                  "the default maximum is shown to the right of the model");
            maximum.value="1001";
            maximum.dispatchEvent(new Event("input",{bubbles:true}));
            check(save.disabled && document.querySelector("#inv-query-status").textContent.includes("1 to 1000"),
                  "an invalid maximum keeps settings from being saved");
            maximum.value="750";
            maximum.dispatchEvent(new Event("input",{bubbles:true}));
            check(!save.disabled,"changing just the maximum enables Save");
            const panel=document.querySelector(".inv-query-settings");
            const guide=document.querySelector(".inv-query-guide");
            const steps=guide.querySelector("#inv-query-steps");
            check(Math.abs(steps.getBoundingClientRect().top - steps.querySelector("details").getBoundingClientRect().top)<1,
                  "no extra space before first step");
            check(!guide.querySelector("details[open]"),"first visit starts collapsed");
            const attrs=guide.querySelector("#inv-prompt-attributes");
            const question=guide.querySelector("#inv-prompt-question");
            const run=guide.querySelector("#inv-prompt-run");
            const answer=guide.querySelector("#inv-prompt-answer");
            check(run.previousElementSibling.textContent==="Copy" && run.parentElement.classList.contains("inv-sql-toolbar") &&
                  run.parentElement.nextElementSibling.textContent.includes("dbms_cloud_ai.generate") &&
                  run.parentElement.nextElementSibling.classList.contains("inv-scroll-frame") &&
                  question.classList.contains("inv-scroll-frame"),"shared scrollbars and prompt action after Copy");
            question.closest("details").open=true;
            const ask=text=>{ question.value=text; question.dispatchEvent(new Event("input",{bubbles:true})); };
            ask("  ");
            check(run.disabled && question.maxLength===500,"require a question and use the saved limit");
            ask("x".repeat(501));
            check(run.disabled,"do not send an oversized prompt");
            ask("x".repeat(498)+"😀");
            check(!run.disabled && guide.querySelector("#inv-prompt-count").textContent==="500 / 500","count UTF-16 characters");
            const counter=guide.querySelector("#inv-prompt-count");
            const frame=question.parentElement.getBoundingClientRect();
            const countBox=counter.getBoundingClientRect();
            check(counter.parentElement===question.parentElement && countBox.width>0 &&
                  Math.abs(countBox.right-frame.right)<=2 && Math.abs(countBox.bottom-frame.bottom)<=2 &&
                  countBox.top>=question.getBoundingClientRect().bottom,
                  "counter stays inside the bottom right corner without covering the question");
            run.click(); run.click();
            check(run.disabled && question.disabled,"prevent duplicate requests");
            await new Promise(resolve=>setTimeout(resolve,0));
            check(!run.disabled && answer.textContent==="<b>Raw response</b>" && !answer.querySelector("b") &&
                  JSON.stringify(prompts)===JSON.stringify([{x01:question.value}]),"send only the question and show plain text");
            const title=panel.querySelector(".inv-settings-heading h2");
            const left=panel.getBoundingClientRect(), right=guide.getBoundingClientRect();
            check(title.textContent==="Chat controls" && guide.querySelector(".inv-settings-heading h2").textContent==="Query" &&
                  title.parentElement.contains(save) && save.getBoundingClientRect().left>title.getBoundingClientRect().right &&
                  Math.abs(left.width/(left.width+right.width)-.60)<.005 && Math.abs(left.top-right.top)<1,
                  "separate 60/40 settings and guide blocks keep Save at the right end of the settings header");
            check(guide.getBoundingClientRect().left>panel.getBoundingClientRect().right &&
                  !guide.querySelector("#inv-query-profile") && JSON.parse(attrs.textContent).model===model &&
                  guide.textContent.includes("dbms_cloud_ai.create_profile") && !guide.textContent.includes("dbms_cloud_ai.set_attributes") &&
                  guide.textContent.includes("INV_QUERY_AGENT"),"Show profile creation and saved model attributes");
            check([...guide.querySelectorAll("p code")].some(tag=>tag.textContent==="INV_NATIVE_AGENT"),
                  "the agent name is a separate inline tag");
            const accessStep=guide.querySelectorAll("details")[2];
            accessStep.querySelector("summary").click();
            check(accessStep.open && accessStep.textContent.includes("inv_access_files"),"Inspect document permissions");
            for(const name of ["INV_NATIVE_SQL","INV_NATIVE_RAG","INV_NATIVE_EMBED","inv_query_turn","inv_evidence_graph"]){
              const sample=[...guide.querySelectorAll("code")].find(code=>code.textContent.includes(name));
              check(sample && !sample.textContent.includes("user_prompt"),"Inspect activity without private prompts");
              sample.closest("details").open=true;
            }
            const guideBody=guide.querySelector(".inv-settings-body");
            const accordion=accessStep.querySelector(".t-acc-panel");
            const toggle=guide.querySelector(".inv-settings-heading #inv-toggle-steps");
            check(toggle.title==="Expand all steps" && toggle.getAttribute("aria-controls")===guideBody.id &&
                  guideBody.classList.contains("inv-scroll-frame") && toggle.offsetHeight===toggle.offsetWidth,
                  "Query uses the square template toggle and scroll frame");
            toggle.click();
            check(guide.querySelectorAll("details[open]").length===8 && toggle.title==="Collapse all steps" &&
                  toggle.getAttribute("aria-expanded")==="true","expand all from a mixed state");
            for(const animation of guide.getAnimations({subtree:true})) animation.finish();
            check([panel, guide].every(p=>getComputedStyle(p).borderRadius==="12px"),"match the Monitoring corners");
            check(guideBody.scrollHeight>guideBody.clientHeight && getComputedStyle(guideBody).overflowY==="auto" &&
                  guide.getBoundingClientRect().bottom===panel.getBoundingClientRect().bottom &&
                  Math.abs(right.height-guide.getBoundingClientRect().height)<1,
                  "expanded steps scroll within Query and do not push down the page");
            check(getComputedStyle(guideBody).scrollBehavior===(matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth"),
                  "guide motion follows system preferences");
            guideBody.scrollTo({top:guideBody.scrollHeight,behavior:"instant"});
            check(guideBody.scrollTop>0 && accordion.offsetHeight>0,"expanded guidance is reachable");
            accessStep.open=false;
            await new Promise(resolve=>setTimeout(resolve,0));
            check(toggle.getAttribute("aria-expanded")==="false" && toggle.title==="Expand all steps",
                  "closing one step updates the master control");
            toggle.click();
            toggle.click();
            check(!guide.querySelector("details[open]") && toggle.getAttribute("aria-label")==="Expand all steps",
                  "collapse all steps without saving settings");
            for(const animation of guide.getAnimations({subtree:true})) animation.finish();
            const last=guide.querySelector("details:last-of-type");
            guideBody.style.height="170px";
            guideBody.style.flex="none";
            guideBody.style.scrollBehavior="auto";
            guideBody.scrollTop=0;
            const pageTop=window.scrollY;
            last.querySelector("summary").click();
            for(const animation of guide.getAnimations({subtree:true})) animation.finish();
            await new Promise(resolve=>setTimeout(resolve,20));
            check(guideBody.scrollTop>0 && window.scrollY===pageTop &&
                  Math.abs(last.getBoundingClientRect().top-guideBody.getBoundingClientRect().top)<2,
                  "opening the last oversized step reveals its start inside Query");
            guideBody.removeAttribute("style");
            panel.parentElement.style.inlineSize="320px";
            check(guide.getBoundingClientRect().top>=panel.getBoundingClientRect().bottom &&
                  guide.scrollWidth<=guide.clientWidth && panel.scrollWidth<=panel.clientWidth &&
                  maximum.labels[0].getBoundingClientRect().top>=modelSelect.labels[0].getBoundingClientRect().bottom,
                  "Stack the query reference and controls on narrow screens");
            panel.parentElement.style.inlineSize="";
            check(!instructions && !document.querySelector(".inv-framework-nav"),"instructions live in the flow only");
            modelSelect.value=alternative;
            modelSelect.dispatchEvent(new Event("change",{bubbles:true}));
            save.click();
            check(dialog.open && dialog.textContent.includes("xAI") && !saves.length,"save discloses destination and waits for consent");
            dialog.querySelector("[data-cancel]").click();
            save.click();
            dialog.querySelector("[data-confirm]").click();
            await new Promise(resolve=>setTimeout(resolve,0));
            check(saves.length===1 && !("x01" in saves[0]) && !("x02" in saves[0]) && saves[0].x03==="Y" &&
                  saves[0].x04==="750" && saves[0].x05===alternative && modelSelect.value===alternative,
                  "only chat controls submitted with explicit consent");
            check(JSON.parse(attrs.textContent).model===alternative && question.maxLength===750 && !answer.textContent,
                  "update attributes and prompt limit after save");
            check(save.disabled && maximum.valueAsNumber===750 && successes===1,"chat controls saved");
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        }, 40);
        """
        css = re.search(r"```css\n(.*?)\n\s*```", source, re.S)[1]
        self.run_controls(("00012",), setup + script + checks, f'<style>{css}</style>')

    def test_application_users_use_temporary_password_and_require_state_confirmation(self):
        source = (APP / "pages/p00013-users.apx").read_text(encoding="utf8")
        script = re.search(r"```javascript\n(.*?)\n\s*```", source, re.S)[1]
        setup = """
        let users=[{username:"REVIEWER",permission:"REVIEW",active:"Y",groupIds:[]}], creates=0, changes=0;
        let groups=[];
        const capabilities={canCreate:true,canLink:false};
        const assignments=[];
        const searches=[];
        const password=document.querySelector("#P13_TEMP_PASSWORD");
        window.apex={server:{process:async (name,args)=>{
          if(name==="ASSIGN_BATCH_OWNER") {
            if(args.x01==="list") return [17,21].map(batchId=>({batchId, versionId:4,receivedAt:"01-12-2026 14:20:12"}));
            assignments.push(args);
            return {saved:true};
          }
          if(name==="MANAGE_USER_GROUPS") {
            const user=users.find(u=>u.username===args.x02);
            if(args.x02 && !user) throw Error("Unexpected target user");
            if(args.x01==="create") groups.push({id:5,name:args.x03});
            if(args.x01==="delete") {
              if(users.some(u=>u.groupIds.includes(Number(args.x03)))) throw Error("Group still in use");
              groups=groups.filter(g=>g.id!==Number(args.x03));
            }
            const shared=user?.groupIds.includes(5);
            return {groups:[{id:0,name:"Administrators",system:"Y",memberCount:1},...groups.map(g=>({...g,member:user?.groupIds.includes(g.id)?"Y":"N",
              memberCount:users.filter(u=>u.groupIds.includes(g.id)).length}))],
              access:user && {active:user.active,documents:shared?2:0,archives:0,
                paths:shared?[{group:groups[0].name,scope:"PDF",count:2}]:[]}};
          }
          if(name==="LIST_APPLICATION_USERS") {
            searches.push(args.x01);
            return {...capabilities,listing:{users:users.filter(user=>(!args.x02 || user.active===args.x02) &&
              user.username.toLowerCase().includes(args.x01.toLowerCase()))}};
          }
          if(name==="LINK_APPLICATION_USER") {
            if(!capabilities.canLink || args.x01!=="OPERATIONS" || args.x02!=="REVIEW" || args.pageItems)
              throw Error("invalid link request");
            creates++;
          } else if(name==="CREATE_APPLICATION_USER") {
            if(args.x01!=="OPERATIONS" || args.x02!=="ADMIN" || args.pageItems!=="#P13_TEMP_PASSWORD" ||
               !password.value || Object.values(args).includes(password.value)) throw Error("missing protected item");
            creates++;
            users.push({username:args.x01,permission:args.x02,active:args.x03,displayName:args.x04,
              email:args.x05,groupIds:JSON.parse(args.x06)});
          } else if(name==="CHANGE_APPLICATION_USER_STATE") {
            changes++;
            if(args.x07==="delete") users=users.filter(u=>u.username!==args.x01);
            else if(args.x07==="edit" && !args.pageItems) {
              Object.assign(users.find(u=>u.username===args.x01),{permission:args.x02,active:args.x03,
                displayName:args.x04,email:args.x05,groupIds:JSON.parse(args.x06)});
            } else throw Error("Unexpected update");
          } else throw Error("Unexpected user action");
          return {saved:true};
        }},message:{showPageSuccess(){}}};
        """
        checks = """
        setTimeout(async()=>{
          try {
            const check=(condition,message)=>{if(!condition) throw Error(message);};
            const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
            const create=document.querySelector("#inv-create-user");
            const state=document.querySelector("#inv-user-state");
            const userRows=document.querySelector('[aria-label="Edit REVIEWER"]').closest("tbody");
            const groupRows=document.querySelector("#group-rows");
            const edit=async()=>{
              userRows.querySelector('[aria-label="Edit REVIEWER"]').click();
              await tick();
              check(create.open && create.querySelector("input[type=text]").readOnly &&
                    !password.required && password.closest(".inv-user-password").hidden,"edit the same sign-in without a password");
            };
            const save=async()=>{
              create.querySelector("[data-confirm]").click();
              await tick();
              check(!create.open,"save user and close the editor");
            };
            const pause=()=>new Promise(resolve=>setTimeout(resolve,240));
            check(userRows.querySelectorAll("td button").length===2 &&
                  userRows.querySelectorAll("td button[title][aria-label] svg").length===2 &&
                  userRows.querySelector('[aria-label="Delete REVIEWER"]'),"only accessible edit and delete icons in the row");
            const sections=document.querySelectorAll(".inv-users-panel > section.inv-settings-block");
            check(sections.length===2 && sections[0].contains(userRows) && sections[1].contains(groupRows) &&
                  sections[0].getBoundingClientRect().bottom < sections[1].getBoundingClientRect().top,
                  "separate users and groups panels");
            for (const section of sections) {
              const plus=section.querySelector(".inv-add-control"), query=section.querySelector("input[type=search]");
              check(plus.querySelector("svg") && plus.getAttribute("aria-label") && plus.offsetWidth===plus.offsetHeight &&
                plus.getBoundingClientRect().right<=query.getBoundingClientRect().left &&
                getComputedStyle(query).fontWeight==="400","square plus before regular weight search");
            }
            check(groupRows.textContent.includes("Administrators") && !groupRows.querySelector("button"),
                  "no delete action on the system group");
            check(password.closest("dialog")===create,"the native password item appears in the create dialog");
            document.querySelector("#group-add").click();
            const groupDialog=document.querySelector("#inv-user-groups");
            groupDialog.getAnimations({subtree:true}).forEach(a=>a.finish());
            const footer=groupDialog.querySelector(".inv-review-actions");
            check(groupDialog.open && groupDialog.querySelector("h2").textContent==="Add Group" &&
              footer.getBoundingClientRect().top-groupDialog.querySelector("label").getBoundingClientRect().bottom>=16 &&
              footer.firstElementChild.offsetHeight===footer.lastElementChild.offsetHeight &&
              footer.firstElementChild.offsetHeight>=36,"Add Group spacing and button size");
            groupDialog.querySelector("input").value="Audit & review";
            groupDialog.querySelector("[data-create-group]").click();
            await tick();
            check(!groupDialog.open && groupRows.textContent.includes("Audit & review"),"new group in separate list");
            const groupSearch=document.querySelector('input[aria-label="Search groups"]');
            groupSearch.value="Missing";
            groupSearch.dispatchEvent(new Event("input"));
            await pause();
            check(!groupRows.textContent.includes("Audit & review") && userRows.textContent.includes("REVIEWER"),
                  "searching groups leaves users visible");
            groupSearch.closest("[role=search]").querySelector(".inv-execution-clear").click();
            await tick();
            check(groupRows.textContent.includes("Audit & review"),"clear the group search");
            await edit();
            const controls=[...create.querySelectorAll("label.inv-inset-label")];
            const picker=create.querySelector(".inv-group-picker");
            check(controls.length===4 && controls.every(l=>l.firstElementChild.tagName==="SPAN" &&
              getComputedStyle(l.control).borderTopWidth==="0px") &&
              !create.querySelector('#user-memberships input[value="0"]'),"inset user fields and role-managed group");
            check(!create.querySelector("fieldset,[data-existing-help]") && !create.textContent.includes("Application role") &&
              picker.querySelector("summary").textContent.includes("Group") && !picker.open, "compact group selector");
            const membership=()=>create.querySelector('#user-memberships input[value="5"]');
            picker.querySelector("summary").click();
            const groupDelete=()=>groupRows.querySelector('[aria-label="Delete Audit & review"]');
            membership().click();
            create.querySelector("#user-display").value="Audit Reviewer";
            const testEmail = user => [user, "example.org"].join("@");
            const auditEmail = testEmail("audit");
            create.querySelector("#user-email").value=auditEmail;
            await save();
            check(users[0].groupIds.length===1 && users[0].groupIds[0]===5 && groupDelete().disabled &&
                  userRows.textContent.includes("Audit Reviewer") && userRows.textContent.includes(auditEmail) &&
                  userRows.textContent.includes("Audit & review"),"updated profile and membership protect occupied group");
            await edit();
            check(!picker.open && picker.querySelector("[data-selection]").textContent==="Audit & review","summary on reopen");
            picker.querySelector("summary").click();
            check(membership().checked && create.querySelector("#user-email").value===auditEmail,
                  "edit loads saved settings");
            const effective=create.querySelector("[data-effective]");
            check(!effective.hidden && effective.textContent.includes("2 PDF") &&
                  effective.textContent.includes("Group Audit & review"),"Effective access after membership");
            membership().click();
            await save();
            check(!users[0].groupIds.length && !groupDelete().disabled,"Remove group membership");
            await edit();
            check(effective.textContent.includes("0 PDF") && !effective.querySelector("li"),"Recalculate access on removal");
            create.querySelector("#user-assign").click();
            await tick();
            const assignment=document.querySelector("#inv-assign-batch");
            const assign=assignment.querySelector("[data-confirm]");
            const batches=assignment.querySelector("select");
            check(assignment.open && assign.disabled && batches.options.length===3,"Explicit selection required");
            batches.value="17";
            batches.dispatchEvent(new Event("change"));
            assignment.querySelector("input").click();
            check(!assign.disabled,"Owner verified");
            batches.value="21";
            batches.dispatchEvent(new Event("change"));
            check(assign.disabled,"Changing batch clears confirmation");
            assignment.querySelector("input").click();
            assign.click();
            await tick();
            check(!assignment.open && assignments.length===1 && assignments[0].x02==="REVIEWER" &&
                  assignments[0].x03==="21" && assignments[0].x01==="assign","Assign only the chosen batch");
            if(create.open) create.querySelector("[data-cancel]").click();
            groupDelete().click();
            check(state.open,"request confirmation before deleting a group");
            state.querySelector("[data-cancel]").click();
            check(groups.length===1,"cancel keeps the group");
            groupDelete().click();
            state.querySelector("[data-confirm]").click();
            await tick();
            check(!groups.length && !groupDelete(),"delete the empty group");
            document.querySelector(".inv-users-add").click();
            const login=create.querySelector("#user-name"), display=create.querySelector("#user-display"), email=create.querySelector("#user-email");
            login.value="as"; display.value="123"; email.value="as@local";
            create.querySelector("[data-confirm]").click();
            check(creates===0 && create.open && [login, display, email].every(el=>el.getAttribute("aria-invalid")==="true" &&
              create.querySelector("#"+el.id+"-error").textContent) && login.closest("label").textContent.includes("2 / 64") &&
              display.closest("label").textContent.includes("3 / 120"), "validate all fields and show counts");
            login.value="operations"; display.value="José O'Neil"; email.value=testEmail("audit+name");
            for(const el of [login,display,email]) el.dispatchEvent(new Event("input"));
            check([login,display,email].every(el=>el.validity.valid && el.getAttribute("aria-invalid")==="false"),"clear valid input errors");
            display.value=email.value="";
            picker.querySelector("summary").click();
            const admin=picker.querySelector('input[value="ADMIN"]');
            check(!admin.checked && picker.querySelector("[data-selection]").textContent==="No group","safe reviewer default");
            admin.click();
            check(!create.querySelector("#user-admin-impact").hidden,"explicit admin access");
            password.value="Synthetic-Password-1";
            create.querySelector("[data-confirm]").click();
            check(!password.value,"the temporary password is cleared after submitting");
            await tick();
            check(creates===1 && !create.open && userRows.textContent.includes("OPERATIONS") &&
                  users[1].active==="Y" && !users[1].displayName && !users[1].email && !users[1].groupIds.length,
                  "refresh the users list after successful account creation");
            const search=document.querySelector('input[aria-label="Search users"]');
            const type=value=>{search.value=value;search.dispatchEvent(new Event("input"));};
            const prior=searches.length;
            type("op");
            await pause();
            check(searches.length===prior, "two characters do not request users");
            type("ope");
            await pause();
            check(searches.at(-1)==="ope" && userRows.querySelector("mark")?.textContent==="OPE" &&
                  userRows.rows.length===1, "typing filters and highlights the username");
            search.closest("[role=search]").querySelector(".inv-execution-clear").click();
            await tick();
            check(userRows.rows.length===2 && !userRows.querySelector("mark"),"clearing restores the users list");
            await edit();
            create.querySelector("#user-active").value="N";
            create.querySelector("[data-cancel]").click();
            check(changes===2 && users[0].active==="Y","cancel leaves application access intact");
            await edit();
            create.querySelector("#user-active").value="N";
            await save();
            check(changes===3 && users[0].active==="N" && userRows.textContent.includes("Inactive"),
                  "confirmed change reflects the updated state");
            check(!document.querySelector("#user-filter") && userRows.rows.length===2 &&
                  userRows.textContent.includes("REVIEWER"),"inactive users stay visible without a filter");
            userRows.querySelector('[aria-label="Delete REVIEWER"]').click();
            check(state.open,"confirm removal of application access");
            state.querySelector("[data-cancel]").click();
            check(changes===3 && users.length===2,"cancel keeps the user");
            userRows.querySelector('[aria-label="Delete REVIEWER"]').click();
            state.querySelector("[data-confirm]").click();
            await tick();
            check(users.length===1 && users[0].username==="OPERATIONS" && !userRows.textContent.includes("REVIEWER"),
                  "confirmed deletion removes only the selected user");
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        }, 40);
        """
        css = re.search(r"```css\n(.*?)\n\s*```", source, re.S)[1]
        frame = f"""
        <style>{css}</style>
        <div class="t-Region">
          <div id="P13_TEMP_PASSWORD_CONTAINER"><input id="P13_TEMP_PASSWORD" type="password"></div>
        """
        self.run_controls(("00013",), setup + script + checks, frame)
        missing_item = """
        setTimeout(async()=>{
          try {
            const manage = document.querySelector('button[aria-label="Edit REVIEWER"]');
            if (!manage || !document.querySelector(".inv-users-add").disabled) throw Error("missing item blocked list or enabled creation");
            manage.click();
            await new Promise(resolve => setTimeout(resolve, 0));
            if (!document.querySelector("#inv-create-user").open ||
                !document.querySelector("[data-effective]").textContent.includes("0 PDF")) throw Error("group access unavailable");
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        }, 40);
        """
        self.run_controls(("00013",), setup + script + missing_item, frame.split('<div id="P13_TEMP_PASSWORD_CONTAINER"')[0])
        existing_account = setup + "\ncapabilities.canCreate=false; capabilities.canLink=true;\n"
        self.run_controls(("00013",), existing_account + script + """
          setTimeout(async()=>{
            document.querySelector(".inv-users-add").click();
            const dialog=document.querySelector("#inv-create-user");
            dialog.querySelector("input[type=text]").value="operations";
            dialog.querySelector("[data-confirm]").click();
            await new Promise(resolve=>setTimeout(resolve,0));
            document.body.dataset.outcome = creates===1 && !dialog.open ? "pass" : "link existing account";
          },40);
        """, frame.split('<div id="P13_TEMP_PASSWORD_CONTAINER"')[0])


    def test_query_agent_renders_literal_results_and_manages_conversations(self):
        setup = """
        const literal="<img src=x>";
        const sql="select bucket from inv_ai_monitoring where source = :source /* <img src=x> */";
        const rankSql="select * from inv_ai_amounts where currency_code = :currency /* <img src=x> */";
        const exact="12345678901234567890.123456";
        let asked, createdName, createdTeam, deletes=0, summaries=0;
        const threads={first:[{
            question:"Prior question",
            result:{status:"sources",metric:"sql",sql,presentation:"pie",title:"Ejecuciones de documentos por estado",
                    rows:[{ESTADO:"Completado",CANTIDAD:8},{ESTADO:"Error",CANTIDAD:2}]}
          }]};
        window.apex={server:{process:async (name,args)=>{
          if(name==="MANAGE_INV_CONVERSATIONS" && args.x01==="create") {
            createdName=args.x02;
            createdTeam=args.x03;
            threads.second=[];
            return {conversationId:"second"};
          }
          if(name==="MANAGE_INV_CONVERSATIONS" && args.x02==="second") {
            if(++deletes===1) return {deleted:false};
            delete threads.second;
            return {deleted:true};
          }
          if(name==="RESTORE_QUERY_CONVERSATION") {
            const id=args.x01 || "first";
            return {conversationId:id,teamId:id==="second"?"22":"11",
              teams:[{id:"11",name:"DEFAULT_TEAM",isDefault:"Y"},{id:"22",name:"PRIVATE_TEAM",isDefault:"N"}],documents:[
              {id:"D1",name:"fixture.pdf",version:1,template:"Billing",pages:[{page:3,method:"ocr",fragments:[]}]},
              {id:"D2",name:"original.pdf",version:1,template:"Billing"},
              {id:"D3",name:"guide.pdf",version:5,template:"Guide",pages:[{page:2,method:"ocr",fragments:[5,7]}]},
              {id:"D4",name:"fixture.pdf",version:1,template:"Billing"}
            ],conversations:Object.keys(threads).map(id=>({id,title:id==="second"?createdName:id})),turns:threads[id]};
          }
          asked=args;
          if (args.x01==="Native SQL") return {status:"sources",metric:"sql",turnId:"native-1",sql:"select filename from inv_ai_documents",
            rows:Array.from({length:5},(_,i)=>({FILENAME:"File <img>"+i, ORIGIN:"Direct"}))};
          if (args.x01==="Summarize") {
            summaries++;
            return {status:"sources",metric:"evidence",
            claims:[{source:1,text:"Summary <i>\\nSecond line"}],
            rows:[{document:"D3",filename:"guide.pdf",page:2,fragment:7,version:5,template:"Guide"},
                  {document:"D1",filename:"fixture.pdf",page:3,version:1,template:"Billing"}]};
          }
          if (args.x01==="List files") return {status:"sources",metric:"sql",rows:
            Array.from({length:5},(_,i)=>({FILENAME:"Contract <img> "+i+".pdf"}))};
          if (args.x01==="Find similar invoice details") return {status:"sources",metric:"sql", rows:[
            {INVOICE_ID:"INV-209",PROCESSED_AT:"2026-01-02T03:04:05+00:00",FILENAME:"fixture.pdf",
             TEMPLATE:"Billing",FIELD:"Reference",ORIGINAL_TEXT:literal,MATCH_TYPE:"Literal"},
            {INVOICE_ID:null,PROCESSED_AT:null,FILENAME:"original.pdf",TEMPLATE:"Billing",FIELD:"Services",
             ORIGINAL_TEXT:"Physiotherapy and rehabilitation. ".repeat(10),MATCH_TYPE:"Relacionada"}
          ]};
          if (args.x01==="Compara el JSON con el OCR") return {status:"sources",metric:"sql", rows:[
            {AMOUNT:"200",COMPARISON:"Valor diferente",JSON_PATH:"$.amount",JSON_VALUE:"<b>201</b>",PAGE:3,SOURCE:"OCR"}
          ]};
          if (args.x01==="What is the total for INV-209?") return {status:"sources",metric:"sql", rows:[
            {INVOICE_ID:"INV-209",PROCESSED_AT:"2026-01-02T03:04:05+00:00",FILENAME:"fixture.pdf",
             TEMPLATE:"Billing",FIELD:"Invoice total",ORIGINAL_TEXT:"USD 200"}
          ]};
          if (args.x01==="Start invoice lookup") {
            const result={status:"sources",metric:"sql",conversationId:"invoice",sql:rankSql,
              title:"Facturas con el mayor total",rows:[{INVOICE_ID:"INV-209",TOTAL:"USD 200",CURRENCY:"USD"}]};
            threads.invoice=[{question:args.x01,result}];
            return result;
          }
          if (args.x01==="And what services does it have?") {
            const result={status:"sources",metric:"sql",conversationId:"invoice",rows:[
              {INVOICE_ID:"INV-209",SERVICES:"Physical therapy"}
            ]};
            threads.invoice.push({question:args.x01,result});
            return result;
          }
          if (["¿Qué?","¡Hola!","Hola, ¿cuántos?"].includes(args.x01)) {
            const result={status:"unclear",reason:"intent",conversationId:args.x02};
            threads[args.x02].push({question:args.x01,result});
            return result;
          }
          const result={status:"sources",metric:"sql",conversationId:args.x02,
                  rows:Array.from({length:51},()=>({CURRENCY:literal,AMOUNT:exact}))};
          threads[args.x02].push({question:args.x01,result});
          return result;
        }}};
        """
        checks = """
        setTimeout(async()=>{
          try {
            const check=(condition,message)=>{if(!condition) throw Error(message);};
            const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
            const dialog=document.querySelector("#inv-query-dialog");
            document.querySelector(".inv-query-launcher").click();
            await tick();
            const question=dialog.querySelector("textarea");
            const history=dialog.querySelector(".inv-query-history");
            const status=dialog.querySelector(".inv-query-composer [role=status]");
            const counts=dialog.querySelector("[data-graph-nodes]");
            const links=dialog.querySelector("[data-graph-links]");
            check(counts?.textContent==="0/10" && links.textContent==="0/8",
                  "opening chat includes all visible PDFs and fragments before a question");
            const view=history.querySelector(".inv-query-view");
            const chart=history.querySelector(".inv-query-chart");
            check(!asked && history.querySelector(".inv-query-question").textContent==="Prior question" &&
                  view.value==="pie" && chart.querySelector(".inv-query-pie") &&
                  Number.parseFloat(getComputedStyle(view).borderRadius)>0,
                  "opening a different page restores the session conversation and its requested pie chart");
            const pie=chart.querySelector(".inv-query-pie");
            const colors=[...pie.querySelectorAll("path")].map(sector=>getComputedStyle(sector).fill);
            const keys=[...chart.querySelectorAll(".inv-query-key")].map(key=>getComputedStyle(key).backgroundColor);
            check(pie.getBoundingClientRect().width>=160 && new Set(colors).size===2 && colors.every((color,i)=>color===keys[i]),
                  "the larger pie uses distinct colors that match its legend");
            const heading=history.querySelector(".inv-query-result-heading");
            const chartAnswer=heading.closest(".inv-query-answer");
            const replyBackground=getComputedStyle(chartAnswer).backgroundColor;
            check(replyBackground!=="rgba(0, 0, 0, 0)",
                  "chart replies keep their chat bubble");
            const sqlButton=heading.querySelector("button");
            check(heading.querySelectorAll("button").length===1 && sqlButton.textContent==="SQL" &&
                  sqlButton.previousElementSibling===view && view.getBoundingClientRect().right<sqlButton.getBoundingClientRect().left &&
                  heading.getBoundingClientRect().top<chart.getBoundingClientRect().top,
                  "unsaved replies without a turn ID cannot be pinned");
            heading.style.inlineSize="14rem";
            const description=heading.querySelector("p");
            const descriptionBounds=description.getBoundingClientRect();
            const actionsBounds=sqlButton.parentElement.getBoundingClientRect();
            check(description.scrollWidth>description.clientWidth && getComputedStyle(description).textOverflow==="ellipsis" &&
                  description.title===description.textContent && descriptionBounds.right<actionsBounds.left &&
                  Math.abs(descriptionBounds.top+descriptionBounds.height/2-actionsBounds.top-actionsBounds.height/2)<1,
                  "a compact answer truncates its title and keeps the controls on the same line");
            heading.style.inlineSize="";
            const output=chart.parentElement;
            const reduced=matchMedia("(prefers-reduced-motion: reduce)").matches;
            view.focus();
            view.value="bar";
            view.dispatchEvent(new Event("change"));
            const bars=[...chart.querySelectorAll(".inv-query-bar span")];
            check(bars.length===2 && chart.textContent.includes("Completado") && bars[1].style.inlineSize==="25%" &&
                  bars[0].getBoundingClientRect().height>=10 &&
                  bars.every((bar,i)=>getComputedStyle(bar).backgroundColor===colors[i]),
                  "the same counts use thicker proportional bars with matching category colors");
            const [resize]=output.getAnimations();
            check(reduced ? !resize : resize?.effect.getTiming().duration===300 &&
                  resize.effect.getKeyframes()[0].height!==resize.effect.getKeyframes()[1].height,
                  "changing the result animates its height unless motion is reduced");
            view.value="table";
            view.dispatchEvent(new Event("change"));
            check(chart.hidden && !history.querySelector(".inv-query-results").hidden && document.activeElement===view &&
                  (reduced ? !output.getAnimations().length : resize.playState==="idle" && output.getAnimations().length===1),
                  "a rapid switch replaces the animation, keeps focus and shows the table");
            check(getComputedStyle(chartAnswer).backgroundColor===replyBackground,
                  "switching to a grouped table keeps the chat bubble background");
            output.getAnimations().forEach(animation=>animation.finish());
            const groupTable=output.querySelector(".inv-query-results");
            const groupCells=[...groupTable.querySelectorAll("th,td")];
            check(groupCells.every(cell=>getComputedStyle(cell).whiteSpace==="nowrap") &&
                  groupCells.filter(cell=>cell.tagName==="TD").every(cell=>getComputedStyle(cell).backgroundColor==="rgb(255, 255, 255)") &&
                  Math.abs(chartAnswer.offsetWidth-history.clientWidth)<=1 &&
                  groupTable.offsetWidth<chartAnswer.offsetWidth,
                  "the grouped answer uses the chat width and insets its white, single-line table");
            sqlButton.click();
            const sqlDialog=document.querySelector("#inv-query-sql-dialog");
            check(sqlDialog.open && sqlDialog.querySelector("code").textContent===sql && !sqlDialog.querySelector("img") &&
                  !sqlDialog.querySelector("table") && !sqlDialog.querySelector("[data-aux-close]").textContent.trim(),
                  "the SQL-only dialog shows literal SQL and an icon close control");
            sqlDialog.querySelector("[data-aux-close]").click();
            sqlDialog.getAnimations().forEach(animation=>animation.finish());
            await tick();
            question.value="  "+literal+"  ";
            question.dispatchEvent(new Event("input"));
            document.querySelector("[data-query-send]").click();
            await tick();
            const latest=history.lastElementChild;
            check(asked.x01===literal && asked.x02==="first" && latest.querySelector(".inv-query-question").textContent===literal &&
                  latest.querySelector("td").textContent===literal && !latest.querySelector("img"),
                  "user text and results stay literal");
            check(latest.querySelectorAll("tbody tr").length===50 && latest.textContent.includes(exact) &&
                  !latest.querySelector(".inv-query-chart"),
                  "limit the currency groups and preserve exact decimal amounts in the table");
            check(counts.textContent==="0/10" && links.textContent==="0/8" &&
                  !dialog.querySelector(".inv-graph-node-label").textContent && !dialog.querySelector(".inv-query-view-graph"),
                  "structured totals do not highlight documents or add a graph button");
            const tableAnswer=latest.querySelector(".inv-query-answer");
            check(getComputedStyle(tableAnswer).backgroundColor==="rgba(0, 0, 0, 0)",
                  "direct table replies have no chat bubble");
            question.value="Find similar invoice details";
            question.dispatchEvent(new Event("input"));
            document.querySelector("[data-query-send]").click();
            await tick();
            const matches=history.lastElementChild;
            const evidenceRows=[...matches.querySelectorAll("tbody tr")];
            const graph=dialog.querySelector(".inv-chat-graph .inv-relation-tree");
            check(!graph.children.length, "SQL rows do not create evidence links");
            const graphPanel=dialog.querySelector(".inv-chat-graph");
            const canvas=graphPanel.querySelector("canvas");
            const tool=key=>graphPanel.querySelector('[data-graph-action="'+key+'"]');
            const toggle=dialog.querySelector("[data-query-graph]");
            check(graphPanel.hidden && toggle.title==="Show graph" && toggle.nextElementSibling.hasAttribute("data-query-expand"),
                  "data answers leave the graph closed by default");
            toggle.click();
            check(!graphPanel.hidden && toggle.getAttribute("aria-expanded")==="true" &&
                  counts.textContent==="0/10" && links.textContent==="0/8",
                  "manual graph shows the authorized catalog without SQL highlights");
            tool("zoom-in").click();
            check(graphPanel.querySelector("[data-graph-zoom]").textContent==="125%", "left viewer zoom");
            tool("fit").click();
            check(!tool("expand") && !graphPanel.querySelector("h3") && getComputedStyle(graphPanel).padding==="0px",
                  "the graph fills the left panel without its own heading or expand action");
            const wheel=new WheelEvent("wheel",{deltaY:-100,cancelable:true});
            canvas.dispatchEvent(wheel);
            check(wheel.defaultPrevented && parseInt(graphPanel.querySelector("[data-graph-zoom]").textContent)>100,
                  "wheel zooms the embedded canvas");
            tool("fit").click();
            check(evidenceRows.length===2 && evidenceRows[0].cells[0].textContent==="INV-209" &&
                  evidenceRows[0].cells[5].textContent===literal && evidenceRows[1].cells[2].textContent==="original.pdf" &&
                  evidenceRows[1].cells[6].textContent==="Relacionada" &&
                  !matches.querySelector("img, [aria-label='Agregar visualización']"),
                  "native table values remain literal and do not expose a dashboard action");
            const evidenceFrame=matches.querySelector(".inv-query-results");
            check(evidenceFrame.querySelectorAll("th")[1].textContent==="PROCESSED AT" &&
                  evidenceRows[0].cells[1].textContent==="2026-01-02T03:04:05+00:00" &&
                  evidenceRows[1].cells[1].textContent==="—",
                  "SQL uses the projected names and preserves timestamps and nulls");
            const frameStyle=getComputedStyle(evidenceFrame);
            const composerStyle=getComputedStyle(dialog.querySelector(".inv-query-composer-field"));
            const headerDivider=getComputedStyle(evidenceFrame.querySelector("th"));
            const cellDivider=getComputedStyle(evidenceRows[0].cells[0]);
            const lastCell=getComputedStyle(evidenceRows[0].cells[6]);
            check(frameStyle.border==="1px solid "+composerStyle.borderTopColor &&
                  frameStyle.borderRadius===composerStyle.borderRadius &&
                  getComputedStyle(evidenceFrame.parentElement).backgroundColor===getComputedStyle(tableAnswer).backgroundColor &&
                  [headerDivider,cellDivider].every(style=>style.borderInlineEndWidth==="1px") &&
                  lastCell.borderInlineEndWidth==="0px",
                  "the table matches the composer outline and keeps its column dividers over the shared reply background");
            check([...evidenceFrame.querySelectorAll("th,td")].every(cell=>getComputedStyle(cell).whiteSpace==="nowrap"),
                  "SQL headings and values stay on a single line");
            check(getComputedStyle(evidenceRows[0].cells[0]).backgroundColor==="rgb(255, 255, 255)",
                  "invoice result cells use a white background");
            check(evidenceFrame.scrollWidth>evidenceFrame.clientWidth && getComputedStyle(evidenceFrame).overflowX==="auto",
                  "long original text overflows within the table's scrollbar");
            evidenceFrame.scrollLeft=evidenceFrame.scrollWidth;
            check(evidenceFrame.scrollLeft>0 && history.scrollWidth===history.clientWidth,
                  "horizontal scrolling reveals the rightmost columns without moving the chat");
            const wheelOnEvidence=(deltaY, options={})=>evidenceRows[0].cells[0].dispatchEvent(
              new WheelEvent("wheel",{deltaY,bubbles:true,cancelable:true,...options}));
            check(wheelOnEvidence(80),"wheel scroll can continue vertically at the right edge");
            evidenceFrame.scrollLeft=0;
            check(wheelOnEvidence(-80),"wheel scroll can continue vertically at the left edge");
            check(!wheelOnEvidence(80) && evidenceFrame.scrollLeft===80,
                  "wheel down on a result cell scrolls the table right");
            check(!wheelOnEvidence(-80) && evidenceFrame.scrollLeft===0,
                  "wheel up on a result cell scrolls the table left");
            check(wheelOnEvidence(80,{deltaX:80}) && wheelOnEvidence(80,{shiftKey:true}) &&
                  wheelOnEvidence(80,{ctrlKey:true}) && evidenceFrame.scrollLeft===0,
                  "horizontal gestures, Shift wheel and zoom keep their native behavior");
            question.value="What is the total for INV-209?";
            question.dispatchEvent(new Event("input"));
            document.querySelector("[data-query-send]").click();
            await tick();
            const lookup=history.lastElementChild.querySelector("table");
            check(lookup.querySelectorAll("th").length===6 && lookup.querySelector("tbody td:last-child").textContent==="USD 200",
                  "looking up an invoice field shows its original value without a text-match column");
            question.value="Compara el JSON con el OCR";
            question.dispatchEvent(new Event("input"));
            document.querySelector("[data-query-send]").click();
            await tick();
            const compared=history.lastElementChild.querySelector("table");
            check(!graph.children.length && counts.textContent==="0/10" && links.textContent==="0/8",
                  "structured comparisons do not highlight the retrieval graph");
            check(!matches.querySelector(".inv-query-view-graph") && !graphPanel.hidden,
                  "new replies preserve explicit graph visibility without per-answer buttons");
            check([...compared.querySelectorAll("td")].slice(-6).map(cell=>cell.textContent).join("|")===
                  "200|Valor diferente|$.amount|<b>201</b>|3|OCR" && !compared.querySelector("b"),
                  "comparison keeps both sources and page, with JSON rendered as plain text");
            question.value="Native SQL";
            question.dispatchEvent(new Event("input"));
            document.querySelector("[data-query-send]").click();
            await tick();
            const nativeRows=history.lastElementChild;
            check(nativeRows.querySelectorAll("tbody tr").length===5 && nativeRows.textContent.includes("File <img>4") &&
                  !nativeRows.querySelector("img") && counts.textContent==="0/10","dynamic SQL table remains literal and does not select evidence");
            check(nativeRows.querySelector('button[title="Save a snapshot to a dashboard"]')?.textContent==="Save",
                  "a saved SQL turn offers a dashboard snapshot");
            const oldConfirm=window.confirm;
            let approvals=0;
            window.confirm=()=>{ approvals++; return false; };
            question.value="Summarize";
            question.dispatchEvent(new Event("input"));
            document.querySelector("[data-query-send]").click();
            await tick();
            window.confirm=oldConfirm;
            const cited=history.lastElementChild;
            const paragraph=cited.querySelector(".inv-query-answer p");
            const citations=cited.querySelectorAll('ol[aria-label="Fuentes"] li');
            check(approvals===0 && summaries===1 && !("x03" in asked) && paragraph.textContent==="Summary <i>\\nSecond line" && !cited.querySelector("p i") &&
                  getComputedStyle(paragraph).whiteSpace==="pre-wrap" &&
                  citations.length===2 && citations[0].textContent==="guide.pdf, pág. 2" &&
                  citations[1].textContent==="fixture.pdf, pág. 3",
                  "RAG uses one request without a prompt and preserves literal lines and all cited pages");
            check(graph.textContent.includes("fragmento 7") && graph.textContent.includes("guide.pdf") &&
                  graph.textContent.includes("fixture.pdf") && graph.querySelectorAll("details").length===2 &&
                  counts.textContent==="7/10" && links.textContent==="5/8",
                  "the graph marks both cited documents, their pages and the supporting fragment");
            question.value="List files";
            question.dispatchEvent(new Event("input"));
            document.querySelector("[data-query-send]").click();
            await tick();
            const list=history.lastElementChild;
            check(list.querySelectorAll("tbody tr").length===5 && list.textContent.includes("Contract <img> 4.pdf") &&
                  !list.querySelector("img") && counts.textContent==="0/10" && !graph.children.length,
                  "five filename results stay literal and clear the earlier retrieval highlights");
            const menu=dialog.querySelector(".inv-query-menu");
            menu.querySelector("summary").click();
            menu.querySelector("[data-query-create]").click();
            const newDialog=document.querySelector("#inv-query-create-dialog");
            const nameInput=newDialog.querySelector("[data-query-name]");
            const save=newDialog.querySelector("[data-query-confirm-create]");
            const closeNew=newDialog.querySelector("[data-aux-close]");
            check(closeNew.offsetWidth===closeNew.offsetHeight && !newDialog.querySelector("#inv-query-name-limit") &&
                  Math.abs(save.getBoundingClientRect().right-save.parentElement.getBoundingClientRect().right)<1,
                  "square close and right-aligned Create without a separate limit caption");
            check(newDialog.open && nameInput.maxLength===20 && save.disabled && !createdName,
                  "new conversations prompt for a name capped at twenty characters");
            nameInput.value="a".repeat(21);
            nameInput.dispatchEvent(new Event("input"));
            check(save.disabled,"an oversized conversation name cannot be submitted");
            const choice=newDialog.querySelector("#inv-new-conversation-team");
            check(choice.value==="DEFAULT_TEAM" && choice.options.length===2,"start with the default team");
            choice.value="PRIVATE_TEAM";
            choice.dispatchEvent(new Event("change"));
            nameInput.value="New status check";
            nameInput.dispatchEvent(new Event("input"));
            save.click();
            await tick();
            const second=dialog.querySelector('[data-conversation-id="second"]');
            const team=dialog.querySelector("#inv-conversation-team"), title=dialog.querySelector("#inv-query-dialog-title");
            const header=title.closest("header"), height=header.offsetHeight;
            check(team.previousElementSibling===title && team.getBoundingClientRect().top>=title.getBoundingClientRect().bottom-1 &&
                  !dialog.querySelector(".inv-query-composer #inv-conversation-team"),"team is directly below the title");
            team.hidden=true;
            check(height===header.offsetHeight,"team subtitle keeps the same header height");
            team.hidden=false;
            check(!newDialog.open && !history.children.length && createdName==="New status check" &&
                  createdTeam==="PRIVATE_TEAM" && dialog.querySelector("#inv-conversation-team").textContent.includes(createdTeam) &&
                  !dialog.querySelector(".inv-query-composer select") &&
                  counts.textContent==="0/10" && links.textContent==="0/8" &&
                  second.textContent===createdName && second.getAttribute("aria-current")==="true" && !status.textContent,
                  "creating opens an empty conversation without deleting the earlier thread");
            menu.querySelector("summary").click();
            menu.querySelector("[data-query-delete]").click();
            const deletion=document.querySelector("#inv-query-delete-dialog");
            const confirm=deletion.querySelector("[data-query-confirm-delete]");
            check(deletion.open && !deletes,"deletion requests confirmation");
            const actions=confirm.parentElement;
            check(Math.abs(actions.getBoundingClientRect().right-confirm.getBoundingClientRect().right)<1 &&
                  actions.firstElementChild.textContent==="Cancel","right-align Cancel and Delete");
            confirm.click();
            await tick();
            check(deletion.open && second.isConnected && deletion.querySelector("[role=status]").textContent.includes("Could not delete"),
                  "a failed deletion keeps the conversation available");
            confirm.click();
            await tick();
            check(!deletion.open && !second.isConnected && history.children.length===2 && !status.textContent &&
                  document.activeElement===question,"delete only the chosen conversation and restore the remaining thread");
            check(dialog.dataset.layout==="expanded", "the desktop assistant opens in the two-panel layout");
            dialog.style.transition="none";
            dialog.style.inlineSize="80rem";
            const composer=dialog.querySelector(".inv-query-composer");
            const field=composer.querySelector(".inv-query-composer-field");
            check(dialog.querySelector(".inv-query-chat").clientWidth>0,
                  "the expanded layout reserves a usable chat column");
            const matchesComposer=()=>{
              const log=history.getBoundingClientRect(), input=composer.getBoundingClientRect();
              return Math.abs(log.left-input.left)<=1 && Math.abs(log.right-input.right)<=1;
            };
            const bubble=history.querySelector(".inv-query-question");
            bubble.getAnimations().forEach(animation=>animation.finish());
            check(dialog.dataset.layout==="expanded" && matchesComposer(),
                  "expanded history shares both edges with the composer");
            const alignsToField=()=>Math.abs(bubble.getBoundingClientRect().right-field.getBoundingClientRect().right)<.5;
            check(alignsToField(),"expanded questions align exactly to the visible composition field");
            history.style.maxBlockSize="3rem";
            check(history.scrollHeight>history.clientHeight && alignsToField(),
                  "the right edges stay aligned when the history scrolls");
            history.style.maxBlockSize="";
            dialog.style.inlineSize="30rem";
            check(matchesComposer() && alignsToField() && history.scrollWidth===history.clientWidth,
                  "history and composer stay aligned in a narrow dialog");
            threads.first=[];
            dialog.querySelector('[data-conversation-id="first"]').click();
            await tick();
            question.value="Start invoice lookup";
            question.dispatchEvent(new Event("input"));
            document.querySelector("[data-query-send]").click();
            await tick();
            check(history.lastElementChild.textContent.includes("USD 200") &&
                  history.lastElementChild.querySelector("th:last-child").textContent==="CURRENCY",
                  "refreshing conversations keeps the invoice result and the ranking currency visible");
            question.value="And what services does it have?";
            question.dispatchEvent(new Event("input"));
            document.querySelector("[data-query-send]").click();
            await tick();
            check(asked.x02==="invoice" && history.lastElementChild.textContent.includes("Physical therapy"),
                  "a follow-up uses the conversation assigned by the invoice lookup");
            question.value="¿Qué?";
            question.dispatchEvent(new Event("input"));
            document.querySelector("[data-query-send]").click();
            await tick();
            check(history.lastElementChild.querySelector(".inv-query-answer").textContent.includes("Aclara qué quieres consultar"),
                  "an unclear question receives guidance without a fixed invoice example");
            for (const [text,greeting] of [["Hola, ¿cuántos?",false],["¡Hola!",true]]) {
              question.value=text;
              question.dispatchEvent(new Event("input"));
              document.querySelector("[data-query-send]").click();
              await tick();
              check(asked.x01===text && history.lastElementChild.querySelector(".inv-query-answer").textContent.startsWith("¡Hola!")===greeting,
                    "welcome only when the entire message is a greeting");
            }
            const sessionListClick=id=>dialog.querySelector(`[data-conversation-id="${id}"]`).click();
            sessionListClick("first");
            await tick();
            sessionListClick("invoice");
            await tick();
            check(history.textContent.includes("Physical therapy") && history.textContent.includes("USD 200") &&
                  history.lastElementChild.querySelector(".inv-query-answer").textContent.startsWith("¡Hola!"),
                  "reopening a conversation reconstructs saved invoice replies");
            const rankedAnswer=history.firstElementChild.querySelector(".inv-query-answer");
            const rankHeader=rankedAnswer.querySelector(".inv-query-result-heading");
            const rankTable=rankedAnswer.querySelector(".inv-query-results");
            const rankSqlButton=rankHeader.querySelector(".inv-query-result-actions button");
            check(rankHeader.querySelector("p").textContent==="Facturas con el mayor total" &&
                  rankSqlButton?.textContent==="SQL" && !rankSqlButton.nextElementSibling &&
                  Math.abs(rankHeader.getBoundingClientRect().right-rankTable.getBoundingClientRect().right)<=1 &&
                  rankHeader.getBoundingClientRect().bottom<=rankTable.getBoundingClientRect().top,
                  "a restored ranking uses the same result toolbar layout as a grouped answer");
            rankSqlButton.click();
            check(sqlDialog.open && sqlDialog.querySelector("code").textContent===rankSql && !sqlDialog.querySelector("img"),
                  "the ranking displays the parameterized SQL as text");
            sqlDialog.querySelector("[data-aux-close]").click();
            sqlDialog.getAnimations().forEach(animation=>animation.finish());
            await tick();
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        }, 40);
        """
        for reduced_motion in (False, True):
            with self.subTest(reduced_motion=reduced_motion):
                self.run_controls(("00010",), setup + checks, '<main class="inv-graph-page"></main>' + query_launcher_markup(),
                                  reduced_motion=reduced_motion)

    def test_dashboard_pins_refreshes_and_rearranges_saved_visualizations(self):
        script = """
        const pageUrl=new URL(location.href);
        pageUrl.searchParams.set("session","123");
        window.history.replaceState(null,"",pageUrl.href);
        const base=document.createElement("base");
        base.href=new URL(".",pageUrl.href).href;
        document.head.append(base);
        const globalScrollStyles=[...document.querySelectorAll("style")].find(style=>style.textContent.includes(".inv-scroll-frame {"));
        document.body.append(globalScrollStyles);
        const sharedChatStyles=[...document.querySelectorAll("style")].find(style=>style.textContent.includes(".inv-query-chat, .inv-dashboard-page"));
        document.body.append(sharedChatStyles);
        const resizeObservers=new Map();
        window.ResizeObserver=class extends ResizeObserver {
          constructor(callback) { super(callback); this.notify=callback; }
          observe(element, options) { super.observe(element,options); resizeObservers.set(element,this.notify); }
        };
        const result={status:"ok",sql:"select count(*) from inv_ai_monitoring",presentation:"bar",
          filters:{metric:"executions",dimension:"state"},rows:[{group:"DONE",value:8},{group:"ERROR",value:2}]};
        const total={id:8,title:"Completed executions",presentation:"total",result:{...result,
          filters:{metric:"executions",dimension:"none",state:"DONE"},rows:[{group:"Total",value:8}]}};
        const legacy={id:9,title:"Older visualization",presentation:"pie"};
        const savedAt="2026-11-24T08:30:00Z";
        const refreshes=[], saves=[], deletes=[];
        let saved, finishRefresh, finishBoardRead, delayedBoardRead, reads=0, snapshotValue=8, refreshedLegacy=false;
        let qualityName, seeded=false, failSave=false, failDelete=false, operationsExists=true;
        let order=[7,8,9], pendingPins=[];
        document.querySelector("#inv-dashboard-test-region").append(document.querySelector("[data-dashboard-page]"));
        window.apex={server:{process:async(name,data)=>{
          if(name!=="MANAGE_INV_DASHBOARDS") throw Error(name);
          if(data.x01==="list") return {dashboards:[
            ...(operationsExists ? [{id:1,name:"Operations"}] : []),
            ...(qualityName ? [{id:2,name:qualityName}] : [])
          ]};
          if(data.x01==="create" && data.x02==="Quality") {
            qualityName=data.x02;
            return {id:2};
          }
          if(data.x01==="create" && data.x02.toLowerCase()==="operations") return {error:"A dashboard with this name already exists."};
          if(data.x01==="read") {
            reads++;
            if(data.x02===delayedBoardRead) await new Promise(resolve=>{finishBoardRead=resolve;});
            const tiles=seeded && data.x02==="2" ? [
              saved && {...saved,refreshedAt:savedAt,result:{...result,rows:[{group:"DONE",value:snapshotValue},{group:"ERROR",value:2},{group:"RUNNING",value:0}]}},
              total, {...legacy,result:refreshedLegacy?result:null}
            ].filter(Boolean) : [];
            return {id:data.x02,name:qualityName,tiles:order.map(id=>tiles.find(tile=>tile.id===id)).filter(Boolean),
              pendingPins:data.x02==="2" ? pendingPins : []};
          }
          if(data.x01==="refresh" && data.x02==="2") {
            refreshes.push(data.x03);
            return new Promise(resolve=>{finishRefresh=()=>{
              if(data.x03===7) snapshotValue=12;
              if(data.x03===9) refreshedLegacy=true;
              resolve(data.x03===8 ? {error:"Fixture failure"} : {refreshed:true});
            };});
          }
          if(data.x01==="save" && data.x02==="2") {
            const operations=data.f01.map(JSON.parse);
            saves.push(operations);
            if(failSave) return {error:"Fixture save failed"};
            for(const operation of operations) {
              if(operation.action==="pin") {
                seeded=true;
                pendingPins=[];
                saved={id:7,title:operation.title,presentation:operation.presentation};
              } else if(operation.action==="layout" && operation.tileId===7) {
                saved={...saved,columnSpan:operation.columnSpan,rowSpan:operation.rowSpan};
                order=[8,9,7];
              } else if(operation.action==="remove" && operation.tileId===8) {
                order=order.filter(id=>id!==8);
              } else if(operation.action==="rename_tile" && operation.tileId===7) {
                saved={...saved,title:operation.title};
              } else throw Error("Unexpected dashboard edit");
            }
            return {saved:true};
          }
          if(data.x01==="rename" && data.x02==="2") {
            if(data.x03.toLowerCase()==="operations") return {error:"A dashboard with this name already exists."};
            qualityName=data.x03;
            return {renamed:true};
          }
          if(data.x01==="delete") {
            deletes.push(data.x02);
            if(failDelete) return {error:"Fixture delete failed"};
            if(data.x02==="2") qualityName=undefined;
            else if(data.x02==="1") operationsExists=false;
            else throw Error("Unexpected dashboard deletion");
            return {deleted:true};
          }
          throw Error("Unexpected dashboard request");
        }}};
        const navRoot = document.createElement("div");
        navRoot.id="t_TreeNav";
        navRoot.innerHTML='<div class="a-TreeView-content"><a href="/dashboards?session=123" aria-level="1">Dashboards</a></div>';
        document.body.append(navRoot);
        const boardNode = {};
        let selectedLink;
        apex.jQuery = el => el===document ? {
          on(){}, one(name, callback){if(name==="apexreadyend") queueMicrotask(callback);}
        } : {
          find: selector=>({closest: css=>[...el.querySelectorAll(selector)].map(link=>link.closest(css))}),
          treeView(method, items) {
            if(method==="getNodes") return [boardNode];
            if(method==="refresh") {
              el.replaceChildren(items[0]);
              for(const node of boardNode.children) {
                const child = document.createElement("div"), link = document.createElement("a");
                child.className="a-TreeView-content";
                link.href=node.link;
                link.textContent=node.label;
                child.append(link);
                el.append(child);
              }
            }
            if(method==="setSelection") selectedLink = items[0].querySelector("a");
          }
        };
        const action=(tile,name)=>{
          const menu=tile.querySelector("[data-board-tile-menu]");
          menu.click();
          [...menu.parentElement.querySelectorAll("button")].find(button=>button.textContent===name).click();
        };
        setTimeout(async()=>{
          try {
            const check=(condition,message)=>{if(!condition) throw Error(message);};
            const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
            const tabs=document.querySelector("[data-board-tabs]");
            const tabNav=tabs.parentElement;
            const selected=()=>tabs.querySelector('[aria-selected="true"]');
            const dashboardPanel=document.querySelector("#inv-dashboard-panel");
            const refresh=document.querySelector("[data-board-refresh]");
            const newBoard=document.querySelector("[data-board-create]");
            const saveBoard=document.querySelector("[data-board-save]");
            const title=document.querySelector(".t-Region-header h1 button");
            check(selectedLink.textContent==="Operations" && selectedLink.hash==="#dashboard-1", "first board selected in navigation");
            check(selected().dataset.boardId==="1" && reads===1 && refresh.disabled && saveBoard.disabled &&
                  title.textContent.trim()==="Operations" && dashboardPanel.getAttribute("aria-labelledby")===selected().id,
                  "the dashboard opens with a cached read and disables refresh when empty");
            check(refresh.closest(".t-Region-headerItems--buttons") && newBoard.closest(".t-Region-headerItems--buttons") &&
                  [refresh,newBoard,saveBoard].every(button=>button.offsetHeight===32) &&
                  [refresh,newBoard].every(button=>button.offsetWidth===32) &&
                  saveBoard.parentElement.lastElementChild===saveBoard && tabs.classList.contains("inv-dashboard-tabs") &&
                  tabNav.getBoundingClientRect().width===tabNav.parentElement.getBoundingClientRect().width &&
                  getComputedStyle(dashboardPanel).overflowX==="hidden" && getComputedStyle(dashboardPanel).overflowY==="auto" &&
                  [refresh,newBoard].every(button=>button.querySelector('svg[aria-hidden="true"]') && !button.textContent.trim() && button.getAttribute("aria-label")),
                  "actions are in the region header and tabs span the dashboard width");
            const footerGap=document.querySelector("#t_Footer").getBoundingClientRect().top-tabNav.getBoundingClientRect().bottom;
            check(footerGap>=0 && footerGap<1,`tab strip meets the footer (${footerGap}px gap)`);
            const activeTabStyle=getComputedStyle(selected());
            check(activeTabStyle.backgroundColor==="rgb(199, 70, 52)" && activeTabStyle.borderRadius==="0px" &&
                  activeTabStyle.fontWeight===getComputedStyle(tabs).fontWeight &&
                  Math.abs(selected().getBoundingClientRect().top-tabNav.getBoundingClientRect().top-
                    parseFloat(getComputedStyle(tabNav).borderTopWidth))<1,
                  "the active tab uses the header red, square corners, regular text and no gap below the gray line");
            newBoard.click();
            const duplicate=document.querySelector("#inv-query-save-dialog");
            const dashboardName=duplicate.querySelector("[data-dashboard-name]");
            dashboardName.focus();
            const nameFocus=getComputedStyle(dashboardName.parentElement);
            const createSubmit=duplicate.querySelector("[data-dashboard-submit]");
            check(getComputedStyle(dashboardName.previousElementSibling).textDecorationLine==="none" &&
                  nameFocus.outlineStyle==="none" && nameFocus.borderColor==="rgb(138, 117, 100)" &&
                  Math.abs(createSubmit.getBoundingClientRect().right-createSubmit.parentElement.getBoundingClientRect().right)<1,
                  "the dashboard name shows focus on its border and Save sits at the right of the dialog");
            const createClose=duplicate.querySelector("[data-aux-close]");
            const closeBounds=createClose.getBoundingClientRect();
            check(createClose.classList.contains("inv-query-header-button") && createClose.querySelector(".fa-times") &&
                  closeBounds.width===closeBounds.height,"the dashboard dialog uses the assistant's square close button");
            dashboardName.value=" operations ";
            duplicate.querySelector("[data-dashboard-submit]").click();
            await tick();
            check(duplicate.open && duplicate.textContent.includes("already exists"),"duplicate create displays the existing-name error in place");
            pendingPins=[{id:"draft-apex-initial",turnId:"TURN",title:"By status",presentation:"pie",result}];
            dashboardName.value="Quality";
            createSubmit.click();
            await tick();
            check(!duplicate.open && !saveBoard.disabled && refresh.disabled && !saves.length &&
                  dashboardPanel.textContent.includes("By status") && dashboardPanel.querySelector(".inv-query-pie"),
                  "a pending visualization previews its chart as a draft without saving it");
            saveBoard.click();
            await tick();
            const [pinned]=saves[0];
            check(saveBoard.disabled && !refresh.disabled && pinned.turnId==="TURN" && pinned.presentation==="pie" &&
                  pinned.clientId.startsWith("draft-") && !Object.values(pinned).includes(result.sql),
                  "Save submits the selected view and trusted turn identifier without raw SQL");
            let tile=document.querySelector(".inv-dashboard-tile");
            check(selectedLink.textContent==="Quality" && navRoot.children.length===3, "created dashboard appears in navigation");
            check(selected().dataset.boardId==="2" && location.hash==="#dashboard-2" &&
                  tile.querySelector("h3").textContent.trim()==="By status" && tile.querySelector(".inv-query-view").value==="pie" &&
                  !tile.querySelector(":scope > p") &&
                  tile.querySelector(".inv-query-pie").getBoundingClientRect().width>160 &&
                  tile.querySelector("time").dateTime===savedAt &&
                  document.querySelector(".inv-dashboard-total strong").textContent==="8",
                  "select the new board and give the pie and total their own large display areas");
            selected().dispatchEvent(new KeyboardEvent("keydown",{key:"ArrowLeft",bubbles:true}));
            const operations=tabs.firstElementChild;
            check(document.activeElement===operations && selected().dataset.boardId==="2",
                  "arrow keys move focus before manual tab activation");
            operations.click();
            await tick();
            check(selectedLink.textContent==="Operations", "navigation follows the active tab");
            check(selected()===operations && location.hash==="#dashboard-1" &&
                  location.pathname===pageUrl.pathname && location.search===pageUrl.search,
                  "tab activation retains the APEX route and session despite the base element");
            pageUrl.hash="dashboard-2";
            const tabsTop=tabNav.getBoundingClientRect().top;
            const panelHeight=dashboardPanel.clientHeight;
            delayedBoardRead="2";
            window.history.pushState(null,"",pageUrl.href);
            window.dispatchEvent(new HashChangeEvent("hashchange"));
            const skeleton=dashboardPanel.querySelector(".inv-dashboard-skeleton");
            check(dashboardPanel.getAttribute("aria-busy")==="true" && getComputedStyle(skeleton).visibility==="hidden",
                  "the panel marks loading without flashing a placeholder immediately");
            await new Promise(resolve=>setTimeout(resolve,150));
            check(getComputedStyle(skeleton).visibility==="visible" && skeleton.getAttribute("aria-hidden")==="true" &&
                  dashboardPanel.clientHeight===panelHeight && tabNav.getBoundingClientRect().top===tabsTop,
                  "a slow switch shows a decorative skeleton and keeps the tab bar fixed");
            delayedBoardRead=null;
            finishBoardRead();
            await tick();
            check(selected().dataset.boardId==="2" && refreshes.length===0 && !refresh.disabled &&
                  dashboardPanel.textContent.includes("No saved result") && dashboardPanel.getAttribute("aria-busy")==="false" &&
                  !dashboardPanel.hasAttribute("data-show-skeleton") && tabNav.getBoundingClientRect().top===tabsTop,
                  "switching tabs reads saved results and guides older tiles to manual refresh");
            const tabGrid=dashboardPanel.querySelector("[data-board-tiles]");
            const tabMotion=tabGrid.getAnimations();
            check(matchMedia("(prefers-reduced-motion: reduce)").matches ? !tabMotion.length :
                  tabMotion.length===1 && tabMotion[0].effect.getKeyframes()[0].opacity<1 &&
                  tabMotion[0].effect.getKeyframes()[0].translate===undefined,
                  "switching boards reveals only the selected dashboard and respects the motion preference");
            tabMotion.forEach(animation=>animation.finish());
            const previousReads=reads;
            const confirmRefresh=document.querySelector("[data-board-refresh-confirm]");
            const progress=document.querySelector("[data-board-refresh-progress]");
            const actionsAlignRight=dialog=>{
              const actions=dialog.querySelector(".inv-query-result-actions");
              const [cancel,primary]=Array.from(actions.querySelectorAll("button")).slice(-2);
              const cancelBounds=cancel.getBoundingClientRect();
              const primaryBounds=primary.getBoundingClientRect();
              return cancelBounds.right<primaryBounds.left &&
                Math.abs(primaryBounds.right-actions.getBoundingClientRect().right)<1;
            };
            refresh.click();
            check(confirmRefresh.open && refreshes.length===0,"the refresh icon asks for confirmation before running any queries");
            check(actionsAlignRight(confirmRefresh),"Cancel and Refresh are aligned to the right");
            confirmRefresh.querySelector("[data-board-refresh-cancel]").click();
            check(!confirmRefresh.open && !progress.open && reads===previousReads,"cancel leaves cached results untouched");
            const realNow=performance.now;
            let refreshClock=0;
            performance.now=()=>refreshClock;
            refresh.click();
            confirmRefresh.querySelector("[data-board-refresh-start]").click();
            const bar=progress.querySelector("progress");
            const percent=progress.querySelector("[data-board-refresh-percent]");
            const progressClose=progress.querySelector("header [data-board-progress-close]");
            const finishedTag=progress.querySelector("[data-board-refresh-finished]");
            const statusRow=progress.querySelector("[data-board-refresh-status]");
            const resultHeaders=[...progress.querySelectorAll("thead th")];
            const firstResult=progress.querySelector("tbody tr");
            const rowPadding=getComputedStyle(firstResult.cells[0]);
            const rem=Number.parseFloat(getComputedStyle(document.documentElement).fontSize);
            check(progress.open && bar.max===3 && bar.value===0 && refreshes.join() === "7" &&
                  progress.textContent.includes("1 of 3 · By status") && percent.textContent==="0%" &&
                  percent.getBoundingClientRect().left>statusRow.getBoundingClientRect().left &&
                  bar.getBoundingClientRect().top-statusRow.getBoundingClientRect().bottom<rem &&
                  progress.getBoundingClientRect().width>30*rem && Number.parseFloat(rowPadding.paddingInlineStart)>0 &&
                  Number.parseFloat(rowPadding.paddingInlineEnd)>0 && progressClose.querySelector(".fa-times") && finishedTag.hidden,
                  "the progress dialog is wider, with padded rows, a right-aligned percentage and a close icon in its header");
            check(resultHeaders.map(cell=>cell.textContent).join() === "Visualization,Status,Time" &&
                  resultHeaders.every(cell=>cell.scope==="col" && getComputedStyle(cell).position==="sticky") &&
                  firstResult.cells[0].scope==="row" && firstResult.cells[2].textContent==="—" &&
                  [...firstResult.cells].every(cell=>getComputedStyle(cell).verticalAlign==="middle"),
                  "refresh results have three sticky column headers and vertically centered cells");
            const dismiss=new Event("cancel",{cancelable:true});
            progress.dispatchEvent(dismiss);
            check(dismiss.defaultPrevented && progress.querySelector("[data-board-progress-close]").disabled,"dismissal waits for the refresh to finish");
            refreshClock+=3723000;
            finishRefresh();
            await tick();
            check(bar.value===1 && percent.textContent==="33%" && refreshes.join() === "7,8" && progress.textContent.includes("2 of 3 · Completed executions"),
                  "queries run in sequence and progress advances after each response");
            refreshClock+=4500;
            finishRefresh();
            await tick();
            check(bar.value===2 && refreshes.join() === "7,8,9" && progress.textContent.includes("Failed"),
                  "a failed query is marked and later visualizations still update");
            refreshClock+=1000;
            finishRefresh();
            await tick();
            performance.now=realNow;
            check(bar.value===3 && percent.textContent==="100%" && progress.textContent.includes("2 of 3 visualizations updated. 1 failed.") &&
                  document.querySelector(".inv-dashboard-total strong").textContent==="8" && !dashboardPanel.textContent.includes("No saved result"),
                  "the summary reports partial success and the failed visualization keeps its last saved result");
            const durations=[...progress.querySelectorAll("tbody time")];
            check(!finishedTag.hidden && finishedTag.textContent==="Finished" &&
                  finishedTag.getBoundingClientRect().left>progress.querySelector("header h2").getBoundingClientRect().right &&
                  finishedTag.getBoundingClientRect().right<progressClose.getBoundingClientRect().left &&
                  durations.map(time=>time.textContent).join(",")==="01:02:03,00:00:05,00:00:01" &&
                  durations.every(time=>time.parentElement.cellIndex===2),
                  "Finished is shown next to Close and durations appear in the Time column");
            progress.querySelector("[data-board-progress-close]").click();
            await tick();
            check(!progress.open && document.activeElement===refresh,"closing the completed refresh restores focus");
            tile=document.querySelector(".inv-dashboard-tile");
            const tileView=tile.querySelector(".inv-query-view");
            const cardControls=tile.querySelector("header .inv-dashboard-card-controls");
            check(tileView.parentElement===cardControls &&
                  tileView.parentElement.firstElementChild===tileView,"put the dashboard view selector before the card actions in its header");
            const hidesIdleControls=matchMedia("(hover: hover) and (pointer: fine)").matches && !tile.matches(":hover");
            const tileHeading=tile.querySelector("header h3 button > span");
            const originalTitle=tileHeading.textContent;
            tileHeading.textContent="Executions by status this month";
            tile.style.inlineSize="330px";
            const headerHeight=tileHeading.closest("header").clientHeight;
            check(getComputedStyle(cardControls).opacity===(hidesIdleControls ? "0" : "1") &&
                  (!hidesIdleControls || tileHeading.scrollWidth<=tileHeading.clientWidth),
                  "the dashboard view selector shares the visibility of the card actions");
            tileView.focus();
            check(document.activeElement===tileView && getComputedStyle(cardControls).opacity==="1" &&
                  tileHeading.scrollWidth>tileHeading.clientWidth && getComputedStyle(tileHeading).textOverflow==="ellipsis" &&
                  tileHeading.closest("header").clientHeight===headerHeight,
                  `revealing card actions truncates the title without adding a second row (${document.activeElement===tileView}, `+
                  `${getComputedStyle(cardControls).opacity}, ${tileHeading.scrollWidth}/${tileHeading.clientWidth}, `+
                  `${getComputedStyle(tileHeading).textOverflow}, ${tileHeading.closest("header").clientHeight}/${headerHeight}, `+
                  `${tile.clientWidth}/${tileHeading.closest("header").clientWidth}/${cardControls.clientWidth})`);
            tileHeading.textContent=originalTitle;
            tile.style.inlineSize="";
            refresh.focus();
            const chart=tile.querySelector("figure");
            const pie=chart.querySelector(".inv-query-pie");
            const shortPie=pie.getBoundingClientRect().width;
            tile.style.minBlockSize="36rem";
            const tilePadding=parseFloat(getComputedStyle(tile).paddingBottom)+parseFloat(getComputedStyle(tile).borderBottomWidth);
            const timestamp=tile.querySelector("time");
            const centeredChart=()=>{
              const heading=tile.querySelector("header").getBoundingClientRect();
              const plotted=chart.getBoundingClientRect();
              const footer=timestamp.getBoundingClientRect();
              return Math.abs(plotted.top-heading.bottom-(footer.top-plotted.bottom))<1 &&
                Math.abs(tile.getBoundingClientRect().bottom-footer.bottom-tilePadding)<1 &&
                footer.left===heading.left;
            };
            const tallPie=pie.getBoundingClientRect();
            check(centeredChart() && tallPie.width>shortPie && Math.abs(tallPie.width-tallPie.height)<1 &&
                  tallPie.width<=chart.clientWidth+1,
                  "a tall card grows the pie within its width, centers it and keeps the timestamp at the bottom left");
            const legend=chart.querySelector(".inv-query-pie-legend");
            const categories=Array.from(legend.querySelectorAll("button"));
            const sectors=chart.querySelectorAll(".inv-query-pie path");
            check(tileView.value==="pie" && categories[0].getAttribute("aria-label").includes(" · 12 ") && reads===previousReads+1,
                  "refreshing asks for current results and preserves the chart type");
            check(getComputedStyle(legend).display==="flex" && categories.map(button=>button.textContent).join(",")==="Complete,Error,Running" &&
                  sectors.length===2,"the horizontal legend only shows category names and zero values need no sector");
            const tooltip=chart.querySelector(".inv-query-pie-tooltip");
            const tooltipBackground=getComputedStyle(tooltip).backgroundColor;
            sectors[1].dispatchEvent(new PointerEvent("pointerenter"));
            check(!tooltip.hidden && tooltip.textContent.includes("Error · 2"),"hovering a segment reveals its details");
            sectors[1].dispatchEvent(new PointerEvent("pointerleave"));
            check(tooltip.hidden,"leaving a segment dismisses the tooltip");
            categories[2].focus();
            check(!tooltip.hidden && tooltip.textContent.includes("Running · 0 (0%)"),"keyboard focus can read zero-valued categories");
            tileView.value="bar";
            tileView.dispatchEvent(new Event("change"));
            check(chart.dataset.view==="bar" && chart.querySelector(".inv-query-bar span").style.blockSize==="100%",
                  "vertical bars use the measured value for height");
            const axis=chart.querySelector(".inv-query-bar-axis");
            const barList=chart.querySelector("ul");
            const barItems=[...barList.children];
            const tallAxis=axis.getBoundingClientRect().height;
            tile.style.minBlockSize="";
            const shortAxis=axis.getBoundingClientRect().height;
            tile.style.minBlockSize="36rem";
            check([...axis.children].map(label=>label.textContent).join(",")==="12,9,6,3,0" &&
                  getComputedStyle(axis).borderInlineEndWidth==="1px" &&
                  getComputedStyle(barList,"::before").borderBlockStartWidth==="1px" &&
                  !barList.querySelector("strong") && centeredChart() && tallAxis>shortAxis,
                  "vertical bars expand with the card and keep the axes without a permanent row of values");
            const barPopup=chart.querySelector(".inv-query-bar-tooltip");
            const firstBar=barItems[0].querySelector(".inv-query-bar");
            const mark=firstBar.firstElementChild;
            check(barPopup.hidden,"the tooltip is hidden at rest");
            mark.dispatchEvent(new PointerEvent("pointerenter"));
            check(!barPopup.hidden && barPopup.textContent==="Complete · 12 (85.7%)" &&
                  barPopup.getBoundingClientRect().bottom<=mark.getBoundingClientRect().top &&
                  getComputedStyle(barPopup).backgroundColor===tooltipBackground,
                  "the tooltip appears above the bar with its total, percentage and the same treatment as the pie tooltip");
            mark.dispatchEvent(new PointerEvent("pointerleave"));
            check(barPopup.hidden,"leaving the bar hides the tooltip");
            firstBar.click();
            check(document.activeElement===firstBar && firstBar.getAttribute("aria-label")===barPopup.textContent && !barPopup.hidden,
                  "focus reveals the same bar details to the user and assistive technology");
            barItems[2].querySelector(".inv-query-bar").focus();
            check(barPopup.textContent==="Running · 0 (0%)","zero values also have accessible details");
            refresh.focus();
            check(barPopup.hidden,"moving focus away hides the tooltip again");
            tileView.value="horizontal";
            tileView.dispatchEvent(new Event("change"));
            const horizontalRows=chart.querySelector("ul");
            const horizontalTrack=horizontalRows.querySelector(".inv-query-bar");
            const tallRows=horizontalRows.getBoundingClientRect();
            const plotBounds=chart.getBoundingClientRect();
            tile.style.minBlockSize="";
            check(chart.dataset.view==="horizontal" && horizontalTrack.firstElementChild.style.inlineSize==="100%" &&
                  Math.abs(tallRows.height-horizontalRows.getBoundingClientRect().height)<1 &&
                  Math.abs(tallRows.top-plotBounds.top-(plotBounds.bottom-tallRows.bottom))<1,
                  "horizontal bars remain compact and centered when the card grows");
            tileView.value="table";
            tileView.dispatchEvent(new Event("change"));
            const tileBody=tile.querySelector(".inv-dashboard-tile-body");
            const tableFrame=tileBody.querySelector(".inv-query-results");
            const compactTableHeight=tableFrame.getBoundingClientRect().height;
            tile.style.minBlockSize="36rem";
            check(chart.hidden && tableFrame.getBoundingClientRect().height===compactTableHeight &&
                  compactTableHeight<tileBody.clientHeight,
                  "the results table keeps its natural height when the tile grows");
            tile.style.minBlockSize="";
            action(tile,"View SQL");
            const sql=document.querySelector("#inv-query-sql-dialog");
            check(sql.open && sql.querySelector("code").textContent===result.sql && !sql.querySelector("table"),
                  "saved tiles open the same query-only SQL popup");
            sql.querySelector("[data-aux-close]").click();
            sql.getAnimations().forEach(animation=>animation.finish());
            await tick();
            const menu=tile.querySelector("[data-board-tile-menu]");
            menu.focus();
            const menuBounds=menu.getBoundingClientRect();
            const moveBounds=tile.querySelector("[data-board-tile-move]").getBoundingClientRect();
            check(moveBounds.right<menuBounds.left && menuBounds.right===menu.closest("header").getBoundingClientRect().right,
                  "the actions menu is the rightmost control in the card header");
            const saveBounds=saveBoard.getBoundingClientRect();
            const toolbarIcons=[refresh, document.querySelector("[data-board-create]")];
            check(menu.querySelector("svg") && menuBounds.width===menuBounds.height && toolbarIcons.every(icon=>{
              const rect=icon.getBoundingClientRect();
              return rect.width===rect.height && rect.height===saveBounds.height;
            }),"the SVG buttons are square and toolbar icons match Save's height");
            action(tile,"Resize");
            const layoutDialog=document.querySelector("[data-board-layout-dialog]");
            const resizeReduced=matchMedia("(prefers-reduced-motion: reduce)").matches;
            const resizeModalMotion=()=>layoutDialog.getAnimations().find(animation=>animation.transitionProperty==="opacity");
            const finishLayoutDialogMotion=()=>layoutDialog.getAnimations().forEach(animation=>animation.finish());
            const finishResize=async()=>{
              finishLayoutDialogMotion();
              await tick();
              document.querySelectorAll(".inv-dashboard-tile").forEach(card=>card.getAnimations().forEach(animation=>animation.finish()));
            };
            check(layoutDialog.open && layoutDialog.querySelectorAll("select").length===2 && saves.length===1,
                  "the resize dialog only offers width and height");
            check(actionsAlignRight(layoutDialog),"Cancel and Save are aligned to the right in Resize");
            check(resizeReduced ? !resizeModalMotion() : resizeModalMotion()?.effect.getTiming().duration===250,
                  "Resize opens with the existing motion preference");
            const resizeWidth=layoutDialog.querySelector("[data-board-layout-columns]");
            const resizeHeight=layoutDialog.querySelector("[data-board-layout-rows]");
            const resizeSubmit=layoutDialog.querySelector("[data-board-layout-submit]");
            finishLayoutDialogMotion();
            resizeWidth.value="2";
            layoutDialog.querySelector("[data-board-layout-cancel]").click();
            check(resizeReduced ? !layoutDialog.open : resizeModalMotion()?.effect.getTiming().duration===150,
                  "Cancel closes Resize smoothly");
            await finishResize();
            check(saveBoard.disabled && !layoutDialog.open,"Cancel leaves the dashboard dimensions unchanged");
            action(document.querySelector(".inv-dashboard-tile"),"Resize");
            finishLayoutDialogMotion();
            resizeWidth.value="2";
            const oldTileWidth=document.querySelector(".inv-dashboard-tile").getBoundingClientRect().width;
            resizeSubmit.click();
            check(!saveBoard.disabled && !refresh.disabled,"a resize enables Save without blocking Refresh");
            const resizedCards=[...document.querySelectorAll(".inv-dashboard-tile")];
            const resizing=resizedCards.map(card=>card.getAnimations()[0]).filter(Boolean);
            check(resizeReduced ? !resizing.length : resizing.length>1 &&
                  Math.abs(resizedCards[0].getBoundingClientRect().width-oldTileWidth)<1 &&
                  resizing.every(animation=>animation.effect.getTiming().duration===300),
                  "a width change animates the resized card and displaced cards unless motion is reduced");
            await finishResize();
            check(resizedCards[0].getBoundingClientRect().width>oldTileWidth &&
                  document.activeElement===resizedCards[0].querySelector("[data-board-tile-menu]"),
                  "the card reaches its new width and receives focus once the dialog closes");
            action(document.querySelector(".inv-dashboard-tile"),"Resize");
            resizeWidth.value="1";
            resizeSubmit.click();
            check(saveBoard.disabled && !refresh.disabled,"reverting a resize disables Save again");
            await finishResize();
            action(document.querySelector(".inv-dashboard-tile"),"Resize");
            resizeHeight.value="2";
            resizeSubmit.click();
            check(document.querySelector(".inv-dashboard-tile").dataset.rows==="2" &&
                  (resizeReduced || document.querySelector(".inv-dashboard-tile").getAnimations().length),
                  "a height-only change also animates the card");
            await finishResize();
            action(document.querySelector(".inv-dashboard-tile"),"Resize");
            resizeWidth.value="2";
            resizeSubmit.click();
            await finishResize();
            tile=document.querySelector(".inv-dashboard-tile");
            const grip=tile.querySelector("[data-board-tile-move]");
            const boardTiles=dashboardPanel.querySelector("[data-board-tiles]");
            const drop=boardTiles.lastElementChild;
            drop.scrollIntoView({block:"nearest"});
            const bounds=drop.getBoundingClientRect();
            const viewport=dashboardPanel.getBoundingClientRect();
            const x=bounds.left+10, y=Math.max(bounds.top,viewport.top)+10;
            const pointer=(type,clientX,clientY)=>grip.dispatchEvent(new PointerEvent(type,
              {pointerId:1,isPrimary:true,button:0,clientX,clientY,bubbles:true}));
            grip.setPointerCapture=()=>{};
            pointer("pointerdown",x-20,y);
            pointer("pointermove",x,y);
            check(tile.classList.contains("is-moving") && drop.hasAttribute("data-drop"),"drag highlights the drop target");
            pointer("pointercancel",x,y);
            check(boardTiles.firstElementChild===tile && !drop.hasAttribute("data-drop"),"canceling a drag leaves the order intact");
            pointer("pointerdown",x-20,y);
            pointer("pointermove",x,y);
            pointer("pointerup",x,y);
            const ordered=[...document.querySelectorAll(".inv-dashboard-tile")];
            tile=ordered[2];
            check(!layoutDialog.open && saves.length===1 && refreshes.length===3 && !saveBoard.disabled && !refresh.disabled &&
                  tile.querySelector("h3").textContent.trim()==="By status" &&
                  getComputedStyle(tile).gridColumnEnd==="span 2" && getComputedStyle(tile).gridRowEnd==="span 2" &&
                  document.activeElement===tile.querySelector("[data-board-tile-move]") && !drop.hasAttribute("data-drop"),
                  "dropping moves the tile in the draft and preserves its size and focus");
            check(!dashboardPanel.querySelector("[data-board-status]").textContent &&
                  dashboardPanel.querySelector("[data-board-announcement].u-VisuallyHidden").textContent.includes("moved to"),
                  "the move is announced without creating a visible status above the cards");
            document.activeElement.dispatchEvent(new KeyboardEvent("keydown",{key:"ArrowLeft",bubbles:true}));
            check(boardTiles.children[1].querySelector("h3").textContent.trim()==="By status","arrow keys also reorder a focused tile");
            document.activeElement.dispatchEvent(new KeyboardEvent("keydown",{key:"ArrowRight",bubbles:true}));
            tile=boardTiles.lastElementChild;
            dashboardPanel.style.inlineSize="320px";
            resizeObservers.get(boardTiles)();
            check(getComputedStyle(tile).gridColumnStart==="1" && getComputedStyle(tile).gridColumnEnd==="span 1" &&
                  getComputedStyle(tile).gridRowEnd==="span 2",
                  "a wide visualization fits one column on narrow screens while keeping its requested height");
            dashboardPanel.style.inlineSize="";
            resizeObservers.get(boardTiles)();
            refresh.click();
            confirmRefresh.querySelector("[data-board-refresh-start]").click();
            check(progress.open && saveBoard.disabled,"running Refresh prevents simultaneous Save");
            for(let i=0;i<3;i++) { finishRefresh(); await tick(); }
            progress.querySelector("[data-board-progress-close]").click();
            check(!saveBoard.disabled && !refresh.disabled && boardTiles.lastElementChild.querySelector("h3").textContent.trim()==="By status" &&
                  saves.length===1,"refresh reloads results and keeps the pending card layout");
            action(boardTiles.firstElementChild,"Delete");
            const removal=document.querySelector("[data-board-remove-dialog]");
            check(removal.open && removal.textContent.includes("Completed executions") && saves.length===1,"remove prompts for confirmation");
            check(actionsAlignRight(removal),"Cancel and Delete are aligned to the right");
            removal.querySelector("[data-board-remove-cancel]").click();
            check(!removal.open && document.querySelectorAll(".inv-dashboard-tile").length===3,"cancel keeps the visualization");
            action(boardTiles.firstElementChild,"Delete");
            removal.querySelector("[data-board-remove-confirm]").click();
            check(!removal.open && document.querySelectorAll(".inv-dashboard-tile").length===2 && saves.length===1,"confirmed removal stays a draft");
            const rename=document.querySelector("[data-board-rename-dialog]");
            const openDelete=rename.querySelector("[data-board-delete-open]");
            const renamedTitle="Document statuses this month";
            boardTiles.querySelector('[data-board-tile-title="7"]').click();
            check(rename.open && rename.querySelector("h2").textContent==="Rename visualization" &&
                  rename.querySelector("input").value==="By status" && getComputedStyle(openDelete).display==="none",
                  "the visualization title opens rename without a dashboard delete action");
            rename.querySelector("input").value=" ";
            rename.querySelector("[data-board-rename-submit]").click();
            check(rename.open && rename.textContent.includes("Enter a visualization title"),"blank visualization names are rejected");
            rename.querySelector("input").value="  "+renamedTitle+"  ";
            rename.querySelector("[data-board-rename-submit]").click();
            check(!rename.open && document.activeElement.textContent.trim()===renamedTitle && saves.length===1 && !saveBoard.disabled,
                  "Rename changes the draft and restores focus to the updated title");
            selected().dispatchEvent(new MouseEvent("dblclick",{bubbles:true}));
            check(rename.open && rename.querySelector("input").value==="Quality","double-click opens rename with the current name");
            check(actionsAlignRight(rename),"Cancel and Rename are aligned to the right");
            check(openDelete.offsetLeft < rename.querySelector("[data-board-rename-cancel]").offsetLeft,
                  "Delete dashboard is placed before Cancel");
            rename.querySelector("input").value="operations";
            rename.querySelector("[data-board-rename-submit]").click();
            await tick();
            check(rename.open && selected().textContent==="Quality" && rename.textContent.includes("already exists"),
                  "duplicate name keeps the rename dialog open with a clear error");
            rename.querySelector("[data-board-rename-cancel]").click();
            title.click();
            check(rename.open && rename.querySelector("input").value==="Quality","clicking the active dashboard heading opens rename");
            const longName="Quality review for operational monitoring and monthly verification across all business units";
            rename.querySelector("input").value="  "+longName+"  ";
            rename.querySelector("[data-board-rename-submit]").click();
            await tick();
            check(selectedLink.textContent===longName, "navigation tracks renames");
            const tabLabel=selected().querySelector("span");
            check(!rename.open && selected().title===longName && title.textContent.trim()===longName && !saveBoard.disabled &&
                  getComputedStyle(tabLabel).textOverflow==="ellipsis" && tabLabel.scrollWidth>tabLabel.clientWidth,
                  "rename updates the heading and tab, and long tab labels truncate visually while keeping their full value");
            selected().dispatchEvent(new KeyboardEvent("keydown",{key:"F2",bubbles:true}));
            check(rename.open && rename.querySelector("input").value===longName,"F2 shows the full dashboard name");
            rename.querySelector("[data-board-rename-cancel]").click();
            const earlierTabs=tabNav.querySelector("[data-board-tabs-previous]");
            const laterTabs=tabNav.querySelector("[data-board-tabs-next]");
            check(earlierTabs.hidden && laterTabs.hidden,"tabs that fit need no scrolling buttons");
            tabNav.style.inlineSize="210px";
            resizeObservers.get(tabNav)();
            tabs.scrollLeft=0;
            tabs.dispatchEvent(new Event("scroll"));
            check(getComputedStyle(tabs).scrollbarWidth==="none" && [earlierTabs,laterTabs].every(button=>
                    !button.hidden && button.offsetWidth===button.offsetHeight && button.querySelector("svg")) &&
                  earlierTabs.getAttribute("aria-disabled")==="true" && laterTabs.getAttribute("aria-disabled")==="false",
                  "overflowing tabs use square arrow buttons with no visible scrollbar");
            const wheel=new WheelEvent("wheel",{deltaY:1000,cancelable:true});
            tabs.dispatchEvent(wheel);
            tabs.dispatchEvent(new Event("scroll"));
            check(wheel.defaultPrevented && tabs.scrollLeft>0 && laterTabs.getAttribute("aria-disabled")==="true",
                  "the wheel scrolls the tab list until it reaches the end");
            const endWheel=new WheelEvent("wheel",{deltaY:100,cancelable:true});
            tabs.dispatchEvent(endWheel);
            check(!endWheel.defaultPrevented,"the tab strip releases the wheel at the edge");
            const rangeEnd=tabs.scrollLeft;
            const scrollTabsTo=tabs.scrollTo;
            let arrowScroll;
            tabs.scrollTo=function(options) {
              arrowScroll=options;
              scrollTabsTo.call(this,{...options,behavior:"instant"});
            };
            earlierTabs.click();
            tabs.scrollTo=scrollTabsTo;
            check(tabs.scrollLeft<rangeEnd && arrowScroll?.behavior===(resizeReduced ? "instant" : "smooth"),
                  "the earlier button reveals previous tabs with the appropriate motion preference");
            earlierTabs.focus({preventScroll:true});
            tabNav.style.inlineSize="";
            resizeObservers.get(tabNav)();
            check(earlierTabs.hidden && laterTabs.hidden && document.activeElement===selected(),
                  "when the tabs fit again, the selected tab keeps keyboard focus");
            operations.click();
            await tick();
            check(saveBoard.disabled,"draft toolbar state belongs to the selected dashboard");
            tabs.lastElementChild.click();
            await tick();
            check(!saveBoard.disabled && document.querySelectorAll(".inv-dashboard-tile").length===2,"returning restores the unsaved draft");
            failSave=true;
            saveBoard.click();
            await tick();
            check(!saveBoard.disabled && dashboardPanel.textContent.includes("Fixture save failed"),"failed save keeps the draft available");
            failSave=false;
            saveBoard.click();
            await tick();
            const [moved,removed,renamed]=saves.at(-1);
            check(saveBoard.disabled && !refresh.disabled && moved.action==="layout" && moved.tileId===7 && moved.beforeTileId===null &&
                  moved.columnSpan===2 && moved.rowSpan===2 && removed.action==="remove" && removed.tileId===8 &&
                  renamed.action==="rename_tile" && renamed.tileId===7 && renamed.title===renamedTitle &&
                  boardTiles.querySelector('[data-board-tile-title="7"]').textContent.trim()===renamedTitle &&
                  document.querySelectorAll(".inv-dashboard-tile").length===2,
                  "one Save persists the layout, removal and renamed visualization in order");
            check(!dashboardPanel.querySelector("[data-board-status]").textContent.trim(),
                  "successful saving clears the dashboard status above the cards");
            pendingPins=[{id:"draft-apex-123",turnId:"TURN",title:"From another page",presentation:"pie",result}];
            for(let attempt=0;attempt<2;attempt++) {
              operations.click();
              await tick();
              tabs.lastElementChild.click();
              await tick();
              check(!saveBoard.disabled && !refresh.disabled && document.querySelectorAll('[data-board-tile-menu="draft-apex-123"]').length===1,
                    "a cross-page pin becomes one pending operation after repeated cached reads");
            }
            pendingPins=[];
            operations.click();
            await tick();
            tabs.lastElementChild.click();
            await tick();
            check(saveBoard.disabled && !refresh.disabled && !dashboardPanel.textContent.includes("From another page"),
                  "a consumed cross-page pin clears stale draft state on the next cached read");
            title.click();
            openDelete.click();
            const deleteDialog=document.querySelector("[data-board-delete-dialog]");
            const cancelDelete=deleteDialog.querySelector("[data-board-delete-cancel]");
            const confirmDelete=deleteDialog.querySelector("[data-board-delete-confirm]");
            check(deleteDialog.open && deleteDialog.textContent.includes(longName) && document.activeElement===cancelDelete,
                  "deletion names the selected board and initially focuses Cancel");
            cancelDelete.click();
            check(!deleteDialog.open && rename.open && deletes.length===0 && selected().textContent===longName,
                  "canceling returns to Rename without deleting");
            openDelete.click();
            failDelete=true;
            confirmDelete.click();
            await tick();
            check(deleteDialog.open && !confirmDelete.disabled && deleteDialog.textContent.includes("Fixture delete failed") &&
                  selected().textContent===longName,"a failed deletion keeps the board and allows retry");
            failDelete=false;
            confirmDelete.click();
            confirmDelete.click();
            await tick();
            check(!deleteDialog.open && !rename.open && deletes.join(",")==="2,2" && tabs.children.length===1 &&
                  selected().textContent==="Operations" && location.hash==="#dashboard-1",
                  "confirmed deletion removes the selected board once and selects the remaining board");
            title.click();
            openDelete.click();
            confirmDelete.click();
            await tick();
            check(navRoot.children.length===1 && selectedLink.textContent==="Dashboards", "empty menu retains the parent link");
            check(tabNav.hidden && tabs.children.length===0 && title.disabled && !location.hash &&
                  dashboardPanel.textContent.includes("Create a dashboard"),"deleting the last board restores the empty state");
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        }, 40);
        """
        markup = query_launcher_markup() + """
          <style>.u-VisuallyHidden { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }</style>
          <section id="inv-dashboard-test-region" class="t-Region">
            <header class="t-Region-header"><h1>Dashboards</h1><div class="t-Region-headerItems--buttons"></div></header>
          </section>
          <footer id="t_Footer" style="position:fixed;inset:auto 0 0;height:36px"></footer>
        """
        for reduced_motion in (False, True):
            with self.subTest(reduced_motion=reduced_motion):
                self.run_controls(("00015",), script, markup, reduced_motion=reduced_motion)


    def test_knowledge_graph_controls_visible_documents(self):
        source = (APP / "pages/p00018-knowledge-graph.apx").read_text(encoding="utf8")
        initializer = re.search(r"```javascript\n(.*?)\n\s*```", source, re.S)[1]
        fixture = """
        // Headless virtual time can finish before a compositor frame is delivered.
        window.requestAnimationFrame = callback => setTimeout(() => callback(performance.now()), 16);
        const requests = [];
        const docs = [
          {id:"direct:one",name:"Invoice sample.pdf",template:"Billing",version:4,date:"17-12-2026 08:52:00"},
          {id:"direct:two",name:"Contract sample.pdf",template:"Contracts",version:8,date:"17-12-2026 09:00:00"}
        ];
        docs[0].pages = [{page:1,method:"ocr",fragments:[1,2,3]},{page:2,method:"native",fragments:[1]}];
        docs[1].pages = [{page:1,method:"native",fragments:[1,2]}];
        let resolveFragment;
        window.apex = {server:{process:async (name, {x01, x02, x03}) => {
          requests.push([x01, x02, x03]);
          if (name==="GRAPH_FRAGMENT") return new Promise(resolve => { resolveFragment=resolve; });
          if (name !== "AI_ACTION" || x01 !== "list") throw Error("Unexpected APEX process");
          return docs;
        }}};
        """
        checks = """
        setTimeout(async () => {
          const check = (value, message) => { if (!value) throw Error(message); };
          try {
            const status = document.querySelector("[data-graph-document-status]");
            const zoom = document.querySelector("[data-graph-zoom]");
            const counts = document.querySelector("[data-graph-nodes]");
            const control = name => document.querySelector('[data-graph-action="'+name+'"]');
            const stage = document.querySelector(".inv-graph-stage");
            const canvas = stage.querySelector("canvas");
            check(canvas.width>0 && canvas.height>0 && !document.querySelector("#graph-doc, #graph-path") &&
                  status.textContent==="2 documents" && counts.textContent==="0/13" &&
                  document.querySelector("[data-graph-links]").textContent==="0/11" &&
                  document.querySelector("[data-graph-updated]").textContent &&
                  document.querySelector("[data-graph-version]").textContent.length===8,
                  "the graph and its announcement use the authorized document and page response");
            const initialZoom = parseInt(zoom.textContent,10);
            check(initialZoom===100, "the camera starts at 100%");
            control("zoom-in").click();
            check(parseInt(zoom.textContent,10)>initialZoom, "zoom in updates the readout");
            control("zoom-out").click();
            check(parseInt(zoom.textContent,10)===initialZoom, "zoom out updates the readout");
            control("zoom-in").click();
            control("fit").click();
            check(parseInt(zoom.textContent,10)===initialZoom, "fit resets the camera zoom");
            const motion = control("motion");
            const initialMotion = motion.getAttribute("aria-pressed");
            motion.click();
            check(motion.getAttribute("aria-pressed")!==initialMotion, "motion toggle exposes its new state");
            const action = motion.getAttribute("aria-pressed") === "true" ? "Pause" : "Resume";
            check(motion.title === action && motion.getAttribute("aria-label") === action, "short motion label");
            const [filter,other] = document.querySelectorAll(".inv-graph-legend button");
            check(filter.textContent==="Billing" && other.textContent==="Contracts" &&
                  getComputedStyle(filter).backgroundColor!==getComputedStyle(other).backgroundColor,
                  "the legend assigns each template its own name and color");
            const before = counts.textContent;
            const context = canvas.getContext("2d");
            if (motion.getAttribute("aria-pressed")==="true") motion.click();
            const capture = canvas.setPointerCapture;
            canvas.setPointerCapture = () => {};
            const moveTo = context.moveTo;
            const drawPoints = async action => {
              const points=[];
              context.moveTo=function(x,y){ points.push([x,y]); moveTo.call(this,x,y); };
              action();
              await new Promise(resolve=>requestAnimationFrame(resolve));
              return points;
            };
            const drag = button => {
              for (const type of ["pointerdown","pointermove","pointerup"]) {
                canvas.dispatchEvent(new PointerEvent(type,{button,pointerId:7,
                  clientX:type==="pointerdown"?10:42, clientY:type==="pointerdown"?10:28}));
              }
            };
            const base = await drawPoints(()=>control("fit").click());
            const moved = await drawPoints(()=>drag(0));
            check(base.length && moved.length===base.length && moved.every(([x,y],i) =>
              Math.abs(x-base[i][0]-32)<.01 && Math.abs(y-base[i][1]-18)<.01), "left drag pans every edge");
            const rotated = await drawPoints(()=>drag(2));
            check(rotated.some(([x,y],i)=>Math.abs(x-moved[i][0])>1) &&
              !canvas.dispatchEvent(new MouseEvent("contextmenu",{button:2,cancelable:true})), "right drag rotates without menu");
            const fit = await drawPoints(()=>control("fit").click());
            check(JSON.stringify(fit)===JSON.stringify(base),"fit resets pan and rotation");
            context.moveTo = moveTo;
            canvas.setPointerCapture = capture;
            const stroke = context.stroke;
            const colors = new Set();
            context.stroke = function() { colors.add(this.strokeStyle); stroke.call(this); };
            filter.click();
            await new Promise(resolve => setTimeout(resolve, 60));
            context.stroke = stroke;
            check(getComputedStyle(filter).textDecorationLine==="none", "selected template has no underline");
            check(counts.textContent===before && filter.getAttribute("aria-pressed")==="true" &&
                  colors.has(filter.style.getPropertyValue("--graph-node")) && colors.has("#58657d"),
                  "template highlights its own edges and keeps the other branches: " + [...colors]);
            filter.click();
            check(filter.getAttribute("aria-pressed")==="false" && counts.textContent===before, "clear template highlight");
            canvas.dispatchEvent(new WheelEvent("wheel",{deltaY:100,cancelable:true}));
            check(parseInt(zoom.textContent)<100 && !control("expand"), "wheel out without expanded dialog");
            control("fit").click();
            canvas.dispatchEvent(new KeyboardEvent("keydown", {key:"PageDown", bubbles:true, cancelable:true}));
            check(status.textContent===docs[0].name+" · Billing · 2 pages","first document selection");
            check(!control("filter"),"Full graph retains its center action");
            control("focus").click();
            await new Promise(resolve => setTimeout(resolve, 60));
            const card = stage.querySelector(".inv-graph-node-label");
            const bounds = canvas.getBoundingClientRect();
            check(card.textContent===docs[0].name && Math.abs(card.getBoundingClientRect().bottom-(bounds.top+bounds.height/2)+18)<2,
                  "the information card follows the centered document");
            canvas.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape",cancelable:true}));
            check(!card.textContent, "Escape dismisses the pinned card");
            canvas.dispatchEvent(new KeyboardEvent("keydown", {key:"PageDown", bubbles:true, cancelable:true}));
            canvas.dispatchEvent(new KeyboardEvent("keydown", {key:"PageDown", bubbles:true, cancelable:true}));
            await new Promise(resolve => setTimeout(resolve, 40));
            check(status.textContent===docs[1].name+" · Contracts · 1 page" &&
                  requests.length===1 && counts.textContent==="5/13" && document.querySelector("[data-graph-links]").textContent==="4/11",
                  "all authorized pages stay expanded without per-document requests");
            canvas.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape"}));
            const ends=[], lineTo=context.lineTo;
            context.lineTo=function(x,y){ends.push([x,y]);lineTo.call(this,x,y);};
            await drawPoints(()=>control("fit").click());
            context.lineTo=lineTo;
            canvas.setPointerCapture=()=>{};
            const point=(type,i)=>canvas.dispatchEvent(new PointerEvent(type,{button:0,pointerId:9,
              clientX:bounds.left+ends[i][0],clientY:bounds.top+ends[i][1]}));
            point("pointermove",2);
            check(requests.length===1 && card.textContent.includes(docs[0].name) && card.textContent.includes("Page 1 · Fragment 1"),
              "hover identifies source without reading the text");
            const pin=i=>{point("pointerdown",i); point("pointerup",i);};
            pin(2);
            const stale=resolveFragment;
            pin(3);
            check(requests.length===3 && requests[2].join()==="direct:one,1,2","pin reads only that PDF and fragment");
            resolveFragment({excerpt:"Term <img> for the contract"});
            await new Promise(resolve=>setTimeout(resolve,25));
            stale({excerpt:"stale text"});
            await new Promise(resolve=>setTimeout(resolve,25));
            check(card.textContent.includes("Term <img>") && !card.querySelector("img") && !card.textContent.includes("stale") &&
              card.textContent.includes("Page 1 · Fragment 2"),"only current excerpt is rendered as plain text");
            canvas.setPointerCapture=capture;
            const host=document.createElement("div");
            document.body.append(host);
            const viewer=InvoiceGraph.mount(host);
            const result={status:"sources",metric:"evidence",rows:[{document:docs[0].id,page:1,fragment:2}]};
            viewer.setScene(docs,result);
            const scale=()=>parseInt(host.querySelector("[data-graph-zoom]").textContent);
            await new Promise(resolve=>setTimeout(resolve,90));
            const reduced=matchMedia("(prefers-reduced-motion: reduce)").matches;
            check(reduced ? scale()===150 : scale()>100 && scale()<150,"camera respects motion preference");
            await new Promise(resolve=>setTimeout(resolve,330));
            check(scale()===150,"focus settles on evidence");
            viewer.setScene(docs,result);
            host.querySelector('[data-graph-action="fit"]').click();
            await new Promise(resolve=>setTimeout(resolve,35));
            check(scale()===100,"manual fit cancels focus motion");
            const detail=document.createElement("div");
            document.body.append(detail);
            const related=InvoiceGraph.mount(detail,{related:true});
            const relatedFilter=detail.querySelector('[data-graph-action="filter"]');
            related.setScene([{name:"base.pdf"},{name:"other.pdf",templateOnly:true}]);
            relatedFilter.click();
            check(detail.querySelector("[data-graph-nodes]").textContent==="0/1" &&
                  detail.querySelector("[data-graph-links]").textContent==="0/0" && !relatedFilter.disabled,
                  "Only the current PDF remains when all matches share just the template");
            relatedFilter.click();
            check(detail.querySelector("[data-graph-links]").textContent==="0/1","Restore template-only matches");
            related.setScene([{name:"base.pdf"},{name:"linked.pdf",templateOnly:false}]);
            check(relatedFilter.disabled && relatedFilter.ariaPressed==="false","No filter needed without template-only matches");
            document.body.dataset.outcome="pass";
          } catch (error) {
            document.body.dataset.outcome=error.message;
          }
        }, 80);
        """
        for reduced_motion in (False, True):
            with self.subTest(reduced_motion=reduced_motion):
                self.run_controls(("00018",), fixture + initializer + checks, reduced_motion=reduced_motion)

    def test_dashboard_only_scrolls_inside_the_grid_with_apex_padding(self):
        harness = """
        const board = document.querySelector("[data-dashboard-page]");
        document.querySelector(".t-Region-body").append(board);
        const tiles = Array.from({length:12}, (_, index) => ({
          id:index+1, title:"Execution count " + index, presentation:"total",
          result:{status:"ok", filters:{metric:"executions"}, rows:[{group:"Total", value:10}]}
        }));
        tiles[0] = {
          id:1, title:"Invoice amounts", presentation:"table", refreshedAt:"2026-12-17T08:52:00Z",
          result:{status:"field_matches", rows:Array.from({length:18}, (_, index) => ({
            filename:"Example-invoice-"+index+".pdf", template:"Billing", field:"Invoice total", text:"$100"
          }))}
        };
        window.apex = {server:{process:async (name, data) => {
          if (name!=="MANAGE_INV_DASHBOARDS") throw Error(name);
          if (data.x01==="list") return {dashboards:[{id:1,name:"Operations"},{id:2,name:"Quality"}]};
          if (data.x01==="read") return {id:1,name:"Operations",tiles};
          throw Error("Unexpected request");
        }}};
        setTimeout(() => {
          try {
            const page = document.scrollingElement;
            const grid = document.querySelector("#inv-dashboard-panel");
            const tilesGrid = document.querySelector("[data-board-tiles]");
            const tabs = document.querySelector("[data-board-tabs]").parentElement;
            const footer = document.querySelector("#t_Footer");
            const main = document.querySelector(".t-Body-main");
            const content = document.querySelector(".t-Body-contentInner");
            const region = document.querySelector(".t-Region");
            const header = region.querySelector(".t-Region-header");
            const check = (condition, message) => { if (!condition) throw Error(message); };
            function checkLayout() {
              check(page.scrollHeight<=page.clientHeight+1, "APEX padding must not create a second scrollbar");
              check(grid.clientHeight>0 && grid.scrollHeight>grid.clientHeight, "the dashboard grid remains scrollable");
              const tabBox = tabs.getBoundingClientRect();
              const panelBox = grid.getBoundingClientRect();
              const contentBox = content.getBoundingClientRect();
              const headerBox = header.getBoundingClientRect();
              const title = document.querySelector(".t-Region-title .inv-dashboard-title-button > span");
              const tile = tilesGrid.querySelector(".inv-dashboard-tile");
              check(title.getBoundingClientRect().left===tile.getBoundingClientRect().left,
                    "the dashboard title aligns with the first visualization");
              const tableFrame = tile.querySelector(".inv-query-results");
              const updated = tile.querySelector(":scope > time");
              check(tableFrame.scrollHeight>tableFrame.clientHeight &&
                    tableFrame.scrollWidth>tableFrame.clientWidth,
                    "the invoice results can scroll in both directions");
              check(updated.getBoundingClientRect().top-tableFrame.getBoundingClientRect().bottom>=12,
                    "the dashboard timestamp clears the invoice table and its horizontal scrollbar");
              const footerGap = footer.getBoundingClientRect().top - tabBox.bottom;
              check(footerGap>=21 && footerGap<22 && getComputedStyle(region).borderBottomLeftRadius === "12px",
                    "the dashboard keeps the standard page inset and bottom corners");
              const tabListBox = tabs.querySelector("[role=tablist]").getBoundingClientRect();
              check(tabBox.left===panelBox.left && tabBox.right===panelBox.right &&
                    tabListBox.left===panelBox.left && tabListBox.right===panelBox.right &&
                    page.scrollWidth===page.clientWidth,
                    "the tab bar and list align with the dashboard panel without horizontal page scrolling");
              const frameStyle = getComputedStyle(region);
              check(headerBox.left-contentBox.left===17 && contentBox.right-headerBox.right===17 &&
                    frameStyle.borderTopLeftRadius==="12px" && frameStyle.borderTopRightRadius==="12px",
                    "the header keeps the inset and rounded top corners of the report");
              const [firstTab, secondTab] = tabs.querySelectorAll('[role="tab"]');
              check(Math.abs(firstTab.getBoundingClientRect().left-tabBox.left)<=1,
                    "the first tab starts at the content edge");
              const divider = getComputedStyle(secondTab);
              check(firstTab.getBoundingClientRect().right===secondTab.getBoundingClientRect().left &&
                    parseFloat(divider.borderInlineStartWidth)>0 && divider.borderInlineStartColor==="rgb(203, 197, 191)",
                    "adjacent tabs meet at a gray divider");
              check(panelBox.right===headerBox.right && panelBox.right-tilesGrid.getBoundingClientRect().right>=16,
                    "the scrollbar is at the content edge with space beside the cards");
              grid.scrollTop = 100;
              check(grid.scrollTop>0 && page.scrollTop===0 && tabs.getBoundingClientRect().top===tabBox.top &&
                    tabs.getBoundingClientRect().bottom<=footer.getBoundingClientRect().top+1,
                    "scrolling the grid keeps the tabs and page in place");
            }
            checkLayout();
            main.style.marginInlineStart = "15rem";
            content.style.maxInlineSize = "calc(100% - 6rem)";
            document.querySelector("#t_Header").style.blockSize = "calc(100dvh - 315px)";
            window.dispatchEvent(new Event("resize"));
            checkLayout();
            document.body.dataset.outcome = "pass";
          } catch (error) { document.body.dataset.outcome = error.message; }
        }, 30);
        """
        chrome = """
          <style>
            body { margin: 0; }
            #t_Header { block-size: 60px; }
            .t-Body-main { padding-block-end: 44px; }
            .t-Body-contentInner, .t-Region-body { padding: 16px; }
            .t-Body-contentInner { box-sizing: border-box; margin-inline: auto; }
            .t-Region { border: 1px solid; margin-block-end: 16px; }
            .t-Region-header { block-size: 56px; }
            .t-Region-headerItems--title { padding-inline-start: 12px; }
            .t-Region-title { margin: 0; }
            .u-VisuallyHidden { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
            #t_Footer { position: fixed; inset: auto 0 0; block-size: 40px; }
          </style>
          <header id="t_Header"></header>
          <div class="t-Body-main">
            <main><div class="t-Body-contentInner">
              <section class="t-Region">
                <header class="t-Region-header">
                  <div class="t-Region-headerItems--title"><h1 class="t-Region-title">Dashboards</h1></div>
                </header>
                <div class="t-Region-body"></div>
              </section>
            </div></main>
          </div>
          <footer id="t_Footer"></footer>
        """
        self.run_controls(("00015",), harness, chrome + query_launcher_markup())

    def test_dashboard_drops_visualization_into_empty_cell(self):
        script = """
        const dashboard=document.querySelector("[data-dashboard-page]");
        document.querySelector(".t-Region").append(dashboard);
        const tiles=[{id:1,title:"Executions by status"},{id:2,title:"Completed executions"},{id:3,title:"Last 30 days"}];
        const requests=[];
        window.apex={server:{process:async(name,data)=>{
          if(name!=="MANAGE_INV_DASHBOARDS") throw Error("Unexpected request");
          if(data.x01==="list") return {dashboards:[{id:1,name:"Operations"}]};
          if(data.x01==="read") return {id:1,name:"Operations",tiles};
          if(data.x01==="save") {
            const [operation]=data.f01.map(JSON.parse);
            requests.push(operation);
            const {gridColumn,gridRow}=operation;
            Object.assign(tiles.find(tile=>tile.id===operation.tileId),{gridColumn,gridRow});
            return {saved:true};
          }
          throw Error("Unexpected dashboard action");
        }}};
        setTimeout(async()=>{
          try {
            const check=(condition,message)=>{if(!condition) throw Error(message);};
            const card=id=>dashboard.querySelector(`[data-board-tile-id="${id}"]`);
            const handle=card(3).querySelector("[data-board-tile-move]");
            const save=document.querySelector("[data-board-save]");
            check(card(2).dataset.gridColumn==="2" && card(3).dataset.gridColumn==="3" && save.disabled,
                  "legacy tiles fill the first row and start with no draft");
            const center=node=>{
              const rect=node.getBoundingClientRect();
              return [rect.left+rect.width/2,rect.top+rect.height/2];
            };
            const pointer=(type,[clientX,clientY])=>handle.dispatchEvent(new PointerEvent(type,
              {pointerId:1,button:0,isPrimary:true,clientX,clientY,bubbles:true}));
            handle.setPointerCapture=()=>{};
            const origin=center(handle);
            pointer("pointerdown",origin);
            pointer("pointermove",[origin[0]-10,origin[1]]);
            const guide=dashboard.querySelector('[data-board-drop-column="2"][data-board-drop-row="2"]');
            check(guide,"dragging reveals an actual cell in the empty second row under the middle card");
            const destination=center(guide);
            pointer("pointermove",destination);
            check(guide.hasAttribute("data-drop"),"the free slot under the middle card is targeted");
            pointer("pointerup",destination);
            const middle=card(2).getBoundingClientRect(), moved=card(3).getBoundingClientRect();
            check(!save.disabled && !requests.length && card(3).dataset.gridRow==="2" && card(3).dataset.gridColumn==="2" &&
                  Math.abs(middle.left-moved.left)<1 && moved.top>middle.bottom,
                  "dropping puts the card below the middle card with a visual gap above");
            save.click();
            await new Promise(resolve=>setTimeout(resolve,0));
            check(save.disabled && requests.length===1 && requests[0].action==="layout" && requests[0].tileId===3 &&
                  requests[0].gridColumn===2 && requests[0].gridRow===2 && card(3).dataset.gridColumn==="2" && card(3).dataset.gridRow==="2",
                  "Save sends the coordinates and the cached response restores them");
            card(3).querySelector("[data-board-tile-move]").dispatchEvent(new KeyboardEvent("keydown",{key:"ArrowDown",bubbles:true}));
            check(!save.disabled && card(3).dataset.gridColumn==="2" && card(3).dataset.gridRow==="3",
                  "the keyboard can place the card in the next empty row");
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        }, 40);
        """
        self.run_controls(("00015",), script, query_launcher_markup() + """
          <section class="t-Region">
            <header class="t-Region-header"><h1>Dashboards</h1></header>
          </section>
        """)

    def test_apex_session_warning_only_redirects_after_expiry(self):
        self.run_controls((), """
        let opened;
        const redirects=[];
        window.apex={
          env:{APP_ID:"100"},
          navigation:{redirect:url=>redirects.push(url)},
          jQuery:()=>({on:(name,selector,handler)=>{
            if (name==="dialogopen.invoiceSession" && selector==="#apex_session_alert_dlg") opened=handler;
          }})
        };
        setTimeout(()=>{
          const message=document.querySelector(".a-AlertMessage-details");
          message.textContent="Your session will expire soon";
          opened({currentTarget:message.parentNode});
          if(redirects.length) throw Error("early redirect");
          message.textContent="Your session has ended";
          opened({currentTarget:message.parentNode});
          document.body.dataset.outcome=redirects.join()==="f?p=100:LOGIN:0"?"pass":"no redirect";
        },20);
        """, '<div id="apex_session_alert_dlg"><div class="a-AlertMessage-details"></div></div>')

    def test_stale_login_redirects_once_without_reusing_session(self):
        self.run_controls((), """
        let completed;
        const redirects=[];
        window.apex={
          env:{APP_ID:"101",APP_SESSION:"123456"},
          navigation:{redirect:url=>redirects.push(url)},
          jQuery:()=>({on:(name,callback)=>{if (name==="ajaxComplete.invoiceSession") completed=callback;}})
        };
        setTimeout(()=>{
          const submit=error=>completed(null,{status:200,responseJSON:{error}}, {url:"wwv_flow.accept?p_context=login"});
          submit("Invalid Login Credentials");
          completed(null,{status:0},{url:"wwv_flow.accept"});
          if(redirects.length) throw Error("unrelated failure redirected");
          submit("Your session has ended.");
          submit("Your session has ended.");
          document.body.dataset.outcome=redirects.join()==="f?p=101:LOGIN:0"?"pass":"bad redirect";
        },20);
        """)

    def test_query_agent_launcher_on_knowledge_graph_and_focus_restoration(self):
        script = """
        const requests=[];
        let answer;
        let stored=[];
        window.apex={server:{process:(name,data)=>{
          if(name==="RESTORE_QUERY_CONVERSATION") return Promise.resolve({conversationId:"first",
            conversations:[{id:"first",title:"Earlier conversation"}],turns:stored});
          requests.push({name,data});
          return new Promise(resolve=>{answer=result=>{
            if(name==="ASK_QUERY_AGENT" && result.status==="sources") stored=[...stored,{question:data.x01,result}];
            resolve(result);
          };});
        }}};
        setTimeout(async()=>{
          try {
            const check=(condition,message)=>{if(!condition) throw Error(message);};
            const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
            const launcher=document.querySelector(".inv-query-launcher");
            const dialog=document.querySelector("#inv-query-dialog");
            const header=document.querySelector("#t_Header");
            const footer=document.querySelector("#t_Footer");
            const main=document.querySelector("#t_Body_main");
            const question=dialog.querySelector("textarea");
            const send=dialog.querySelector("[data-query-send]");
            const heading=dialog.querySelector("h2");
            const create=dialog.querySelector("[data-query-create]");
            const sessions=dialog.querySelector("#inv-query-conversations");
            const sessionsToggle=dialog.querySelector("[data-query-sessions]");
            const close=dialog.querySelector("[data-query-close]");
            const expand=dialog.querySelector("[data-query-expand]");
            const reduced=matchMedia("(prefers-reduced-motion: reduce)").matches;
            const opacityMotion=()=>dialog.getAnimations().find(animation=>animation.transitionProperty==="opacity");
            check(!launcher.hidden && launcher.getBoundingClientRect().bottom<=(footer.getBoundingClientRect().top),
                  "launcher stays above the footer");
            launcher.click();
            check(dialog.open && document.activeElement===question && !requests.length &&
                  getComputedStyle(launcher).visibility==="hidden",
                  "opening hides the launcher and focuses the question without a provider request");
            check(reduced ? !opacityMotion() : opacityMotion()?.effect.getTiming().duration===250,
                  "opening uses the expected motion preference");
            dialog.getAnimations().forEach(animation=>animation.finish());
            await tick();
            const graph=dialog.querySelector(".inv-chat-graph");
            const chat=dialog.querySelector(".inv-query-chat");
            const graphBounds=graph.getBoundingClientRect(), chatBounds=chat.getBoundingClientRect();
            check(dialog.dataset.layout==="expanded" && sessions.hidden &&
                  graphBounds.width>chatBounds.width*1.5 && graphBounds.right<=chatBounds.left+1 &&
                  graphBounds.height===chatBounds.height && !graph.querySelector("[data-graph-empty]").hidden,
                  "the initial wide layout shows a large graph on the left with Conversations closed");
            const process = apex.server.process;
            const redirects=[];
            apex.env={APP_ID:"100",APP_SESSION:"123456"};
            apex.navigation={redirect:url=>redirects.push(url)};
            apex.server.process=async()=>{throw {status:200,responseJSON:{error:"Your session has ended."}};};
            window.dispatchEvent(new Event("focus"));
            await tick();
            const message=chat.querySelector("[role=status]");
            check(!graph.offsetWidth && !message.textContent && redirects.join()==="f?p=100:LOGIN:0",
                  "expired session redirects to a fresh login without a button");
            apex.server.process=async()=>{throw Error("network");};
            window.dispatchEvent(new Event("focus"));
            await tick();
            check(message.querySelector("button").textContent==="Retry" && !graph.offsetHeight,"temporary failure can retry");
            apex.server.process=process;
            message.querySelector("button").click();
            await tick();
            check(graph.offsetWidth && !message.textContent,"retry restores graph");
            const graphButton=dialog.querySelector("[data-query-graph]");
            graphButton.click();
            check(!graph.offsetWidth && graphButton.getAttribute("aria-expanded")==="false" &&
              chat.offsetWidth>=graphBounds.width && graphButton.title==="Show graph","hide graph gives full width to chat");
            graphButton.click();
            check(graph.offsetWidth && graphButton.title==="Hide graph","graph can be shown again");
            expand.click();
            dialog.getAnimations().forEach(animation=>animation.finish());
            await tick();
            check(!graph.offsetHeight && chat.offsetHeight===chat.parentElement.clientHeight,
                  "collapsed chat uses all available space");
            const bounds=dialog.getBoundingClientRect();
            const input=question.getBoundingClientRect();
            const icon=send.getBoundingClientRect();
            const field=question.parentElement.getBoundingClientRect();
            check(heading.textContent.trim()==="AI Assistant" && heading.previousElementSibling===sessionsToggle &&
                  sessionsToggle.classList.contains("t-Button--headerTree") &&
                  sessionsToggle.querySelector(".t-Header-controlsIcon[aria-hidden=true]") && expand.nextElementSibling===close &&
                  expand.getBoundingClientRect().right<close.getBoundingClientRect().left &&
                  create.closest("details"),"conversations open from the title area and Minimize is on the far right");
            const assistantHeader=getComputedStyle(heading.closest("header"));
            const menuLines=getComputedStyle(sessionsToggle.querySelector(".t-Header-controlsIcon"),"::before");
            check(assistantHeader.backgroundColor==="rgb(247, 245, 243)" && getComputedStyle(heading).color==="rgb(41, 39, 36)" &&
                  getComputedStyle(dialog).backgroundColor==="rgb(255, 255, 255)" &&
                  getComputedStyle(sessionsToggle).backgroundColor==="rgba(0, 0, 0, 0)" &&
                  menuLines.width==="12px" && menuLines.backgroundColor==="rgb(41, 39, 36)",
                  "the assistant uses a soft gray header, white canvas and dark native navigation icon");
            check(bounds.top>=header.getBoundingClientRect().bottom &&
                  bounds.top-header.getBoundingClientRect().bottom<=24 &&
                  footer.getBoundingClientRect().top-bounds.bottom>=0 &&
                  footer.getBoundingClientRect().top-bounds.bottom<=24,
                  "the drawer spans the height between header and footer");
            check(bounds.bottom-field.bottom<=54 && icon.top>field.top && icon.bottom<field.bottom &&
                  icon.left>input.right && icon.right<field.right && send.querySelector("svg") &&
                  !send.textContent.trim() && question.getAttribute("aria-label")==="Question" && !question.labels.length &&
                  question.placeholder==="Ask a question…" && question.getAttribute("aria-describedby")==="inv-query-limit" &&
                  !dialog.querySelector("#inv-query-chat-privacy"),
                  "the composer is at the bottom with its icon to the right of the text and inside the field");
            check(!dialog.querySelector("#inv-query-count") && dialog.querySelector("#inv-query-limit").classList.contains("u-VisuallyHidden"),
                  "the question limit is available to assistive technology without a visual counter");
            const resizeQuestion=rows=>{
              question.value=Array.from({length:rows},()=>"Line").join("\\n");
              question.dispatchEvent(new Event("input"));
              return question.clientHeight;
            };
            const three=resizeQuestion(3);
            const five=resizeQuestion(5);
            check(three>input.height && five>three && question.scrollHeight<=five+1 &&
                  resizeQuestion(7)===five && question.scrollHeight>five,
                  "the composer grows to five rows before the scrollbar to the left of Send is needed");
            question.value="x".repeat(question.maxLength+1);
            question.dispatchEvent(new Event("input"));
            send.click();
            check(question.maxLength===500 && send.disabled && !requests.length &&
                  dialog.querySelector(".inv-query-composer [role=status]").textContent.includes("500"),
                  "the limit guards against a programmatically oversized question");
            function toggleSize() {
              const before = dialog.getBoundingClientRect();
              expand.click();
              const start = dialog.getBoundingClientRect();
              const tween = dialog.getAnimations().find(animation => ["inline-size", "width"].includes(animation.transitionProperty));
              if (reduced) {
                check(!tween && Math.abs(start.width - before.width)>100, "reduced motion switches size immediately");
                return start;
              }
              check(tween?.effect.getTiming().duration===300 && Math.abs(start.width - before.width)<6 &&
                    Math.abs(start.left - before.left)<6, "the layout switch starts at the visible panel size and position");
              tween.currentTime = 90;
              const intermediate = dialog.getBoundingClientRect().width;
              dialog.getAnimations().forEach(animation=>animation.finish());
              const after = dialog.getBoundingClientRect();
              check(intermediate > Math.min(before.width, after.width)+5 &&
                    intermediate < Math.max(before.width, after.width)-5, "the panel interpolates through an intermediate width");
              return after;
            }
            const expanded=toggleSize();
            const workspace=sessions.parentElement;
            const finishSessions=()=>{
              getComputedStyle(sessions).opacity;
              [...sessions.getAnimations(), ...workspace.getAnimations()].forEach(animation=>animation.finish());
            };
            // The conversation rail transitions independently of the outer dialog.
            finishSessions();
            const expandedStyle=getComputedStyle(dialog);
            const navigationLink=document.querySelector("#t_Body_nav a");
            navigationLink.focus();
            check(!dialog.matches(":modal") && document.activeElement===navigationLink,
                  "the maximized assistant leaves application navigation available to the keyboard");
            expand.focus();
            const rootWidth=document.documentElement.clientWidth;
            const mainLeft=main.getBoundingClientRect().left;
            const gutter=Math.max(16,(rootWidth-mainLeft-1504)/2);
            check(Math.abs(expanded.left-mainLeft-gutter)<=1 &&
                  Math.abs(expanded.top-header.getBoundingClientRect().bottom-16)<=1 &&
                  Math.abs(expanded.bottom-footer.getBoundingClientRect().top)<=1 &&
                  Math.abs(rootWidth-expanded.right-gutter)<=1 &&
                  expandedStyle.borderTopWidth==="1px" && expandedStyle.borderTopLeftRadius==="12px" &&
                  expandedStyle.borderTopRightRadius==="12px" &&
                  expandedStyle.boxShadow==="none" &&
                  expanded.width>bounds.width && expand.getAttribute("aria-label")==="Restore side panel" &&
                  sessions.hidden && graph.getBoundingClientRect().right<=chat.getBoundingClientRect().left+1,
                  "maximizing matches the inset content and leaves Conversations closed");
            const sidebarMotion=()=>sessions.getAnimations().find(animation=>animation.transitionProperty==="translate");
            const graphWidth=graph.getBoundingClientRect().width;
            sessionsToggle.click();
            finishSessions();
            check(graph.getBoundingClientRect().width===graphWidth,"opening Conversations leaves the graph width intact");
            sessionsToggle.click();
            check(sessions.hidden && sessions.inert && sessionsToggle.getAttribute("aria-expanded")==="false" &&
                  (reduced ? !sidebarMotion() : sidebarMotion()?.effect.getTiming().duration===350),
                  "collapsing conversations animates the exit and immediately removes inactive controls from keyboard navigation");
            finishSessions();
            check(graph.getBoundingClientRect().width===graphWidth,"closing Conversations leaves the graph visible");
            sessionsToggle.click();
            check(!sessions.hidden && !sessions.inert && sessionsToggle.getAttribute("aria-expanded")==="true" &&
                  (reduced ? !sidebarMotion() : sidebarMotion()?.effect.getTiming().duration===400),
                  "expanding conversations restores access and respects the motion preference");
            finishSessions();
            question.click();
            check(dialog.open && !sessions.hidden && sessionsToggle.getAttribute("aria-expanded")==="true",
                  "clicking the composer keeps conversations open in the maximized assistant");
            toggleSize();
            check(dialog.matches(":modal") && Math.abs(dialog.getBoundingClientRect().width-bounds.width)<1 && sessions.hidden,
                  "restoring maximized chat returns it to the side panel");
            sessionsToggle.click();
            const conversationsHeading=sessions.querySelector("h3");
            check(getComputedStyle(sessions).backgroundColor===getComputedStyle(dialog).backgroundColor &&
                  getComputedStyle(sessions).color===assistantHeader.color &&
                  parseFloat(getComputedStyle(heading).fontSize)>parseFloat(getComputedStyle(conversationsHeading).fontSize),
                  "conversations share the white chat surface and keep the title hierarchy");
            conversationsHeading.click();
            check(!sessions.hidden,"clicking inside conversations keeps the sidebar open");
            question.click();
            check(sessions.hidden && sessions.inert && dialog.open && sessionsToggle.getAttribute("aria-expanded")==="false",
                  "clicking the composer collapses conversations and leaves the chat open");
            sessionsToggle.click();
            dialog.dispatchEvent(new PointerEvent("pointerdown",{clientX:0,clientY:0}));
            dialog.dispatchEvent(new MouseEvent("click",{clientX:0,clientY:0}));
            check(sessions.hidden && dialog.open,"the backdrop dismisses conversations before the assistant");
            question.value="How many executions completed?";
            question.dispatchEvent(new Event("input"));
            send.click();
            const outgoing=dialog.querySelector(".inv-query-question");
            const typing=dialog.querySelector(".inv-query-typing");
            check(requests.length===1 && requests[0].name==="ASK_QUERY_AGENT" &&
                  requests[0].data.x01===outgoing.textContent && question.value==="" && send.disabled && create.disabled,
                  "the floating chat uses the application query callback");
            check(typing.querySelectorAll("i").length===3 && !dialog.querySelector(".inv-query-answer"),
                  "the question appears immediately with a pending indicator");
            check(reduced ? !outgoing.getAnimations().length && !typing.querySelector("i").getAnimations().length :
                  outgoing.getAnimations().some(animation=>animation.effect.getTiming().duration===500) &&
                  typing.querySelector("i").getAnimations()[0]?.effect.getTiming().duration===1200,
                  "messages and typing dots preserve the reference motion and reduced-motion fallback");
            close.click();
            check(reduced ? !dialog.open : dialog.open && opacityMotion()?.effect.getTiming().duration===150,
                  "exit keeps the dialog open for its transition unless motion is reduced");
            dialog.getAnimations().forEach(animation=>animation.finish());
            await tick();
            check(!dialog.open && document.activeElement===launcher && getComputedStyle(launcher).visibility==="visible",
                  "closing restores the launcher and returns focus to it");
            answer({status:"sources",metric:"sql",sql:"select count(*) from inv_ai_monitoring",rows:[{TOTAL:8}]});
            await tick();
            check(document.activeElement===launcher,"a late response leaves focus on the closed launcher");
            launcher.click();
            check(dialog.open && dialog.querySelector(".inv-query-answer strong").textContent==="8" &&
                  getComputedStyle(dialog.querySelector(".inv-query-total")).textAlign==="center" &&
                  !dialog.querySelector(".inv-query-typing") && !dialog.querySelector(".inv-query-composer [role=status]").textContent,
                  "reopening preserves the reply without a separate success message");
            dialog.getAnimations().forEach(animation=>animation.finish());
            dialog.dispatchEvent(new PointerEvent("pointerdown",{clientX:0,clientY:0}));
            dialog.dispatchEvent(new MouseEvent("click",{clientX:0,clientY:0}));
            dialog.getAnimations().forEach(animation=>animation.finish());
            await tick();
            check(!dialog.open && dialog.querySelector(".inv-query-answer strong").textContent==="8",
                  "clicking outside minimizes without clearing the conversation");
            stored=[...stored,{question:"Question from another window",result:{status:"sources",
              metric:"sql",rows:[{TOTAL:2}]}}];
            launcher.click();
            await tick();
            check(dialog.querySelector(".inv-query-turn:last-child .inv-query-question").textContent==="Question from another window",
                  "reopening refreshes turns saved by another window in the same session");
            [...dialog.querySelectorAll(".inv-query-result-heading button")].find(button=>button.textContent==="SQL").click();
            const sql=document.querySelector("#inv-query-sql-dialog");
            const sqlOpacity=()=>sql.getAnimations().find(animation=>animation.transitionProperty==="opacity");
            check(sql.open && (reduced ? !sqlOpacity() : sqlOpacity()?.effect.getTiming().duration===250),
                  "the SQL modal opens with the requested motion preference");
            sql.getAnimations().forEach(animation=>animation.finish());
            sql.dispatchEvent(new Event("cancel",{cancelable:true}));
            check(reduced ? !sql.open : sql.open && sqlOpacity()?.effect.getTiming().duration===150,
                  "Escape closes the SQL window with the same smooth exit as the X");
            sql.getAnimations().forEach(animation=>animation.finish());
            await tick();
            check(!sql.open && dialog.open,"closing the SQL window leaves the assistant open");
            dialog.getAnimations().forEach(animation=>animation.finish());
            const cancel=new Event("cancel",{cancelable:true});
            dialog.dispatchEvent(cancel);
            check(cancel.defaultPrevented && (reduced ? !dialog.open : dialog.dataset.motion==="closing"),
                  "Escape uses the same close transition");
            dialog.getAnimations().forEach(animation=>animation.finish());
            await tick();
            check(!dialog.open && !dialog.hasAttribute("data-motion") && document.activeElement===launcher,
                  "closing resets the motion state");
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        }, 40);
        """
        chrome = ('<header id="t_Header" style="position:fixed;inset:0 0 auto;height:64px"></header>'
                  '<nav id="t_Body_nav"><a href="?assistantNav=1">Monitoring</a></nav>'
                  '<main id="t_Body_main" class="inv-graph-page" style="margin-left:196px"></main>'
                  '<footer id="t_Footer" style="position:fixed;inset:auto 0 0;height:50px"></footer>')
        for reduced_motion in (False, True):
            with self.subTest(reduced_motion=reduced_motion):
                self.run_controls(("00010",), script, chrome + query_launcher_markup(), reduced_motion=reduced_motion)

    def test_query_agent_preserves_its_view_across_a_page_reload(self):
        harness = """
        const restoreRequests = [];
        const draft = "  Una pregunta sin enviar.\\nCon dos líneas.  ";
        window.apex = {server:{process:async (name, data) => {
          if (name!=="RESTORE_QUERY_CONVERSATION") throw Error(name);
          restoreRequests.push(data.x01);
          return {conversationId:data.x01 || "recent", maxQuestionChars:history.state?.proofPhase ? 10 : 750, turns:[], conversations:[
            {id:"recent", title:"Recent conversation"}, {id:"older", title:"Earlier conversation"}
          ]};
        }}};
        setTimeout(async () => {
          try {
            const check = (condition, message) => { if (!condition) throw Error(message); };
            const tick = () => new Promise(resolve => setTimeout(resolve,0));
            const dialog = document.querySelector("#inv-query-dialog");
            const launcher = document.querySelector(".inv-query-launcher");
            const conversations = dialog.querySelector("#inv-query-conversations");
            const expand = dialog.querySelector("[data-query-expand]");
            const toggle = dialog.querySelector("[data-query-sessions]");
            const question = dialog.querySelector("textarea");
            const send = dialog.querySelector("[data-query-send]");
            if (new URLSearchParams(location.search).has("assistantNav")) {
              check(!dialog.open && !restoreRequests.length && !question.value,
                    "navigation opens the destination page with the assistant closed");
              document.body.dataset.outcome = "pass";
              return;
            }
            const phase = history.state?.proofPhase;
            if (!phase) {
              check(!dialog.open, "a new page starts with the assistant minimized");
              launcher.click();
              await tick();
              check(dialog.matches(":modal") && !dialog.dataset.layout && dialog.offsetWidth<innerWidth/2 &&
                    !dialog.querySelector("[data-query-graph]") && !dialog.querySelector(".inv-chat-graph").offsetWidth,
                    "ordinary pages open the compact assistant without graph controls");
              expand.click();
              check(!dialog.querySelector(".inv-chat-graph").offsetWidth && !dialog.matches(":modal"),
                    "manually maximizing ordinary chat does not expose a graph");
              dialog.querySelector("[data-query-close]").click();
              await tick();
              launcher.click();
              await tick();
              check(!dialog.dataset.layout && dialog.matches(":modal"), "reopening returns to the side panel");
              expand.click();
              toggle.click();
              conversations.querySelector('[data-conversation-id="older"]').click();
              await tick();
              toggle.click();
              check(question.maxLength===750,"the composer uses the configured maximum");
              question.value=draft;
              question.dispatchEvent(new Event("input"));
              history.replaceState({...history.state, proofPhase:"expanded"}, "");
              location.reload();
              return;
            }
            if (phase==="expanded") {
              check(dialog.open && dialog.dataset.layout==="expanded" && conversations.hidden &&
                    expand.getAttribute("aria-label")==="Restore side panel" &&
                    restoreRequests[0]==="older" &&
                    conversations.querySelector('[data-conversation-id="older"][aria-current=true]'),
                    "reload restores the maximized chat, collapsed history and selected conversation");
              check(question.value===draft && question.maxLength===10 && send.disabled &&
                    question.getAttribute("aria-invalid")==="true",
                    "reload preserves the full unsent draft and blocks sending when the configured limit shrank");
              question.value="Short";
              question.dispatchEvent(new Event("input"));
              check(!send.disabled && !question.hasAttribute("aria-invalid"),"editing to fit the new limit enables Send");
              expand.click();
              toggle.click();
              history.replaceState({...history.state, proofPhase:"compact"}, "");
              location.reload();
              return;
            }
            if (phase==="compact") {
              check(dialog.open && !dialog.dataset.layout && !conversations.hidden && question.value==="Short" &&
                    expand.getAttribute("aria-label")==="Maximize AI Assistant",
                    "reload also restores the side panel with its history open");
              dialog.querySelector("[data-query-close]").click();
              history.replaceState({...history.state, proofPhase:"minimized"}, "");
              location.reload();
              return;
            }
            check(!dialog.open && !restoreRequests.length, "reload leaves a minimized assistant closed");
            launcher.click();
            expand.click();
            const navigationLink = document.querySelector("#t_Body_nav a");
            navigationLink.focus();
            check(dialog.open && !dialog.matches(":modal") && document.activeElement === navigationLink,
                  "the navigation link can receive focus before leaving the maximized assistant");
            navigationLink.click();
          } catch (error) { document.body.dataset.outcome = error.message; }
        }, 30);
        """
        self.run_controls((), harness, '<nav id="t_Body_nav"><a href="?assistantNav=1">Monitoring</a></nav>'
                          + query_launcher_markup(), reduced_motion=True)

    def test_vision_preview_matches_select_ai_typography(self):
        styles = []
        for name in ("p00010-settings", "p00012-query-settings"):
            source = (APP / f"pages/{name}.apx").read_text(encoding="utf8")
            styles.append(re.search(r"```css\n(.*?)\n\s*```", source, re.S)[1])
        styles.append(".inv-vision-settings { font-size: .875rem; line-height: 1.5; }")
        self.run_controls(("00010", "00012"), """
          const measure = id => {
            const preview = document.getElementById(id);
            preview.innerHTML = "<h2>Title</h2><p>Text</p><h2>List</h2><ul><li>A</li><li>B</li></ul>";
            return Array.from(preview.querySelectorAll("*"), node => {
              const s = getComputedStyle(node);
              return [s.fontSize, s.lineHeight, s.fontWeight, s.margin, s.padding];
            });
          };
          const region = document.createElement("section");
          region.className = "t-Region";
          region.append(document.querySelector(".inv-vision-settings"));
          document.body.append(region);
          const frame = getComputedStyle(region);
          if (frame.borderTopLeftRadius!=="12px" || frame.borderTopRightRadius!=="12px" || frame.overflow!=="clip") {
            document.body.dataset.outcome = "Vision region must clip both header corners";
          }
          const preview = document.createElement("div");
          preview.id = "inv-query-preview";
          preview.className = "inv-query-markdown inv-scroll-frame";
          document.body.append(preview);
          const reference = measure("inv-query-preview");
          const vision = measure("inv-vision-preview");
          document.body.dataset.outcome ||= reference[1][0] === "16px" &&
            JSON.stringify(vision) === JSON.stringify(reference) ? "pass" : "Preview typography differs";
        """, "<style>" + "\n".join(styles) + "</style>")

    def test_vision_settings_preview_the_actual_model_rules_and_save_only_preferences(self):
        from extractor.vision import _chat_request

        source = (APP / "pages/p00010-settings.apx").read_text(encoding="utf8")
        script = re.search(r"```javascript\n(.*?)\n\s*```", source, re.S)[1]
        css = re.search(r"```css\n(.*?)\n\s*```", source, re.S)[1]
        rules = _chat_request("cohere.test", [], b"", None).messages[0].content[0].text
        self.assertEqual(rules, _chat_request("google.test", [], b"", None).messages[0].content[0].text)
        setup = "const rules=" + json.dumps(rules) + ";\n" + """
        const saves=[], previews=[];
        const settings={model:"cohere.test-vision", prompt:null};
        window.apex={server:{process:async (name,args)=>{
          if (name==="READ_VISION_SETTINGS") return settings;
          if (name==="READ_VISION_MODELS") return {models:[]};
          if (name==="PREVIEW_VISION_MARKDOWN") {
            previews.push(args.x01);
            return {html:args.x01===rules ? "<p>"+rules+"</p>" : '<h2 id="unsafe">Date</h2><img onerror="alert(1)">'};
          }
          if (name!=="SAVE_VISION_SETTINGS") throw Error(name);
          saves.push(args);
          return {saved:true,settings:{...settings,prompt:args.x03 || null}};
        }},message:{showPageSuccess(){}}};
        """
        checks = """
        setTimeout(async () => {
          try {
            const get=id=>document.getElementById("inv-vision-"+id);
            const prompt=get("prompt"), preview=get("preview"), count=get("prompt-count");
            const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
            const check=(condition,message)=>{if(!condition) throw Error(message)};
            const save=async ()=>{
              document.querySelector(".inv-vision-save").click();
              document.querySelector(".inv-vision-settings dialog [data-confirm]").click();
              await tick();
            };
            check(!get("prompt-help") && prompt.getAttribute("aria-describedby")==="inv-vision-prompt-count" &&
                  rules.startsWith("## Objetivo") && rules.includes("## Lectura de campos") && rules.includes("## Respuesta") &&
                  rules.includes('"evidence"'), "Spanish Markdown matches the vision contract without obsolete help");
            check(previews[0]===rules && preview.textContent===rules && !preview.hidden &&
                  prompt.hidden && prompt.value===rules && count.textContent===rules.length+" / 1000",
                  "the empty setting shows the exact vision system rules and their character count");
            await save();
            check(saves[0].x03==="" && prompt.value===rules,"saving only the model never duplicates the rules");
            get("edit-button").click();
            check(document.activeElement===prompt && preview.hidden && !prompt.hidden,"focus editable instructions");
            const draft="## Date\\n\\nUse the **printed date**.";
            prompt.value=draft;
            prompt.dispatchEvent(new Event("input",{bubbles:true}));
            check(count.textContent===draft.length+" / 1000","the counter follows the current Markdown");
            prompt.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape"}));
            await tick();
            check(document.activeElement===preview && preview.querySelector("h2").textContent==="Date" &&
                  !preview.querySelector("img,[id]") && saves.length===1,"preview allows only safe formatting and never saves");
            await save();
            check(saves[1].x03===draft && prompt.value===draft && !preview.hidden,"preserve custom instructions");
            preview.click();
            prompt.value="";
            prompt.dispatchEvent(new Event("input",{bubbles:true}));
            get("preview-button").click();
            await tick();
            check(preview.textContent===rules && count.textContent===rules.length+" / 1000",
                  "clearing a draft previews the restored default and its character count");
            await save();
            check(saves[2].x03==="" && prompt.value===rules,"clear a preference without overriding the model rules");
            get("edit-button").click();
            prompt.value+= "\\n\\n"+draft;
            prompt.dispatchEvent(new Event("input",{bubbles:true}));
            await save();
            check(saves[3].x03===draft && prompt.value===draft,"appending a preference does not duplicate the system rules");
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        }, 40);
        """
        self.run_controls(("00010",), setup + script + checks,
                          f'<style>{css}</style><button class="inv-vision-save">Save</button>')

    def test_vision_settings_keep_saved_model_when_catalog_is_unavailable(self):
        source = (APP / "pages/p00010-settings.apx").read_text(encoding="utf8")
        script = re.search(r"```javascript\n(.*?)\n\s*```", source, re.S)[1]
        setup = """
        const kept = "cohere.test-vision";
        let read = 0, catalogRequests = 0, success = 0, attempts = 0, submitted;
        window.apex = {server:{process:async (name,args) => {
          if (name === "READ_VISION_SETTINGS") {
            read++;
            return {model:kept, prompt:"Prefer the printed invoice date."};
          }
          if (name === "READ_VISION_MODELS") {
            catalogRequests++;
            throw Error("discovery unavailable");
          }
          if (name === "PREVIEW_VISION_MARKDOWN") return {html:args.x01};
          submitted=args;
          if (++attempts===1) return {saved:false,message:"The change could not be saved."};
          return {saved:true,settings:{model:kept,prompt:"Use the printed date."}};
        }}, message:{showPageSuccess:() => success++}};
        """
        checks = """
        setTimeout(async () => {
          try {
            const model=document.querySelector("#inv-vision-model");
            if (document.querySelector("#inv-vision-enabled")) throw Error("obsolete vision switch");
            const prompt=document.querySelector("#inv-vision-prompt");
            const save=document.querySelector(".inv-vision-save");
            const dialog=document.querySelector(".inv-vision-settings dialog");
            const status=document.querySelector("#inv-vision-status");
            const nextTick=()=>new Promise(r=>setTimeout(r,0));
            const confirmSave=()=>{save.click();dialog.querySelector("[data-confirm]").click();};
            const check=(condition, message)=>{if(!condition) throw Error(message);};
            check(read===1 && catalogRequests===1,"the saved settings and model catalog load independently");
            check(model.value===kept && !save.disabled,"restore the model even when discovery fails");
            check(document.querySelector(".inv-vision-settings").textContent.includes("catalog is unavailable"),
                  "catalog error stays visible while the stored model remains selected");
            check(prompt.value==="Prefer the printed invoice date." && !prompt.disabled && prompt.maxLength===1000,
                  "the editable prompt also loads independently of the catalog");
            prompt.value="Use the printed date.";
            confirmSave();
            await nextTick();
            check(submitted.x01===kept && submitted.x02==="" && submitted.x03===prompt.value,
                  "editing the prompt leaves the saved model selected");
            check(status.textContent==="The change could not be saved." && success===0,
                  "a rejected save surfaces the error without a success notice");
            confirmSave();
            await nextTick();
            check(success===1 && model.value===kept && prompt.value==="Use the printed date.",
                  "a successful save applies the canonical settings returned by the database");
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        }, 40);
        """
        self.run_controls(("00010",), setup + script + checks, '<button class="inv-vision-save">Save</button>')

    def test_vision_settings_require_confirmation_to_enable_gemini(self):
        source = (APP / "pages/p00010-settings.apx").read_text(encoding="utf8")
        self.assertRegex(source, r"(?m)^\s*label: Save$")
        script = re.search(r"```javascript\n(.*?)\n\s*```", source, re.S)[1]
        setup = """
        const proxy = "google.gemini-2.5-flash", hosted = "cohere.test-vision", other = "xai.test-vision";
        let saved, success = 0;
        window.apex = {server:{process:async (name, args) => {
          if (name === "READ_VISION_SETTINGS") {
            return {model:null, prompt:null};
          }
          if (name === "READ_VISION_MODELS") {
            return {models:[{id:proxy,access:"PROXY"},{id:hosted,access:"HOSTED"},{id:other,access:"PROXY"}]};
          }
          if (name === "PREVIEW_VISION_MARKDOWN") return {html:args.x01};
          saved=args;
          return {saved:true, settings:{model:args.x01, prompt:null}};
        }}, message:{showPageSuccess:() => success++}};
        """
        checks = """
        setTimeout(async () => {
          try {
            const model=document.querySelector("#inv-vision-model");
            if (document.querySelector("#inv-vision-enabled")) throw Error("obsolete vision switch");
            const check=(condition, message)=>{if(!condition) throw Error(message);};
            const save = document.querySelector(".inv-vision-save");
            check(model.value==="" && !model.disabled, "require an explicit model selection");
            check([...model.options].map(option=>option.textContent).join("|")===`Choose a model|${proxy}|${hosted}|${other}`,"model labels use model names only");
            const dialog=document.querySelector(".inv-vision-settings dialog");
            const label=model.closest("label");
            check(label.querySelector("span").textContent==="Vision model" &&
                getComputedStyle(label).borderTopStyle==="solid" && getComputedStyle(model).borderTopWidth==="0px",
                "model uses the shared inset field label");
            check(!document.querySelector(".inv-vision-settings").textContent.includes("OCI region"),"remove region and date");
            const choose=value=>{model.value=value;model.dispatchEvent(new Event("change"));};
            choose("");
            save.click();
            check(!dialog.open && !saved,"require a model at Save, keeping the model selector usable");
            choose(other);
            save.click();
            check(!dialog.open && !saved,"unsupported models cannot enable inference");
            choose(proxy);
            save.click();
            check(dialog.open && dialog.textContent.includes("Google") && !saved,"confirm Google processing before saving");
            dialog.querySelector("[data-cancel]").click();
            check(!dialog.open && !saved,"cancel leaves the choice unsaved");
            save.click();
            dialog.querySelector("[data-confirm]").click();
            await new Promise(r => setTimeout(r, 0));
            check(saved.x01===proxy && saved.x02==="Y" && success===1,"save confirmation");
            check(!document.querySelector("#inv-vision-status").textContent,"no regional notice when selecting the model");
            save.click();
            check(dialog.open && success===1,"saving settings still requires confirmation");
            dialog.querySelector("[data-confirm]").click();
            await new Promise(r => setTimeout(r, 0));
            check(saved.x01===proxy && saved.x02==="" && success===2,"save already approved model without another Google approval");
            document.body.dataset.outcome="pass";
          } catch(e) {document.body.dataset.outcome=e.message;}
        }, 10);
        """
        self.run_controls(("00010",), setup + script + checks, '<button class="inv-vision-save">Save</button>')

    def test_template_round_trip_and_external_batch_pagination(self):
        list_page = (APP / "pages/p00004-plantillas.apx").read_text(encoding="utf8")
        self.assertRegex(list_page, r"(?s)button add_template.*?hot: true.*?redirectThisApp.*?page: 11")
        self.assertRegex(list_page, r"(?s)button import_template.*?hot: true")
        self.assertNotIn('id="inv-template-detail"', list_page)
        editor_page = (APP / "pages/p00011-template-fields.apx").read_text(encoding="utf8")
        editor_css = editor_page.split("```css", 1)[1].split("```", 1)[0]

        harness = """
        const check = (test, text) => { if (!test) throw Error(text); };
        const nextTick = () => new Promise(r => setTimeout(r, 10));
        const list = document.getElementById("invoice-editor");
        const editor = document.getElementById("invoice-field-editor");
        const zip = document.getElementById("invoice-monitor");
        const dom = selector => document.querySelector(selector);
        let saved, downloaded, redirected, selected, resolveSave, removed, pages = [];
        const creates = [], successes = [];
        let dismissPreferences;
        const nativeMessage = document.createElement("div");
        nativeMessage.id = "t_Alert_Success";
        document.body.append(nativeMessage);
        const templates = [
          {id:"1",name:catalog.name,prefix:"source/billing/",count:12,editUrl:"?p11_template=1&cs=fixture"},
          {id:"2",name:"Contracts",prefix:"source/contracts/",count:0,direct_mode:"segments",editUrl:"?p11_template=2&cs=fixture"}
        ];
        Object.assign(catalog.fields[0], {json_path:'$."Order ID"', json_type:"string"});
        window.apex = {navigation:{redirect:url=>{redirected=url;}},
          message:{
            setDismissPreferences: options => { dismissPreferences=options; },
            showPageSuccess: text => { successes.push(text); nativeMessage.textContent=text; }
          },
          server:{process:async (name, data) => {
          if (name === "ABRIR") {
            if (data.x01 === "1") return {definition:JSON.stringify({...catalog, version:3})};
            return {templates:removed ? [] : templates,createUrl:"?page=11"};
          }
          if (name === "DELETE_TEMPLATE") { removed=data.x01; return {removed:true}; }
          if (name === "GUARDAR") {
            creates.push(data.x01);
            saved=JSON.parse(data.f01.join(""));
            if (creates.length===1) await new Promise(resolve=>{resolveSave=resolve;});
            return {id:"2",editUrl:"?p11_template=2&cs=fixture"};
          }
          if (name === "RECIENTES") return {batches:[{BATCH_ID:27,OBJECT_KEY:"entrada/externo.zip"}]};
          if (name === "ESTADO") {
            if (data.x01) selected=data.x01;
            if (!selected) return {};
            const offset=Number(data.x02); pages.push(offset);
            return {tracking:"entrada/externo.zip",items:[{BATCH_ID:27,STATE:"DONE",PROCESSED_DOCS:21,ETA_SECONDS:0}],
                    documentCount:21,documents:[{MEMBER_NAME:"documento-"+offset,STATE:"DONE"}]};
          }
          throw Error(name);
        }}};
        HTMLAnchorElement.prototype.click=function() {downloaded=this.href;};
        (async()=>{
          await InvoiceEditor.start(); InvoiceMonitor.start();
          const existing=dom("#inv-template-list tr");
          const typeTags=list.querySelectorAll("#inv-template-list td:nth-child(3) .inv-template-badge");
          check([...list.querySelectorAll(".inv-template-grid th")].map(th=>th.textContent).join("|")===
                "#|Template|Template type|Source prefix|Fields|Status|Actions" &&
                typeTags.length===2 && typeTags[0].textContent==="Extract" && typeTags[1].textContent==="Document" &&
                existing.cells[3].textContent===templates[0].prefix && existing.cells[4].textContent==="12",
                "the template type follows its name and missing modes default to Extract");
          const edit=existing.querySelector('a[aria-label^="Edit fields"]');
          check(edit.getAttribute("href")==="?p11_template=1&cs=fixture" && edit.querySelector("svg") &&
                !existing.querySelector('a[aria-label^="View fields"]') && !list.querySelector("#inv-template-detail"),
                "the pencil points to the separate editor");
          existing.querySelector('button[aria-label^="Download JSON"]').click(); await nextTick();
          const exported=await (await fetch(downloaded)).json();
          check(exported.name===catalog.name && !Object.hasOwn(exported,"version"),"download saved template");
          const trash=existing.querySelector('button[aria-label^="Delete template"]');
          const confirmDelete=dom("#inv-template-delete");
          check(trash===existing.querySelector("td:last-child").lastElementChild, "template delete is the rightmost action");
          trash.click();
          check(confirmDelete.open && confirmDelete.textContent.includes(catalog.name) &&
                confirmDelete.querySelector("[data-confirm]").textContent === "Delete", "confirm the selected template with Delete");
          const cancelDelete=confirmDelete.querySelector("[data-cancel]");
          check(document.activeElement===cancelDelete && getComputedStyle(cancelDelete).borderWidth==="0px" &&
                getComputedStyle(cancelDelete).boxShadow==="none","Cancel retains focus without the blue border");
          cancelDelete.click();
          check(!confirmDelete.open && !removed,"cancel leaves the template active");
          trash.click();
          confirmDelete.querySelector("[data-confirm]").click();
          await nextTick();
          check(removed==="1" && !confirmDelete.open && list.textContent.includes("No templates have been saved."),
                "confirmed deletion reloads the list");
          const alertBox=nativeMessage.getBoundingClientRect();
          check(successes.join("|")==="Template deleted." && !dom("#inv-message").textContent &&
                dismissPreferences?.dismissPageSuccess===true && dismissPreferences.dismissPageSuccessDuration===3000 &&
                getComputedStyle(nativeMessage).position==="fixed" && alertBox.top<100 &&
                alertBox.right>innerWidth-40 && alertBox.right<=innerWidth,
                "APEX displays a dismissible success notice at the upper-right for three seconds");
          check(exported.fields[0].json_path==='$."Order ID"' && exported.fields[0].json_type==="string",
                "download retains the JSON mapping");
          const legacy=structuredClone(exported);
          legacy.fields.find(field=>field.key==="cufe").applicability="conditional";
          const importFile=async definition=>{
            const transfer=new DataTransfer();
            transfer.items.add(new File([JSON.stringify(definition)],"plantilla.json",{type:"application/json"}));
            const input=dom("#inv-json-file"); input.files=transfer.files; input.dispatchEvent(new Event("change"));
            for(let i=0; i<100 && dom(".inv-template-import").disabled; i++) await nextTick();
          };
          const badType=structuredClone(legacy);
          badType.fields[0].json_type="object";
          await importFile(badType);
          check(!redirected && dom("#inv-message").textContent.includes("JSON type"), "reject unsupported JSON types");
          const metadata={key:"order",label:"Order",type:"string",applicability:"optional",
                          field_source:"metadata",json_path:"$.order",json_type:"string"};
          await importFile({...legacy,fields:[{...legacy.fields[0],field_source:"extraction"}]});
          check(!redirected && dom("#inv-message").textContent.includes("JSON path"),"reject an explicit extraction path");
          for (const invalid of [{...metadata,field_source:"other"}, {...metadata,labels:["Order"]},
                                 {...metadata,json_path:undefined}]) {
            await importFile({...legacy,fields:[legacy.fields[0],invalid]});
            check(!redirected && dom("#inv-message").classList.contains("inv-error"),"reject invalid source or mapping");
          }
          await importFile({...legacy,fields:[metadata]});
          check(!redirected && dom("#inv-message").textContent.includes("Extraction"),"require an extraction field");
          legacy.fields[2]=metadata;
          await importFile({...legacy,name:"Imported catalog",version:9});
          check(redirected?.startsWith("?page=11#import="),"import navigates with one-time draft");
          const hash=new URL(redirected, location.href).hash;
          const key="invoice-template-import:"+new URLSearchParams(hash.slice(1)).get("import");
          history.replaceState(null, "", hash);
          list.remove();
          await InvoiceEditor.start();
          const groups=()=>editor.querySelectorAll("#inv-fields details[data-field]");
          const label=()=>groups()[0].querySelector("input");
          check(!dom("#inv-template-detail").hidden && dom("#inv-name").value==="Imported catalog" &&
                document.activeElement===dom("#inv-name") && groups().length===12 && !sessionStorage.getItem(key),
                "import draft populates the separate editor once");
          const fieldAction=(index,selector)=>groups()[index].parentElement.querySelector(selector);
          const badges=()=>Array.from(groups(), group=>group.querySelector("summary .inv-field-applicability"));
          const sourceBadge=index=>groups()[index].querySelector("summary .inv-field-source");
          check([...groups()].every((group,index)=>badges()[index].nextElementSibling===sourceBadge(index) &&
                sourceBadge(index).textContent===group.querySelectorAll("select")[2].selectedOptions[0].text) &&
                sourceBadge(2).textContent==="Metadata" && sourceBadge(0).textContent==="Extraction",
                "each summary shows its selected source next to applicability");
          const captions={required:"Required",optional:"Optional"};
          check(new Set(badges().map(badge=>badge.dataset.applicability)).size===2 &&
                badges().every(badge=>badge.textContent===captions[badge.dataset.applicability]),
                "collapsed and expanded fields show only required and optional");
          const cufeIndex=catalog.fields.findIndex(field=>field.key==="cufe");
          const cufeApplicability=groups()[cufeIndex].querySelectorAll("select")[1];
          check(badges()[cufeIndex].textContent==="Optional" && cufeApplicability.value==="optional" &&
                Array.from(cufeApplicability.options, option=>option.value).join() === "required,optional",
                "a legacy conditional field opens as optional with only two choices");
          const applicability=groups()[0].querySelectorAll("select")[1];
          const originalApplicability=applicability.value;
          applicability.value=originalApplicability==="required" ? "optional" : "required";
          applicability.dispatchEvent(new Event("change"));
          check(badges()[0].textContent===captions[applicability.value] &&
                badges()[0].dataset.applicability===applicability.value,
                "editing applicability updates its badge immediately");
          applicability.value=originalApplicability;
          applicability.dispatchEvent(new Event("change"));
          const editIcon=fieldAction(1,".inv-field-edit"), saveIcon=fieldAction(0,".inv-field-save");
          for (const [i, action] of [saveIcon, editIcon].entries()) {
            const [badge, source, remove, icon] = [badges()[i], sourceBadge(i), fieldAction(i, ".inv-field-remove"), action]
              .map(el=>el.getBoundingClientRect());
            const gap=icon.left-remove.right;
            check(badge.height>0 && badge.height===source.height && source.height===remove.height && remove.height===icon.height &&
                  gap>0 && Math.abs(source.left-badge.right-gap)<1 && Math.abs(remove.left-source.right-gap)<1,
                  "both badges and visible field buttons have matching heights and spacing");
          }
          check(editIcon.querySelector('svg[aria-hidden="true"]') && saveIcon.querySelector('svg[aria-hidden="true"]') &&
                !editIcon.textContent.trim() && !saveIcon.textContent.trim() &&
                editIcon.getAttribute("aria-label")==="Edit field 2" &&
                saveIcon.getAttribute("aria-label")==="Save template from field 1" &&
                getComputedStyle(fieldAction(0,".inv-field-edit")).display==="none" &&
                getComputedStyle(fieldAction(1,".inv-field-save")).display==="none",
                "field edit and save use named SVG buttons in their respective states");
          check(groups()[0].open && !groups()[1].open && groups()[0].querySelectorAll("label").length===7 &&
                groups()[0].querySelector("textarea").rows===3 && fieldAction(0,".inv-field-remove svg") &&
                groups()[0].querySelector(".inv-field-number").textContent==="#1",
                "each field has labeled form controls and a remove icon");
          check(groups()[2].querySelector(".inv-json-path input").value==="$.order" &&
                groups()[2].querySelector(".inv-json-type select").value==="string" &&
                !groups()[2].querySelector("textarea"), "import restores the metadata controls");
          const grid=groups()[0].querySelector(".inv-template-field-controls");
          const [descriptionBox, labelsBox]=[...grid.querySelectorAll("textarea")].map(control=>control.getBoundingClientRect());
          const inset=Array.from(grid.querySelectorAll("label.inv-inset-label"));
          check(inset.map(label=>label.querySelector("span").textContent).join("|")===
                "Field label|Field key|Type|Applicability|Source|Description|Matching labels" &&
                inset.every(label=>label.control && getComputedStyle(label.control).borderTopWidth==="0px") &&
                inset.slice(0,5).every(label=>label.offsetHeight===dom("#inv-name").closest("label").offsetHeight),
                "all extraction controls use inset labels");
          const source=inset[4].control;
          check(source.value==="extraction" && Array.from(source.options, option=>option.text).join()==="Extraction,Metadata" &&
                !grid.querySelector(".inv-json-path"), "legacy comparisons default to extraction");
          source.value="metadata"; source.dispatchEvent(new Event("change"));
          check(sourceBadge(0).textContent==="Metadata" && sourceBadge(0).dataset.source==="metadata" &&
                badges()[0].textContent===captions[originalApplicability], "switching source updates only the source badge");
          check(!grid.querySelector("textarea") && grid.querySelector(".inv-json-path input").value==='$."Order ID"' &&
                grid.querySelector(".inv-json-type select").value==="string" &&
                [...grid.querySelectorAll("label")].every(label=>label.classList.contains("inv-inset-label") &&
                  label.offsetHeight===inset[0].offsetHeight && getComputedStyle(label.control).borderTopWidth==="0px"),
                "metadata inherits the legacy mapping and uses inset labels");
          source.value="extraction"; source.dispatchEvent(new Event("change"));
          check(sourceBadge(0).textContent==="Extraction" && sourceBadge(0).dataset.source==="extraction",
                "switching back restores the Extraction badge");
          const mode=dom("#inv-direct-mode");
          for (const value of ["segments","fields"]) {
            mode.value=value;
            mode.dispatchEvent(new Event("change"));
            check(dom("#inv-fields-title").textContent==="Fields", "field heading stays consistent across processing modes");
          }
          const typeBox=inset[2].getBoundingClientRect();
          const applicabilityBox=inset[3].getBoundingClientRect(), sourceBox=inset[4].getBoundingClientRect();
          check(getComputedStyle(grid).gridTemplateColumns.split(" ").length===5 &&
                sourceBox.left>applicabilityBox.right && sourceBox.top===applicabilityBox.top &&
                Math.abs(descriptionBox.right-typeBox.right)<2 && Math.abs(labelsBox.left-applicabilityBox.left)<2 &&
                getComputedStyle(dom("#inv-fields")).overflowY==="auto" &&
                dom("#inv-fields").scrollHeight>dom("#inv-fields").clientHeight &&
                groups()[0].querySelector("textarea").getBoundingClientRect().height>=80,"wide form uses multiple columns and internal scrolling");
          const templateName=dom("#inv-name");
          check(getComputedStyle(editor).maxWidth==="none" &&
                dom("#inv-template-detail").getBoundingClientRect().width===editor.getBoundingClientRect().width &&
                templateName.closest("label").querySelector("span").textContent==="Template name" &&
                getComputedStyle(templateName).borderTopWidth==="0px", "template form fills the editor and keeps the label inside the control");
          editor.style.inlineSize="22rem";
          check(getComputedStyle(grid).gridTemplateColumns.split(" ").length===1 && grid.scrollWidth<=grid.clientWidth,
                "narrow forms stack without horizontal overflow");
          check(badges().every((badge,index)=>{
            const tag=badge.getBoundingClientRect(), source=sourceBadge(index).getBoundingClientRect();
            const remove=fieldAction(index,".inv-field-remove").getBoundingClientRect();
            const action=fieldAction(index,groups()[index].open?".inv-field-save":".inv-field-edit").getBoundingClientRect();
            return tag.top===source.top && source.top===remove.top && tag.height===remove.height && action.height===tag.height &&
                   tag.right<source.left && source.right<remove.left &&
                   Math.abs((remove.left-source.right)-(action.left-remove.right))<1;
          }), "both badges align with evenly spaced buttons even at narrow widths");
          editor.style.inlineSize="";
          const toggle=dom("#inv-toggle-fields");
          toggle.click();
          check([...groups()].every(group=>group.open) && toggle.getAttribute("aria-expanded")==="true", "expand every field");
          toggle.click();
          check([...groups()].every(group=>!group.open), "collapse every field");
          const fieldList=dom("#inv-fields"), lastField=groups()[groups().length-1], lastSummary=lastField.querySelector("summary");
          const reduced=matchMedia("(prefers-reduced-motion: reduce)").matches;
          const canAnimate=CSS.supports("selector(details::details-content)") && !reduced;
          const fieldTransitions=()=>fieldList.getAnimations({subtree:true})
            .filter(animation=>animation.transitionProperty==="grid-template-rows");
          check(getComputedStyle(fieldList).scrollBehavior===(reduced ? "auto" : "smooth"), "scroll follows the motion preference");
          fieldList.style.scrollBehavior="auto";
          fieldList.style.maxBlockSize="26rem";
          for (const animation of fieldTransitions()) animation.finish();
          fieldList.scrollTop=fieldList.scrollHeight;
          await nextTick();
          const beforeExpand=fieldList.scrollTop, pageTop=window.scrollY;
          lastSummary.click();
          const opening=fieldTransitions();
          check(Boolean(opening.length)===canAnimate, "opening respects the motion preference");
          for (const animation of opening) animation.finish();
          await nextTick();
          check(lastField.open && fieldList.scrollTop>beforeExpand && window.scrollY===pageTop &&
                lastField.getBoundingClientRect().bottom<=fieldList.getBoundingClientRect().bottom,
                "opening the last field reveals its form within the internal list");
          lastSummary.click();
          const closing=fieldTransitions();
          check(!lastField.open && Boolean(closing.length)===canAnimate, "closing respects the motion preference");
          for (const animation of closing) animation.finish();
          fieldList.style.maxBlockSize="";
          fieldList.style.scrollBehavior="";
          fieldAction(0,".inv-field-edit").click();
          fieldAction(1,".inv-field-edit").click();
          check(!groups()[0].open && groups()[1].open, "opening one field folds the other");
          dom("#inv-add").click();
          check(groups().length===13 && groups()[12].open && !groups()[1].open &&
                document.activeElement===groups()[12].querySelector("input"),"add focuses the expanded form");
          fieldAction(12,".inv-field-remove").click();
          const deleteField=dom("#inv-field-delete");
          check(deleteField.open && deleteField.querySelector("[data-field-name]").textContent==="New field" && groups().length===13,
                "the trash names the field and asks before altering the draft");
          deleteField.querySelector("[data-cancel]").click();
          check(!deleteField.open && groups().length===13 && groups()[12].open,"cancel keeps the field and its open panel");
          fieldAction(12,".inv-field-remove").click();
          deleteField.querySelector("[data-confirm]").click();
          check(!deleteField.open && groups().length===12 && !groups()[0].open && !creates.length,"delete removes only the draft field");
          fieldAction(0,".inv-field-edit").click();
          label().value="Campo editado"; label().dispatchEvent(new Event("input",{bubbles:true}));
          const description=groups()[0].querySelector("textarea");
          description.value="Identificador del emisor, en el encabezado";
          description.dispatchEvent(new Event("input",{bubbles:true}));
          check(groups()[0].querySelector("summary").textContent===`#1 Campo editado ${captions[originalApplicability]} Extraction`,
                "summary retains its number, applicability and source when the label changes");
          fieldAction(0,".inv-field-save").click();
          check(dom(".inv-template-save").disabled, "field save locks the header save while pending");
          check(!Object.hasOwn(saved,"version") && saved.name==="Imported catalog" && creates[0]==="",
                "import creates a template without a previous version");
          check(saved.fields[0].definition==="Identificador del emisor, en el encabezado" &&
                saved.fields[1].definition===catalog.fields[1].definition,"save and preserve descriptions");
          check(saved.fields.find(field=>field.key==="cufe").applicability==="optional",
                "the imported legacy field is saved as optional");
          check(saved.fields[0].json_path==='$."Order ID"' && saved.fields[0].json_type==="string" &&
                saved.fields[0].source===catalog.fields[0].source && !Object.hasOwn(saved.fields[0],"field_source") &&
                saved.fields[2].field_source==="metadata" && saved.fields[2].json_path==="$.order",
                "editing other fields preserves the imported mapping");
          label().value="Edición posterior"; label().dispatchEvent(new Event("input",{bubbles:true}));
          resolveSave(); await nextTick();
          check(label().value==="Edición posterior" && dom("#inv-message").textContent.includes("unsaved") &&
                location.search==="?p11_template=2&cs=fixture","save preserves edits made in flight");
          dom(".inv-template-save").click(); await nextTick();
          check(creates[1]==="2" && saved.fields[0].label==="Edición posterior" &&
                successes.join("|")==="Template deleted.|Template saved.|Template updated." &&
                !dom("#inv-message").textContent && dom(".inv-template-save").disabled &&
                fieldAction(0,".inv-field-save").disabled,"save targets the returned version and disarms both save controls");
          const batchSearch=zip.querySelector(".inv-filter");
          batchSearch.value="EXT"; batchSearch.dispatchEvent(new Event("input"));
          await new Promise(resolve=>setTimeout(resolve,240));
          const batchMatch=zip.querySelector(".inv-batch-matches mark");
          check(batchMatch?.textContent==="ext","batch finder highlights the literal match");
          batchMatch.closest("button").click();
          await nextTick(); check(selected==="27" && zip.querySelector(".inv-range").textContent==="1–20 of 21","external selection");
          zip.querySelector(".inv-next").click(); await nextTick();
          check(pages.includes(20) && zip.querySelector(".inv-results").textContent.includes("documento-20"),"next");
          zip.querySelector(".inv-prev").click(); await nextTick();
          check(zip.querySelector(".inv-range").textContent==="1–20 of 21","previous");
          document.body.dataset.outcome="pass";
        })().catch(e=>{document.body.dataset.outcome="failure: "+e.message;});
        """
        for reduced_motion in (False, True):
            with self.subTest(reduced_motion=reduced_motion):
                self.run_controls(("00004", "00011", "00007"), harness,
                                  '<style>.t-Button + .t-Button {margin-inline-start: .25rem;}</style>'
                                  f"<style>{editor_css}</style>"
                                  '<button class="inv-template-import">Import</button>'
                                  '<input type="hidden" id="P11_TEMPLATE"><button class="inv-template-save">Save</button>',
                                  reduced_motion=reduced_motion)

    def test_template_json_mapping_validation_and_clear(self):
        harness = """
        const check = (test, text) => { if (!test) throw Error(text); };
        const saved=[];
        window.apex={server:{process:async (name,data)=>{
          if (name==="ABRIR") return {definition:JSON.stringify(catalog)};
          if (name!=="GUARDAR") throw Error(name);
          saved.push(JSON.parse(data.f01.join("")).fields[0]);
          return {id:"40", editUrl:"?p11_template=40"};
        }}};
        (async()=>{
          await InvoiceEditor.start();
          const field=document.querySelector("#inv-fields details");
          const source=field.querySelectorAll("select")[2];
          const switchSource=value=>{ source.value=value; source.dispatchEvent(new Event("change")); };
          const save=document.querySelector(".inv-template-save");
          check(save.disabled && source.value==="extraction" && !field.querySelector(".inv-json-path"), "legacy default");
          switchSource("metadata");
          const path=document.querySelector(".inv-json-path input");
          const type=document.querySelector(".inv-json-type select");
          const changePath=value=>{ path.value=value; path.dispatchEvent(new Event("input")); };
          const submit=async()=>{ save.click(); await new Promise(resolve=>setTimeout(resolve,0)); };
          check(!save.disabled && path.required && type.disabled && type.value==="any" && !path.value &&
                !field.querySelector("textarea"), "metadata requires a path instead of matching labels");
          check(document.getElementById(path.getAttribute("aria-describedby")).textContent.includes("only mapped"),
                "the path explains the impact on assistant access");
          for (const invalid of ["", " ", "$", "customer.name", '$."name"', "$..name", "$.lines[01]", "$[*].lines[0]",
                                 "$"+".a".repeat(17), '$."'+"é".repeat(255)+'"']) {
            changePath(invalid);
            await submit();
            check(!saved.length && document.querySelector("#inv-message.inv-error")?.textContent.includes("Field 1"),
                  "reject invalid mapping "+invalid);
          }
          changePath("");
          check(!save.disabled && type.disabled, "clearing a path keeps the source change unsaved");
          for (const value of ["$.customer.name", "$[*].id", "$.lines[0].code", "$.lines[*].code"]) {
            changePath(value);
            check(!type.disabled && !save.disabled, "path enables the type and Save");
            await submit();
            check(saved.at(-1)?.json_path===value && saved.at(-1).json_type==="any" && save.disabled &&
                  saved.at(-1).field_source==="metadata" && !Object.hasOwn(saved.at(-1),"labels") &&
                  !Object.hasOwn(saved.at(-1),"definition"),
                  "save JSON path with the default type");
          }
          for (const value of ["number", "boolean"]) {
            type.value=value;
            type.dispatchEvent(new Event("change"));
            await submit();
            check(saved.at(-1).json_type===value && save.disabled, "changing only the type persists");
          }
          changePath("");
          await submit();
          check(!save.disabled && type.disabled && type.value==="any" && saved.at(-1).json_type==="boolean",
                "clearing a required metadata path blocks save");
          switchSource("extraction");
          await submit();
          check(!Object.hasOwn(saved.at(-1),"json_path") && !Object.hasOwn(saved.at(-1),"json_type") &&
                !Object.hasOwn(saved.at(-1),"field_source") && save.disabled &&
                saved.at(-1).definition===catalog.fields[0].definition &&
                saved.at(-1).labels.join()===catalog.fields[0].labels.join(),
                "switching back restores matching labels and removes the metadata mapping");
          document.body.dataset.outcome="pass";
        })().catch(e=>{document.body.dataset.outcome="failure: "+e.message;});
        """
        self.run_controls(("00011",), harness,
                          '<input type="hidden" id="P11_TEMPLATE" value="39"><button class="inv-template-save">Save</button>')

    def test_template_editor_loads_and_saves_the_requested_version(self):
        harness = """
        const editor=document.getElementById("invoice-field-editor");
        const region=document.createElement("div");
        region.className="t-Region";
        region.innerHTML='<h2 class="t-Region-title">Template fields</h2>';
        editor.before(region); region.append(editor);
        const detail=document.getElementById("inv-template-detail");
        const save=document.querySelector(".inv-template-save");
        const redirects=[];
        let resolveOpen, savedWith, savedHash, failSave=false;
        window.apex = {navigation:{redirect:(...args)=>redirects.push(args)},server:{process:async (name, data)=>{
          if (name==="ABRIR" && data.x01==="39") {
            await new Promise(resolve=>{resolveOpen=resolve;});
            return {definition:JSON.stringify(catalog),hash:"original"};
          }
          if (name==="GUARDAR") {
            if (failSave) throw Error("Save failed in the fixture");
            savedWith=data.x01; savedHash=data.x02;
            return {id:"39",hash:"saved",editUrl:"?p11_template=39"};
          }
          throw Error("unexpected template version");
        }}};
        (async()=>{
          const loading=InvoiceEditor.start();
          if (!detail.hidden || !save.disabled) throw Error("save disabled until template loads");
          resolveOpen(); await loading;
          const input=document.getElementById("inv-name");
          const help=detail.querySelector(":scope > p");
          if (!help?.textContent.includes("which fields to extract") || help.nextElementSibling!==input.closest("label"))
              throw Error("field guidance appears above Template name");
          const changeName=value=>{input.value=value;input.dispatchEvent(new Event("input",{bubbles:true}));};
          if (detail.hidden || !save.disabled || input.value!==catalog.name)
              throw Error("load the requested template with Save disabled");
          changeName("Billing edit");
          if (save.disabled) throw Error("a changed name enables Save");
          changeName(catalog.name);
          if (!save.disabled) throw Error("restoring the original name disables Save");
          changeName("Billing saved");
          save.click();
          await new Promise(resolve=>setTimeout(resolve,10));
          if (savedWith!=="39" || savedHash!=="original" || location.search!=="?p11_template=39" || !save.disabled)
              throw Error("save must preserve the template ID and send the loaded definition hash");
          changeName("Billing saved twice");
          save.click();
          await new Promise(resolve=>setTimeout(resolve,10));
          if (savedWith!=="39" || savedHash!=="saved" || !save.disabled)
              throw Error("a second edit must reuse the ID and the latest hash");
          const back=region.querySelector('a[aria-label="Back to Templates"]');
          const dialog=document.getElementById("inv-template-leave");
          back.click();
          if (dialog.open || redirects.length!==1 || redirects[0][0]!==back.href || redirects[0][1]!==true)
              throw Error("a clean editor returns directly to Templates");
          changeName("Billing draft");
          back.click();
          if (!dialog.open || redirects.length!==1) throw Error("the editor confirms before discarding a draft");
          dialog.querySelector("[data-cancel]").click();
          if (dialog.open || input.value!=="Billing draft" || redirects.length!==1)
              throw Error("cancel preserves the draft and stays in the editor");
          back.click(); dialog.querySelector("[data-discard]").click();
          if (dialog.open || redirects.length!==2 || redirects[1][0]!==back.href || redirects[1][1]!==true ||
              !window.dispatchEvent(new Event("beforeunload",{cancelable:true})))
              throw Error("confirmed discard returns without a second warning");
          changeName("Billing to save before leaving");
          failSave=true;
          back.click(); dialog.querySelector("[data-save]").click();
          await new Promise(resolve=>setTimeout(resolve,10));
          if (redirects.length!==2 || save.disabled || !document.getElementById("inv-message").textContent.includes("Save failed"))
              throw Error("a failed Save keeps the draft in the editor");
          failSave=false;
          back.click(); dialog.querySelector("[data-save]").click();
          await new Promise(resolve=>setTimeout(resolve,10));
          if (redirects.length!==3 || redirects[2][0]!==back.href || savedWith!=="39" || !save.disabled)
              throw Error("Save from the confirmation updates the selected template before returning");
          document.body.dataset.outcome="pass";
        })().catch(e=>{document.body.dataset.outcome="failure: "+e.message;});
        """
        self.run_controls(("00011",), harness,
                          '<input type="hidden" id="P11_TEMPLATE" value="39"><button class="inv-template-save">Save</button>')

    def test_pdf_fields_and_ocr_lines_have_separate_clickable_layers(self):
        harness = """
        const data = {tracking:"fixture", templateName:"Invoice Catalog", preview:"#original", items:[{STATE:"DONE",STAGE:"DONE",TEMPLATE_NAME:"Previous catalog"}],
          pages:[{PAGE_NO:1,WIDTH_PX:1200,HEIGHT_PX:900,IMAGE_URL:"data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7",METHOD:"native",FRAGMENT_TOTAL:2,FRAGMENT_SHOWN:2}],
          fields:[{FIELD_KEY:"invoice",LABEL:"Factura",STATUS:"found",NORMALIZED_TEXT:"DEMO",ANCHOR_TEXT:"Raw OCR excerpt",PAGE_NO:1,EVIDENCE_BOX:[.84,.005,.98,.03]},
                  {FIELD_KEY:"missing",LABEL:"Issue date",STATUS:"absent"}],
          lines:[{PAGE_NO:1,FRAGMENT_NO:1,TEXT_VALUE:"Otro texto",EVIDENCE_BOX:"[0.1,0.5,0.2,0.6]"},
                 {PAGE_NO:1,FRAGMENT_NO:2,TEXT_VALUE:"Otra región",EVIDENCE_BOX:"[0.3,0.5,0.4,0.6]"}]};
        for(let i=0;i<30;i++) data.fields.push({FIELD_KEY:"fixture-"+i,LABEL:"Field "+i,NORMALIZED_TEXT:"Value"});
        let notifyUpload, uploadCount=0, tracked;
        const awaitUpload=()=>new Promise(resolve=>{notifyUpload=resolve;});
        // Chromium's virtual-time budget can expire while a native FileReader task is pending.
        window.FileReader=class {
          readAsDataURL(blob) {
            const url=URL.createObjectURL(blob);
            try {
              const request=new XMLHttpRequest();
              request.open("GET",url,false);
              request.overrideMimeType("text/plain; charset=x-user-defined");
              request.send();
              const binary=request.responseText.replace(/[\uF780-\uF7FF]/g, c=>String.fromCharCode(c.charCodeAt(0)&255));
              this.result="data:application/octet-stream;base64,"+btoa(binary);
              this.onload();
            } finally { URL.revokeObjectURL(url); }
          }
        };
        window.apex={
          server:{chunk:text=>text.match(/.{1,8000}/g),process:(name,args,options)=>{
            if(name==="PROBAR") {
              uploadCount++;
              return new Promise((resolve,reject)=>{notifyUpload({args,options,resolve,reject});});
            }
            if(args.x01) tracked=args.x01;
            return Promise.resolve(data);
          }},
          item:id=>({setValue:value=>{document.getElementById(id).value=value;}})
        };
        InvoiceMonitor.start();
        setTimeout(()=>{
          try {
            const toolbar=document.querySelector(".inv-page-controls"), spread=document.querySelector(".inv-split");
            const docTitle=spread.querySelector("#inv-documento"), fieldsTitle=spread.querySelector("#inv-campos");
            const templateTitle=document.querySelector(".inv-template-heading");
            const filter=document.querySelector(".inv-field-filter");
            const fieldName=document.querySelector(".inv-field-name");
            if(templateTitle.hidden || templateTitle.textContent!=="Previous catalog" || !templateTitle.nextElementSibling.matches(".inv-timeline"))
              throw Error("the template used for this extraction appears above the timeline");
            const rem=getComputedStyle(document.documentElement).fontSize;
            if([templateTitle,docTitle,fieldsTitle].some(title=>getComputedStyle(title).fontSize!==rem || getComputedStyle(title).fontWeight!=="650"))
              throw Error("review headings match the region heading typography");
            if(toolbar.closest("section")!==spread.firstElementChild || toolbar.previousElementSibling!==docTitle) throw Error("document title above controls");
            if(Math.abs(docTitle.getBoundingClientRect().top-fieldsTitle.getBoundingClientRect().top)>1) throw Error("matching panel headers");
            if(filter.disabled || filter.getBoundingClientRect().bottom>fieldsTitle.getBoundingClientRect().top ||
               !filter.closest(".t-Region-headerItems--buttons")) throw Error("filter belongs to the page header");
            if(fieldsTitle.textContent!=="Extracted fields (32/1)") throw Error("total and found in heading");
            if(document.querySelector(".inv-open-original")) throw Error("duplicate PDF action");
            const status=document.querySelector(".inv-status");
            if(getComputedStyle(status).position!=="absolute") throw Error("completed status shouldn't occupy a row");
            const image=spread.querySelector("img"), panel=spread.firstElementChild.getBoundingClientRect();
            const documentLoader=spread.querySelector(".inv-document-loader");
            if(documentLoader.dataset.state!=="ready" || image.closest(".inv-preview").inert) throw Error("loaded evidence is revealed");
            if(getComputedStyle(spread).borderTopWidth!=="1px" || parseFloat(getComputedStyle(spread).borderTopLeftRadius)<=0)
              throw Error("the two review panes share a rounded border");
            const page=image.getBoundingClientRect(), resultsPanel=spread.lastElementChild.getBoundingClientRect();
            const resultsArea=spread.querySelector(".inv-results");
            const [found, missing]=resultsArea.querySelectorAll(".inv-match");
            if(Math.abs(found.getBoundingClientRect().width-resultsArea.clientWidth)>1 ||
               Math.abs(missing.getBoundingClientRect().left-resultsArea.getBoundingClientRect().left)>1) throw Error("full-width result rows");
            const foundTag=found.querySelector(".inv-field-status"), missingTag=missing.querySelector(".inv-field-status");
            if(fieldName.disabled || fieldName.options[1].text!=="Factura" ||
               fieldName.getBoundingClientRect().left>=filter.getBoundingClientRect().left) throw Error("field selector at the left");
            if(Math.abs(found.querySelector("h3").offsetHeight-missing.querySelector("h3").offsetHeight)>1) throw Error("even field title sizing");
            if(document.querySelector(".inv-refresh")) throw Error("no PDF refresh button");
            if(foundTag?.textContent!=="Found" || missingTag?.textContent!=="Missing") throw Error("field status tags");
            if(getComputedStyle(foundTag).backgroundColor===getComputedStyle(missingTag).backgroundColor) throw Error("status colors");
            if(getComputedStyle(missing).backgroundColor==="rgba(0, 0, 0, 0)" ||
               getComputedStyle(missing).backgroundColor===getComputedStyle(found).backgroundColor) throw Error("missing row has its own fill");
            if(missingTag.getBoundingClientRect().left<=missing.querySelector("h3").getBoundingClientRect().right) throw Error("status aligned to the right");
            if(missing.querySelector("strong, small, p") || found.querySelector("p") || found.textContent.includes("Raw OCR excerpt"))
              throw Error("redundant field text");
            const valueStyle=getComputedStyle(found.querySelector("strong"));
            if(Math.abs(parseFloat(valueStyle.fontSize) - parseFloat(rem)*.9)>.01 ||
               valueStyle.fontWeight!=="400" || valueStyle.color!=="rgb(0, 0, 0)") throw Error("plain black field values");
            const previewArea=documentLoader.querySelector(".inv-preview");
            if(Math.abs(page.width-previewArea.clientWidth)>1 || getComputedStyle(previewArea).overflowY!=="auto")
              throw Error("the document fits its own scroll pane");
            const docHeader=docTitle.closest("header").getBoundingClientRect().top;
            if(previewArea.scrollHeight>previewArea.clientHeight) {
              previewArea.scrollTop=50;
              if(previewArea.scrollTop<=0 || Math.abs(docTitle.closest("header").getBoundingClientRect().top-docHeader)>1)
                throw Error("the document scrolls below the fixed controls");
              previewArea.scrollTop=0;
            }
            if(getComputedStyle(image.parentElement).boxShadow!=="none") throw Error("document shadow");
            if(Math.abs(resultsPanel.height-panel.height)>1 || resultsArea.scrollHeight<=resultsArea.clientHeight) throw Error("results contained by document height");
            resultsArea.scrollTop=100;
            if(resultsArea.scrollTop!==100) throw Error("results scroll independently");
            resultsArea.scrollTop=0;
            const mask=spread.querySelector(".inv-evidence-mask");
            found.dispatchEvent(new PointerEvent("pointerenter",{pointerType:"mouse"}));
            if(!mask.classList.contains("is-active") || getComputedStyle(mask).clipPath==="none" ||
               getComputedStyle(mask).pointerEvents!=="none" || !spread.querySelector(".inv-box.is-spotlit")) throw Error("hover spotlights the PDF");
            if(!matchMedia("(prefers-reduced-motion: reduce)").matches && getComputedStyle(mask).transitionProperty!=="opacity") throw Error("spotlight cross-fade");
            found.dispatchEvent(new PointerEvent("pointerleave",{pointerType:"mouse"}));
            if(mask.classList.contains("is-active")) throw Error("hover spotlight removed when leaving");
            const field=document.querySelector(".inv-match button"); field.click();
            if(getComputedStyle(field).textDecorationLine!=="none") throw Error("field title not underlined");
            const mark=document.querySelector(".inv-box");
            if(document.activeElement!==mark || mark.getAttribute("aria-pressed")!=="true") throw Error("field to box");
            const caption=spread.querySelector(".inv-spot-label");
            const bounds=mark.parentElement.getBoundingClientRect();
            const label=caption.getBoundingClientRect();
            const style=getComputedStyle(mark);
            if(caption.hidden || caption.textContent!=="1. Factura" ||
               label.left<bounds.left || label.right>bounds.right ||
               label.top<=mark.getBoundingClientRect().bottom) throw Error("top-right caption fits below evidence");
            if(style.borderTopColor!=="rgba(0, 0, 0, 0)" || style.backgroundColor!=="rgba(0, 0, 0, 0)" ||
               style.outlineStyle!=="solid") throw Error("one outline around untinted evidence");
            mark.click(); if(document.activeElement!==field) throw Error("box to field");
            const cleared=()=>!mask.classList.contains("is-active") && caption.hidden &&
              !found.classList.contains("is-selected") && mark.getAttribute("aria-pressed")==="false" &&
              field.getAttribute("aria-pressed")==="false";
            document.body.click();
            if(!cleared()) throw Error("clicking outside the sheet clears the active evidence");
            field.click(); image.click();
            if(!cleared()) throw Error("clicking the unmarked sheet clears the active evidence");
            field.click(); mark.dispatchEvent(new KeyboardEvent("keydown", {bubbles:true,key:"Escape"}));
            if(!cleared() || document.activeElement!==mark) throw Error("Escape clears the active evidence and retains focus");
            const pick=status=>{filter.value=status; filter.dispatchEvent(new Event("change"));};
            pick("absent");
            if(spread.querySelector("img")!==image || documentLoader.dataset.state!=="ready") throw Error("filter changes keep the loaded document");
            if(resultsArea.querySelectorAll(".inv-match").length!==1 || !resultsArea.textContent.includes("Issue date") ||
               spread.querySelector(".inv-box")) throw Error("filter missing fields and marks");
            if(fieldsTitle.textContent!=="Extracted fields (32/1)") throw Error("count unaffected by filters");
            pick("ambiguous");
            if(!resultsArea.textContent.includes("No fields match these filters.")) throw Error("empty status filter");
            pick("absent");
            const layer=document.querySelectorAll(".inv-page-controls select")[1];
            layer.value="ocr"; layer.dispatchEvent(new Event("change"));
            const only=document.querySelectorAll(".inv-box");
            const results=document.querySelector(".inv-results").textContent;
            if(only.length!==2 || only[0].dataset.key!=="line-1" || !results.includes("Otro texto") || !results.includes("PDF text") || resultsArea.querySelector(".inv-field-status")) throw Error("native text layer");
            if(fieldsTitle.textContent!=="Recognized text (2)" || spread.querySelector(".inv-ocr-summary")) throw Error("recognized count only in heading");
            const region=document.querySelector(".inv-region-filter");
            if(region.options[2].text!=="Text region 2" || region.closest(".inv-pdf-text-filter").hidden) throw Error("region choices shown");
            region.value="line-2"; region.dispatchEvent(new Event("change"));
            if(resultsArea.querySelectorAll(".inv-match").length!==1 || !resultsArea.textContent.includes("Otra región") ||
               spread.querySelectorAll(".inv-box").length!==1 || !spread.querySelector(".inv-box[data-key='line-2']")) throw Error("filter recognized region");
            if(!filter.closest(".inv-pdf-field-filters").hidden) throw Error("field filter hidden in recognized text");
            layer.value="fields"; layer.dispatchEvent(new Event("change"));
            if(!region.closest(".inv-pdf-text-filter").hidden) throw Error("region filter hidden in template fields");
            if(filter.value!=="absent" || resultsArea.querySelectorAll(".inv-match").length!==1) throw Error("restore status filter after overlay switch");
            pick("found");
            if(resultsArea.querySelectorAll(".inv-match").length!==1 || !spread.querySelector(".inv-box[data-key='invoice']")) throw Error("filter found and keep mark");
            fieldName.value="missing"; fieldName.dispatchEvent(new Event("change"));
            if(resultsArea.querySelector(".inv-match")) throw Error("combined field and status without matches");
            pick("");
            if(resultsArea.querySelectorAll(".inv-match").length!==1 || !resultsArea.textContent.includes("Issue date")) throw Error("filter by field");
            fieldName.value=""; fieldName.dispatchEvent(new Event("change"));
            if(resultsArea.querySelectorAll(".inv-match").length!==data.fields.length) throw Error("reset status filter");
            const search=document.getElementById("inv-pdf-search");
            if (!search.closest(".t-Region-headerItems--buttons")) throw Error("search and filters are in the page header");
            const type=value=>{search.value=value;search.dispatchEvent(new Event("input"));};
            const value=found.querySelector("strong").textContent;
            type(value.slice(0,2));
            if(resultsArea.querySelector(".inv-search-match")) throw Error("two characters never highlight results");
            type(value);
            if(resultsArea.querySelector(".inv-search-match")?.textContent!==value ||
               !spread.querySelector(".inv-box[data-key=invoice]") || spread.querySelector("img")!==image)
              throw Error("live field search highlights the value and preserves the PDF evidence");
            type("non-matching value");
            if(resultsArea.querySelector(".inv-match")) throw Error("live field search filters unmatching results");
            type("");
            if(resultsArea.querySelectorAll(".inv-match").length!==data.fields.length) throw Error("clearing search restores all fields");
            const file=document.createElement("input"); file.type="file"; file.id=file.name="P6_FILE";
            document.querySelector(".t-Region-body > .container").append(file);
            const run=document.querySelector(".inv-pdf-run");
            const back=document.querySelector(".inv-pdf-back");
            if(!run.hidden || back.hidden || back.nextElementSibling.textContent!=="Direct Processing") throw Error("completed result uses the back arrow beside the title");
            back.click();
            document.querySelector("#inv-pdf-exit [data-accept]").click();
            if(!run.disabled) throw Error("empty form disables extraction");
            if(!templateTitle.hidden) throw Error("a new execution clears the previous template heading");
            const upload=new DataTransfer(); upload.items.add(new File(["%PDF-1.4"],"synthetic.pdf",{type:"application/pdf"}));
            file.files=upload.files; file.dispatchEvent(new Event("change"));
            const preview=documentLoader.querySelector(".inv-preview");
            if(preview.querySelector("iframe, img") || !layer.disabled ||
               getComputedStyle(spread).display!=="none") throw Error("preview stays hidden until submit");
            if(!status.textContent.includes("Ready to extract: synthetic.pdf")) throw Error("selection feedback");
            if(!run.disabled || getComputedStyle(spread).display!=="none") throw Error("a PDF alone cannot start extraction");
            const template=document.getElementById("P6_ROUTE");
            template.value="source/invoice-catalog/";
            template.dispatchEvent(new Event("change"));
            if(run.disabled) throw Error("selecting a template enables extraction for a valid PDF");
            const large=new DataTransfer();
            large.items.add(new File([new Uint8Array(12*1024*1024+1)],"book.pdf",{type:"application/pdf"}));
            file.files=large.files; file.dispatchEvent(new Event("change"));
            if(!run.disabled || !status.textContent.includes("12 MiB")) throw Error("Extract rejects oversized files");
            template.add(new Option("[Document] Contracts","source/contracts/"));
            template.value="source/contracts/";
            template.dispatchEvent(new Event("change"));
            if(run.disabled || !status.textContent.includes("Ready to extract: book.pdf")) throw Error("Document accepts a large PDF");
            template.value="source/invoice-catalog/";
            template.dispatchEvent(new Event("change"));
            if(!run.disabled || !status.textContent.includes("12 MiB")) throw Error("changing template rechecks the size");
            const invalid=new DataTransfer(); invalid.items.add(new File(["invalid"],"invalid.txt"));
            file.files=invalid.files; file.dispatchEvent(new Event("change"));
            if(!status.classList.contains("is-error") || getComputedStyle(status).position==="absolute") throw Error("file errors are visible");
            if(!run.disabled) throw Error("invalid file disables extraction");
            file.value=""; file.dispatchEvent(new Event("change"));
            setTimeout(async()=>{
              try {
                if(getComputedStyle(spread).display!=="none" || resultsArea.querySelector(".inv-match")) throw Error("removing a file keeps past results hidden");
                file.files=upload.files; file.dispatchEvent(new Event("change"));
                if(run.disabled || getComputedStyle(spread).display!=="none") throw Error("review waits for extraction");
                const request=awaitUpload();
                run.click();
                if(!run.disabled || getComputedStyle(run,"::before").animationName!=="inv-pdf-spin") throw Error("inline spinner and blocked action on submit");
                if(getComputedStyle(document.querySelector(".t-Region-body > .container")).display!=="none") throw Error("upload form is hidden during submit");
                const first=await request;
                if(first.args.pageItems || Object.hasOwn(first.args,"x03") || "x07" in first.args || "f02" in first.args ||
                   first.args.x04!=="synthetic.pdf" || first.args.x06!==template.value ||
                   atob(first.args.f01.join(""))!=="%PDF-1.4" || !(first.options.timeout>0)) throw Error("Ajax upload sends file bytes without setting session state");
                if(resultsArea.closest(".t-skel").dataset.state!=="loading" || !resultsArea.inert) throw Error("upload shows the placeholder");
                if(documentLoader.dataset.state!=="loading" || !preview.inert || preview.querySelector("iframe, img"))
                  throw Error("document remains concealed while the upload is pending");
                if(!status.textContent.includes("Uploading the original PDF") || getComputedStyle(spread).display==="none" ||
                   document.querySelector('[aria-current="step"]').textContent!=="ReceivedIn progress") throw Error("submit immediately opens the live timeline");
                if(templateTitle.hidden || templateTitle.textContent!=="Invoice Catalog") throw Error("the current template appears during upload");
                const placeholder=documentLoader.querySelector(".inv-document-placeholder");
                const documentBounds=documentLoader.getBoundingClientRect(), placeholderBounds=placeholder.getBoundingClientRect();
                if(documentBounds.height<=0 || ["top","right","bottom","left"].some(edge=>Math.abs(documentBounds[edge]-placeholderBounds[edge])>1))
                  throw Error("document skeleton covers the full preview");
                if(placeholder.children[2].getBoundingClientRect().height<documentBounds.height/2)
                  throw Error("document skeleton shows rows through the preview");
                run.click();
                if(uploadCount!==1) throw Error("no duplicate upload while waiting for confirmation");
                first.reject(new Error("network error"));
                await new Promise(resolve=>setTimeout(resolve,0));
                if(run.disabled || !status.classList.contains("is-error") || getComputedStyle(spread).display!=="none") throw Error("failed upload restores the form and shows an error");
                const metadata=document.getElementById("P6_METADATA");
                const attach=(content,name="extra.json")=>{
                  const transfer=new DataTransfer();
                  transfer.items.add(new File([content],name,{type:"application/json"}));
                  metadata.files=transfer.files;
                  metadata.dispatchEvent(new Event("change"));
                };
                const nonUtf8=new Uint8Array([91,34,255,34,93]);
                for(const [content,name] of [["{}","notes.txt"],[""],["{bad}"],[nonUtf8],["null"],["1"],[" ".repeat(256*1024+1)]]) {
                  attach(content,name);
                  run.click();
                  await new Promise(resolve=>setTimeout(resolve,0));
                  if(uploadCount!==1 || run.disabled || !status.classList.contains("is-error") || !status.textContent.includes("JSON"))
                    throw Error("invalid metadata is rejected before uploading the PDF");
                }
                const raw='[ { "customer":{"city":"Bogotá"} }, true ]'+" ".repeat(8000);
                attach(raw,"tags.JSON");
                const split=new DataTransfer();
                split.items.add(new File(["%PDF-1.4", new Uint8Array(384*1024)],"synthetic.pdf",{type:"application/pdf"}));
                file.files=split.files; file.dispatchEvent(new Event("change"));
                const opening=awaitUpload();
                run.click();
                const part=await opening;
                if(part.args.x02!=="0" || part.args.x05!=="N" || "x07" in part.args || "f02" in part.args ||
                   atob(part.args.f01.join("")).length!==384*1024)
                  throw Error("large PDF begins with a bounded part");
                const finishing=awaitUpload();
                part.resolve({received:true});
                const last=await finishing;
                if(last.args.x01!==part.args.x01 || last.args.x02!=="1" || last.args.x05!=="Y") throw Error("last part belongs to the same ordered upload");
                const sent=Uint8Array.from(atob(last.args.f02.join("")), c=>c.charCodeAt(0));
                if(last.args.x07!=="tags.JSON" || last.args.f02.length!==2 || new TextDecoder("utf-8",{fatal:true}).decode(sent)!==raw)
                  throw Error("the original JSON is sent exactly once with the final PDF part");
                data.tracking="second-extraction";
                data.pages[0].IMAGE_URL+="#second-extraction";
                data.fields[0].NORMALIZED_TEXT="SECOND";
                last.resolve({tracking:data.tracking});
                await new Promise(resolve=>setTimeout(resolve,20));
                if(tracked!==data.tracking || file.value || metadata.value || !resultsArea.textContent.includes("SECOND") || resultsArea.inert)
                  throw Error("accepted upload is tracked and revealed on the same page");
                const secondImage=spread.querySelector(".inv-page-image img");
                if(secondImage===image || secondImage?.getAttribute("src")!==data.pages[0].IMAGE_URL)
                  throw Error("the same page number displays the new extraction's image");
                document.body.dataset.outcome="pass";
              } catch(e) { document.body.dataset.outcome=e.message; }
            },20);
          } catch(e) { document.body.dataset.outcome=e.message; }
        },20);
        """
        self.run_controls(("00006",), harness, """
            <section class="t-Region inv-pdf-input">
              <div class="t-Region-header">
                <div class="t-Region-headerItems--title"><h2 class="t-Region-title">Direct Processing</h2></div>
                <div class="t-Region-headerItems--buttons"><button type="button" class="inv-pdf-run">Run extraction</button></div>
              </div>
              <div class="t-Region-bodyWrap"><div class="t-Region-body">
                <div class="container"><select id="P6_ROUTE" required>
                  <option value="">Choose a template</option><option value="source/invoice-catalog/">Invoice Catalog</option>
                </select><div id="P6_METADATA_CONTAINER"><input id="P6_METADATA" type="file"></div></div>
                <!-- region source -->
              </div></div>
            </section>
        """)

    def test_pdf_hover_scrolls_only_document_to_reveal_evidence(self):
        harness = """
        const field=(label,top)=>({FIELD_KEY:label,LABEL:label,STATUS:"found",PAGE_NO:1,
          EVIDENCE_BOX:[.2,top,.4,top+.025]});
        const image="data:image/svg+xml,"+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="640" height="2000"/>');
        const data={tracking:"fixture",items:[{STATE:"DONE",STAGE:"DONE",TEMPLATE_NAME:"Billing"}],
          pages:[{PAGE_NO:1,WIDTH_PX:640,HEIGHT_PX:2000,IMAGE_URL:image}],
          fields:[field("First evidence",.025),field("Last evidence",.86),
            ...Array.from({length:24},(_,i)=>({FIELD_KEY:"padding-"+i,LABEL:"Field "+i,STATUS:"absent"}))]};
        window.apex={server:{process:async()=>data}};
        InvoiceMonitor.start();
        setTimeout(()=>{
          try {
            const preview=document.querySelector(".inv-preview"), results=document.querySelector(".inv-results");
            const [first,last]=results.querySelectorAll(".inv-match");
            const mark=field=>preview.querySelector(`[data-key="${field}"]`);
            const visible=marker=>{
              const top=preview.getBoundingClientRect().top+preview.clientTop;
              const box=marker.getBoundingClientRect();
              return box.top>=top-1 && box.bottom<=top+preview.clientHeight+1;
            };
            const hover=(row,type="mouse")=>row.dispatchEvent(new PointerEvent("pointerenter",{pointerType:type}));
            const scrollTo=preview.scrollTo.bind(preview), requests=[];
            preview.scrollTo=options=>{requests.push(options);scrollTo({...options,behavior:"instant"});};
            const behavior=matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth";
            results.scrollTop=90;
            const listTop=results.scrollTop, outerTop=window.scrollY;
            if(preview.inert || !listTop || !visible(mark("First evidence")) || visible(mark("Last evidence")))
              throw Error("fixture has a scrolled results list and both visible and hidden evidence");
            hover(last,"touch");
            if(requests.length || preview.scrollTop) throw Error("touch does not scroll on pointerenter");
            hover(last);
            if(requests.at(-1)?.behavior!==behavior || !visible(mark("Last evidence")) || !preview.scrollTop)
              throw Error("hover reveals evidence below the viewport using the requested motion preference");
            const position=preview.scrollTop;
            hover(last);
            if(preview.scrollTop!==position) throw Error("visible evidence keeps the current document position");
            hover(first);
            if(requests.at(-1)?.behavior!==behavior || !visible(mark("First evidence")) || preview.scrollTop>=position)
              throw Error("hover reveals evidence above the viewport");
            if(results.scrollTop!==listTop || window.scrollY!==outerTop)
              throw Error("hover never moves the field list or page");
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        },20);
        """
        for reduced_motion in (False, True):
            with self.subTest(reduced_motion=reduced_motion):
                self.run_controls(("00006",), harness, reduced_motion=reduced_motion)

    def test_pdf_highlights_services_from_their_saved_cell_locations(self):
        harness = """
        const line = (FRAGMENT_NO, TEXT_VALUE, EVIDENCE_BOX, PAGE_NO=1) => ({FRAGMENT_NO, TEXT_VALUE, EVIDENCE_BOX, PAGE_NO});
        const service = (FIELD_KEY, ORIGINAL_TEXT) => ({FIELD_KEY, ORIGINAL_TEXT, LABEL:FIELD_KEY,
          STATUS:"found", METHOD:"native", PAGE_NO:1, EVIDENCE:"Servicio / " + ORIGINAL_TEXT.split("; ")[0]});
        const data = {tracking:"fixture", items:[{STATE:"DONE", STAGE:"DONE", TEMPLATE_NAME:"Billing"}],
          pages:[{PAGE_NO:1,WIDTH_PX:600,HEIGHT_PX:800,IMAGE_URL:"data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"}],
          fields:[service("Services", "Glucosa en suero; Radiografia de torax"), service("Ambiguous", "Repetido; Radiografia de torax")],
          lines:[line(1,"Glucosa en suero",[.23,.2,.51,.22]), line(2,"Radiografia de torax",[.23,.25,.58,.27]),
            line(3,"Repetido",[.23,.10,.38,.12]), line(4,"Repetido",[.23,.13,.38,.15]),
            line(5,"Glucosa en suero",[.23,.2,.51,.22],2)]};
        window.apex={server:{process:async()=>data}};
        InvoiceMonitor.start();
        setTimeout(()=>{
          try {
            const marker=document.querySelector('[data-key="Services"]');
            const [match,ambiguous]=document.querySelectorAll(".inv-match");
            const mask=document.querySelector(".inv-evidence-mask");
            if(!marker || marker.style.left!=="23%" || marker.style.top!=="20%" || !ambiguous || ambiguous.querySelector("button"))
              throw Error("service cells on the matching page yield one box only where the match is unique");
            if(Math.abs(parseFloat(marker.style.width)-35)>.01 || Math.abs(parseFloat(marker.style.height)-7)>.01)
              throw Error("the service box includes both table rows");
            match.dispatchEvent(new PointerEvent("pointerenter",{pointerType:"mouse"}));
            if(!mask.classList.contains("is-active") || !marker.classList.contains("is-spotlit")) throw Error("hover highlights the service evidence");
            match.dispatchEvent(new PointerEvent("pointerleave",{pointerType:"mouse"}));
            if(mask.classList.contains("is-active")) throw Error("leaving the service clears the hover highlight");
            document.body.dataset.outcome="pass";
          } catch(e) { document.body.dataset.outcome=e.message; }
        },20);
        """
        self.run_controls(("00006",), harness)

    def test_pdf_tracks_live_stages_and_resets_when_starting_a_new_execution(self):
        harness = """
        let row={STATE:"QUEUED", STAGE:"QUEUED"}, fields=[], nextPoll;
        window.apex={server:{process:async()=>({tracking:"fixture", preview:"#original", items:[row], fields})}};
        const schedule=window.setTimeout;
        window.setTimeout=(fn, ms)=>ms===1000 ? (nextPoll=fn, 0) : schedule(fn, ms);
        const run=document.querySelector(".inv-pdf-run");
        const form=document.querySelector(".t-Region-body > .container");
        const shell=document.querySelector(".inv-pdf-input");
        const header=shell.querySelector(".t-Region-header");
        const monitor=document.getElementById("invoice-monitor");
        const panel=document.querySelector(".inv-results").closest(".t-skel");
        const placeholder=panel.querySelector(".t-skel-skeleton");
        const results=panel.querySelector(".inv-results");
        const documentLoader=document.querySelector(".inv-document-loader");
        const preview=documentLoader.querySelector(".inv-preview");
        const check=(condition, message)=>{ if(!condition) throw Error(message); };
        const current=()=>document.querySelector('[aria-current="step"]');
        const documentPending=()=>documentLoader.dataset.state==="loading" &&
          documentLoader.getAttribute("aria-busy")==="true" && preview.inert && !preview.querySelector("iframe, img");
        InvoiceMonitor.start();
        (async()=>{
          await Promise.resolve();
          check(run.disabled && getComputedStyle(form).display==="none", "tracked job stays locked after reload");
          check(panel.dataset.state==="loading" && panel.getAttribute("aria-busy")==="true" && results.inert,
                "busy results are replaced by the placeholder");
          check(documentPending(), "reopening a queued job keeps the original PDF hidden");
          const documentControls=[...document.querySelectorAll(".inv-page-controls select")];
          check(documentControls.every(select=>{
            const label=select.closest("label"), style=getComputedStyle(select);
            return select.disabled && style.color===getComputedStyle(label.querySelector("span")).color &&
              style.backgroundColor==="rgba(0, 0, 0, 0)" && style.opacity==="1";
          }), "disabled document selectors gray out their label and value together");
          const searchToolbar=document.querySelector(".inv-pdf-filters");
          check(searchToolbar.hidden && [...searchToolbar.querySelectorAll(".inv-pdf-field-filters select, input")]
            .every(control=>control.disabled), "running jobs hide and disable field filtering");
          check(placeholder.getAttribute("aria-hidden")==="true" && getComputedStyle(placeholder).visibility==="visible" && !results.textContent,
                "decorative skeleton is visible in place of waiting text");
          const reducedMotion=matchMedia("(prefers-reduced-motion: reduce)").matches;
          check(getComputedStyle(placeholder.firstElementChild).animationName===(reducedMotion ? "none" : "t-skel-pulse"), "respect motion preference");
          const received=current();
          await nextPoll();
          check(current()===received, "unchanged stage keeps its animation");
          check(panel.firstElementChild===placeholder, "polling does not recreate or restart the skeleton");
          for(const [stage, title] of [["READ_PDF","Read PDF"],["OCR","Optical recognition"],
                                       ["EXTRACT_FIELDS","Extract fields"],["LOCATE_EVIDENCE","Locate evidence"]]) {
            row={STATE:"RUNNING", STAGE:stage};
            await nextPoll();
            check(current().textContent===title+"In progress", "polling advances to "+title);
            check(documentPending(), "the document stays behind the skeleton during "+title);
            check(getComputedStyle(current()).animationName==="inv-pdf-progress", "active stage is animated");
            check(current().previousElementSibling.dataset.state==="Complete", "previous stage is complete");
          }
          row={STATE:"DONE", STAGE:"DONE"};
          fields=[{FIELD_KEY:"invoice", LABEL:"Invoice number", STATUS:"found", NORMALIZED_TEXT:"DEMO"},
                  {FIELD_KEY:"amount", LABEL:"Invoice total", STATUS:"found", METHOD:"genai", NORMALIZED_TEXT:"25000", PAGE_NO:1},
                  {FIELD_KEY:"reference", LABEL:"Reviewed reference", STATUS:"found", METHOD:"genai", NORMALIZED_TEXT:"OLD",
                   EFFECTIVE_VALUE:"QA-CORRECTED", REVIEW_STATE:"APROBADO", PAGE_NO:1}];
          await nextPoll();
          const vision=results.querySelector('.inv-field-status[data-status="review"]');
          check(vision?.textContent==="Needs review" && vision.closest("article").textContent.includes("VLM"),
                "a value recovered by vision is identified and requires review");
          const approved=results.querySelector('.inv-field-status[data-status="approved"]');
          check(approved?.textContent==="Approved" && approved.closest("article").textContent.includes("QA-CORRECTED"),
                "direct processing shows the reviewed value and status when reopened");
          check(current().textContent==="ResultComplete" && getComputedStyle(form).display==="none", "completed review keeps the form hidden");
          const body=monitor.closest(".t-Region-body");
          check(body?.closest(".t-Region")===shell && header.nextElementSibling.contains(body),
                "the APEX body and the header share one region");
          const innerWidth=body.clientWidth - parseFloat(getComputedStyle(body).paddingLeft) -
            parseFloat(getComputedStyle(body).paddingRight);
          check(body.clientWidth===shell.clientWidth && monitor.clientWidth===innerWidth,
                "review takes the full width inside the APEX body inset");
          check(getComputedStyle(shell).borderTopLeftRadius==="12px" &&
                getComputedStyle(shell).boxShadow==="none" &&
                getComputedStyle(header).borderBottomWidth==="1px",
                "the shared shell uses the report border and radius");
          const back=document.querySelector(".inv-pdf-back");
          check(run.hidden && !back.hidden && back.getAttribute("aria-label")==="Back to new execution", "completion offers a back arrow");
          check(panel.dataset.state==="ready" && panel.getAttribute("aria-busy")==="false" && !results.inert && results.textContent.includes("DEMO"),
                "real results replace the busy state and become accessible");
          const frame=preview.querySelector("iframe");
          check(frame?.getAttribute("src")==="#original" && documentLoader.dataset.state==="loading" && preview.inert,
                "successful extraction without page images starts loading the original PDF");
          frame.dispatchEvent(new Event("load"));
          check(documentLoader.dataset.state==="ready" && !preview.inert, "the original PDF is revealed after loading");
          check(getComputedStyle(results).transitionDuration===(reducedMotion ? "0s" : "0.4s, 0.4s"), "reveal follows the motion preference");
          back.click();
          const exit=document.querySelector("#inv-pdf-exit");
          const cancel=exit.querySelector("[data-cancel]"), accept=exit.querySelector("[data-accept]");
          check(exit.open && exit.querySelector("h2").textContent==="Exit review view?" &&
                cancel.textContent==="Cancel" && accept.textContent==="Accept" && !back.hidden,
                "back asks in English before leaving the review");
          cancel.click();
          check(!exit.open && !back.hidden && preview.querySelector("iframe")===frame,
                "cancel keeps the open review and its document");
          back.click();
          accept.click();
          check(!exit.open, "accept closes the confirmation");
          check(back.hidden && !run.hidden && run.disabled && run.textContent==="Run extraction" && getComputedStyle(form).display!=="none", "new execution restores upload controls");
          check(getComputedStyle(document.querySelector(".inv-split")).display==="none" && !results.querySelector(".inv-match"), "previous review is hidden");
          check(document.activeElement.id==="P6_FILE", "focus returns to the PDF input");
          const transfer=new DataTransfer();
          transfer.items.add(new File(["%PDF-1.4"], "synthetic.pdf"));
          const upload=document.getElementById("P6_FILE");
          upload.files=transfer.files;
          upload.dispatchEvent(new Event("change"));
          const template=document.getElementById("P6_ROUTE");
          check(run.disabled && template.value==="", "a new execution requires selecting a template");
          template.value="source/qa/"; template.dispatchEvent(new Event("change"));
          check(!run.disabled, "a template and valid PDF enable extraction");
          template.value=""; template.dispatchEvent(new Event("change"));
          check(run.disabled, "clearing the template disables extraction again");
          template.value="source/qa/"; template.dispatchEvent(new Event("change"));
          form.querySelector(".a-FileDrop-remove").click();
          check(run.disabled, "APEX remove disables extraction even without a native change event");
          document.body.dataset.outcome="pass";
        })().catch(error=>{document.body.dataset.outcome=error.message;});
        """
        self.run_controls(("00006",), harness, """
            <style>
              .inv-pdf-input .t-Region-body { max-width: 54rem; }
              .inv-pdf-input:is(.is-processing, .is-reviewing) > .t-Region-bodyWrap { display: none; }
            </style>
            <section class="t-Region inv-pdf-input">
              <div class="t-Region-header">
                <div class="t-Region-headerItems--title"><h2 class="t-Region-title">Direct Processing</h2></div>
                <button class="inv-pdf-run">Run extraction</button>
              </div>
              <div class="t-Region-bodyWrap"><div class="t-Region-body" style="padding: 1rem">
                <div class="container"><div id="P6_FILE_CONTAINER">
                  <select id="P6_ROUTE" required><option value="">Choose a template</option><option value="source/qa/">QA</option></select>
                  <input type="file" id="P6_FILE">
                  <button type="button" class="a-FileDrop-remove">Remove</button>
                </div></div>
                <!-- region source -->
              </div></div>
            </section>
        """)

    def test_pdf_retries_temporary_status_error_without_refresh(self):
        harness = """
        let calls=0;
        window.apex={server:{process:async()=>{
          if(++calls===1) throw Error("temporary");
          return {};
        }}};
        const schedule=window.setTimeout;
        window.setTimeout=(fn, ms)=>schedule(fn, ms===4000 ? 5 : ms);
        InvoiceMonitor.start();
        setTimeout(()=>{
          const status=document.querySelector(".inv-status");
          const review=document.querySelector(".inv-split");
          document.body.dataset.outcome=calls===2 && !status.classList.contains("is-error") &&
            getComputedStyle(review).display==="none" ? "pass" : "automatic status retry and empty review hidden";
        },40);
        """
        self.run_controls(("00006",), harness)

    def test_documents_and_extracted_fields_use_page_navigation(self):
        page = (APP / "pages/p00002-documentos.apx").read_text(encoding="utf8")
        self.assertIn("#APP_FILES#invoice-transcript.js?v=", page)
        script = (FILES / "invoice-transcript.js").read_text(encoding="utf8") + "\n" + re.search(r"```javascript\n(.*?)\n\s*```", page, re.S)[1]
        styles = re.search(r"```css\n(.*?)\n\s*```", page, re.S)[1]
        dialogs = re.search(r"region dialogs \(.*?```html\n(.*?)\n\s*```", page, re.S)[1]

        fields = re.search(r"region fields \(.*?```html\n(.*?)\n\s*```", page, re.S)[1]

        for mode in ("documents", "batch", "direct", "metadata", "layout", "continued", "split", "hyphens", "lists"):
            with self.subTest(mode=mode):
                direct = mode in ("direct", "metadata", "layout", "continued", "split", "hyphens", "lists")
                listing = mode == "documents"
                html = (dialogs.replace("&P2_BATCH!ATTR.", "" if direct else "7")
                        .replace("&P2_TEST!ATTR.", "evidence-2" if direct else "")
                        .replace("&P2_DOCUMENT!ATTR.", "" if direct or listing else "11")
                        .replace("&P2_BACK_URL!ATTR.", "#monitoring" if direct or listing else "#batch-7"))
                markup = f"<style>.t-Report-wrap {{float:left;}} {styles}</style>{html}"
                if listing:
                    eye = re.search(r"column VIEW_URL \(.*?```html\n(.*?)\n\s*```", page, re.S)[1]
                    markup += (
                        '<style>body{margin:0} .t-Body-main{padding-block-end:44px} '
                        '.t-Body-contentInner,.t-Region-body{padding:16px} .inv-batch-detail{margin-block-end:16px} '
                        '#t_Footer{position:fixed;inset:auto 0 0;height:40px}</style>'
                        '<div class="t-Body-main"><main class="t-Body-contentInner">'
                        '<section id="documentos" class="inv-batch-detail"><header class="t-Region-header">'
                        '<h2 class="t-Region-title">Batch 7 · Documents</h2>'
                        '<div class="t-Region-headerItems--buttons"></div></header><div class="t-Region-body">'
                        '<div class="t-Report"><div class="t-Report-wrap"><div class="t-Report-tableWrap">'
                        '<table class="t-Report-report"><thead><tr><th id="MEMBER_NAME">PDF</th><th>Actions</th></tr></thead><tbody><tr><td headers="MEMBER_NAME">Sample[1].pdf</td><td>'
                        + eye.replace("#VIEW_URL!ATTR#", "?p2_batch=7&amp;p2_document=11&amp;cs=fixture").replace("#MEMBER_NAME!ATTR#", "sample.pdf")
                        + '''</td></tr></tbody></table></div><table class="t-Report-pagination"><tr><td><table><tr>
                        <td class="pagination"></td><td class="pagination"><a href="#previous">Previous</a></td>
                        <td class="pagination">21 - 40</td><td class="pagination"><a class="t-Report-paginationLink" href="#next">Next<span class="a-Icon"></span></a></td>
                        <td class="pagination"></td></tr></table></td></tr></table></div></div></div></section>
                        </main></div><footer id="t_Footer"></footer>'''
                    )
                else:
                    markup += ('<section class="inv-fields-detail"><header class="t-Region-header">'
                               '<h2 class="t-Region-title">Extracted fields</h2>'
                               '<div class="t-Region-headerItems--buttons"></div></header>'
                               '<div class="t-Region-body">' + fields + '</div></section>')
                harness = "const mode=" + json.dumps(mode) + ";\n" + """
                const direct = ["direct","metadata","layout","continued","split","hyphens","lists"].includes(mode);
                const gridRow = (page,y,values,x=0) => values.map((value,i) => ({
                    PAGE_NO:page,TEXT_VALUE:value,EVIDENCE_BOX:[.07+i*.31+x,y,.26+i*.31+x,y+.012]
                }));
                const headers=["Artículo","Unidades","Precio"];
                const firstPage=[...gridRow(1,.85,headers), ...gridRow(1,.88,["A","1","10"])];
                const secondPage=[...gridRow(2,.05,["ARTÍCULO","Unidades","Precio"],.003),
                    ...Array.from({length:21},(_,i)=>gridRow(2,.09+.04*i,["B"+i,"2","20"])).flat()];
                const listing = mode === "documents";
                const calls = [], refreshes = [];
                const filters = {P2_SEARCH: "", P2_STATUS: ""};
                const items = [
                  {LABEL:"Invoice number", FIELD_KEY:"number", EFFECTIVE_VALUE:"DEMO-7", PAGE_NO:1,
                   METHOD:"native", REVIEW_STATE:"LEIDO", REQUIRED_FLAG:1, RESULT_ID:25, REVISION:12},
                  {LABEL:"Total", FIELD_KEY:"total", EFFECTIVE_VALUE:"300.00", METHOD:"genai",
                   REVIEW_STATE:"REVISAR", REQUIRED_FLAG:0, CAN_APPROVE:1, RESULT_ID:26, REVISION:0},
                  {LABEL:"Reference", FIELD_KEY:"reference", EFFECTIVE_VALUE:"REF-7", EVIDENCE:"Ref: REF-7",
                   METHOD:"ocr", REVIEW_STATE:"REVISAR", REQUIRED_FLAG:1, CAN_APPROVE:0, RESULT_ID:27, REVISION:0}
                ];
                if (mode==="metadata") window.requestAnimationFrame = callback => setTimeout(() => callback(performance.now()), 16);
                window.apex = {
                    jQuery: element => ({on: (event, handler) => element.addEventListener(event, handler)}),
                    item: name => ({getValue: () => filters[name], setValue: value => { filters[name] = value; }}),
                    region: id => ({refresh: () => {
                      refreshes.push([id, filters.P2_SEARCH, filters.P2_STATUS]);
                      document.getElementById(id).dispatchEvent(new Event("apexafterrefresh"));
                    }}),
                    server: {process: async (name, params) => {
                      calls.push({name, params});
                      if (name === "LOAD_DOCUMENT_FIELDS" && mode==="lists") return {
                        filename:"lists.pdf",isOwner:0,items:[],fragments:[
                          {PAGE_NO:1,TEXT_VALUE:"1. REQUISITOS",EVIDENCE_BOX:[.1,.15,.8,.18]},
                          {PAGE_NO:1,TEXT_VALUE:"Se debe presentar:",EVIDENCE_BOX:[.1,.74,.6,.76]},
                          {PAGE_NO:1,TEXT_VALUE:"3. Solicitud\\n  • Original\\n    1) Copia de la docu-\\n       mentación\\n    2) Otro soporte\\n  ◦ Anexo",EVIDENCE_BOX:[.1,.77,.8,.9]},
                          {PAGE_NO:2,TEXT_VALUE:"4. Comprobante",EVIDENCE_BOX:[.1,.1,.6,.12]},
                          {PAGE_NO:2,TEXT_VALUE:"▪",EVIDENCE_BOX:[.15,.13,.17,.15]},
                          {PAGE_NO:2,TEXT_VALUE:"Resumen",EVIDENCE_BOX:[.19,.13,.52,.15]},
                          {PAGE_NO:2,TEXT_VALUE:"de la cuenta",EVIDENCE_BOX:[.19,.16,.65,.18]},
                          {PAGE_NO:2,TEXT_VALUE:"5. Cierre",EVIDENCE_BOX:[.1,.19,.7,.21]},
                          {PAGE_NO:2,TEXT_VALUE:"Importe 12.50",EVIDENCE_BOX:[.1,.3,.7,.32]},
                          {PAGE_NO:3,TEXT_VALUE:"- Otra lista\\n\\t* <img>\\n- Final"},
                          {PAGE_NO:4,TEXT_VALUE:"7. Adjuntos\\n    1) Factura\\n        • Original",EVIDENCE_BOX:[.1,.69,.75,.77]},
                          {PAGE_NO:5,TEXT_VALUE:"• Copia",EVIDENCE_BOX:[.18,.19,.6,.21]},
                          {PAGE_NO:5,TEXT_VALUE:"2) Recibo",EVIDENCE_BOX:[.14,.22,.6,.24]},
                          {PAGE_NO:6,TEXT_VALUE:"8. ENTREGA",EVIDENCE_BOX:[.12,.12,.72,.16]},
                          {PAGE_NO:7,TEXT_VALUE:"1. Otro trámite\\n    4) Firma\\n"},
                          {PAGE_NO:8,TEXT_VALUE:"    5) Sello\\n        - Digital"},
                          {PAGE_NO:9,TEXT_VALUE:"        - Manual\\n2. Acuse"},
                          {PAGE_NO:10,TEXT_VALUE:"1. Nueva lista\\n  1. Sublista"},
                          {PAGE_NO:11,TEXT_VALUE:"\\n2. Segundo punto"},
                          {PAGE_NO:13,TEXT_VALUE:"3. Página omitida",FRAGMENT_TRUNCATED:1},
                          {PAGE_NO:14,TEXT_VALUE:"4. Texto parcial"}
                        ]};
                      if (name === "LOAD_DOCUMENT_FIELDS" && mode==="hyphens") return {
                        filename:"words.pdf",isOwner:0,items:[],fragments:[
                          {PAGE_NO:1,TEXT_VALUE:"Se verificó la docu-\\r\\nmentación del pres‐\\ntador.",EVIDENCE_BOX:[.1,.15,.8,.21]},
                          {PAGE_NO:1,TEXT_VALUE:"El trata-",EVIDENCE_BOX:[.10,.32,.82,.34]},
                          {PAGE_NO:1,TEXT_VALUE:"miento continúa.",EVIDENCE_BOX:[.10,.345,.4,.36]},
                          {PAGE_NO:1,TEXT_VALUE:"La autori-",EVIDENCE_BOX:[.1,.87,.91,.92]},
                          {PAGE_NO:2,TEXT_VALUE:"zación está vigente.",EVIDENCE_BOX:[.1,.08,.63,.11]},
                          {PAGE_NO:2,TEXT_VALUE:"RL-IPS-\\n2026-0313, 10-\\n20, técnico-\\nlegal y médico-quirúrgico.",EVIDENCE_BOX:[.1,.16,.7,.21]},
                          ...gridRow(2,.85,headers), ...gridRow(2,.89,["Proce-","1","30"]),
                          ...gridRow(3,.06,headers), ...gridRow(3,.09,["dimiento"]),
                          ...gridRow(3,.13,["Aten\\u00ad\\nción","3","20"]),
                          {PAGE_NO:4,TEXT_VALUE:"Texto sin coor-\\ndenadas.\\nOtra línea.\\nNo unir-\\n\\notra sección."}
                        ]};
                      if (name === "LOAD_DOCUMENT_FIELDS" && mode==="split") return {
                        filename:"services.pdf",isOwner:0,items:[],fragments:[
                          ...gridRow(1,.84,headers), ...gridRow(1,.88,["Reparación de","1","10"]),
                          ...gridRow(2,.05,headers), ...gridRow(2,.081,["la cubierta"]),
                          ...Array.from({length:21},(_,i)=>gridRow(2,.09+.04*i,["B"+i,"2","20"])).flat(),
                          ...gridRow(2,.926,["Entrega de"]),
                          ...gridRow(3,.08,["material","3","30"]), ...gridRow(3,.12,["C","4","40"]),
                          ...[1,2,3].map(page=>({PAGE_NO:page,TEXT_VALUE:"Página "+page,EVIDENCE_BOX:[.85,.96,.9,.98]}))
                        ]};
                      if (name === "LOAD_DOCUMENT_FIELDS" && mode==="continued") return {
                        filename:"prices.pdf",isOwner:0,items:[],fragments:[
                          ...firstPage, ...secondPage, ...gridRow(3,.05,headers), ...gridRow(3,.09,["C","3","30"]),
                          ...[1,2,3].map(page=>({PAGE_NO:page,TEXT_VALUE:"Página "+page,EVIDENCE_BOX:[.85,.96,.9,.98]}))
                        ]};
                      if (name === "LOAD_DOCUMENT_FIELDS" && mode==="layout") return {
                        filename:"layout.pdf",isOwner:0,items:[],fragments:[
                          {PAGE_NO:1,TEXT_VALUE:"Footer",EVIDENCE_BOX:[.1,.95,.2,.97]},
                          {PAGE_NO:1,TEXT_VALUE:"INFORME DE PRUEBA\\nDatos generales\\nREFERENCIA\\nABC-27",EVIDENCE_BOX:"[0.1,0.03,0.45,0.09]"},
                          {PAGE_NO:1,TEXT_VALUE:"1. EMPRESA",EVIDENCE_BOX:[.1,.12,.4,.13]},
                          {PAGE_NO:1,TEXT_VALUE:"NIT\\n101-2",EVIDENCE_BOX:[.7,.149,.8,.17]},
                          {PAGE_NO:1,TEXT_VALUE:"RAZÓN SOCIAL\\nA | B <img> [x](bad)",EVIDENCE_BOX:[.1,.15,.52,.17]},
                          {PAGE_NO:1,TEXT_VALUE:"Correo:",EVIDENCE_BOX:[.1,.23,.2,.24]},
                          {PAGE_NO:1,TEXT_VALUE:["correo","example.org"].join("@"),EVIDENCE_BOX:[.25,.231,.55,.24]},
                          {PAGE_NO:1,TEXT_VALUE:"FECHA",EVIDENCE_BOX:[.1,.28,.19,.29]},
                          {PAGE_NO:1,TEXT_VALUE:"01/01/2026",EVIDENCE_BOX:[.1,.295,.23,.31]},
                          {PAGE_NO:1,TEXT_VALUE:"2. PRODUCTOS\\nArtículo",EVIDENCE_BOX:[.1,.38,.27,.41]},
                          {PAGE_NO:1,TEXT_VALUE:"Unidad",EVIDENCE_BOX:[.54,.40,.65,.41]},
                          {PAGE_NO:1,TEXT_VALUE:"Total",EVIDENCE_BOX:[.80,.40,.90,.41]},
                          {PAGE_NO:1,TEXT_VALUE:"Pieza",EVIDENCE_BOX:[.1,.424,.22,.435]},
                          {PAGE_NO:1,TEXT_VALUE:"2",EVIDENCE_BOX:[.54,.43,.6,.44]},
                          {PAGE_NO:1,TEXT_VALUE:"100",EVIDENCE_BOX:[.85,.43,.89,.44]},
                          {PAGE_NO:1,TEXT_VALUE:"azul",EVIDENCE_BOX:[.1,.438,.23,.45]},
                          {PAGE_NO:1,TEXT_VALUE:"En este contrato de servicios las partes acuerdan que la empresa se denominará EL",EVIDENCE_BOX:[.1,.50,.90,.515]},
                          {PAGE_NO:1,TEXT_VALUE:"PRESTADOR, quien acepta las condiciones.\\nPRIMERA. OBJETO.\\nEl servicio se presta",EVIDENCE_BOX:[.101,.52,.9,.565]},
                          {PAGE_NO:1,TEXT_VALUE:"SEGUNDA. PLAZO.",EVIDENCE_BOX:[.101,.59,.39,.60]},
                          {PAGE_NO:1,TEXT_VALUE:"EL PRESTADOR\\nprestará los servicios durante el período que se establece en el anexo.",EVIDENCE_BOX:[.10,.592,.90,.62]},
                          {PAGE_NO:1,TEXT_VALUE:"El plazo termina en diciembre.",EVIDENCE_BOX:[.10,.624,.40,.64]},
                          {PAGE_NO:1,TEXT_VALUE:"La entidad deberá incorporar en el expediente la copia completa de la remisión",EVIDENCE_BOX:[.1,.87,.90,.92]},
                          {PAGE_NO:1,TEXT_VALUE:"Página 1",EVIDENCE_BOX:[.85,.96,.90,.97]},
                          {PAGE_NO:1,TEXT_VALUE:"RL-IPS-0313",EVIDENCE_BOX:[.38,.96,.59,.97]},
                          {PAGE_NO:2,TEXT_VALUE:"RL-IPS-0313",EVIDENCE_BOX:[.1,.96,.29,.97]},
                          {PAGE_NO:2,TEXT_VALUE:"Página 2",EVIDENCE_BOX:[.85,.96,.90,.97]},
                          {PAGE_NO:2,TEXT_VALUE:"Contrato de prueba",EVIDENCE_BOX:[.09,.02,.42,.03]},
                          {PAGE_NO:3,TEXT_VALUE:"Contrato  de prueba",EVIDENCE_BOX:[.09,.019,.42,.032]},
                          {PAGE_NO:3,TEXT_VALUE:"Contrato de prueba",EVIDENCE_BOX:[.1,.32,.42,.34]},
                          {PAGE_NO:2,TEXT_VALUE:"correspondiente al servicio. Para calcular el indicador de oportunidad se",EVIDENCE_BOX:[.10,.06,.90,.08]},
                          {PAGE_NO:2,TEXT_VALUE:"dividirá el total por el número de casos.",EVIDENCE_BOX:[.10,.085,.56,.10]},
                          {PAGE_NO:2,TEXT_VALUE:"El último párrafo de esta página concluye aquí y debe permanecer separado.",EVIDENCE_BOX:[.1,.85,.90,.92]},
                          {PAGE_NO:3,TEXT_VALUE:"otro contenido",EVIDENCE_BOX:[.1,.08,.42,.10]},
                          {PAGE_NO:3,TEXT_VALUE:"La última línea disponible de este fragmento ha quedado incompleta por el límite",EVIDENCE_BOX:[.1,.85,.90,.92],TEXT_TRUNCATED:1},
                          {PAGE_NO:4,TEXT_VALUE:"de otra sección",EVIDENCE_BOX:[.1,.08,.42,.10]},
                          {PAGE_NO:5,TEXT_VALUE:"Último\\nfragmento",EVIDENCE_BOX:"malformed"}]};
                      if (name === "LOAD_DOCUMENT_FIELDS" && mode==="metadata") return {
                        filename:"report.pdf",isOwner:0,items:[],
                        related:[{FILENAME:"<em>other.pdf",REASON:"Shared claim",DOC_URL:"?p2_test=fixture"},
                                 {FILENAME:"ignore.pdf",REASON:"Same template",DOC_URL:"https://example.com/"},
                                 ...Array.from({length:7},(_,i)=>({FILENAME:"reporte_RAT-2026-01845"+i+".pdf",
                                    REASON:"Same template",DOC_URL:"?p2_test=report"+i}))],
                        metadata:[{LOCATION_PATH:"$.case",VALUE_TYPE:"string",FIELD_VALUE:"<img src=x>"+"long/path/".repeat(23)+"fin"},
                                  {LOCATION_PATH:"$.count",VALUE_TYPE:"number",FIELD_VALUE:"0"}],
                        fragments:[{PAGE_NO:1,TEXT_VALUE:"<script>bad</scr"+"ipt>"},
                                   {PAGE_NO:1,TEXT_VALUE:"first"}, {PAGE_NO:2,TEXT_VALUE:"![x](https://example.org)",TEXT_TRUNCATED:1}]};
                      if (name === "LOAD_DOCUMENT_FIELDS") return {filename: direct ? "direct.pdf" : "sample.pdf", items, isOwner:1};
                      if (name === "MANAGE_PDF_ACCESS") {
                        if (direct ? params.x02!=="evidence-2" : params.x03!=="11") throw Error("Wrong PDF");
                        const choices=[{kind:"user",name:"READER"},{kind:"group",name:"Team <em>1</em>"},
                                       {kind:"group",name:"Administrators"}];
                        if (params.x01==="add" && params.x04==="group" && params.x05===choices[1].name)
                          return {readers:[{id:9,name:params.x05,kind:"Group"}],choices:choices.filter(c=>c.name!==params.x05)};
                        if (params.x01==="list" || (params.x01==="remove" && params.x06==="9")) return {readers:[],choices};
                        throw Error("Invalid sharing action");
                      }
                      const field = direct ? items.find(item => item.FIELD_KEY === params.x02)
                                           : items.find(item => item.RESULT_ID === params.x03);
                      field.REVIEW_STATE = "APROBADO";
                      if (direct ? params.x03 === "CORRECT" : true) field.EFFECTIVE_VALUE = direct ? params.x04 : params.x05;
                      return {code:"saved"};
                    }}
                };
                """ + script + """
                const check = (ok, message) => { if (!ok) throw Error(message); };
                const tick = () => new Promise(resolve => setTimeout(resolve, 0));
                (async () => {
                    const heading = document.querySelector(".t-Region-title");
                    const back = heading.previousElementSibling;
                    const filterToolbar = document.querySelector("#inv-document-filters");
                    check(back.getAttribute("aria-label")===(listing || direct ? "Back to Monitoring" : "Back to Documents") &&
                          back.getAttribute("href")===(listing || direct ? "#monitoring" : "#batch-7"),
                          "Back links point to the appropriate parent");
                    if (listing) {
                    check(filterToolbar.parentElement.matches(".t-Region-headerItems--buttons"),
                          "Document filters appear in the report header");
                    const search = filterToolbar.querySelector("input");
                    const status = filterToolbar.querySelector("select");
                    const clearSearch = document.querySelector("#inv-document-clear");
                    check(clearSearch.hidden, "Empty search has no clear button");
                    const type = value => { search.value = value; search.dispatchEvent(new Event("input")); };
                    const waitForSearch = () => new Promise(resolve => setTimeout(resolve, 240));
                    type("sa");
                    await waitForSearch();
                    check(refreshes.length===0 && !clearSearch.hidden, "Two characters do not filter");
                    search.dispatchEvent(new CompositionEvent("compositionstart"));
                    type(" Sample[1].pdf ");
                    await waitForSearch();
                    check(refreshes.length===0, "Composition does not submit partial text");
                    search.dispatchEvent(new CompositionEvent("compositionend"));
                    await waitForSearch();
                    check(!filterToolbar.querySelector("button:not(.inv-execution-clear)") &&
                          document.querySelector('td[headers="MEMBER_NAME"] mark')?.textContent==="Sample[1].pdf",
                          "Typing applies and marks the literal filename without a search button");
                    status.value = "REVIEW";
                    status.dispatchEvent(new Event("change"));
                    clearSearch.click();
                    check(JSON.stringify(refreshes)===JSON.stringify([
                        ["documentos", "Sample[1].pdf", ""],
                        ["documentos", "Sample[1].pdf", "REVIEW"],
                        ["documentos", "", "REVIEW"]
                    ]) && clearSearch.hidden && document.activeElement===search,
                    "Search trims a literal file query, combines status and clears only the text");
                    const report = document.querySelector(".t-Report");
                    const wrap = report.querySelector(".t-Report-wrap");
                    const frame = wrap.querySelector(".t-Report-tableWrap");
                    const table = frame.querySelector(".t-Report-report");
                    check(wrap.offsetWidth===report.clientWidth && frame.offsetWidth===wrap.clientWidth &&
                          table.offsetWidth===frame.clientWidth,
                          "the report and its table fill the available width");
                    check(frame.scrollHeight===frame.clientHeight, "a short list fits without scrolling");
                    const rows = table.tBodies[0];
                    for (let i=0; i<20; i++) rows.append(rows.firstElementChild.cloneNode(true));
                    const footer = document.querySelector("#t_Footer");
                    const pager = report.querySelector(".t-Report-pagination");
                    const gap = () => footer.getBoundingClientRect().top - pager.getBoundingClientRect().bottom;
                    const pageFits = () => document.scrollingElement.scrollHeight===innerHeight;
                    const height = frame.clientHeight;
                    check(height>innerHeight*.6 && frame.scrollHeight>height && gap()>0 && gap()<75 && pageFits(),
                          "a long list uses the available height with pagination above the footer");
                    const pagerTop = pager.getBoundingClientRect().top;
                    frame.scrollTop = 100;
                    check(frame.scrollTop===100 && pager.getBoundingClientRect().top===pagerTop,
                          "pagination stays in place when rows scroll");
                    footer.style.height = "220px";
                    report.style.inlineSize = "375px";
                    window.dispatchEvent(new Event("resize"));
                    frame.scrollLeft = 60;
                    check(frame.clientHeight<height-150 && frame.scrollHeight>frame.clientHeight &&
                          gap()>0 && gap()<75 && pageFits() && frame.scrollLeft===60,
                          "the table resizes with a shorter, narrower view and contains column overflow");
                    const nextCell = report.querySelector('a[href="#next"]').parentElement;
                    const nextMarkup = '<a href="#new-page">Next</a>';
                    nextCell.innerHTML = nextMarkup;
                    document.querySelector(".inv-batch-detail").dispatchEvent(new Event("apexafterrefresh"));
                    for (const [href,label] of [["#previous","Previous"],["#new-page","Next"]]) {
                        const link = report.querySelector(`a[href="${href}"]`);
                        const glyph = link.querySelector('svg[aria-hidden="true"]');
                        const bounds = link.getBoundingClientRect();
                        check(link.getAttribute("aria-label")===label && glyph && bounds.width===bounds.height && bounds.width>=32,
                              "each refresh preserves functional, accessible square SVG pagination links");
                    }
                        const target = new URL(document.querySelector('a[title="View fields"]').href).searchParams;
                        check(target.get("p2_batch")==="7" && target.get("p2_document")==="11" && target.get("cs")==="fixture" &&
                              !calls.length, "View fields links to the signed document page");
                    } else {
                        await tick();
                        const request = calls[0].params;
                        check(calls[0].name==="LOAD_DOCUMENT_FIELDS" &&
                              (direct ? request.x03==="evidence-2" : request.x01==="11" && request.x02==="7"),
                              "Field requests use the current Direct execution or the batch and document pair");
                        const detail = document.querySelector(".inv-fields-detail");
                        const share = filterToolbar.querySelector("[data-share-pdf]");
                        const transcript=detail.querySelector("[data-transcript]");
                        const characters=filterToolbar.querySelector("[data-characters]"), download=filterToolbar.querySelector("[data-download-md]");
                        check(download.nextElementSibling===share && download.previousElementSibling===characters &&
                              download.querySelector("svg") && download.ariaLabel==="Download Markdown" &&
                              !download.textContent.trim() && !transcript.querySelector("summary"),"Count and Markdown precede Share");
                        check(download.hidden===transcript.hidden && characters.hidden===transcript.hidden &&
                              (download.hidden || (download.offsetWidth>0 && download.offsetWidth===download.offsetHeight)),
                              "Square Markdown button and count only when text exists");
                        if (mode==="lists") {
                            const article=transcript.querySelector("article");
                            const root=article.querySelector(":scope > ol");
                            check(root?.start===3 && root.children.length===3 && root.lastElementChild.value===5 &&
                                  article.querySelector("h4")?.textContent==="1. REQUISITOS" &&
                                  article.querySelector("p")?.textContent==="Se debe presentar:", "Preserve section and numbered items");
                            const nested=root.querySelector("li > ul > li > ol");
                            check(nested?.classList.contains("inv-list-paren") && nested.children.length===2 &&
                                  nested.firstElementChild.textContent==="Copia de la documentación" &&
                                  nested.getBoundingClientRect().left>root.querySelector("ul").getBoundingClientRect().left,
                                  "Nested indentation, numbering and joined word");
                            check(root.children[1].querySelector("ul li").textContent==="Resumen de la cuenta" &&
                                  article.querySelector(":scope > ul ul li")?.textContent==="<img>" && !article.querySelector("img"),
                                  "PDF boxes and unpositioned text both preserve nesting safely");
                            const lists=[...article.querySelectorAll(":scope > ol")];
                            check(lists.length===6 && lists[1].start===7 && lists[1].lastElementChild.value===8 &&
                                  lists[1].querySelectorAll(":scope > li > ol > li").length===2 &&
                                  lists[1].querySelector("ol ul li:last-child")?.textContent==="Copia",
                                  "Nested bullets and numbered parent survive page breaks and margin shifts");
                            check(lists[2].querySelector("ol")?.start===4 && lists[2].querySelector("ol > li:last-child")?.value===5 &&
                                  lists[2].querySelectorAll("ol ul li").length===2 && lists[2].lastElementChild.value===2 &&
                                  lists[3].children.length===2 && lists[3].querySelector("ol").children.length===1 &&
                                  lists.slice(3).map(ol=>ol.start).join()==="1,3,4",
                                  "Text indentation persists across pages, restart, missing and partial pages stay separate");
                            const search=filterToolbar.querySelector("input");
                            search.value="documentación";
                            search.dispatchEvent(new Event("input"));
                            check(article.querySelector("li mark")?.textContent==="documentación","Search nested text");
                            let blob;
                            URL.createObjectURL=b=>{blob=b;return "blob:fixture";};
                            HTMLAnchorElement.prototype.click=()=>{};
                            download.click();
                            const md=await blob.text();
                            check(md.includes(["3. Solicitud","    - Original","        1) Copia de la documentación",
                                  "        2) Otro soporte","    - Anexo","4. Comprobante","    - Resumen de la cuenta",
                                  "5. Cierre"].join("\\n")) && md.includes("- Otra lista\\n    - \\\\<img\\\\>\\n- Final") &&
                                  !md.includes("<mark"),"Markdown nesting, escaping and page continuation");
                            check(md.includes(["7. Adjuntos","    1) Factura","        - Original","        - Copia",
                                  "    2) Recibo","8. ENTREGA"].join("\\n")) &&
                                  md.includes(["1. Otro trámite","    4) Firma","    5) Sello","        - Digital",
                                  "        - Manual","2. Acuse","","1. Nueva lista","    1. Sublista","2. Segundo punto"].join("\\n")),
                                  "Markdown preserves exact nesting, numbers and independent lists across pages");
                            document.body.dataset.outcome="pass";
                            return;
                        }
                        if (mode==="hyphens") {
                            const article=transcript.querySelector("article");
                            const unwrap=text=>InvoiceTranscript.unwrap(text);
                            check(unwrap("docu-\\nmenta-\\nción")==="documentación" &&
                                  unwrap("REHABILI-\\nTACIÓN")==="REHABILITACIÓN" &&
                                  unwrap("no‑\\nlineal")==="no‑lineal" && unwrap("A -\\nB")==="A -\\nB" &&
                                  unwrap("PDF-\\nABC")==="PDF-ABC" && unwrap("123-\\n456")==="123-456",
                                  "Repeated splits, capitals, literal identifiers and non-breaking hyphens");
                            const expected=["Se verificó la documentación del prestador.","El tratamiento continúa.",
                                "La autorización está vigente.","RL-IPS-2026-0313, 10-20, técnico-legal y médico-quirúrgico.",
                                "Texto sin coordenadas.\\nOtra línea.\\nNo unir-\\n\\notra sección."];
                            check(JSON.stringify([...article.querySelectorAll("p")].map(p=>p.textContent))===JSON.stringify(expected),
                                  "Unwrap line, fragment and page breaks while retaining literal hyphens and paragraph breaks");
                            check([...article.querySelectorAll("tbody tr")].map(r=>r.cells[0].textContent).join("|")==="Procedimiento|Atención",
                                  "Rejoin discretionary hyphens inside and across table cells");
                            const search=filterToolbar.querySelector("input");
                            search.value="autorización";
                            search.dispatchEvent(new Event("input"));
                            check(article.querySelector("mark")?.textContent==="autorización","Search reconstructed words");
                            let blob;
                            URL.createObjectURL=b=>{blob=b;return "blob:fixture";};
                            HTMLAnchorElement.prototype.click=()=>{};
                            download.click();
                            const md=await blob.text();
                            check(expected.slice(0,4).every(p=>md.includes(p)) && md.includes("Texto sin coordenadas.") &&
                                  md.includes("| Procedimiento | 1 | 30 |\\n| Atención | 3 | 20 |") && !md.includes("<mark"),
                                  "Download the same words, cell contents and literal identifiers as Markdown");
                            document.body.dataset.outcome="pass";
                            return;
                        }
                        if (mode==="split") {
                            const article=transcript.querySelector("article");
                            const expected=[["Reparación de la cubierta","1","10"],
                                ...Array.from({length:21},(_,i)=>["B"+i,"2","20"]),
                                ["Entrega de material","3","30"],["C","4","40"]];
                            const actual=[...article.querySelectorAll("tbody tr")].map(r=>[...r.cells].map(c=>c.textContent));
                            check(article.children.length===1 && article.querySelectorAll("thead tr").length===1 &&
                                  JSON.stringify(actual)===JSON.stringify(expected),"Join split cells before reading the next row");
                            let blob;
                            URL.createObjectURL=b=>{blob=b;return "blob:fixture";};
                            HTMLAnchorElement.prototype.click=()=>{};
                            download.click();
                            const md=await blob.text();
                            check(md.trim()===["# Extracted text","","| Artículo | Unidades | Precio |","| --- | --- | --- |",
                                  ...expected.map(row=>"| "+row.join(" | ")+" |")].join("\\n"),"One line per logical Markdown row");
                            const line=(page,y,values)=>gridRow(page,y,values).filter(c=>c.TEXT_VALUE);
                            const titles=["Código","Servicio","Precio"];
                            const halves=(end,start)=>InvoiceTranscript.prepare([
                              ...gridRow(1,.83,titles),...line(1,.87,end),...gridRow(2,.06,titles),...line(2,.09,start)
                            ]).blocks;
                            const joined=halves(["A1","Ajuste de",""],["","la pieza","45"]);
                            check(joined.length===1 && joined[0].rows[0].join("|")==="A1|Ajuste de la pieza|45",
                                  "Continue a middle cell and complete the amount without a following row");
                            const separateTitle=halves(["A1","Servicio","45"],["","Otra sección",""]);
                            check(separateTitle[0].rows[0].join("|")==="A1|Servicio|45" &&
                                  JSON.stringify(separateTitle.slice(1)).includes("Otra sección"),"Retain standalone text");
                            const amounts=halves(["A1","Servicio",""],["","","35"]);
                            check(amounts.length===1 && amounts[0].rows[0].join("|")==="A1|Servicio|35",
                                  "Recover complementary columns");
                            const two=InvoiceTranscript.prepare([
                              ...gridRow(1,.85,["Ref","Concepto"]),...gridRow(1,.89,["ab-1","Trabajo de"]),
                              ...gridRow(2,.05,["Ref","Concepto"]),...line(2,.09,["","campo"])
                            ]).blocks;
                            check(two.length===1 && two[0].rows[0].join("|")==="ab-1|Trabajo de campo","Wrap in a two-column table");
                            for (const other of [["A2","otra pieza",""],["ab-2","otra pieza",""],["","otra pieza","99"]]) {
                                const separate=halves(["A1","Servicio","45"],other);
                                check(separate.length===1 && separate[0].rows[0].join("|")==="A1|Servicio|45" &&
                                      separate[0].rows[1].join("|")===other.join("|"),"Preserve distinct sparse rows with a new code or price");
                            }
                            document.body.dataset.outcome="pass";
                            return;
                        }
                        if (mode==="continued") {
                            const article=transcript.querySelector("article");
                            const rows=[...article.querySelectorAll("tbody tr")].map(r=>[...r.cells].map(c=>c.textContent));
                            check(article.querySelectorAll("table").length===1 && article.querySelectorAll("thead tr").length===1 &&
                                  article.querySelector("th").textContent==="Artículo" && rows.length===23 &&
                                  rows[0][0]==="A" && rows[21][0]==="B20" && rows[22].join(",")==="C,3,30",
                                  "One header and ordered rows across three pages, including repeated margin cells");
                            let blob;
                            URL.createObjectURL=b=>{blob=b;return "blob:fixture";};
                            HTMLAnchorElement.prototype.click=()=>{};
                            download.click();
                            const md=await blob.text();
                            const expected=["| Artículo | Unidades | Precio |","| --- | --- | --- |",
                                            ...rows.map(row=>"| "+row.join(" | ")+" |")];
                            check(md.trim()==="# Extracted text\\n\\n"+expected.join("\\n"),"One continuous Markdown table");
                            const tables=lines=>InvoiceTranscript.prepare(lines).blocks.filter(b=>b.columns);
                            const next=gridRow(2,.11,["D","4","40"]);
                            check(tables([...firstPage,...next])[0].rows.length===2,"Aligned continuation without a heading");
                            const pair=page=>[...gridRow(page,page===1 ? .83 : .08,["Item","Price"]),
                                              ...gridRow(page,page===1 ? .87 : .12,["Product","17"])];
                            const pairs=tables([...pair(1),...pair(2)]);
                            check(pairs.length===1 && pairs[0].rows.length===2,"Keep both identical data rows in a two-column table");
                            for (const other of [
                              [...gridRow(2,.04,["2. OTRA SECCIÓN"]),...gridRow(2,.08,headers),...next],
                              [...gridRow(2,.08,headers,.08),...gridRow(2,.11,["D","4","40"],.08)],
                              [...gridRow(2,.08,["Artículo","Unidades","Peso"]),...next],
                              [...gridRow(2,.4,headers),...gridRow(2,.43,["D","4","40"])],
                              [...gridRow(3,.08,headers),...gridRow(3,.11,["D","4","40"])],
                              [...gridRow(2,.08,headers),...next.map(c=>({...c,TEXT_TRUNCATED:1}))]
                            ]) check(tables([...firstPage,...other]).length===2,"Keep unrelated or incomplete tables separate");
                            document.body.dataset.outcome="pass";
                            return;
                        }
                        if (mode==="layout") {
                            const article=transcript.querySelector("article");
                            const content=article.textContent;
                            const sample=InvoiceTranscript.prepare([
                              {PAGE_NO:1,TEXT_VALUE:"1 / 2",EVIDENCE_BOX:[.1,.96,.3,.98]},
                              {PAGE_NO:2,TEXT_VALUE:"2 / 2",EVIDENCE_BOX:[.7,.96,.9,.98]},
                              {PAGE_NO:2,TEXT_VALUE:"Nota",EVIDENCE_BOX:[.3,.02,.4,.03]},
                              {PAGE_NO:2,TEXT_VALUE:"Nota",EVIDENCE_BOX:[.5,.02,.6,.03]},
                              {PAGE_NO:2,TEXT_VALUE:"1 / 2"}
                            ]);
                            check(sample.count===13 && sample.blocks[0].raw==="Nota\\nNota\\n1 / 2",
                                  "Count only retained text and keep same-page duplicates and unpositioned content");
                            check(article.querySelector("h3")?.textContent==="INFORME DE PRUEBA" &&
                                  article.querySelectorAll("h4").length===4 && content.indexOf("Footer")>content.indexOf("PRODUCTOS"),
                                  "Order by coordinates and split title, section and merged labels");
                            const clauses=[...article.querySelectorAll("h4")].slice(-2);
                            check(clauses[0].previousElementSibling.textContent.endsWith("denominará EL PRESTADOR, quien acepta las condiciones.") &&
                                  clauses[0].nextElementSibling.textContent==="El servicio se presta" &&
                                  clauses[1].nextElementSibling.textContent.startsWith("EL PRESTADOR prestará") &&
                                  clauses[1].nextElementSibling.nextElementSibling.textContent==="El plazo termina en diciembre.",
                                  "Join narrative fragments while retaining embedded and overlapping clause boundaries");
                            const pairs=[...article.querySelectorAll(".inv-document-pairs tbody tr")].map(r=>[...r.cells].map(c=>c.textContent));
                            check(JSON.stringify(pairs)===JSON.stringify([["REFERENCIA","ABC-27"],["RAZÓN SOCIAL","A | B <img> [x](bad)"],
                                  ["NIT","101-2"],["Correo",["correo","example.org"].join("@")],["FECHA","01/01/2026"]]) &&
                                  !article.querySelector("img,a"),"Geometry of horizontal and vertical pairs and safe values");
                            check(article.querySelector("table:last-of-type tbody td").textContent==="Pieza azul" &&
                                  article.querySelector("p:last-child").textContent==="Último\\nfragmento","Wrap table rows and preserve fallback text");
                            const search=filterToolbar.querySelector("input");
                            check(!/Page [1-5]|Página [12]|RL-IPS-0313/.test(content) &&
                                  content.match(/Contrato +de prueba/g)?.length===1 && content.includes("Footer") &&
                                  content.includes("separado.") && !content.includes("límite de otra sección") &&
                                  [...article.querySelectorAll("p")].some(p=>p.textContent.includes("remisión correspondiente") &&
                                      p.textContent.endsWith("se dividirá el total por el número de casos.")),
                                  "Remove repeated margins only, retain body text, unique notes and paragraph boundaries");
                            search.value="remisión correspondiente";
                            search.dispatchEvent(new Event("input"));
                            check(article.querySelector("p mark")?.textContent===search.value,"Search across a page break");
                            search.value="EL PRESTADOR";
                            search.dispatchEvent(new Event("input"));
                            check(article.querySelectorAll("p mark").length===2,"Find phrases across PDF fragment boundaries");
                            search.value="101-2";
                            search.dispatchEvent(new Event("input"));
                            check(article.querySelector("td mark")?.textContent==="101-2","Highlight paired value");
                            let blob;
                            URL.createObjectURL=b=>{blob=b;return "blob:fixture";};
                            HTMLAnchorElement.prototype.click=()=>{};
                            download.click();
                            const md=await blob.text();
                            check(md.includes("denominará EL PRESTADOR, quien acepta las condiciones.\\n\\n### PRIMERA. OBJETO.") &&
                                  md.includes("### SEGUNDA. PLAZO.\\n\\nEL PRESTADOR prestará"),"Same paragraph breaks in Markdown");
                            check(md.includes("## INFORME DE PRUEBA") && md.includes("### 1. EMPRESA") &&
                                  md.includes("| NIT | 101-2 |") && md.includes("| Pieza azul | 2 | 100 |") &&
                                  md.includes("A \\\\| B \\\\<img\\\\> \\\\[x\\\\](bad)") && !md.includes("<mark") &&
                                  md.includes("remisión correspondiente al servicio. Para calcular el indicador de oportunidad se dividirá") &&
                                  !/## Page |Página [12]|RL-IPS-0313/.test(md) && md.includes("Footer") &&
                                  md.match(/Contrato +de prueba/g)?.length===1 &&
                                  md.includes("\\n\\n    Último\\n    fragmento"),"Markdown tables, literal values and page boundaries");
                            document.body.dataset.outcome="pass";
                            return;
                        }
                        if (mode==="metadata") {
                            check(share.hidden && !transcript.hidden && characters.getAttribute("aria-expanded")==="true" &&
                                transcript.querySelectorAll("article p").length===2 && !transcript.querySelector("article h3") && !transcript.querySelector("[data-partial]").hidden &&
                                !detail.querySelector("img,script") && !detail.querySelector("[data-field-message]").textContent,
                                "Visible document with literal text, pages and truncation notice");
                            const article=transcript.querySelector("article"), paragraph=article.querySelector("p");
                            const padding=parseFloat(getComputedStyle(article).paddingInlineStart)+parseFloat(getComputedStyle(article).paddingInlineEnd);
                            check(getComputedStyle(paragraph).maxInlineSize==="none" &&
                                  Math.abs(paragraph.offsetWidth+padding-article.clientWidth)<2,
                                  "Paragraphs use the full text column beside the graph");
                            const panel=transcript.querySelector("aside");
                            const card=panel.querySelector(".inv-graph-node-label"), tag=panel.querySelector("#inv-related-title");
                            check(!panel.hidden && !panel.querySelector("h3,[data-relation]") && tag.textContent==="Knowledge Graph" &&
                                  !card.textContent && !panel.querySelector("a"),"In-graph tag with no extra header or footer");
                            const canvas=panel.querySelector("canvas"), context=canvas.getContext("2d");
                            const control=name=>panel.querySelector('[data-graph-action="'+name+'"]');
                            const zoom=()=>panel.querySelector("[data-graph-zoom]").textContent;
                            const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
                            if(control("motion").getAttribute("aria-pressed")==="true") control("motion").click();
                            check(panel.querySelector("[data-graph-nodes]").textContent==="0/9" &&
                                  panel.querySelector("[data-graph-links]").textContent==="0/8" && !panel.textContent.includes("ignore"),
                                  "Only local relationships are drawn before a selection");
                            for(const width of [270,550]) {
                                const host=panel.querySelector(".inv-graph-host");
                                host.style.width=width+"px";
                                const box=canvas.getBoundingClientRect(), tools=panel.querySelector(".inv-graph-controls").getBoundingClientRect();
                                const view=panel.querySelector(".inv-graph-viewport").getBoundingClientRect();
                                const badge=tag.getBoundingClientRect(), rem=parseFloat(getComputedStyle(document.documentElement).fontSize);
                                check(box.width>180 && box.height>150 && tools.left>=box.right-1 &&
                                      Math.abs(view.right-tools.right-.75*rem)<1 && Math.abs(view.bottom-tools.bottom-.75*rem)<1 &&
                                      [...host.querySelectorAll("[data-graph-action]")].every(b=>b.offsetWidth===2.25*rem && b.offsetHeight===2.25*rem),
                                      "Full-size graph controls in the bottom right "+width);
                                check(badge.bottom<tools.top && Math.abs(badge.left-view.left-.75*rem)<1 &&
                                      Math.abs(view.top-badge.top+.75*rem)<1,"Tag stays at the upper left "+width);
                                host.style.width="";
                            }
                            // Wait for the real canvas resize after restoring the responsive width.
                            await new Promise(resolve=>{
                                const ready=new ResizeObserver(()=>{ready.disconnect(); resolve();});
                                ready.observe(canvas);
                            });
                            await frame();
                            const end=context.lineTo, edges=[];
                            context.lineTo=function(x,y){ edges.push([x,y,this.getLineDash().length]); end.call(this,x,y); };
                            const draw=async action=>{
                                edges.length=0;
                                action();
                                await frame();
                                return edges.slice(-8);
                            };
                            const pointer=(type,x,y,button=0)=>{
                                const rect=canvas.getBoundingClientRect();
                                canvas.dispatchEvent(new PointerEvent(type,{button,pointerId:4,clientX:rect.left+x,clientY:rect.top+y}));
                            };
                            canvas.setPointerCapture=()=>{};
                            const drag=button=>{
                                pointer("pointerdown",10,12,button);
                                pointer("pointermove",40,27,button);
                                pointer("pointerup",40,27,button);
                            };
                            const start=await draw(()=>control("fit").click());
                            check(start.length===8 && start.filter(p=>p[2]).length===7,"Template-only edges are dashed");
                            const shifted=await draw(()=>drag(0));
                            check(shifted.every(([x,y],i)=>Math.abs(x-start[i][0]-30)<1 && Math.abs(y-start[i][1]-15)<1),
                                  "Left drag moves the entire graph");
                            const rotated=await draw(()=>drag(2));
                            check(rotated.some(([x,y],i)=>Math.hypot(x-shifted[i][0],y-shifted[i][1])>5),"Right drag rotates nodes");
                            control("zoom-in").click();
                            check(zoom()==="125%","Related zoom button");
                            canvas.dispatchEvent(new WheelEvent("wheel",{deltaY:-80,cancelable:true}));
                            check(parseInt(zoom())>125,"Related wheel zoom");
                            const reset=await draw(()=>control("fit").click());
                            check(zoom()==="100%" && JSON.stringify(reset)===JSON.stringify(start),"Fit restores camera");
                            const [x,y]=reset[1];
                            pointer("pointerdown",x,y);
                            pointer("pointerup",x,y);
                            canvas.dispatchEvent(new PointerEvent("pointerleave"));
                            await frame();
                            const link=card.querySelector("a"), rect=link.getBoundingClientRect();
                            const checkAccent=color=>check(getComputedStyle(card).borderColor===color &&
                                getComputedStyle(card,"::after").backgroundImage.split(color).length===4,
                                "Card border, connector and dot match the node "+color);
                            checkAccent("rgb(8, 106, 178)");
                            check(link.getAttribute("href").endsWith("?p2_test=report0") &&
                                  card.querySelector("small").textContent==="Same template" && !card.hidden &&
                                  document.elementFromPoint(rect.left+4,rect.top+5)===link,
                                  "Clickable link and reason stay on the node after leaving the canvas");
                            link.focus();
                            link.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape",bubbles:true}));
                            check(!card.textContent && document.activeElement===canvas,"Escape on a link returns focus to the graph");
                            pointer("pointerdown",x,y);
                            pointer("pointerup",x,y);
                            const filter=control("filter");
                            check(!control("focus") && !filter.disabled && filter.ariaPressed==="false" &&
                                  filter.firstElementChild.getBoundingClientRect().width>0,"Relationship filter replaces centering only here");
                            const filtered=await draw(()=>filter.click());
                            check(filtered.length===1 && filtered[0][2]===0 && !card.textContent &&
                                  panel.querySelector("[data-graph-nodes]").textContent==="0/2" &&
                                  filter.ariaPressed==="true" && filter.title==="Show all documents" &&
                                  !filter.firstElementChild.getBoundingClientRect().width &&
                                  filter.lastElementChild.getBoundingClientRect().width>0 &&
                                  getComputedStyle(filter).backgroundColor==="rgb(199, 70, 52)",
                                  "Filter hides template-only nodes, links and their pinned card");
                            const key=key=>canvas.dispatchEvent(new KeyboardEvent("keydown",{key,cancelable:true}));
                            key("PageUp");
                            check(card.querySelector("a").textContent==="<em>other.pdf" && !panel.querySelector("em") &&
                                  card.querySelector("small").textContent==="Shared claim","Navigate to the previous visible document");
                            control("zoom-in").click();
                            const restored=await draw(()=>filter.click());
                            check(restored.length===8 && restored.filter(e=>e[2]).length===7 &&
                                  filter.ariaPressed==="false" && zoom()==="125%" &&
                                  card.querySelector("small").textContent==="Shared claim","Restore suggestions without losing selection or zoom");
                            await draw(()=>filter.click());
                            key("PageUp");
                            check(!panel.querySelector("a") && card.textContent==="report.pdfCurrent PDF",
                                  "Selecting the current PDF removes the previous link");
                            checkAccent("rgb(191, 62, 48)");
                            key("Escape");
                            check(!filter.disabled && filter.ariaPressed==="true" && !panel.querySelector("a"),"Dismiss without resetting filter");
                            key("PageDown");
                            key("PageDown");
                            check(card.querySelector("small").textContent==="Shared claim","Keyboard skips filtered documents");
                            context.lineTo=end;
                            if (matchMedia("(min-width:52rem)").matches)
                                check(panel.getBoundingClientRect().left>transcript.querySelector("article").getBoundingClientRect().right,
                                    "Relationships appear beside the text");
                            check(characters.textContent==="50 characters" &&
                                  getComputedStyle(characters).fontWeight==="400","Count stored text only");
                            const table=detail.querySelector(".inv-fields-scroll tbody");
                            check(table.rows.length===2 && !table.querySelector("button") && table.textContent.includes("Metadata") &&
                                table.textContent.includes("<img src=x>") && table.rows[1].cells[3].textContent==="0",
                                "Read-only JSON values, even without extraction fields");
                            const value=table.rows[0].cells[3].querySelector("span"), preview=detail.querySelector("[data-cell-preview]");
                            check(value.tabIndex===0 && value.scrollHeight>value.clientHeight &&
                                  value.clientHeight<=Math.ceil(parseFloat(getComputedStyle(value).lineHeight)*2) &&
                                  getComputedStyle(value).webkitLineClamp==="2","Long values have a two-line limit");
                            value.dispatchEvent(new MouseEvent("mouseenter"));
                            check(preview.matches(":popover-open") && preview.textContent===value.textContent &&
                                  !preview.querySelector("img"),"Hover shows the complete literal value");
                            value.dispatchEvent(new MouseEvent("mouseleave"));
                            check(!preview.matches(":popover-open"),"Preview dismissed");
                            value.focus();
                            check(preview.matches(":popover-open"),"Keyboard also shows the full value");
                            value.blur();
                            const search=filterToolbar.querySelector("input");
                            search.value="case";
                            search.dispatchEvent(new Event("input"));
                            check(table.rows.length===1 && table.rows[0].querySelector("mark") && !transcript.hidden,"Filter metadata");
                            characters.click();
                            check(transcript.hidden && !download.hidden && characters.getAttribute("aria-expanded")==="false","Collapse from header");
                            search.value="FIRST";
                            search.dispatchEvent(new Event("input"));
                            check(!table.rows.length && !transcript.hidden && characters.getAttribute("aria-expanded")==="true" &&
                                  transcript.querySelector("article mark").textContent==="first" &&
                                  !detail.querySelector("[data-field-message]").textContent,"Find text without matching fields");
                            filterToolbar.querySelector("#inv-document-clear").click();
                            check(!transcript.querySelector("mark") && table.rows.length===2,"Reset marks and fields");
                            let file,filename;
                            URL.createObjectURL=blob=>{file=blob;return "blob:fixture";};
                            HTMLAnchorElement.prototype.click=function(){filename=this.download;};
                            download.click();
                            const md=await file.text();
                            check(filename==="report.md" && !md.includes("RAT-2026") && md.includes("Partial text") &&
                                !md.includes("## Page ") && md.includes("    <script>bad</scr"+"ipt>\\n    first\\n\\n    ![x]"),"Safe literal Markdown in source order");
                            document.body.dataset.outcome = "pass";
                            return;
                        }
                        check(transcript.hidden,"No empty text panel when fragments are unavailable");
                        check(!share.hidden,"Owner can open PDF permissions");
                        const sharing = detail.querySelector("#inv-share-pdf");
                        share.click();
                        check(sharing.ariaBusy==="true" && !sharing.querySelector("[role=status]").textContent &&
                              sharing.querySelector("[data-recipient]").selectedOptions[0].text==="Select user",
                              "No transient message or false empty state while reading permissions");
                        await tick();
                        const kind=sharing.querySelector("select"),recipient=sharing.querySelector("[data-recipient]");
                        const grant=sharing.querySelector("[data-grant]");
                        check(grant.querySelector("svg") && !grant.textContent.trim() && grant.ariaLabel==="Add reader" &&
                              grant.offsetWidth===grant.offsetHeight && grant.offsetWidth>0,"Square, accessible add reader icon");
                        recipient.style.height="2.7rem";
                        const box=recipient.closest("label").getBoundingClientRect(), plus=grant.getBoundingClientRect();
                        check(Math.abs(box.height-plus.height)<1 && Math.abs(box.top-plus.top)<1 &&
                              Math.abs(plus.width-plus.height)<1 &&
                              Math.abs(plus.right-grant.parentElement.getBoundingClientRect().right)<1,
                              "Add button follows the inset control height and stays in the row");
                        check(share.querySelector("svg") && recipient.options[1].value==="READER" && grant.disabled &&
                              !sharing.querySelector("input") && sharing.querySelector(".inv-scroll-frame").hidden,
                              "Select from eligible readers, no empty table");
                        kind.value="group";
                        kind.dispatchEvent(new Event("change"));
                        check(recipient.options[2].value==="Administrators","System group in PDF sharing choices");
                        recipient.selectedIndex=1;
                        recipient.dispatchEvent(new Event("change"));
                        grant.click();
                        await tick();
                        check(sharing.open && !sharing.querySelector("em") && sharing.querySelector("tbody td").textContent.includes("<em>") &&
                              !recipient.disabled && recipient.options.length===2 && recipient.options[1].value==="Administrators" &&
                              grant.disabled && !sharing.querySelector(".inv-scroll-frame").hidden,
                              "Show group names as text and prevent duplicate grants");
                        const headings=sharing.querySelectorAll("thead th");
                        check(!sharing.querySelector("[role=status]").textContent && headings[2].textContent==="Access" &&
                              sharing.querySelector("tbody td:nth-child(3)").textContent==="Read" &&
                              headings[3].textContent==="Actions" && getComputedStyle(headings[3]).whiteSpace==="nowrap",
                              "Read access belongs to the row and Actions stays on one line");
                        sharing.querySelector("tbody button").click();
                        await tick();
                        check(!sharing.querySelector("tbody tr") && !recipient.disabled && recipient.options.length===3,
                              "Revoke the PDF grant and restore eligible group");
                        sharing.querySelector("[data-close]").click();
                        const visibleRows = () => [...detail.querySelectorAll("tbody tr")];
                        check(heading.textContent===(direct ? "direct.pdf" : "sample.pdf") &&
                              visibleRows().map(row => row.cells[0].textContent).join()==="1,2,3" &&
                              visibleRows().map(row => row.cells[2].textContent).join()==="Required,Optional,Required" &&
                              visibleRows().map(row => row.cells[5].textContent).join()==="PDF,VLM,OCR" &&
                              !document.querySelector("#inv-fields-dialog"), "File name, applicability, and methods appear on the page");
                        const search = filterToolbar.querySelector('input[aria-label="Search text and fields"]');
                        const clear = filterToolbar.querySelector("#inv-document-clear");
                        search.value = " REF: ref-7 ";
                        search.dispatchEvent(new InputEvent("input", {isComposing:true}));
                        check(visibleRows().length===3, "Search waits for text composition to finish");
                        search.dispatchEvent(new CompositionEvent("compositionend"));
                        check(visibleRows().length===1 && visibleRows()[0].querySelector("th").textContent==="Reference",
                              "Search matches evidence literally and ignores case");
                        check(visibleRows()[0].querySelector("mark")?.textContent==="Ref: REF-7", "Evidence match is marked");
                        search.value = "[no matches]";
                        search.dispatchEvent(new Event("input"));
                        check(!visibleRows().length && detail.querySelector("[data-field-message]").textContent.includes("No fields match"),
                              "Unmatched searches show an empty-state message");
                        clear.click();
                        check(visibleRows().length===3 && document.activeElement===search && clear.hidden, "Clear restores the report");
                        const review = document.querySelector("#inv-field-review");
                        check(review.parentElement===document.body && !review.closest("#wwvFlowForm"),
                              "The review form opens outside the APEX page form");
                        if (direct) {
                            check(!detail.querySelector('[aria-label="Review Invoice number"]'), "Read direct fields cannot be reviewed");
                            detail.querySelector('[aria-label="Review Total"]').click();
                            check(review.open && review.querySelector("[data-suggestion]").textContent==="300.00",
                                  "Direct approval shows the existing suggestion");
                            review.querySelector("[data-approve]").click();
                            await tick();
                            const approval = calls.find(call=>call.name==="SAVE_DIRECT_REVIEW").params;
                            check(!review.open && approval.x03==="APPROVE" && approval.x04==="" &&
                                  visibleRows()[1].textContent.includes("Approved"), "Direct approval reloads the fields page");
                        }
                        detail.querySelector(direct ? '[aria-label="Review Reference"]' : '[aria-label="Review Invoice number"]').click();
                        const correction = review.querySelector("form");
                        check(review.open && !correction.hidden, "Correction opens for the selected field");
                        correction.elements.value.value = "QA-CORRECTED";
                        correction.elements.reason.value = "Confirmed visually";
                        correction.requestSubmit();
                        check(correction.elements.value.readOnly, "The form is locked during the save");
                        await tick();
                        if (direct) {
                            const request = calls.filter(call=>call.name==="SAVE_DIRECT_REVIEW").at(-1).params;
                            check(request.x03==="CORRECT" && request.x04==="QA-CORRECTED" && request.x05==="Confirmed visually",
                                  "Direct correction sends its value and reason");
                        } else {
                            const request = calls.find(call=>call.name==="APPROVE_DOCUMENT_FIELD").params;
                            check(request.x01==="11" && request.x02==="7" && request.x03===25 && request.x04===12 &&
                                  request.x05==="QA-CORRECTED", "Batch correction retains the batch, document, result and row revision");
                        }
                        check(!review.open && detail.textContent.includes("QA-CORRECTED"), "The saved value is shown in the report");
                    }
                    document.body.dataset.outcome = "pass";
                })().catch(error => { document.body.dataset.outcome = error.message; });
                """
                self.run_controls((), harness, markup if listing else '<form id="wwvFlowForm">' + markup + '</form>')

    def run_controls(self, page_numbers, harness, markup="", *, reduced_motion=False):
        regions = []
        for number in page_numbers:
            source = next((APP / "pages").glob(f"p{number}-*.apx")).read_text(encoding="utf8")
            region = re.search(r"```html\n(.*?)\n[ \t]*```", source, re.S)[1]
            if number == "00006":
                css = re.search(r"```css\n(.*?)\n\s*```", source, re.S)[1]
                regions.append(f'<style>{css}</style>')
                if "<!-- region source -->" in markup:
                    markup = markup.replace("<!-- region source -->", region)
                    continue
                region = f'<section class="inv-pdf-input">{region}</section>'
            regions.append(region)
        code = "\n".join((FILES / filename).read_text(encoding="utf8") for filename in
                         ("invoice-editor.js", "invoice-monitor.js", "invoice-graph.js", "invoice-assistant.js"))
        catalog = json.loads((ROOT / "source/invoice-catalog.json").read_text(encoding="utf8"))
        styles = (FILES / "invoice.css").read_text(encoding="utf8")
        html = "<!doctype html><meta charset=utf-8><style>" + styles + "</style><body>" + global_markup() + markup + "".join(regions)
        html += "<script>const catalog=" + json.dumps(catalog) + ";\n" + code + "\n" + harness + "</script>"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "controls.html"
            path.write_text(html, encoding="utf8")
            motion = ["--force-prefers-reduced-motion"] if reduced_motion else []
            run = subprocess.run([BROWSER, "--headless", "--disable-gpu", "--disable-background-networking", *motion,
                                  "--no-first-run", "--window-size=1447,1018", "--user-data-dir=" + str(Path(temp) / "profile"),
                                  "--dump-dom", "--virtual-time-budget=4000", path.as_uri()],
                                 capture_output=True, timeout=45)
            result = re.search(rb'<body data-outcome="([^"]+)"', run.stdout)
            self.assertEqual(result[1] if result else None, b"pass", result[1].decode() if result else None)
