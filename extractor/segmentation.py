"""Stream Document pages from the isolated parser. Only the parent accesses OCI."""
from contextlib import closing

import pypdfium2 as pdfium

from .documents import InputError, native_text, open_reader, readable, recognize
from .geometry import document_lines, document_page
from .ocr_review import review_lines


def _page(data, index, page, text, transcribe):
    ocr_page = None
    corrections = {}
    pending = set()

    def capture(lines, width, height):
        nonlocal ocr_page
        ocr_page = document_lines(lines, width, height)

    def review(_, image, lines):
        corrections.update(review_lines(image, lines, transcribe, pending))

    if not readable(text):
        recognize(data, index, capture=capture, review=review)
    rendered = document_page(page, index + 1, ocr_page, corrections)
    if not rendered:
        raise InputError("page_render_failed")
    return rendered, len(corrections), len(pending)


def stream_document(data, channel):
    def exchange(kind, value):
        channel.send((kind, value))
        return channel.recv()

    reader = open_reader(data)
    with pdfium.PdfDocument(data) as pdf:
        if len(pdf) != len(reader.pages):
            raise InputError("page_count_mismatch")
        done = exchange("start", len(pdf))
        for index in range(done, len(pdf)):
            with closing(pdf[index]) as page:
                result = _page(data, index, page, native_text(reader.pages[index]),
                               lambda jpeg: exchange("review", jpeg))
            exchange("page", result)
