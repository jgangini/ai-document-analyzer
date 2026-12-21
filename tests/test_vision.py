import json
from unittest.mock import MagicMock, Mock, call

import pytest
from oci.exceptions import ServiceError
from oci.generative_ai_inference import models

from extractor import vision, worker as worker_module
from extractor.worker import DocumentWorker, _extract_document
from scripts.sample_zip import sample_pdf


def _field(key, label, kind="string", applicability="required"):
    return {"key": key, "labels": [label], "label": label, "type": kind, "applicability": applicability}


def _fallback(monkeypatch, responses, *, model="meta.llama-test-vision", **settings):
    connection, signer, client = Mock(), Mock(), Mock()
    cursor = Mock()
    context = MagicMock()
    context.__enter__.return_value = cursor
    connection.cursor.return_value = context
    cursor.fetchone.return_value = (json.dumps({
        "enabled": "Y", "region": "us-ashburn-1", "model": model,
        "compartment": "ocid1.compartment.oc1..example", **settings,
    }),)
    client.chat.side_effect = responses
    factory = Mock(return_value=client)
    monkeypatch.setattr(vision, "GenerativeAiInferenceClient", factory)
    return vision.VisionFallback(connection, signer), cursor, client, factory


def _response(data, *, cohere=False):
    text = json.dumps(data) if not isinstance(data, str) else data
    if cohere:
        response = models.CohereChatResponseV2(finish_reason="COMPLETE", message=models.CohereAssistantMessageV2(
            content=[models.CohereTextContentV2(text=text)]))
    else:
        response = models.GenericChatResponse(choices=[models.ChatChoice(finish_reason="stop",
            message=models.AssistantMessage(content=[models.TextContent(text=text)]))])
    return Mock(data=Mock(chat_response=response))


@pytest.mark.parametrize("response,status", [
    (Mock(), "vision_ready"),
    (ServiceError(404, "NotAuthorizedOrNotFound", {}, "unavailable"), "vision_access_denied"),
])
def test_gemini_access_check_only_sends_fixed_text(monkeypatch, response, status):
    fallback, _, client, factory = _fallback(monkeypatch, [response], enabled="N")
    assert vision.probe_gemini(fallback.connection, fallback.signer) == status
    assert factory.call_args.kwargs["signer"] is fallback.signer
    details, = client.chat.call_args.args
    assert details.compartment_id == "ocid1.compartment.oc1..example"
    assert details.serving_mode.model_id == "google.gemini-2.5-flash"
    assert details.serving_mode.serving_type == "ON_DEMAND"
    message, = details.chat_request.messages
    content, = message.content
    assert content.type == "TEXT" and content.text == "Reply OK."


@pytest.mark.parametrize("model", ["meta.llama-test-vision", "cohere.command-a-vision"])
def test_only_required_unresolved_fields_use_regional_on_demand_vision(monkeypatch, model):
    reply = _response({"amount": {"value": "$ 25.000,00", "evidence": "Total: $ 25.000,00"},
                       "date": {"value": "2026-13-40", "evidence": "Fecha: 2026-13-40"},
                       "keep": {"value": "DUPLICATE", "evidence": "No. DUPLICATE"},
                       "optional": {"value": "NEW", "evidence": "Optional: NEW"}},
                      cohere=model.startswith("cohere."))
    fallback, cursor, client, factory = _fallback(monkeypatch, [reply], model=model)
    fields = [_field("amount", "Total", "currency"), _field("date", "Fecha", "date"),
              _field("keep", "No."), _field("optional", "Optional", applicability="optional")]
    fields[0]["definition"] = "Final amount payable, excluding subtotals."
    initial = [{"key": "amount", "status": "absent"},
               {"key": "date", "status": "invalid", "page": 2, "original": "?"},
               {"key": "keep", "status": "found", "original": "ORIGINAL", "method": "native"},
               {"key": "optional", "status": "absent"}]
    results = initial.copy()
    render = Mock(return_value=[(2, b"synthetic-image")])
    fallback(results, {"fields": fields}, render)
    render.assert_called_once_with([2])
    cursor.execute.assert_called_once_with("select inv_data.inv_vision_settings.extraction_snapshot() from dual")
    assert factory.call_args.args == ({"region": "us-ashburn-1"},)
    assert factory.call_args.kwargs["timeout"] == (3, 12)
    assert results[0] == {"key": "amount", "status": "found", "page": 2, "method": "genai",
                          "original": "$ 25.000,00", "normalized": "25000.00", "currency": None,
                          "evidence": "Total: $ 25.000,00"}
    assert results[1:] == initial[1:]
    details, = client.chat.call_args.args
    assert details.compartment_id == "ocid1.compartment.oc1..example"
    assert details.serving_mode.serving_type == "ON_DEMAND"
    assert details.serving_mode.model_id == model
    assert details.chat_request.api_format == ("COHEREV2" if model.startswith("cohere.") else "GENERIC")
    text, image = details.chat_request.messages[1].content
    assert json.loads(text.text) == [
        {"key": "amount", "kind": "currency", "labels": ["Total"],
         "description": "Final amount payable, excluding subtotals."},
        {"key": "date", "kind": "date", "labels": ["Fecha"], "description": ""},
    ]
    assert image.image_url.url == "data:image/jpeg;base64,c3ludGhldGljLWltYWdl"
    assert not details.chat_request.tools


