#!/usr/bin/env python3
"""Thin stdlib access to Cloudflare D1 and R2, plus an in-memory stand-in for tests.

Every database object offers the same three things:

    db.execute(sql, params).fetchall()   -> list of tuples
    db.batch([(sql, params), ...])       -> one transaction
    db.dry_run                           -> True when writes are only counted

D1 limits this module is written around (developers.cloudflare.com/d1/platform/limits,
checked 2026-12-20): SQL text 100 KB, 100 bound parameters per query, 2 MB per
string/row, 50 MB per response, 30 s per query or batch. `bulk()` therefore sends many rows as
ONE bound JSON parameter and unpacks it with json_each(), and readers paginate.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.cloudflare.com/client/v4"
DEFAULT_DB_ID = "c5355ef2-43e9-4911-afa4-2ecb82f0d529"   # berlin-gewerbe
DEFAULT_BUCKET = "berlin-gewerbe-raw"
TOKEN_FILE = Path.home() / ".config" / "berlin-gewerbe" / "cf-api-token"
ACCOUNT_FILE = Path.home() / ".config" / "jobs-assistant" / "cf-account-id.txt"
MAX_PARAM_BYTES = 400_000      # one JSON parameter (D1 allows 2 MB)
MAX_REQUEST_BYTES = 900_000    # one batch request


class CloudflareError(RuntimeError):
    """The API was unreachable, refused the request or reported an error."""


def _read(path: Path) -> str | None:
    try:
        return path.read_text().strip() or None
    except OSError:
        return None


def token() -> str | None:
    return (os.environ.get("CLOUDFLARE_API_TOKEN") or os.environ.get("CF_API_TOKEN")
            or _read(TOKEN_FILE))


def _request(method: str, path: str, tok: str, data: bytes | None = None,
             ctype: str = "application/json", timeout: int = 60, retries: int = 3) -> bytes:
    """One API call. Retries are safe: every write in this repo is idempotent."""
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(API + path, method=method, data=data, headers={
            "Authorization": f"Bearer {tok}", "Content-Type": ctype})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            msg = f"HTTP {e.code}: {e.read()[:400].decode('utf-8', 'replace')}"
            if e.code not in (429, 500, 502, 503, 504) or attempt == retries:
                raise CloudflareError(msg) from None
        except OSError as e:                         # URLError, timeouts, resets
            if attempt == retries:
                raise CloudflareError(f"{type(e).__name__}: {e}") from None
        time.sleep(2 * attempt)
    raise AssertionError("unreachable")


def api(method: str, path: str, tok: str, body=None, **kw):
    raw = _request(method, path, tok,
                   json.dumps(body).encode() if body is not None else None, **kw)
    res = json.loads(raw)
    if not res.get("success"):
        raise CloudflareError(str(res.get("errors")))
    return res.get("result")


def account_id(tok: str) -> str:
    return (os.environ.get("CF_ACCOUNT_ID") or _read(ACCOUNT_FILE)
            or api("GET", "/accounts", tok)[0]["id"])


# ---------------------------------------------------------------- databases

class Result:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class D1:
    dry_run = False

    def __init__(self, tok: str | None = None, db_id: str | None = None):
        self._tok = tok or token()
        if not self._tok:
            raise CloudflareError(
                "no Cloudflare token: run through `agent-secret exec CLOUDFLARE_API_TOKEN -- ...`, "
                f"set CF_API_TOKEN, or put it in {TOKEN_FILE}")
        db = db_id or os.environ.get("D1_DATABASE_ID") or DEFAULT_DB_ID
        self._path = f"/accounts/{account_id(self._tok)}/d1/database/{db}/raw"
        self.rows_read = self.rows_written = 0

    def _post(self, body) -> list[list[tuple]]:
        out = []
        for res in api("POST", self._path, self._tok, body):
            if not res.get("success", True):
                raise CloudflareError(str(res))
            meta = res.get("meta") or {}
            self.rows_read += meta.get("rows_read") or 0
            self.rows_written += meta.get("rows_written") or 0
            out.append([tuple(r) for r in (res.get("results") or {}).get("rows", [])])
        return out

    def execute(self, sql: str, params=()) -> Result:
        out = self._post({"sql": sql, "params": list(params)})
        return Result(out[-1] if out else [])

    def batch(self, stmts) -> None:
        for group in _groups(stmts):
            self._post({"batch": [{"sql": s, "params": list(p)} for s, p in group]})


class Sqlite:
    """In-memory database for tests and rehearsals, with D1's limits enforced."""
    dry_run = False

    def __init__(self):
        self.conn = sqlite3.connect(":memory:", isolation_level=None)
        self.conn.execute("PRAGMA foreign_keys=ON")      # D1 enforces them too

    def execute(self, sql: str, params=()) -> Result:
        params = list(params)
        if len(params) > 100 or len(sql.encode()) > 100_000:
            raise CloudflareError("statement would exceed the D1 limits")
        if any(isinstance(p, str) and len(p.encode()) > 2_000_000 for p in params):
            raise CloudflareError("parameter would exceed the D1 limits")
        return Result(self.conn.execute(sql, params).fetchall())

    def batch(self, stmts) -> None:
        for group in _groups(stmts):
            self.conn.execute("BEGIN")
            try:
                for sql, params in group:
                    self.execute(sql, params)
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            self.conn.execute("COMMIT")


