#!/usr/bin/env python3
"""A local stand-in for PLM's tech-pack worker route, for tests and dry runs of scripts/plm_jobs.py.

Mirrors haki-studio/plm PR #3021 (app/api/agents/techpacks/route.ts + lib/techpacks/requests.ts) closely enough
that a worker that passes here speaks the real contract:

  POST /api/agents/techpacks   auth: `x-cron-secret: <secret>` or `Authorization: Bearer <secret>` (401 otherwise)
    {action:'claim', worker}                                   -> {ok, job|null}  (stale claims > 6 h released first)
    {action:'progress', id, attempt, stage?, text?, open_questions?, blocked?}   (also the heartbeat: refreshes claimed_at)
    {action:'upload_url', id, attempt, kind: summary|reference, filename} -> {ok, kind, path, token, signed_url}
    {action:'complete', id, attempt, revision, summary?, reference?, open_questions?, cost_usd?}
    {action:'fail', id, attempt, error}
  `attempt` (the claim's job.attempt, echoed back) is the run's fence: a call whose attempt is not the row's current
  one is 409 (another run took the request over). Field name per the #3021 review ask (2026-12-08); the route at
  #3021 head 1405cea1 does not have it yet, so the name `attempt` is provisional.
  PUT /storage/v1/object/upload/sign/pipeline-files/<path>?token=<t>   the signed upload (one use per token)

Everything lives in memory (plus an optional JSON state file, so `serve` and `seed` can be separate commands).
No database, no network beyond 127.0.0.1, no Anthropic API.

  fake_plm.py serve --port 8787 --state /tmp/fake-plm.json --secret-file ~/.config/haki/fake-plm.secret
  fake_plm.py seed  --state /tmp/fake-plm.json --product "Alabasta Tee" [--mode new|research] [--notes "..."]
  fake_plm.py show  --state /tmp/fake-plm.json

The secret is read from a mode-600 file, never from argv, and never printed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hmac
import json
import os
import re
import stat
import sys
import threading
import unicodedata
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROUTE = "/api/agents/techpacks"
UPLOAD_PREFIX = "/storage/v1/object/upload/sign/pipeline-files/"
ORG = "00000000-0000-4000-8000-00000000a001"
STALE_CLAIM_S = 6 * 3600
MAX_ATTEMPTS = 3
MAX_ERROR = 500
WORKING = ("claimed", "building")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def engine_slug_for(name: str, product_id: str) -> str:
    """lib/techpacks/requests.ts engineSlugFor."""
    base = unicodedata.normalize("NFKD", name)
    base = "".join(c for c in base if not unicodedata.combining(c)).lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:48].rstrip("-")
    return f"{base or 'product'}-{product_id.replace('-', '')[:6]}"


def sanitize_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]", "_", name)[-120:] or "file"


def read_secret_file(path: str) -> str:
    if os.stat(path).st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise SystemExit(f"{path} is readable by others: chmod 600 it")
    raw = open(path, encoding="utf-8").read().strip()
    m = re.search(r"^(?:export\s+)?CRON_SECRET\s*=\s*['\"]?([^'\"\n]+)", raw, re.M)   # an env file, like the box's N2 file
    return m.group(1).strip() if m else raw


class FakePLM:
    """The route's behaviour over an in-memory list of tech_packs rows."""

    def __init__(self, secret: str, state_path: str | None = None, now=None, redirect: int | bool = False,
                 require_attempt: bool = True):
        self._secret = secret
        self.state_path = state_path
        self.now = now or (lambda: dt.datetime.now(dt.timezone.utc))
        self.redirect = 307 if redirect is True else redirect   # answer every POST with this 30x (the worker must not follow it)
        self.require_attempt = require_attempt
        self.redirect_hits: list[dict] = []  # requests that arrived at the redirect target (a followed redirect)
        self.lock = threading.Lock()
        self.rows: list[dict] = []
        self.files: list[dict] = []        # product_files rows
        self.uploads: dict[str, int] = {}  # storage path -> bytes received
        self.tokens: dict[str, str] = {}   # one-use upload token -> path
        self.calls: list[dict] = []        # every POST body received (action + id), for tests
        self.base = ""
        self._srv = None
        if state_path and os.path.exists(state_path):
            self._load()

    def __repr__(self):
        return f"FakePLM({self.base!r}, secret=<redacted>)"

    # ---- state ----------------------------------------------------------------------------------------------
    def _load(self):
        d = json.load(open(self.state_path))
        self.rows, self.files, self.uploads, self.tokens = d["rows"], d["files"], d["uploads"], d.get("tokens", {})

    def _reload(self):
        """`seed` may run as another process while `serve` is up: the file is the truth when there is one."""
        if self.state_path and os.path.exists(self.state_path):
            self._load()

    def _save(self):
        if not self.state_path:
            return
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"rows": self.rows, "files": self.files, "uploads": self.uploads, "tokens": self.tokens}, f, indent=1)
        os.replace(tmp, self.state_path)

    def seed(self, product_name: str, mode: str = "new", notes: str = "", product_id: str | None = None,
             steering_export: dict | None = None, steering_export_error: str | None = None) -> dict:
        """What a press of "Make tech pack" writes (app/techpacks/request-actions.ts, insert branch)."""
        with self.lock:
            pid = product_id or str(uuid.uuid4())
            slug = engine_slug_for(product_name, pid)
            now = iso(self.now())
            row = {
                "id": str(uuid.uuid4()), "organization_id": ORG, "product_id": pid, "engine_slug": slug,
                "folder_name": f"requested:{slug}", "product_label": product_name, "product_name": product_name,
                "request_status": "requested", "request_mode": mode, "request_inputs": {"notes": notes, "source": "plm-button"},
                "requested_at": now, "claimed_at": None, "attempts": 0, "request_error": None, "engine_stage": None,
                "last_change_at": now, "last_change_text": "Tech pack requested in PLM: queued on the box",
                "revision": None, "open_questions": None, "blocked": None, "cost_usd": None,
                "summary_file_id": None, "reference_file_id": None,
            }
            # a product sent from the Steering Studio: the claim response carries its export (or why it could not)
            if steering_export is not None:
                row["steering_export"] = steering_export
            if steering_export_error is not None:
                row["steering_export_error"] = steering_export_error
            self.rows.append(row)
            self._save()
            return dict(row)

    def take_over(self, rid: str) -> dict:
        """tests: what PLM does when a stale claim is re-claimed by another run (attempt + 1, claimed again)"""
        with self.lock:
            r = self.row(rid)
            r.update(request_status="claimed", attempts=r["attempts"] + 1, claimed_at=iso(self.now()))
            self._save()
            return r

    def row(self, rid: str) -> dict | None:
        return next((r for r in self.rows if r["id"] == rid), None)

    # ---- the route ------------------------------------------------------------------------------------------
    def authorized(self, headers) -> bool:
        got = headers.get("x-cron-secret") or ""
        m = re.match(r"^Bearer\s+(.+)$", (headers.get("authorization") or "").strip(), re.I)
        if m:
            got = got or m.group(1).strip()
        return bool(self._secret) and hmac.compare_digest(got.encode(), self._secret.encode())

    def handle(self, body) -> tuple[int, dict]:
        if not isinstance(body, dict):
            return 400, {"ok": False, "error": "body must be JSON"}
        err = self._validate(body)
        if err:
            return 400, {"ok": False, "error": err}
        with self.lock:
            self._reload()
            self.calls.append({"action": body["action"], "id": body.get("id"), "attempt": body.get("attempt")})
            try:
                return self._dispatch(body)
            finally:
                self._save()

    def _validate(self, b) -> str | None:
        a = b.get("action")
        if a not in ("claim", "progress", "upload_url", "complete", "fail"):
            return "action: Invalid discriminator value"
        if a == "claim":
            w = b.get("worker")
            return None if isinstance(w, str) and 1 <= len(w.strip()) <= 80 else "worker: required, 1-80 chars"
        if not (isinstance(b.get("id"), str) and UUID_RE.match(b["id"])):
            return "id: Invalid uuid"
        at = b.get("attempt")
        if at is None and self.require_attempt:
            return "attempt: required (echo the claim's job.attempt)"
        if at is not None and not (isinstance(at, int) and not isinstance(at, bool) and at >= 1):
            return "attempt: int >= 1"
        if a == "progress":
            if "stage" in b and not (isinstance(b["stage"], str) and len(b["stage"].strip()) <= 40):
                return "stage: max 40"
            if "text" in b and not (isinstance(b["text"], str) and len(b["text"].strip()) <= 500):
                return "text: max 500"
            if "open_questions" in b and not (isinstance(b["open_questions"], int) and b["open_questions"] >= 0):
                return "open_questions: int >= 0"
            if "blocked" in b and not isinstance(b["blocked"], bool):
                return "blocked: boolean"
        if a == "upload_url":
            if b.get("kind") not in ("summary", "reference"):
                return "kind: summary|reference"
            if not (isinstance(b.get("filename"), str) and 1 <= len(b["filename"].strip()) <= 200):
                return "filename: 1-200 chars"
        if a == "complete":
            if not (isinstance(b.get("revision"), str) and 1 <= len(b["revision"].strip()) <= 20):
                return "revision: 1-20 chars"
            for k in ("summary", "reference"):
                f = b.get(k)
                if f is None:
                    continue
                if not (isinstance(f, dict) and isinstance(f.get("path"), str) and 1 <= len(f["path"]) <= 600
                        and isinstance(f.get("filename"), str) and 1 <= len(f["filename"].strip()) <= 200
                        and isinstance(f.get("size_bytes"), int) and f["size_bytes"] >= 0):
                    return f"{k}: {{path, filename, size_bytes}}"
            c = b.get("cost_usd")
            if c is not None and not (isinstance(c, (int, float)) and not isinstance(c, bool) and 0 <= c <= 999_999.9999):
                return "cost_usd: number >= 0"
            if "open_questions" in b and not (isinstance(b["open_questions"], int) and b["open_questions"] >= 0):
                return "open_questions: int >= 0"
        if a == "fail" and not (isinstance(b.get("error"), str) and 1 <= len(b["error"].strip()) <= 4000):
            return "error: 1-4000 chars"
        return None

    def _claim(self, worker: str):
        now = self.now()
        cutoff = now - dt.timedelta(seconds=STALE_CLAIM_S)
        for r in self.rows:
            if r["request_status"] in WORKING and r["claimed_at"] and dt.datetime.fromisoformat(r["claimed_at"].replace("Z", "+00:00")) < cutoff:
                if r["attempts"] >= MAX_ATTEMPTS:
                    r.update(request_status="failed", request_error=f"Gave up after {r['attempts']} tries: the box stopped reporting each time.")
                else:
                    r.update(request_status="requested", claimed_at=None, last_change_text="Back in the queue: the box stopped reporting")
        queued = sorted((r for r in self.rows if r["request_status"] == "requested"), key=lambda r: r["requested_at"] or "")
        if not queued:
            return None
        r = queued[0]
        r.update(request_status="claimed", claimed_at=iso(now), attempts=r["attempts"] + 1, request_error=None,
                 last_change_at=iso(now), last_change_text=f"Picked up by {worker}")
        return r

    def _dispatch(self, b) -> tuple[int, dict]:
        now = iso(self.now())
        if b["action"] == "claim":
            r = self._claim(b["worker"].strip())
            if not r:
                return 200, {"ok": True, "job": None}
            return 200, {"ok": True, "job": {
                "id": r["id"], "engine_slug": r["engine_slug"], "mode": r["request_mode"], "inputs": r["request_inputs"] or {},
                "attempt": r["attempts"], "product": {"id": r["product_id"], "name": r["product_name"]} if r["product_id"] else None,
                **{k: r[k] for k in ("steering_export", "steering_export_error") if k in r}}}
        r = self.row(b["id"])
        if not r:
            return 404, {"ok": False, "error": "unknown request"}
        if r["request_status"] not in WORKING:
            return 409, {"ok": False, "error": f"request is {r['request_status']}; only a claimed or building request takes updates"}
        if b.get("attempt") is not None and b["attempt"] != r["attempts"]:
            return 409, {"ok": False, "error": f"attempt {b['attempt']} is no longer live (attempt {r['attempts']} took over)"}
        folder = f"{ORG}/{r['product_id']}/tech_pack/"
        if b["action"] == "progress":
            r.update(request_status="building", last_change_at=now, claimed_at=now)   # progress = heartbeat
            for k, col in (("stage", "engine_stage"), ("text", "last_change_text"), ("open_questions", "open_questions"), ("blocked", "blocked")):
                if k in b:
                    r[col] = b[k]
            return 200, {"ok": True}
        if b["action"] == "upload_url":
            path = f"{folder}{uuid.uuid4()}-{sanitize_name(b['filename'])}"
            token = uuid.uuid4().hex
            self.tokens[token] = path
            return 200, {"ok": True, "kind": b["kind"], "path": path, "token": token,
                         "signed_url": f"{self.base}{UPLOAD_PREFIX}{path}?token={token}"}
        if b["action"] == "complete":
            for f in (b.get("summary"), b.get("reference")):
                if f and (not f["path"].startswith(folder) or ".." in f["path"] or "//" in f["path"]):
                    return 400, {"ok": False, "error": f"file path outside this product's tech_pack folder: {f['path']}"}
            ids = {}
            for k in ("summary", "reference"):
                f = b.get(k)
                if f:
                    fid = str(uuid.uuid4())
                    self.files.append({"id": fid, "product_id": r["product_id"], "display_name": f["filename"], "storage_path": f["path"],
                                       "size_bytes": f["size_bytes"], "file_type": "tech_pack", "uploaded": self.uploads.get(f["path"]),
                                       "description": f"Tech pack Rev {b['revision']} ({k}), made from a PLM request"})
                    ids[k] = fid
            r.update(request_status="delivered", revision=b["revision"], engine_stage="delivered", request_error=None,
                     last_change_at=now, last_change_text=f"Tech pack Rev {b['revision']} delivered")
            if "summary" in ids:
                r["summary_file_id"] = ids["summary"]
            if "reference" in ids:
                r["reference_file_id"] = ids["reference"]
            if "open_questions" in b:
                r["open_questions"] = b["open_questions"]
            if b.get("cost_usd") is not None:
                r["cost_usd"] = b["cost_usd"]
            return 200, {"ok": True, "summary_file_id": ids.get("summary"), "reference_file_id": ids.get("reference")}
        r.update(request_status="failed", request_error=b["error"].strip()[:MAX_ERROR], last_change_at=now,
                 last_change_text="Tech pack request failed")
        return 200, {"ok": True}

    def upload(self, raw_path: str, data: bytes) -> tuple[int, dict]:
        u = urlparse(raw_path)
        if not u.path.startswith(UPLOAD_PREFIX):
            return 404, {"error": "not found"}
        path = u.path[len(UPLOAD_PREFIX):]
        token = (parse_qs(u.query).get("token") or [""])[0]
        with self.lock:
            self._reload()
            if self.tokens.get(token) != path:
                return 400, {"error": "invalid upload token"}
            del self.tokens[token]
            self.uploads[path] = len(data)
            self._save()
        return 200, {"Key": f"pipeline-files/{path}"}

    # ---- http -----------------------------------------------------------------------------------------------
    def start(self, port: int = 0) -> str:
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):   # quiet; never logs headers
                pass

            def _send(self, code, body, extra=None):
                raw = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)

            def _body(self):
                n = int(self.headers.get("content-length") or 0)
                return self.rfile.read(n) if n else b""

            def do_POST(self):
                raw = self._body()
                if urlparse(self.path).path.startswith("/elsewhere"):
                    return self._hit("POST")
                if urlparse(self.path).path != ROUTE:
                    return self._send(404, {"ok": False, "error": "not found"})
                if fake.redirect:
                    return self._send(fake.redirect, {"ok": False}, {"location": f"{fake.base}/elsewhere{ROUTE}"})
                if not fake.authorized(self.headers):
                    return self._send(401, {"ok": False, "error": "unauthorized"})
                try:
                    body = json.loads(raw or b"null")
                except ValueError:
                    return self._send(400, {"ok": False, "error": "body must be JSON"})
                self._send(*fake.handle(body))

            def _hit(self, method):
                fake.redirect_hits.append({"method": method, "path": self.path,
                                           "carried_secret": fake.authorized(self.headers)})
                return self._send(200, {"ok": True, "job": None})

            def do_GET(self):
                return self._hit("GET")

            def do_PUT(self):
                self._send(*fake.upload(self.path, self._body()))

        self._srv = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.base = f"http://127.0.0.1:{self._srv.server_address[1]}"
        threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        return self.base

    def stop(self):
        if self._srv:
            self._srv.shutdown()
            self._srv.server_close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8787)
    s.add_argument("--state", required=True)
    s.add_argument("--secret-file", required=True)
    s.add_argument("--redirect", type=int, default=0, help="answer every POST with this 30x code")
    d = sub.add_parser("seed")
    d.add_argument("--state", required=True)
    d.add_argument("--product", required=True)
    d.add_argument("--mode", choices=("new", "research"), default="new")
    d.add_argument("--notes", default="")
    w = sub.add_parser("show")
    w.add_argument("--state", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        fake = FakePLM(read_secret_file(os.path.expanduser(a.secret_file)), a.state, redirect=a.redirect)
        fake._save()
        print(f"fake PLM on {fake.start(a.port)}{ROUTE} (state {a.state}; secret from file, not shown)", flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            fake.stop()
        return 0
    fake = FakePLM("", a.state)
    if a.cmd == "seed":
        r = fake.seed(a.product, a.mode, a.notes)
        print(f"seeded request {r['id']} product {r['product_id']} engine_slug {r['engine_slug']}")
        return 0
    for r in fake.rows:
        print(json.dumps({k: r[k] for k in ("id", "engine_slug", "request_status", "attempts", "engine_stage", "revision",
                                              "open_questions", "cost_usd", "request_error", "last_change_text")}))
    for f in fake.files:
        print("file", json.dumps(f))
    return 0


if __name__ == "__main__":
    sys.exit(main())