@pytest.mark.parametrize("prompt,expected_part", [
    ("Use the invoice date.\nSkip the due date.", True),
    ("x" * (vision.MAX_PROMPT_CHARS + 1), False),
])
def test_custom_preferences_keep_template_fields_and_evidence_validation(monkeypatch, prompt, expected_part):
    fallback, _, client, _ = _fallback(monkeypatch, [_response({
        "date": {"value": "2026-12-07", "evidence": "Due date: 2026-12-07"},
    })], prompt=prompt)
    row = {"key": "date", "status": "absent"}
    results = [row]
    fallback(results, {"fields": [_field("date", "Invoice date", "date")]}, lambda _: [(1, b"invoice-page")])
    request = client.chat.call_args.args[0].chat_request
    assert request.messages[0].content[0].text == vision.SYSTEM
    fields, *additional, image = request.messages[1].content
    assert json.loads(fields.text)[0]["labels"] == ["Invoice date"]
    assert image.type == "IMAGE"
    if expected_part:
        assert [part.text for part in additional] == ["Preferencias adicionales de extracción:\n" + prompt]
    else:
        assert not additional
    assert results == [row]


@pytest.mark.parametrize("settings", [{"enabled": "N"}, {"region": "bad.host"},
                                       {"model": "ocid1.generativeaiendpoint.oc1..example"}])
def test_disabled_or_invalid_configuration_never_renders_or_creates_client(monkeypatch, settings):
    fallback, _, _, factory = _fallback(monkeypatch, [], **settings)
    render = Mock()
    result = {"key": "date", "status": "absent"}
    results = [result]
    fallback(results, {"fields": [_field("date", "Fecha", "date")]}, render)
    render.assert_not_called()
    factory.assert_not_called()
    assert results == [result]


def test_no_settings_read_when_required_fields_are_found_or_already_ambiguous(monkeypatch):
    fallback, cursor, _, factory = _fallback(monkeypatch, [])
    render = Mock()
    fallback([{"key": "name", "status": "found"}, {"key": "date", "status": "ambiguous"}],
             {"fields": [_field("name", "Name"), _field("date", "Fecha", "date")]}, render)
    cursor.execute.assert_not_called()
    render.assert_not_called()
    factory.assert_not_called()


