"""Recover field candidates from the positions of complete OCR fragments."""
import re


SERVICE_HEADERS = ["codigo", "servicio", "cant", "unitario", "total"]
SERVICE_CODE = re.compile(r"[A-Z0-9]\d{5}", re.I)
MONEY_CELL = re.compile(r"(?:\$\s*)?\d+(?:\.\d{3})*(?:,\d{1,2})?")
NIT = re.compile(r"nit[\s.:#]*(?:ficticio\s*)?((?:\d{1,3}(?:\.\d{3}){2}|\d{9})-[\dA-Z])", re.I)
INVOICE_TITLE = "factura de servicios medicos"
INVOICE_NUMBER = re.compile(r"(?=.{1,64}$)(?=.*\d)[A-Z0-9]+(?:[- /][A-Z0-9]+)*", re.I)
ROLES = {
    "prestador": "nit del prestador",
    "emisor": "nit del prestador",
    "pagador": "nit del adquirente",
    "receptor": "nit del adquirente",
    "adquirente": "nit del adquirente",
}


def _center(box):
    return (box[1] + box[3]) / 2


def _nearby_value_boxes(cells, anchor):
    left, top, right, bottom = anchor
    height = bottom - top
    to_right = []
    below = []
    for text, box, original in cells:
        x0, y0, _, y1 = box
        overlap = min(bottom, y1) - max(top, y0)
        if 0 <= x0 - right <= 6 * height and overlap >= 0.5 * min(height, y1 - y0):
            to_right.append((x0 - right, abs(_center(box) - _center(anchor)), text, original))
        if 0 <= y0 - bottom <= 1.75 * height and abs(x0 - left) <= 1.5 * height:
            below.append((y0 - bottom, abs(x0 - left), text, original))
    # Only the first fragment in each direction can belong to the label. A
    # second label blocks that direction instead of exposing its own value.
    for candidates in (to_right, below):
        if candidates:
            nearest = min(candidate[:2] for candidate in candidates)
            for distance, offset, text, box in candidates:
                if (distance, offset) == nearest:
                    yield text, box


def _row_box(box, vertical):
    x0, y0, x1, y1 = box
    return (y0, x0, y1, x1) if vertical else box


def _same_row(a, b):
    return abs(_center(a) - _center(b)) <= 0.45 * min(a[3] - a[1], b[3] - b[1])


def _money(text):
    return MONEY_CELL.fullmatch(text) and any(c in text for c in ".,$")


def _has_peer(neighbors, label, amount, forward):
    # A second label/amount pair must align at both outer edges of the columns.
    start, end = (0, 2) if forward else (2, 0)
    tolerance = 0.5 * (label[3] - label[1])
    labels = [box for text, box, _ in neighbors
              if abs(box[start] - label[start]) <= tolerance and any(c.isalpha() for c in text)]
    return any(abs(box[end] - amount[end]) <= tolerance and _money(text)
               and any(_same_row(peer, box) for peer in labels)
               for text, box, _ in neighbors)


def _amount_neighbors(cells, label):
    height = label[3] - label[1]
    row = [(text, box, original) for text, box, original in cells
           if _same_row(label, box) and (box[0] >= label[2] or box[2] <= label[0])]
    amounts = [cell for cell in row if _money(cell[0])]
    if len(amounts) > 1:
        return
    # Keep competing nearby values for the normal ambiguity check. Work on
    # projected boxes only here, so evidence always refers to the source scan.
    yield from _nearby_value_boxes(cells, label)
    if not amounts:
        return
    text, box, original = amounts[0]
    forward = box[0] >= label[2]
    start, end = (label[2], box[0]) if forward else (box[2], label[0])
    if end - start > 0.4:
        return
    if any(value != "$" and other[0] < end and other[2] > start for value, other, _ in row):
        return
    neighbors = [cell for cell in cells
                 if 0.8 * height <= abs(_center(cell[1]) - _center(label)) <= 6 * height]
    if _has_peer(neighbors, label, box, forward):
        yield text, original


def _price_header(cells, label, fold):
    return any(fold(text).rstrip(".,:") in ("cant", "unitario")
               and abs(_center(box) - _center(label)) <= label[3] - label[1]
               for text, box, _ in cells)


def nearby_values(ocr_page, matches_label, fold, *, currency=False):
    total, fragments = ocr_page
    if total != len(fragments):
        return
    fragments = [(text, box) for text, box in fragments if box]
    for label, anchor in fragments:
        if not matches_label(label):
            continue
        vertical = currency and anchor[3] - anchor[1] > anchor[2] - anchor[0]
        projected = _row_box(anchor, vertical)
        cells = [(text.strip(), _row_box(box, vertical), box) for text, box in fragments]
        if (currency or fold(label).strip().rstrip(":") == "total") and _price_header(cells, projected, fold):
            continue
        yield _amount_neighbors(cells, projected) if currency else _nearby_value_boxes(cells, projected)


