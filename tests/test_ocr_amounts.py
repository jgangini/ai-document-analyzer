"""Currency extraction must preserve the scanned page and original evidence."""
import json
import unittest
from decimal import Decimal
from pathlib import Path

from extractor.fields import extract

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / ".source/test/04_facturas"


class MetadataTemplates(unittest.TestCase):
    def test_template_paths_match_each_document_type(self):
        for folder, name, count in (
            ("01_contratos", "Contracts", 26),
            ("02_autorizaciones", "Authorizations", 42),
            ("03_reportes_accidente", "Accident Reports", 34),
            ("04_facturas", "Billing", 18),
        ):
            with self.subTest(template=name):
                slug = name.lower().replace(" ", "-")
                template = json.loads((ROOT / "fixtures" / f"{slug}-template.json").read_bytes())
                self.assertEqual(template["name"], name)
                fields = template["fields"]
                self.assertEqual(len({field["key"] for field in fields}), len(fields))
                if name != "Billing":
                    self.assertEqual(template["direct_mode"], "segments")
                    self.assertEqual(len(fields), count)
                metadata = [field for field in fields if field.get("field_source") == "metadata"]
                self.assertEqual(len(metadata), count)
                for field in metadata:
                    self.assertNotIn("labels", field)
                    self.assertNotIn("definition", field)
                expected = {f["json_path"]: f["json_type"] for f in metadata}
                self.assertEqual(len(expected), count)
                samples = ROOT / ".source/test" / folder
                if not samples.is_dir():
                    self.skipTest("Local JSON corpus unavailable")
                documents = list(samples.glob("*.json"))
                self.assertTrue(documents)
                for sample in documents:
                    data = json.loads(sample.read_bytes())
                    nested = data.pop("DSMetadata_por_cada_tipo_documental")
                    values = {"$." + key: value for key, value in data.items()}
                    values.update({"$.DSMetadata_por_cada_tipo_documental." + key: value
                                   for key, value in nested.items()})
                    types = {str: "string", int: "number", float: "number", bool: "boolean"}
                    self.assertEqual(expected, {path: types[type(value)] for path, value in values.items()})


@unittest.skipUnless(SAMPLES.is_dir(), "Local scanned invoice corpus unavailable")
class InvoiceCorpus(unittest.TestCase):
    def test_pdf_totals_without_access_to_metadata(self):
        from extractor.worker import _extract_document

        template = json.loads((ROOT / "fixtures/ocr-json-template.json").read_bytes())
        for stem, page in (("BOFE175209", 1), ("BOFE179345", 1), ("BOFE186093", 2), ("MEDI26108725", 1)):
            with self.subTest(invoice=stem):
                pdf, = SAMPLES.glob(f"Factura_{stem}_FICTICIO*.pdf")
                fields = _extract_document(pdf.read_bytes(), template)
                total, = (field for field in fields if field["key"] == "valor_total_factura")
                self.assertEqual(total["status"], "found")
                self.assertEqual((total["method"], total["page"]), ("ocr", page))
                self.assertEqual(len(total["box"]), 4)
                self.assertEqual(total["original"], total["evidence"])
                metadata = json.loads(pdf.with_suffix(".json").read_bytes(), parse_float=Decimal)
                self.assertEqual(Decimal(total["normalized"]), metadata["DSMetadata_por_cada_tipo_documental"]["NMValor"])


def rotate(box, turns):
    x0, y0, x1, y1 = box
    for _ in range(turns):
        x0, y0, x1, y1 = 1 - y1, x0, 1 - y0, x1
    return [x0, y0, x1, y1]


class ScannedAmounts(unittest.TestCase):
    cells = [
        ("Impuesto", [.40, .45, .53, .47]),
        ("85,40", [.82, .45, .91, .47]),
        ("ImporteCOP", [.40, .48, .53, .50]),
        ("$", [.66, .48, .68, .50]),
        ("1.235,40", [.78, .48, .91, .50]),
        ("Artículos", [.40, .51, .53, .53]),
        ("12", [.87, .51, .91, .53]),
    ]

    def result(self, cells, turns=0, incomplete=False):
        fragments = [(text, rotate(box, turns)) for text, box in cells]
        pages = [(1, "ocr", ""), (2, "ocr", "\n".join(t for t, _ in fragments))]
        field = dict(key="importe", labels=["Importe", "Total"], type="currency", currency="COP")
        return extract(pages, {"fields": [field]}, {2: (len(cells) + incomplete, fragments)})[0]

    def test_distant_amount_in_rotated_column(self):
        for turns in range(4):
            with self.subTest(turns=turns):
                result = self.result(self.cells, turns)
                self.assertEqual(result["status"], "found")
                self.assertEqual(result["normalized"], "1235.40")
                self.assertEqual(result["page"], 2)
                self.assertEqual(result["evidence"], "1.235,40")
                self.assertEqual(result["box"], rotate(self.cells[4][1], turns))

    def test_no_guess_from_incomplete_or_unrelated_column(self):
        self.assertEqual(self.result(self.cells, incomplete=True)["status"], "absent")
        for cells in (self.cells[1:], self.cells[2:],
                      self.cells + [("Saldo", [.70, .48, .76, .50])],
                      self.cells + [("50,00", [.70, .48, .76, .50])]):
            for turns in range(4):
                with self.subTest(turns=turns, extra=cells[-1][0]):
                    self.assertNotEqual(self.result(cells, turns)["status"], "found")


    def test_no_bypass_from_rotated_fallback_or_price_header(self):
        for turns in range(4):
            for cells in (
                [self.cells[2], self.cells[4]],
                [("Unitario", [.55, .12, .64, .15]), ("Total COP", [.72, .12, .80, .15]),
                 ("COP 1.020", [.72, .17, .80, .20])],
                self.cells[:3] + [("50,00", [.60, .48, .68, .50]), self.cells[4]],
            ):
                with self.subTest(turns=turns, cells=cells):
                    self.assertNotEqual(self.result(cells, turns)["status"], "found")

    def test_valid_alternative_below_remains_ambiguous(self):
        cells = self.cells[:3] + [self.cells[4], ("2.000,00", [.40, .51, .52, .53])]
        self.assertEqual(self.result(cells)["status"], "ambiguous")

    def test_unrelated_quantity_header_on_another_row(self):
        cells = self.cells + [("Cant.", [.40, .10, .50, .12])]
        for turns in range(4):
            self.assertEqual(self.result(cells, turns)["normalized"], "1235.40")
