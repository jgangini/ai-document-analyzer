"""Locate preview evidence on the same visible PDFium canvas used for the JPEG."""
import io
import math
import re
import sys
from contextlib import closing

import pypdfium2 as pdfium

MAX_IMAGES = 16
MAX_IMAGE_BYTES = 256 * 1024
MAX_PAGE_FRAGMENTS = 120
MAX_TEST_FRAGMENTS = 800
MAX_SOURCE_LINES = 1000
MAX_OCR_LINE_CHARS = 2001
MAX_FRAGMENT_CHARS = 500


def _bounds(points, width, height):
    if len(points) < 2 or width <= 0 or height <= 0:
        return None
    x, y = zip(*points)
    edges = (min(x) / width, min(y) / height, max(x) / width, max(y) / height)
    if not all(math.isfinite(v) for v in edges):
        return None
    box = [round(max(0, min(1, v)), 6) for v in edges]
    return box if box[0] < box[2] and box[1] < box[3] else None


def document_lines(lines, width, height):
    return len(lines), [(text, _bounds(points, width, height)) for points, text, _ in lines]


def ocr_lines(lines, width, height):
    bounded = [(s[:MAX_OCR_LINE_CHARS], _bounds(points, width, height)) for points, s, _ in lines[:MAX_SOURCE_LINES]]
    return len(lines), bounded


def _ocr_match(lines, field):
    value = field["original"]
    evidence = field.get("evidence", "")
    pattern = re.compile(r"(?<!\w)" + re.escape(value) + r"(?!\w)")
    matches = [(s, box) for s, box in lines if box and s == evidence and value in s]
    if not matches:
        matches = [(s, box) for s, box in lines if box and pattern.search(s)]
    return (matches[0][0][:250], matches[0][1]) if len(matches) == 1 else None


def _unique_hit(text, value):
    with closing(text.search(value, match_case=True, match_whole_word=True)) as search:
        hit = search.get_next()
        return hit if hit and search.get_next() is None else None


def _native_match(text, bitmap, page, field):
    value = field["original"]
    hit = _unique_hit(text, value)
    if not hit:
        evidence = field.get("evidence", "")
        if value not in evidence or len(evidence) <= len(value):
            return None
        hit = _unique_hit(text, evidence)
        value = evidence
    if not hit or text.count_rects(*hit) != 1:
        return None
    box = _bitmap_box(text.get_rect(0), bitmap, bitmap.get_posconv(page))
    return (value[:250], box) if box else None


def _bitmap_box(rect, bitmap, position):
    left, bottom, right, top = rect
    corners = [position.to_bitmap(x, y) for x in (left, right) for y in (bottom, top)]
    return _bounds(corners, bitmap.width, bitmap.height)


def _native_lines(text, page, bitmap, limit):
    left, bottom, right, top = page.get_bbox()
    position = bitmap.get_posconv(page)
    lines = []
    total = 0
    for index in range(text.count_rects()):
        x0, y0, x1, y1 = text.get_rect(index)
        visible = max(x0, left), max(y0, bottom), min(x1, right), min(y1, top)
        if visible[0] >= visible[2] or visible[1] >= visible[3]:
            continue
        total += 1
        if len(lines) < limit:
            label = text.get_text_bounded(*visible).strip()
            box = _bitmap_box(visible, bitmap, position)
            if label and box:
                lines.append((label, box))
            else:
                total -= 1
    return total, lines


def _jpeg(bitmap):
    with bitmap.to_pil().convert("RGB") as image:
        for quality in (70, 35):
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=quality)
            if output.tell() <= MAX_IMAGE_BYTES:
                return output.getvalue()
    return None


