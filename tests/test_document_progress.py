import io
import json
import unittest
from unittest.mock import Mock, patch

from PIL import Image
from pypdf import PdfWriter

from extractor.checkpoint import ContinueDocument, DocumentProgress
from extractor.segmentation import stream_document


class DocumentProgressTests(unittest.TestCase):
    def test_resume_skips_saved_pages_and_preserves_ocr_on_all_100_pages(self):
        pdf = PdfWriter()
        for _ in range(100):
            pdf.add_blank_page(width=80, height=30)
        buf = io.BytesIO()
        pdf.write(buf)
        pages = []
        visited = []

        def recognize(data, index, capture, review):
            visited.append(index)
            lines = [([[1, 1], [79, 20]], "informemensualpendiente", .8)]
            review(index, Image.new("RGB", (80, 30), "white"), lines)
            capture(lines, 80, 30)

        def exchange(message):
            kind, payload = message
            if kind == "start":
                self.assertEqual(payload, 100)
                return len(pages)
            if kind == "review":
                return {"1": "informe mensual pendiente"}
            page, corrected, pending = payload
            self.assertEqual((corrected, pending), (1, 0))
            fragment, = page[6]
            self.assertEqual(fragment["ocr_original"], "informemensualpendiente")
            self.assertEqual(fragment["text"], "informe mensual pendiente")
            pages.append(page[0])
            if len(pages) == 51:
                raise ContinueDocument

        channel = Mock()
        channel.recv.side_effect = lambda: exchange(channel.send.call_args.args[0])
        with patch("extractor.segmentation.recognize", recognize):
            with self.assertRaises(ContinueDocument):
                stream_document(buf.getvalue(), channel)
            stream_document(buf.getvalue(), channel)
        self.assertEqual(visited, list(range(100)))
        self.assertEqual(pages, list(range(1, 101)))

    def test_interrupted_page_reuses_only_confirmed_batches(self):
        cursor, vision = Mock(), Mock()
        vision.transcribe.return_value = {"1": "informe mensual"}
        first = DocumentProgress(cursor, ("id", "first"), vision, 100)
        with patch("extractor.checkpoint.time.monotonic", side_effect=[50, 90]):
            first("review", b"sheet one")
            with self.assertRaises(ContinueDocument):
                first("review", b"sheet two")
        cache = cursor.var.return_value.setvalue.call_args.args[1]
        self.assertEqual(len(json.loads(cache)), 1)
        self.assertEqual(cursor.callproc.call_args.args[0], "inv_data.inv_test_worker.checkpoint")
        cursor.connection.commit.assert_called_once()
        cursor.var.return_value.getvalue.return_value.read.return_value = cache
        resumed = DocumentProgress(cursor, ("id", "second"), vision, float("inf"))
        resumed("start", 100)
        self.assertEqual(resumed("review", b"sheet one"), vision.transcribe.return_value)
        vision.transcribe.assert_called_once_with(b"sheet one")
        resumed("review", b"sheet two")
        self.assertEqual(vision.transcribe.call_count, 2)