class DryRun:
    """Passes reads through and only counts writes."""
    dry_run = True

    def __init__(self, db):
        self._db = db
        self.planned: dict[str, int] = {}

    def execute(self, sql: str, params=()) -> Result:
        if re.match(r"\s*(SELECT|WITH)\b", sql, re.I):
            return self._db.execute(sql, params)
        self._count(sql, params)
        return Result([])

    def batch(self, stmts) -> None:
        for sql, params in stmts:
            self._count(sql, params)

    def _count(self, sql, params):
        n = 1
        if "json_each(?)" in sql:
            n = len(json.loads(next(p for p in params if isinstance(p, str) and p[:1] == "[")))
        what = " ".join(sql.split("(")[0].split()[:6])
        self.planned[what] = self.planned.get(what, 0) + n

    def report(self) -> str:
        return "\n".join(f"  would run: {k} ... x{n}" for k, n in self.planned.items()) \
            or "  nothing to write"


def _groups(stmts):
    group, size = [], 0
    for sql, params in stmts:
        n = len(sql) + sum(len(p.encode()) if isinstance(p, str) else 8 for p in params)
        if group and size + n > MAX_REQUEST_BYTES:
            yield group
            group, size = [], 0
        group.append((sql, params))
        size += n
    if group:
        yield group


def json_chunks(items, limit: int = MAX_PARAM_BYTES):
    """Split a list into JSON array strings below the parameter limit."""
    cur, size = [], 2
    for it in items:
        s = json.dumps(it, ensure_ascii=False, separators=(",", ":"))
        n = len(s.encode()) + 1
        if cur and size + n > limit:
            yield "[" + ",".join(cur) + "]"
            cur, size = [], 2
        cur.append(s)
        size += n
    if cur:
        yield "[" + ",".join(cur) + "]"


def bulk(table: str, cols: list[str], rows: list[dict], conflict: str = "DO NOTHING"):
    """INSERT statements for many rows, each with a single JSON parameter."""
    sel = ",".join(f"json_extract(value,'$[{i}]')" for i in range(len(cols)))
    sql = (f"INSERT INTO {table}({','.join(cols)}) SELECT {sel} FROM json_each(?) "
           f"WHERE true ON CONFLICT {conflict}")
    return [(sql, [chunk]) for chunk in json_chunks([[r.get(c) for c in cols] for r in rows])]


# ---------------------------------------------------------------- R2

class R2:
    def __init__(self, tok: str | None = None, bucket: str | None = None):
        self._tok = tok or token()
        if not self._tok:
            raise CloudflareError("no Cloudflare token for R2")
        bucket = bucket or os.environ.get("R2_BUCKET") or DEFAULT_BUCKET
        self._bucket = f"/accounts/{account_id(self._tok)}/r2/buckets/{bucket}"

    def put(self, key: str, data: bytes, timeout: int = 60, retries: int = 3) -> None:
        _request("PUT", f"{self._bucket}/objects/{urllib.parse.quote(key)}", self._tok, data,
                 "application/gzip", timeout, retries)

    def get(self, key: str) -> bytes:
        return _request("GET", f"{self._bucket}/objects/{urllib.parse.quote(key)}", self._tok)


class RawArchive:
    """Best-effort copy of every fetched page in R2: <source>/<date>/<kind>/<name>.html.gz

    Off by default. Switched on per source with RAW_ARCHIVE_SOURCES=gsg,gewobag: only
    list sources whose terms allow keeping copies (docs/LISTING_SOURCES.md).
    Never raises, and gives up for the rest of the run after a few failures in a
    row, so a broken R2 can neither stop nor noticeably slow down a scrape.
    """
    MAX_FAILURES = 3

    def __init__(self, r2=None, sources=()):
        self._r2, self.saved, self.failed, self._streak = r2, 0, 0, 0
        self.sources = set(sources)

    def enable(self) -> None:
        self.sources = {s.strip() for s in os.environ.get("RAW_ARCHIVE_SOURCES", "").split(",") if s.strip()}
        if not self.sources:
            return
        try:
            self._r2 = R2()
        except Exception as e:
            print(f"raw archive off: {e}", file=sys.stderr)

    def page(self, source: str, url: str, html: str, kind: str = "list") -> None:
        if self._r2 is None or source not in self.sources or not html:
            return
        try:
            tail = re.sub(r"[^A-Za-z0-9._-]+", "-", urllib.parse.urlsplit(url).path).strip("-")[-60:]
            key = (f"{source}/{time.strftime('%Y-%m-%d')}/{kind}/{tail}-"
                   f"{hashlib.sha1(url.encode()).hexdigest()[:8]}-{time.strftime('%H%M%S')}.html.gz")
            self._r2.put(key, gzip.compress(html.encode("utf-8", "replace")), timeout=10, retries=1)
            self.saved += 1
            self._streak = 0
        except Exception as e:
            self.failed += 1
            self._streak += 1
            print(f"    raw archive upload failed: {e}", file=sys.stderr)
            if self._streak >= self.MAX_FAILURES:
                print("    raw archive: switched off for this run", file=sys.stderr)
                self._r2 = None


ARCHIVE = RawArchive()     # disabled until scrape.py calls ARCHIVE.enable()