def _segments(lines, corrections):
    """Join neighboring lines into page-local passages that fit INV_V_TEST_FRAGMENTS."""
    text = raw = ""
    bounds = None
    for i, (original, box) in enumerate(lines):
        original = original.strip()
        label = corrections.get(i, original)
        if not label:
            continue
        if text and bounds and box and len(text) + 1 + len(label) <= MAX_FRAGMENT_CHARS:
            gap = box[1] - bounds[3]
            height = box[3] - box[1]
            if -height <= gap <= 1.5 * height and box[0] < bounds[2] and box[2] > bounds[0]:
                text += "\n" + label
                raw += "\n" + original
                bounds = [min(bounds[0], box[0]), min(bounds[1], box[1]),
                          max(bounds[2], box[2]), max(bounds[3], box[3])]
                continue
        if text:
            yield text, bounds, raw
        while len(label) > MAX_FRAGMENT_CHARS:
            end = label.rfind(" ", 1, MAX_FRAGMENT_CHARS + 1)
            if end < 0:
                end = MAX_FRAGMENT_CHARS
            yield label[:end], box, label[:end]
            original = label = label[end:].lstrip()
        text, bounds, raw = label, box, original
    if text:
        yield text, bounds, raw


def _locate_fields(fields, number, ocr_page, text, bitmap, page):
    # Truncated OCR candidates cannot prove a unique field match.
    candidates = ocr_page[1] if ocr_page and ocr_page[0] == len(ocr_page[1]) else []
    for field in fields:
        if field.get("page") != number or not field.get("original") or field.get("box"):
            continue
        try:
            match = _ocr_match(candidates, field) if field["method"] == "ocr" else _native_match(text, bitmap, page, field)
        except (pdfium.PdfiumError, ValueError):
            continue
        if match:
            field["anchor_text"], field["box"] = match


def _render(page, number, fields, ocr_page, limit, native_page, segment, corrections):
    width, height = page.get_size()
    if min(width, height) <= 0 or not math.isfinite(width * height):
        return None
    with closing(page.render(scale=min(2, 1280 / max(width, height)))) as bitmap:
        picture = _jpeg(bitmap)
        if not picture:
            return None
        with closing(page.get_textpage()) as text:
            method = "native" if native_page or ocr_page is None else "ocr"
            source_limit = sys.maxsize if segment else limit
            total, lines = _native_lines(text, page, bitmap, source_limit) if method == "native" else ocr_page
            if segment:
                if total > len(lines):
                    return None
                passages = list(_segments(lines, corrections))
                total = len(passages)
            else:
                passages = [(label, box, label) for label, box in lines[:limit]]
            _locate_fields(fields, number, ocr_page, text, bitmap, page)
        fragments = [{"text": label[:MAX_FRAGMENT_CHARS], "box": box, "cut": int(len(label) > MAX_FRAGMENT_CHARS),
                      **({"ocr_original": raw, "correction": "vlm"} if raw != label else {})}
                     for label, box, raw in passages[:limit]]
        return number, bitmap.width, bitmap.height, picture, method, total, fragments


def document_page(page, number, ocr_page, corrections):
    return _render(page, number, [], ocr_page, sys.maxsize, ocr_page is None, True, corrections)


def preview_pages(data, fields, ocr_pages, *, native_pages=()):
    images = []
    remaining_fragments = MAX_TEST_FRAGMENTS
    try:
        doc = pdfium.PdfDocument(data)
    except pdfium.PdfiumError:
        return images
    with doc:
        matched = [f["page"] for f in fields if f.get("page")]
        numbers = list(dict.fromkeys([*matched, *range(1, len(doc) + 1)]))[:MAX_IMAGES]
        for number in sorted(numbers):
            try:
                with closing(doc[number - 1]) as page:
                    image = _render(page, number, fields, ocr_pages.get(number),
                                    min(MAX_PAGE_FRAGMENTS, remaining_fragments), number in native_pages, False, {})
            except (pdfium.PdfiumError, OverflowError, ValueError):
                continue
            if image:
                remaining_fragments -= len(image[-1])
                images.append(image)
    return images


def vision_pages(data, preferred, limit=3):
    images = []
    with pdfium.PdfDocument(data) as doc:
        numbers = dict.fromkeys([*preferred, *range(1, len(doc) + 1)])
        for number in [n for n in numbers if 1 <= n <= len(doc)][:limit]:
            try:
                with closing(doc[number - 1]) as page:
                    width, height = page.get_size()
                    if min(width, height) <= 0 or not math.isfinite(width * height):
                        continue
                    with closing(page.render(scale=min(2.5, 1800 / max(width, height)))) as bitmap:
                        image = _jpeg(bitmap)
                    if image:
                        images.append((number, image))
            except (pdfium.PdfiumError, OverflowError, ValueError):
                continue
    return images
