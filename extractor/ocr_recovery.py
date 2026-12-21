"""Read horizontal text that the page detector missed, using the same OCR model."""

import logging
from itertools import islice

import numpy as np


MAX_RETRIES = 24
MIN_CONFIDENCE = 0.85


def _runs(mask):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return edges.reshape(-1, 2).tolist()


def _missing_regions(image, lines):
    # Detect text bands before masking the recognized boxes. This preserves
    # the baseline even when only one cell is missing from a table row.
    ink = np.asarray(image.convert("L")) < 150
    height, width = ink.shape
    bands = _runs(ink.sum(axis=1) > max(3, width * 0.009))
    for points, _, _ in lines:
        xs, ys = zip(*points)
        left, top = max(0, int(min(xs))), max(0, int(min(ys)))
        ink[top:int(max(ys)) + 1, left:int(max(xs)) + 1] = False

    for top, bottom in bands:
        size = bottom - top
        if not 7 <= size <= min(64, height // 10):
            continue
        row = ink[top:bottom]
        columns = row.sum(axis=0)
        # Exclude vertical rules and separate cells at wide gaps.
        spans = _runs((columns > 0) & (columns < size))
        if not spans:
            continue
        left, right = spans[0]
        for start, end in spans[1:] + [(width + size, width + size)]:
            if start - right >= size:
                if right - left >= 2 * size and 0.08 <= row[:, left:right].mean() <= 0.55:
                    yield left, top, right, bottom
                left = start
            right = end


def recover_lines(engine, image, lines):
    """Add confident missing lines in reading order, retaining the original evidence."""
    recovered = []
    try:
        for left, top, right, bottom in islice(_missing_regions(image, lines), MAX_RETRIES):
            pad = (bottom - top) // 5
            crop = image.crop((max(0, left - pad), max(0, top - pad),
                               min(image.width, right + pad), min(image.height, bottom + pad)))
            result, _ = engine(crop, use_det=False, use_cls=False)
            if not result:
                continue
            text, score = result[0]
            if score >= MIN_CONFIDENCE and len(text.strip()) >= 3:
                box = [[left, top], [right, top], [right, bottom], [left, bottom]]
                recovered.append((box, text, score))
    except Exception:
        # Diagnostics from the engine may contain document text.
        logging.getLogger(__name__).warning("ocr_recovery_failed")

    if not recovered:
        return lines
    merged = list(lines)
    for box, text, score in recovered:
        left, top = box[0]
        center = (top + box[2][1]) / 2
        for i, (points, _, _) in enumerate(merged):
            xs, ys = zip(*points)
            if min(ys) > center or (max(ys) >= center and min(xs) > left):
                merged.insert(i, (box, text, score))
                break
        else:
            merged.append((box, text, score))
    return merged