def _rows(fragments, slope=0):
    def baseline(box):
        return _center(box) - slope * box[0]

    row = []
    fragments = sorted(fragments, key=lambda item: baseline(item[1]))
    for text, box in fragments:
        if row:
            first = row[0][1]
            tolerance = min(first[3] - first[1], box[3] - box[1]) * 0.75
            if baseline(box) - baseline(first) > tolerance:
                yield sorted(row, key=lambda item: item[1][0])
                row = []
        row.append((text, box))
    if row:
        yield sorted(row, key=lambda item: item[1][0])


def _service_tables(fragments, fold):
    headers = [(fold(text).rstrip(".,:"), text, box) for text, box in fragments]
    for label, _, code in headers:
        if label != "codigo":
            continue
        nearby = sorted(((key, value, box) for key, value, box in headers
                         if box[0] >= code[0] and key in SERVICE_HEADERS
                         and abs(_center(box) - _center(code)) <= 1.6 * (code[3] - code[1])),
                        key=lambda item: item[2][0])
        if [key for key, _, _ in nearby] != SERVICE_HEADERS or len({box[0] for _, _, box in nearby}) != 5:
            continue
        total = nearby[-1][2]
        slope = (_center(total) - _center(code)) / (total[0] - code[0])
        headers_row = [(value, box) for _, value, box in nearby]
        rows = _rows(fragments, slope)
        for row in rows:
            if row == headers_row:
                services = _service_rows(rows, row)
                if services:
                    yield services
                break


def _service_rows(rows, headers):
    code_x, service_x, quantity_x, price_x, _ = (box[0] for _, box in headers)
    description_x = (code_x + service_x) / 2
    amount_x = (quantity_x + price_x) / 2
    descriptions = []
    boxes = []
    for row in rows:
        if not any(box[0] < description_x and SERVICE_CODE.fullmatch(text) for text, box in row):
            break
        cells = [(text, box) for text, box in row if description_x <= box[0] < box[2] <= quantity_x]
        description = " ".join(text for text, _ in cells)
        if not any(char.isalpha() for char in description):
            return None
        if not any(box[0] >= amount_x and MONEY_CELL.fullmatch(text) for text, box in row):
            return None
        descriptions.append(description)
        boxes.extend(box for _, box in cells)
    if descriptions:
        box = [min(b[0] for b in boxes), min(b[1] for b in boxes),
               max(b[2] for b in boxes), max(b[3] for b in boxes)]
        return "descripcion de servicios", "; ".join(descriptions), descriptions[0], box
    return None


def _role_nits(rows, headers):
    left, right = (box for _, box in headers)
    split = (left[2] + right[0]) / 2
    bottom = max(left[3], right[3]) + 4 * max(left[3] - left[1], right[3] - right[1])
    for row in rows:
        if min(box[1] for _, box in row) > bottom:
            break
        for text, box in row:
            match = NIT.fullmatch(text)
            if match and not box[0] < split < box[2]:
                role = headers[int(box[0] >= split)][0]
                yield role, match[1], text, box


def layout_candidates(ocr_page, fold):
    total, fragments = ocr_page
    if total != len(fragments):
        return
    fragments = [(text, box) for text, box in fragments if box]
    yield from _service_tables(fragments, fold)
    title = INVOICE_TITLE.replace(" ", "")
    titles = [box for text, box in fragments if fold(text).replace(" ", "") == title]
    for _, top, right, bottom in titles:
        for value, box in fragments:
            if box[0] >= right and top - (bottom - top) <= _center(box) <= bottom and INVOICE_NUMBER.fullmatch(value):
                yield INVOICE_TITLE, value, value, box
    rows = list(_rows(fragments))
    for index, row in enumerate(rows):
        if len(row) != 2:
            continue
        labels = [fold(text).rstrip(".,:") for text, _ in row]
        roles = [ROLES.get(label.split()[0]) if label else None for label in labels]
        if (any(bottom < row[0][1][1] for _, _, _, bottom in titles)
                and re.match(r"ips(?:\s|modelo)", labels[0]) and re.match(r"eps(?:\s|modelo)", labels[1])):
            roles = [ROLES["prestador"], ROLES["pagador"]]
        if all(roles) and roles[0] != roles[1]:
            yield from _role_nits(rows[index + 1:], list(zip(roles, (box for _, box in row))))
