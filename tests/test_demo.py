import json
import unittest
from pathlib import Path

from extractor.documents import page_texts
from extractor.fields import extract
from scripts.sample_zip import sample_pdf


class DemoTest(unittest.TestCase):
    def test_billing_defaults_to_cop_for_a_total_printed_with_a_dollar_sign(self):
        template = json.loads((Path(__file__).resolve().parents[1] / "source/invoice-catalog.json").read_text(encoding="utf-8"))
        for printed_total, currency in (("$ 8.000,50", "COP"), ("USD 8.000,50", "USD")):
            with self.subTest(printed_total=printed_total):
                fields = extract([(1, "native", f"TOTAL: {printed_total}")], template)
                total = next(field for field in fields if field["key"] == "valor_total_factura")
                self.assertEqual((total["status"], total["normalized"], total["currency"]),
                                 ("found", "8000.50", currency))

    def test_public_sample_without_external_corpus(self):
        template = json.loads((Path(__file__).resolve().parents[1] / "source/invoice-catalog.json").read_text(encoding="utf-8"))
        values = {r["key"]:r.get("normalized") for r in extract(page_texts(sample_pdf()), template)}
        self.assertEqual(values["numero_factura"], "DEMO-001")
        self.assertEqual(values["anio_factura"], "2026")
        self.assertEqual(values["valor_total_factura"], "25000")
        self.assertIsNone(values["cufe"])

