"""Bounded visual review of suspect OCR lines, after local recovery."""

import io
import re

from PIL import Image, ImageDraw

from .fields import fold

BATCH_SIZE = 16
# A digit embedded in running text can be a misread letter. Standalone
# numbers, punctuation and the digits of identifiers must remain intact.
EMBEDDED = re.compile(r"(?<=[a-z]{2}i)[06](?=n(?![\d_-]))")


def _priority(text, score):
    if not 4 <= len(text) <= 160 or not any(c.isalpha() for c in text):
        return 0
    if EMBEDDED.search(text) or "\ufffd" in text:
        return 4
    if score < .90 or _section_number(text):
        return 3
    if re.search(r"[^\W\d_]{19,}", text):
        return 2
    return int(bool(re.search(r"[^\W\d_]{15,}", text)))


# A section number may repeat as a separately recognized header on the same page.
SECTION = re.compile(r"^(?:clausula|articulo|seccion|clause|article|section) *([0-9o]+)\.(?= *[a-z])")


def _section_number(text):
    match = SECTION.match(fold(text))
    if match and "o" in match[1] and any(c.isdigit() for c in match[1]):
        return match[1].replace("o", "0")
    return None


def _valid(original, proposed, header=None):
    if (not isinstance(proposed, str) or not proposed.isprintable() or not proposed.strip()
            or len(proposed) > 200 or proposed.strip() == original):
        return False
    # Allow word boundaries and accents, never a paraphrase or a new figure.
    old = EMBEDDED.sub("o", original)
    number = _section_number(old)
    if number:
        label = SECTION.match(fold(proposed))
        if header != number or not label or label[1] != number:
            return False
        old = re.sub(r"[0-9oO]+(?=\.)", number, old, count=1)
    left = fold(old).replace(" ", "")
    right = fold(proposed).replace(" ", "")
    if len(left) != len(right):
        return False
    if left != right:
        # Uppercase I and lowercase l can look identical in a scan. Only
        # resolve them in title-case words, never in codes such as RL-I2.
        original_letters = old.replace(" ", "")
        word_ends = {len(fold(proposed[:m.end()]).replace(" ", "")) - 1
                     for m in re.finditer(r"\b[A-Z][a-z]*l\b", proposed)}
        for i, (a, b) in enumerate(zip(left, right)):
            if a == b or (a == "\ufffd" and b.isalpha()):
                continue
            if not (i in word_ends and i < len(original_letters) and original_letters[i] == "I" and b == "l"):
                return False
    numbers = r"\d+(?:[.,/:-]\d+)*"
    return re.findall(numbers, old) == re.findall(numbers, proposed)


def review_lines(image, lines, transcribe, pending=None):
    ranked = sorted(((rank, i) for i, (_, text, score) in enumerate(lines)
                     if (rank := _priority(text, score))), key=lambda item: -item[0])
    changes = {}
    unresolved = set()
    for start in range(0, len(ranked), BATCH_SIZE):
        batch = ranked[start:start + BATCH_SIZE]
        unresolved.update(i for _, i in batch)
        crops = _crops(image, lines, batch)
        if not crops:
            continue
        response = transcribe(_sheet(crops))
        for number, (index, _) in enumerate(crops, 1):
            text = response.get(str(number))
            original = lines[index][1]
            previous = lines[index - 1] if index else None
            header = previous[1] if previous and previous[2] >= .95 else None
            if text == original and not _section_number(original):
                unresolved.discard(index)
            elif _valid(original, text, header):
                changes[index] = text.strip()
                unresolved.discard(index)
    if pending is not None:
        pending.update(unresolved)
    return changes


def _crops(image, lines, batch):
    crops = []
    for _, i in batch:
        xs, ys = zip(*lines[i][0])
        left, top = max(0, int(min(xs)) - 2), max(0, int(min(ys)) - 2)
        right, bottom = min(image.width, int(max(xs)) + 2), min(image.height, int(max(ys)) + 2)
        if not (6 <= bottom - top <= 100 and right - left >= bottom - top):
            continue
        crop = image.crop((left, top, right, bottom))
        crop.thumbnail((1500, 70))
        crops.append((i, crop))
    return crops


def _sheet(crops):
    sheet = Image.new("RGB", (max(c.width for _, c in crops) + 64,
                              sum(max(32, c.height) + 12 for _, c in crops)), "white")
    draw = ImageDraw.Draw(sheet)
    y = 0
    for number, (_, crop) in enumerate(crops, 1):
        draw.text((5, y + 6), str(number), fill="black", font_size=23)
        sheet.paste(crop, (60, y + 6))
        y += max(32, crop.height) + 12
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=88)
    return buf.getvalue()
