import sqlite3
import unittest
from unittest.mock import Mock, patch

from extractor.documents import InputError
from extractor.worker import DocumentWorker
from extractor.segmentation import stream_document
from scripts.sample_zip import LINES, sample_pdf
from tests import test_apex_ui


class TemplateModeTests(unittest.TestCase):
    def test_direct_template_selector_labels_modes_and_returns_prefix(self):
        page = (test_apex_ui.APP / "pages/p00006-probar-pdf.apx").read_text(encoding="utf8")
        lov = page.split("pageItem P6_ROUTE (", 1)[1].split("sqlQuery: ", 1)[1].splitlines()[0]
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("""
            attach database ':memory:' as inv_data;
            create table inv_data.inv_v_test_templates (name, prefix, is_default, direct_mode);
            insert into inv_data.inv_v_test_templates values
              ('Billing', 'source/billing/', 0, 'fields'),
              ('Contracts', 'source/contracts/', 1, 'segments'),
              ('Archive', 'source/archive/', 0, null);
        """)
        self.assertEqual(db.execute(lov).fetchall(), [
            ("[Document] Contracts", "source/contracts/"),
            ("[Extract] Archive", "source/archive/"),
            ("[Extract] Billing", "source/billing/"),
        ])

    def test_direct_segments_skip_fields_and_vision_but_zip_uses_saved_fields(self):
        template = {"direct_mode": "segments", "fields": [
            {"key": "number", "type": "string", "labels": ["Factura No."]}
        ]}
        data = sample_pdf()
        stage = Mock()
        worker = DocumentWorker(vision=Mock())
        try:
            stage.return_value = 0
            worker.segment(data, stage, 30)
            self.assertEqual([c.args[0] for c in stage.call_args_list], ["start", "page"])
            worker.vision.assert_not_called()
            page, corrected, pending = stage.call_args.args[1]
            self.assertEqual((corrected, pending), (0, 0))
            self.assertEqual(page[4:6], ("native", 1))
            passage, = page[6]
            self.assertEqual(passage["text"].splitlines(), LINES)
            self.assertEqual(passage["cut"], 0)
            self.assertEqual(len(passage["box"]), 4)
            result, = worker.extract(data, template)
            self.assertEqual(result["normalized"], "DEMO-001")
            worker.vision.assert_called_once()
        finally:
            worker.close()

    def test_scanned_pdf_splits_long_lines_and_rejects_partial_results(self):
        text = "Contrato firmado " * 45

        def recognize(data, index, capture, review):
            capture([([[1, 1], [9, 4]], text, .99)], 10, 10)
            return text

        channel = Mock()
        channel.recv.return_value = 0
        data = sample_pdf(scan=True)
        with patch("extractor.segmentation.recognize", recognize):
            stream_document(data, channel)
            page, _, _ = channel.send.call_args.args[0][1]
            self.assertEqual(page[4:6], ("ocr", 2))
            self.assertEqual(" ".join(row["text"] for row in page[6]), text.strip())
            for row in page[6]:
                self.assertLessEqual(len(row["text"]), 500)
                self.assertEqual(row["box"], [.1, .1, .9, .4])
                self.assertEqual(row["cut"], 0)
            with patch("extractor.geometry.MAX_TEST_FRAGMENTS", 1):
                stream_document(data, channel)
                self.assertEqual(channel.send.call_args.args[0][1][0][5], 2)
            with patch("extractor.segmentation.document_page", return_value=None), self.assertRaisesRegex(InputError, "page_render_failed"):
                stream_document(data, channel)

    @unittest.skipUnless(test_apex_ui.BROWSER, "Local Chromium required")
    def test_editor_validates_mode_changes_and_saves_segments(self):
        harness = """
        let saved;
        window.apex = {server:{process:async (name,data)=>{
          if (name==="ABRIR") return {definition:JSON.stringify({name:"Contracts",direct_mode:"segments",fields:[]})};
          if (name!=="GUARDAR") throw Error(name);
          saved=JSON.parse(data.f01.join(""));
          return {id:"40",editUrl:"?p11_template=40"};
        }}};
        (async()=>{
          await InvoiceEditor.start();
          const mode=document.getElementById("inv-direct-mode");
          const save=document.querySelector(".inv-template-save");
          const submit=async()=>{ save.click(); await new Promise(resolve=>setTimeout(resolve,0)); };
          if (mode.labels[0].querySelector("span").textContent!=="Template type" ||
              [...mode.options].map(option=>option.value+"="+option.text).join()!=="fields=Extract,segments=Document")
            throw Error("show template types without changing stored modes");
          if (mode.value!=="segments" || !save.disabled) throw Error("load saved mode");
          mode.value="fields"; mode.dispatchEvent(new Event("change"));
          if (save.disabled) throw Error("mode only change");
          await submit();
          if (saved || !document.querySelector("#inv-message.inv-error")) throw Error("require fields");
          mode.value="segments"; mode.dispatchEvent(new Event("change"));
          if (!save.disabled) throw Error("reverting mode resets save");
          const name=document.getElementById("inv-name");
          name.value="New contracts"; name.dispatchEvent(new Event("input"));
          await submit();
          if (saved.direct_mode!=="segments" || saved.fields.length) throw Error("save segments");
          document.body.dataset.outcome="pass";
        })().catch(e=>{document.body.dataset.outcome="failure: "+e.message;});
        """
        test_apex_ui.ApexControlsTest().run_controls(
            ("00011",), harness,
            '<input type="hidden" id="P11_TEMPLATE" value="39"><button class="inv-template-save">Save</button>')
