from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from extractor.documents import recognize
from extractor.ocr_recovery import MAX_RETRIES, recover_lines
from scripts.sample_zip import sample_pdf


def scan(rows):
    page = Image.new("RGB", (400, 200 + rows * 20), "white")
    draw = ImageDraw.Draw(page)
    for n in range(rows):
        top = 25 + n * 20
        for left in (20, 240):
            for x in range(left, left + 90, 6):
                # Stagger the strokes so they resemble glyphs instead of solid table rules.
                offset = (x - left) // 6 % 2
                draw.rectangle((x, top + offset, x + 1, top + 10 + offset), fill="black")
    return page


def test_missing_cell_recovers_before_price_and_does_not_duplicate_it():
    price = ([[235, 20], [335, 20], [335, 38], [235, 38]], "$42.000", .99)
    engine = Mock(return_value=([["Consulta", .96]], []))
    lines = recover_lines(engine, scan(1), [price])
    assert lines == [([[20, 25], [106, 25], [106, 37], [20, 37]], "Consulta", .96), price]
    assert engine.call_args.kwargs == {"use_det": False, "use_cls": False}
    assert recover_lines(engine, scan(1), lines) == lines
    assert engine.call_count == 1


def test_failed_or_uncertain_read_never_erases_evidence_or_logs_text(caplog):
    first = [([[20, 25], [106, 37]], "recognized", .99)]
    engine = Mock(side_effect=[([["guess", .6]], []), RuntimeError("private document")])
    assert recover_lines(engine, scan(2), first) == first
    assert "private document" not in caplog.text
    assert engine.call_count == 2


def test_bounded_recovery_when_detector_misses_everything():
    engine = Mock(return_value=(None, []))
    assert recover_lines(engine, scan(0), []) == []
    engine.assert_not_called()
    assert recover_lines(engine, scan(25), []) == []
    assert engine.call_count == MAX_RETRIES


def test_recognize_uses_same_recovered_evidence_for_text_and_geometry():
    capture = Mock()
    line = ([[12, 23], [100, 37]], "recovered", .98)
    engine = Mock(return_value=(None, []))
    with patch("extractor.documents._ocr_engine", engine), patch(
        "extractor.ocr_recovery.recover_lines", return_value=[line]
    ) as retry:
        assert recognize(sample_pdf(scan=True), 0, capture) == "recovered"
    assert retry.call_args.args[0] is engine
    assert capture.call_args.args[0] == [line]


def test_visual_review_rejects_altered_numbers_identifiers_and_invented_terms():
    from extractor.ocr_review import review_lines

    image = scan(1)
    box = [[20, 25], [106, 37]]
    read = Mock(return_value={"1": "Modificación", "2": "Atención", "3": "Valor 120",
                              "4": "RL-IPS-0312", "5": "Sin renovación automática", "6": "Fecha 31/12/2028"})
    lines = [(box, s, .87) for s in ("Modificaci6n", "Atenci\ufffdn", "Valor 1 20",
                                       "RL-IPS-0311", "Sin renovación", "Fecha 31/12/2027")]
    assert review_lines(image, lines, read) == {0: "Modificación", 1: "Atención"}
    read.assert_called_once()
    assert read.call_args.args[0].startswith(b"\xff\xd8")
    read.reset_mock()
    assert review_lines(image, [(box, "Texto legible", .99), (box, "123.450", .7)], read) == {}
    read.assert_not_called()


def test_review_prioritizes_suspect_characters_and_visits_every_batch():
    from extractor.ocr_review import review_lines

    box = [[20, 25], [106, 37]]
    lines = [(box, "Contratodeprestacion", .99)] * 110
    lines.append((box, "Atenci6n", .99))
    read = Mock(side_effect=[{"1": "Atención"}, {}] + [{"1": "Contrato de prestación"}] * 5)
    pending = set()
    changes = review_lines(scan(1), lines, read, pending)
    assert changes[110] == "Atención" and changes[95] == "Contrato de prestación"
    assert read.call_count == 7
    assert pending == set(range(111)) - changes.keys()


def test_visual_review_resolves_letters_in_words_without_changing_codes():
    from extractor.ocr_review import review_lines

    box = [[20, 25], [106, 37]]
    lines = [(box, text, .8) for text in ("EIpresentecontrato", "RL-I2", "Vigencia 2026")]
    read = Mock(return_value={"1": "El presente contrato", "2": "RL-l2", "3": "Vigencia 2020"})
    assert review_lines(scan(1), lines, read) == {0: "El presente contrato"}


def test_section_zero_requires_independent_number_and_matching_visual_transcription():
    from extractor.ocr_review import review_lines

    box = [[20, 25], [106, 37]]
    for raw, number in (("0o1", "001"), ("Oo8", "008"), ("07o", "070"), ("1o0", "100")):
        original = "Clausula" + raw + ".Objeto"
        proposed = "Cláusula " + number + ". Objeto"
        lines = [(box, number, .99), (box, original, .97)]
        pending = set()
        assert review_lines(scan(1), lines, lambda _: {"1": proposed}, pending) == {1: proposed}
        assert not pending
        assert lines[1][1] == original


def test_section_review_keeps_conflicts_prices_codes_dates_and_unverified_changes_pending():
    from extractor.ocr_review import review_lines

    box = [[20, 25], [106, 37]]
    for header, score, raw, proposed in (
        ("999", .99, "Clausula0o1.Objeto", "Cláusula 001. Objeto"),
        ("001", .8, "Clausula0o1.Objeto", "Cláusula 001. Objeto"),
        ("001", .99, "Clausula0o1.Objeto", "Cláusula 002. Objeto"),
        ("001", .99, "Clausula0o1.Objeto", "Clausula0o1.Objeto"),
        ("001", .99, "Clausula0o1.Objeto", "Cláusula 0o1. Objeto"),
        ("001", .99, "Clausula0o1.Objeto", None),
        ("001", .99, "Clausula0o1.Monto 200", "Cláusula 001. Monto 300"),
        ("001", .99, "Clausula0o1.Vence 31/12/2026", "Cláusula 001. Vence 31/12/2027"),
        ("001", .99, "Clausula0o1.RL-1o2", "Cláusula 001. RL-102"),
        ("001", .99, "Valor0o1.COP", "Valor 001. COP"),
        ("001", .99, "Clausula011.Objeto", "Cláusula 001. Objeto"),
    ):
        lines = [(box, header, score), (box, raw, .85)]
        pending = set()
        assert review_lines(scan(1), lines, lambda _: {"1": proposed}, pending) == {}
        assert pending == {1}
