"""Durable progress for one claimed Direct document."""
import hashlib
import json
import time

import oracledb


class ContinueDocument(Exception):
    """Release the claim and request another invocation."""


def save_page(cursor, claim, page, *stats):
    number, width, height, image, method, total, fragments = page
    picture = cursor.var(oracledb.DB_TYPE_BLOB)
    picture.setvalue(0, image)
    lines = cursor.var(oracledb.DB_TYPE_CLOB)
    lines.setvalue(0, json.dumps(fragments, ensure_ascii=False))
    cursor.callproc("inv_data.inv_test_worker.save_page",
                    [*claim, number, width, height, picture, total, len(fragments), lines, method, *stats])


class DocumentProgress:
    def __init__(self, cursor, claim, vision, deadline):
        self.cursor = cursor
        self.claim = claim
        self.vision = vision
        self.deadline = deadline
        self.cache = {}

    def __call__(self, kind, payload):
        if kind == "start":
            self.total = payload
            done = self.cursor.var(int)
            cache = self.cursor.var(oracledb.DB_TYPE_CLOB)
            self.cursor.callproc("inv_data.inv_test_worker.start_document", [*self.claim, payload, done, cache])
            if cache.getvalue() is not None:
                self.cache = json.loads(cache.getvalue().read())
            self.cursor.connection.commit()
            return done.getvalue()
        if kind == "review":
            return self._review(payload)
        page, corrected, pending = payload
        save_page(self.cursor, self.claim, page, corrected, pending)
        self.cursor.connection.commit()
        self.cache.clear()
        if page[0] < self.total and time.monotonic() + 45 >= self.deadline:
            raise ContinueDocument

    def _review(self, jpeg):
        if self.vision is None or len(jpeg) > 512 * 1024:
            return {}
        digest = hashlib.sha256(jpeg).hexdigest()
        if digest in self.cache:
            return self.cache[digest]
        if time.monotonic() + 20 >= self.deadline:
            raise ContinueDocument
        result = self.vision.transcribe(jpeg)
        self.cache[digest] = result
        cache = self.cursor.var(oracledb.DB_TYPE_CLOB)
        cache.setvalue(0, json.dumps(self.cache, ensure_ascii=False))
        self.cursor.callproc("inv_data.inv_test_worker.checkpoint", [*self.claim, cache])
        self.cursor.connection.commit()
        return result