@pytest.mark.parametrize("responses", [
    [_response({"item": {"value": "One", "evidence": "Product: One"}}),
     _response({"item": {"value": "Two", "evidence": "Product: Two"}})],
    [_response({"item": {"value": "One", "evidence": "Other label: One"}}), _response({})],
    [_response('{"item":{"value":"One","value":"Two","evidence":"Product: One"}}')],
    [_response('Extra text\n```json\n{"item":{"value":"One","evidence":"Product: One"}}\n```')],
    [_response({"item": {"value": "One", "evidence": "Product: One"}}),
     ServiceError(403, "Forbidden", {}, "document text must stay out of the log")],
])
def test_conflicting_unsupported_or_unavailable_vision_keeps_original_result(monkeypatch, caplog, responses):
    fallback, _, _, _ = _fallback(monkeypatch, responses)
    result = {"key": "item", "status": "absent"}
    results = [result]
    fallback(results, {"fields": [_field("item", "Product")]},
             lambda _: [(1, b"first"), (2, b"second")][:len(responses)])
    assert results == [result]
    assert "document text" not in caplog.text


def test_worker_ocr_fills_missing_fields_and_preserves_native_preview(monkeypatch):
    def recognize(_data, index, *, capture):
        assert index == 0
        lines = [
            ([[10, 10], [40, 10], [40, 14], [10, 14]], "Factura No.: OCR-002", .9),
            ([[10, 20], [21, 20], [21, 24], [10, 24]], "Paciente:", .9),
            ([[24, 20], [39, 20], [39, 24], [24, 24]], "Persona Demo", .9),
        ]
        capture(lines, 100, 100)
        return "\n".join(line[1] for line in lines)

    scan = Mock(side_effect=recognize)
    monkeypatch.setattr(worker_module, "recognize", scan)
    template = {"fields": [_field("number", "Factura No."), _field("patient", "Paciente"),
                           _field("note", "Nota", applicability="optional")]}
    channel = Mock()
    fields, (page,) = _extract_document(sample_pdf(), template, channel)
    number, patient, note = fields
    assert (number["normalized"], number["method"]) == ("DEMO-001", "native")
    assert number["box"]
    assert (patient["normalized"], patient["method"], patient["box"]) == (
        "Persona Demo", "ocr", [.24, .20, .39, .24])
    assert note == {"key": "note", "status": "absent"}
    assert page[4] == "native" and any("DEMO-001" in row["text"] for row in page[-1])
    assert [args.args[0][1] for args in channel.send.call_args_list] == [
        "OCR", "EXTRACT_FIELDS", "LOCATE_EVIDENCE"]
    scan.assert_called_once()


def test_worker_ocr_reuses_scanned_pages_and_keeps_conflicts_for_review(monkeypatch):
    def pages(data, ocr):
        yield 1, "native", "Reference: PDF-01"
        yield 2, "ocr", ocr(data, 1)
        yield 3, "native", "A second page with PDF text"

    scanned_pages = ["Person: One\nOptional: Found", "Scanned page", "Person: Two"]
    scan = Mock(side_effect=lambda _data, index, **_: scanned_pages[index])
    monkeypatch.setattr(worker_module, "page_texts", pages)
    monkeypatch.setattr(worker_module, "recognize", scan)
    fields = _extract_document(b"fixture", {"fields": [
        _field("reference", "Reference"), _field("person", "Person"),
        _field("bonus", "Optional", applicability="optional"),
    ]})
    assert [c.args[1] for c in scan.call_args_list] == [1, 0, 2]
    assert [(f["status"], f.get("normalized")) for f in fields] == [
        ("found", "PDF-01"), ("ambiguous", None), ("found", "Found")]


def test_worker_ocr_failure_keeps_native_value_without_logging_document_text(monkeypatch, caplog):
    scan = Mock(side_effect=RuntimeError("Private text"))
    monkeypatch.setattr(worker_module, "recognize", scan)
    number = _field("number", "Factura No.")
    fields = _extract_document(sample_pdf(), {"fields": [number]})
    scan.assert_not_called()
    assert fields[0]["normalized"] == "DEMO-001"

    fields = _extract_document(sample_pdf(), {"fields": [number, _field("date", "Due date", "date")]})
    scan.assert_called_once()
    assert fields[0]["normalized"] == "DEMO-001"
    assert fields[1] == {"key": "date", "status": "absent"}
    assert "ocr_fallback_unavailable" in caplog.text and "Private text" not in caplog.text


