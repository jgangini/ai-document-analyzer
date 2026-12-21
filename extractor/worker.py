"""Bound the wall time of one document, including native PDF and ONNX calls."""
import multiprocessing
import logging
import time

from .documents import InputError, page_texts, recognize
from .fields import extract
from .geometry import ocr_lines, preview_pages, vision_pages
from .segmentation import stream_document


class DocumentError(Exception):
    """A permanent document error, safe to record without its contents."""


def _retry_missing_fields(data, pages, native_pages, template, geometry, ocr, fields):
    pending = {field["key"] for field in fields if field["status"] in ("absent", "invalid")}
    if pending and native_pages:
        try:
            ocr_pages = [(number, "ocr", ocr(data, number - 1) if number in native_pages else text)
                         for number, _, text in pages]
        except Exception:
            # A failed scan cannot settle whether candidates on other pages are unique.
            logging.getLogger(__name__).warning("ocr_fallback_unavailable")
        else:
            scanned = {field["key"]: field for field in extract(ocr_pages, template, geometry, field_keys=pending)
                       if field["status"] != "absent"}
            for index, field in enumerate(fields):
                candidate = scanned.get(field["key"])
                if candidate and (field["status"] == "absent" or candidate["status"] != "invalid"):
                    fields[index] = candidate


def _extract_document(data, template, channel=None):
    contacted_ocr = False
    geometry = {}

    def ocr(content, index):
        nonlocal contacted_ocr
        if channel is not None and not contacted_ocr:
            channel.send(("stage", "OCR"))
            contacted_ocr = True

        def capture(lines, width, height):
            geometry[index + 1] = ocr_lines(lines, width, height)

        return recognize(content, index, capture=capture)

    pages = list(page_texts(data, ocr=ocr))
    native_pages = {number for number, method, _ in pages if method == "native"}
    fields = extract(pages, template, geometry)
    _retry_missing_fields(data, pages, native_pages, template, geometry, ocr, fields)

    if channel is None:
        return fields
    channel.send(("stage", "EXTRACT_FIELDS"))
    channel.send(("stage", "LOCATE_EVIDENCE"))
    return fields, preview_pages(data, fields, geometry, native_pages=native_pages)


def _serve(channel):
    # Parser diagnostics can quote bytes from uploaded documents.
    logging.getLogger("pypdf").setLevel(logging.CRITICAL + 1)
    try:
        while True:
            request = channel.recv()
            if request is None:
                return
            operation, data, options = request
            try:
                if operation == "vision":
                    result = vision_pages(data, options)
                elif operation == "document":
                    result = stream_document(data, channel)
                else:
                    template, track = options
                    result = _extract_document(data, template, channel if track else None)
                channel.send((True, result))
            except InputError as exc:
                channel.send((False, str(exc)))
            except Exception as exc:
                channel.send((False, type(exc).__name__))
    except EOFError:
        pass
    finally:
        channel.close()


class DocumentWorker:
    def __init__(self, seconds=150, *, vision=None):
        self.seconds = seconds
        self.vision = vision
        self.process = None
        self.channel = None

    def segment(self, data, handle, seconds):
        return self._request(("document", data, None), seconds, handle=handle)

    def extract(self, data, template, on_stage=None):
        options = (template, on_stage is not None)
        result = self._request(("extract", data, options), self.seconds, on_stage)
        if self.vision is not None:
            fields = result if on_stage is None else result[0]
            try:
                self.vision(fields, template, lambda preferred: self._request(("vision", data, preferred), 12))
            except DocumentError:
                logging.getLogger(__name__).warning("vision_render_unavailable")
        return result

    def _request(self, request, seconds, on_stage=None, handle=None):
        if self.process is None:
            context = multiprocessing.get_context("spawn")
            self.channel, child = context.Pipe()
            self.process = context.Process(target=_serve, args=(child,), daemon=True)
            self.process.start()
            child.close()
        try:
            self.channel.send(request)
            deadline = time.monotonic() + seconds
            while self.channel.poll(max(0, deadline - time.monotonic())):
                ok, result = self.channel.recv()
                if ok in ("start", "page", "review"):
                    self.channel.send(handle(ok, result))
                    continue
                if ok != "stage":
                    break
                on_stage(result)
            else:
                raise DocumentError("document_timeout")
        except (EOFError, OSError) as exc:
            self.close()
            raise DocumentError("document_worker_exit") from exc
        except Exception:
            self.close()
            raise
        if not ok:
            raise DocumentError(result)
        return result

    def close(self):
        if self.process is not None:
            self.process.terminate()
            self.process.join(timeout=3)
            if self.process.is_alive():
                self.process.kill()
                self.process.join()
            self.channel.close()
            self.process.close()
            self.process = None