@pytest.mark.parametrize(("alias", "method"), [("Factura", "genai"), ("Factura No.", "native")])
def test_worker_uses_vision_only_if_the_real_pdf_is_missing_the_required_field(monkeypatch, alias, method):
    fallback, _, client, _ = _fallback(monkeypatch, [_response(
        '```json\n{"item":{"value":"DEMO-001","evidence":"Factura No.: DEMO-001"}}\n```',
    )], model="google.gemini-2.5-flash")
    worker = DocumentWorker(vision=fallback)
    execution = Mock()
    execution.attach_mock(client.chat, "chat")
    try:
        # The shorter alias lacks a deterministic match against the complete printed label.
        template = {"fields": [_field("item", alias)]}
        result, pages = worker.extract(sample_pdf(), template, on_stage=execution.stage)
    finally:
        worker.close()
    assert result[0]["method"] == method
    assert result[0]["normalized"] == "DEMO-001"
    assert result[0]["page"] == pages[0][0] == 1
    if method == "genai":
        client.chat.assert_called_once()
        stages = execution.mock_calls
        chat_index = next(i for i, invocation in enumerate(stages) if invocation[0] == "chat")
        assert call.stage("OCR") in stages[:chat_index]
        assert client.chat.call_args.args[0].chat_request.messages[1].content[1].image_url.url.startswith(
            "data:image/jpeg;base64,/9j/")
    else:
        client.chat.assert_not_called()
        assert call.stage("OCR") not in execution.mock_calls


@pytest.mark.parametrize("model", ["google.gemini-2.5-flash", "cohere.command-a-vision"])
def test_visual_review_after_recovery_retains_original_ocr_and_box(monkeypatch, model):
    from extractor import documents, ocr_recovery

    first = ([[10, 10], [190, 30]], "Tarifa 52.000", .99)
    recovered = ([[10, 31], [190, 51]], "Rehabilitaci6nfisica", .98)
    monkeypatch.setattr(documents, "_ocr_engine", Mock(return_value=([first], [])))
    monkeypatch.setattr(ocr_recovery, "recover_lines", lambda engine, image, lines: lines + [recovered])
    reply = _response({"1": "Rehabilitación física", "2": "Tarifa 99.000"}, cohere=model.startswith("cohere."))
    fallback, _, client, _ = _fallback(monkeypatch, [reply], model=model, prompt="Private instructions")
    channel = Mock()
    from extractor.segmentation import stream_document

    def receive():
        kind, payload = channel.send.call_args.args[0]
        return fallback.transcribe(payload) if kind == "review" else 0

    channel.recv.side_effect = receive
    stream_document(sample_pdf(scan=True), channel)
    page, corrected, pending = channel.send.call_args.args[0][1]
    assert (corrected, pending) == (1, 0)
    raw = Mock()
    raw.recv.side_effect = [0, {}, None]
    stream_document(sample_pdf(scan=True), raw)
    baseline, corrected, pending = raw.send.call_args.args[0][1]
    assert (corrected, pending) == (0, 1)
    passage, = page[-1]
    assert passage["text"] == "Tarifa 52.000\nRehabilitación física"
    assert passage["correction"] == "vlm"
    assert passage["ocr_original"] == baseline[-1][0]["text"] == "Tarifa 52.000\nRehabilitaci6nfisica"
    assert passage["box"] == baseline[-1][0]["box"]
    assert [item.args[0][0] for item in channel.send.call_args_list] == ["start", "review", "page"]
    details, = client.chat.call_args.args
    assert details.serving_mode.model_id == model
    assert "Private instructions" not in str(details.chat_request)


@pytest.mark.parametrize("bad", ["not json", '{"1":"one","1":"two"}', OSError("private")])
def test_unavailable_visual_transcription_keeps_ocr(monkeypatch, bad, caplog):
    fallback, _, _, _ = _fallback(monkeypatch, [bad if isinstance(bad, Exception) else _response(bad)])
    assert fallback.transcribe(b"crop") == {}
    assert "private" not in caplog.text
    disabled, _, _, factory = _fallback(monkeypatch, [], enabled="N")
    assert disabled.transcribe(b"crop") == {}
    factory.assert_not_called()
