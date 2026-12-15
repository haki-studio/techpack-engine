#!/usr/bin/env python3
"""The hakibox worker for PLM's "Make tech pack" queue (mission techpack-knit-print, Engine PR C).

One run = one tick (systemd/techpack-plm.timer starts it every 5 min):

  1. jobs this box already holds move on: a builder session's board stage is reported as progress, a delivered pack
     is uploaded and completed, a build with no delivery after --build-hours is failed;
  2. while fewer than --max-active builds run here (default 1: one build at a time), and the box has room
     (scripts/storage.py free-ok + governor heavy-ok), claim the oldest requested pack and build it:
       * a product whose engine slug names a family variant (families/<family>/variants/<stem>.yaml, e.g. the tee
         "Alabasta Tee" -> alabasta) is built here and now with scripts/family_build.py through scripts/heavy.sh
         (no model at all), then uploaded + completed in the same tick;
       * anything else goes the /techpack way: its own build worktree .claude/worktrees/tp-<slug>, the request's
         inputs in inbox/<slug>/, intake.py apply, projects/<slug>/plm.json (the PLM link), then
         scripts/dispatch.sh build <slug> (a background Claude builder session). Later ticks watch the board.
       * a product sent from PLM's Steering Studio: the claim carries its attached export (`steering_export`), and the
         brief takes garment, fit block, process, sizes and elements from it (never a family template; a brief not
         written from this export is replaced, the old one kept as brief_previous.md). An export PLM could not hand
         over (`steering_export_error`) or one that is malformed fails the request. Neither field: as above.
  Every call after the claim echoes the claim's `attempt`. A 409 means another run took the request over (PLM
  re-queued a silent claim): this box stops that build at once and never retries it. Progress is PLM's heartbeat,
  so a build in flight re-reports at least every 30 min (HEARTBEAT_S = 25 min, ticks 5 min apart).
  3. anything that goes wrong after a claim calls `fail` with the error, once. A failed request is never retried
     here; a new press of "Make tech pack" in PLM queues it again.

Route: POST <PLM_URL>/api/agents/techpacks (plm PR #3021): claim | progress | upload_url | complete | fail.
Files go up through the signed upload link PLM hands out (PUT, never redirected), then `complete` files them.
cost_usd on complete: 0 for a family build (it calls no model: measured, not guessed); a builder session's spend is
not metered per pack, so it is sent as unknown (left out) unless the build wrote out/plm_delivery.json with a
measured "cost_usd".

  plm_jobs.py tick [--dry-run] [--no-api] [--config PATH] [--max-active N] [--build-hours H]
  plm_jobs.py request --product-id UUID   queue one flagged TEST pack (plm#3134), no person; timer: techpack-plm-nightly
  plm_jobs.py timings           the last 20 timing lines (request + done, minutes per stage)
  plm_jobs.py config            show the config with the secret redacted (set / length only)
  plm_jobs.py status            the jobs this box holds

Config: ~/.config/haki/techpack-plm.env (mode 600; TECHPACK_PLM_ENV overrides the path):
  PLM_URL=https://<plm host>
  PLM_SECRET_FILE=~/.config/haki/plm-agents-box.env   (default; the box's N2 PLM cron secret file, mode 600)
  PLM_SECRET_VAR=CRON_SECRET                          (default; the variable name inside that file)
The secret is read from that file only: never from argv or the environment, never printed, never passed to a child
process; it goes out only in the x-cron-secret header to PLM_URL. No redirect is followed.

Flags: --dry-run = no side effects at all (no PLM call, no file, no process: it says what it would do).
--no-api = no Anthropic usage: model (Claude builder session) builds are not started; a request that needs one is
failed with that reason. The model path runs only when USE_ANTHROPIC_API=true (the systemd unit sets it) and
--no-api is absent. This script itself never calls the Anthropic API. State: $TECHPACK_STATE/plm-jobs (~/.techpack).
Tests: python3 -m pytest -q tests/test_plm_jobs.py (against scripts/fake_plm.py).
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import glob
import hashlib
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ROUTE = "/api/agents/techpacks"
CONFIG_PATH = os.path.expanduser(os.environ.get("TECHPACK_PLM_ENV", "~/.config/haki/techpack-plm.env"))
DEFAULT_SECRET_FILE = "~/.config/haki/plm-agents-box.env"
DEFAULT_SECRET_VAR = "CRON_SECRET"
MIN_SECRET = 16
GOVERNOR = os.path.expanduser("~/.claude/company/bin/governor.py")
DONE_STAGES = ("delivered", "review", "reviewed")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
REV_RE = re.compile(r"(?:^|[^A-Za-z])Rev\s*([A-Z])(\d*)(?![A-Za-z])")
PROPOSED_RE = re.compile(r"(\d+) values? still \[proposed")
MAX_DELIVER_TRIES = 3
HEARTBEAT_S = 25 * 60   # progress is PLM's heartbeat: resend at least every 30 min (ticks are 5 min apart)
GARMENTS = [  # product-name word -> intake garment (a hat still needs a catalogue style, LESSONS H1)
    (r"\b(t-?shirt|tee)s?\b", "tee"), (r"\bhood(ie|ed)\b", "hoodie"), (r"\b(jacket|coat|bomber)\b", "jacket"),
    (r"\b(jeans?|pants|trousers|shorts)\b", "pants"), (r"\b(sweater|knit|cardigan|jumper)\b", "sweater"),
    (r"\b(crewneck|sweatshirt|fleece)\b", "sweatshirt"),
    (r"\b(cap|hat|beanie|snapback|trucker|bucket|visor)\b", "cap"),
]


class ConfigError(Exception):
    pass


class ApiError(Exception):
    """a refused or failed call. Its text is the server's reply (truncated): never a header, never a signed URL."""

    def __init__(self, status, action, body):
        self.status, self.action, self.body = status, action, body
        super().__init__(f"{action}: HTTP {status}: {str(body)[:300]}")


class BuildError(Exception):
    pass


# ---- config ----------------------------------------------------------------------------------------------------

def _private(path):
    if os.stat(path).st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise ConfigError(f"{path} is readable by others: chmod 600 it")


def _kv(path):
    out = {}
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip().removeprefix("export ").strip()] = v.strip().strip('"').strip("'")
    return out


def load_config(path=None, env=None):
    """-> {PLM_URL, secret, secret_file, secret_var}. Only PLM_URL may come from the environment; the secret never."""
    path = path or CONFIG_PATH
    env = os.environ if env is None else env
    if not os.path.isfile(path):
        raise ConfigError(f"{path} missing: write PLM_URL=https://<plm host> (and PLM_SECRET_FILE= if the secret "
                          f"is not in {DEFAULT_SECRET_FILE}), chmod 600")
    _private(path)
    cfg = _kv(path)
    if env.get("PLM_URL"):
        cfg["PLM_URL"] = env["PLM_URL"]
    u = urlparse(cfg.get("PLM_URL", ""))
    if not (u.scheme == "https" and u.hostname) and not (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost")):
        raise ConfigError(f"{path}: PLM_URL missing or not https (only a local fake may use http)")
    sfile = os.path.expanduser(cfg.get("PLM_SECRET_FILE") or DEFAULT_SECRET_FILE)
    svar = cfg.get("PLM_SECRET_VAR") or DEFAULT_SECRET_VAR
    if not os.path.isfile(sfile):
        raise ConfigError(f"secret file {sfile} missing (PLM_SECRET_FILE in {path})")
    _private(sfile)
    secret = _kv(sfile).get(svar, "")
    if len(secret) < MIN_SECRET:
        raise ConfigError(f"{sfile} has no {svar}= line of >= {MIN_SECRET} chars (set PLM_SECRET_VAR in {path} "
                          f"to the name used there; default {DEFAULT_SECRET_VAR})")
    return {"PLM_URL": cfg["PLM_URL"].rstrip("/"), "secret": secret, "secret_file": sfile, "secret_var": svar}


def describe_config(cfg):
    s = cfg.get("secret", "")
    return {"PLM_URL": cfg.get("PLM_URL") or "(unset)", "secret_file": cfg.get("secret_file"),
            "secret_var": cfg.get("secret_var"), "secret": f"set ({len(s)} chars)" if s else "(unset)"}


def model_enabled(argv, env=None):
    """--no-api always wins; else USE_ANTHROPIC_API=true; default off."""
    env = os.environ if env is None else env
    if "--no-api" in argv:
        return False
    return env.get("USE_ANTHROPIC_API", "false").strip().lower() == "true"


# ---- the PLM client --------------------------------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """never follow a redirect: urllib would resend the secret header to wherever it points."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, f"redirect refused ({code})", headers, fp)


_OPENER = urllib.request.build_opener(_NoRedirect)


def _http_ok(url):
    u = urlparse(url)
    return (u.scheme == "https" and bool(u.hostname)) or (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost"))


class Client:
    def __init__(self, base_url, secret, timeout=30):
        self.base = base_url.rstrip("/")
        self._secret = secret               # never logged, never in an exception text, never in argv or a child env
        self.timeout = timeout

    def __repr__(self):
        return f"Client({self.base!r}, secret=<redacted>)"

    def post(self, payload):
        action = payload.get("action", "?")
        req = urllib.request.Request(f"{self.base}{ROUTE}", data=json.dumps(payload).encode(), method="POST",
                                     headers={"content-type": "application/json", "x-cron-secret": self._secret})
        try:
            with _OPENER.open(req, timeout=self.timeout) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raw = e.read() if e.fp else b""
            try:
                body = json.loads(raw)
            except Exception:
                body = raw[:300].decode("utf-8", "replace")
            raise ApiError(e.code, action, body.get("error", body) if isinstance(body, dict) else body) from None
        except (urllib.error.URLError, OSError) as e:
            raise ApiError(0, action, f"network: {getattr(e, 'reason', e)}") from None

    def claim(self, worker):
        return self.post({"action": "claim", "worker": worker}).get("job")

    def request(self, product_id, worker, mode="research", notes=""):
        """Queue a TEST request the way the button does (plm#3134: test:true, flagged agent-test, 6 per 24 h). -> {ok, id}"""
        return self.post({"action": "request", "test": True, "product_id": product_id, "mode": mode, "notes": notes, "worker": worker})

    def probe(self):
        """key check, no side effect: an action PLM does not know. The route checks the secret BEFORE it reads the
        body, so 401 = the secret is wrong; 400 (body refused) = the secret was accepted. Nothing is claimed or written."""
        try:
            self.post({"action": "probe"})
        except ApiError as e:
            # only PLM's own schema refusal counts: a 400 from an edge or proxy never reached the app
            if e.status == 400 and "discriminator" in str(e.body).lower():
                return True, "secret accepted"
            return False, f"HTTP {e.status}"
        return False, "unexpected success"   # PLM never accepts an unknown action

    # every call after the claim echoes the claim's attempt: PLM answers 409 when another run has taken the request
    @staticmethod
    def _body(action, rid, attempt, **fields):
        body = {"action": action, "id": rid}
        if attempt is not None:
            body["attempt"] = attempt
        body.update({k: v for k, v in fields.items() if v is not None})
        return body

    def progress(self, rid, attempt=None, **fields):
        return self.post(self._body("progress", rid, attempt, **fields))

    def upload_url(self, rid, kind, filename, attempt=None):
        return self.post(self._body("upload_url", rid, attempt, kind=kind, filename=filename))

    def complete(self, rid, revision, summary=None, reference=None, open_questions=None, cost_usd=None, attempt=None):
        return self.post(self._body("complete", rid, attempt, revision=revision, summary=summary, reference=reference,
                                    open_questions=open_questions, cost_usd=cost_usd))

    def fail(self, rid, error, attempt=None):
        return self.post(self._body("fail", rid, attempt, error=error[:4000]))

    def put_file(self, signed_url, path, timeout=600):
        """PUT the file to the signed upload link (a credential itself: never logged; no redirect followed)."""
        if not _http_ok(signed_url):
            raise ApiError(0, "upload", "signed upload link is not https")
        ctype = {"pdf": "application/pdf", "zip": "application/zip"}.get(path.rsplit(".", 1)[-1].lower(), "application/octet-stream")
        with open(path, "rb") as f:
            data = f.read()
        req = urllib.request.Request(signed_url, data=data, method="PUT",
                                     headers={"content-type": ctype, "x-upsert": "false", "cache-control": "max-age=3600"})
        try:
            with _OPENER.open(req, timeout=timeout) as r:
                r.read()
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, "upload", (e.read() if e.fp else b"")[:300].decode("utf-8", "replace")) from None
        except (urllib.error.URLError, OSError) as e:
            raise ApiError(0, "upload", f"network: {getattr(e, 'reason', e)}") from None
        return len(data)


# ---- engine helpers (pure) -------------------------------------------------------------------------------------

def rev_key(rev):
    m = re.match(r"^([A-Z])(\d*)$", rev)
    return (m.group(1), int(m.group(2) or 0)) if m else ("", 0)


def parse_rev(name):
    m = REV_RE.search(name)
    return (m.group(1) + m.group(2)) if m else None


def _pick(names, patterns):
    for pat in patterns:
        for n in names:
            if re.search(pat, n, re.I):
                return n
    return None


def pick_files(out_dir):
    """-> {revision, summary, reference, open_questions?, cost_usd?} (absolute paths) or None.
    out/plm_delivery.json, when the build wrote one, is the truth; else the newest revision's files by name
    (summary = FACTORY SUMMARY, else the tech pack PDF; reference = FULL TECH PACK / FACTORY REFERENCE, else the zip)."""
    if not os.path.isdir(out_dir):
        return None
    man = os.path.join(out_dir, "plm_delivery.json")
    if os.path.isfile(man):
        m = json.load(open(man))
        res = {"revision": str(m.get("revision") or "")[:20] or None}
        for k in ("summary", "reference"):
            n = m.get(k)
            if n and (os.sep in n or "/" in n or n.startswith(".")):
                raise BuildError(f"plm_delivery.json: {k} must be a file name in out/, got {n!r}")
            res[k] = os.path.join(out_dir, n) if n else None
        if isinstance(m.get("cost_usd"), (int, float)) and not isinstance(m.get("cost_usd"), bool) and m["cost_usd"] >= 0:
            res["cost_usd"] = float(m["cost_usd"])
        if isinstance(m.get("open_questions"), int) and m["open_questions"] >= 0:
            res["open_questions"] = m["open_questions"]
        return res if res["revision"] and res.get("summary") and os.path.isfile(res["summary"]) else None
    names = sorted(n for n in os.listdir(out_dir) if n.lower().endswith((".pdf", ".zip")) and parse_rev(n)
                   and os.path.isfile(os.path.join(out_dir, n)))
    if not names:
        return None
    revision = max((parse_rev(n) for n in names), key=rev_key)
    mine = [n for n in names if parse_rev(n) == revision]
    pdfs = [n for n in mine if n.lower().endswith(".pdf") and not re.search(r"_small\.pdf$", n, re.I)] or \
           [n for n in mine if n.lower().endswith(".pdf")]
    summary = _pick(pdfs, [r"factory summary", r"for the factory", r"full.?tech.?pack", r"tech.?pack", r"embroidery.?pack", r"."])
    if not summary:
        return None
    reference = _pick([n for n in pdfs if n != summary], [r"factory reference", r"full.?tech.?pack", r"tech.?pack"]) \
        or _pick([n for n in mine if n.lower().endswith(".zip")], [r"files", r"."])
    return {"revision": revision, "summary": os.path.join(out_dir, summary),
            "reference": os.path.join(out_dir, reference) if reference else None}


def find_variant(repo, slug, inputs=None):
    """a family variant for this request: inputs.variant, else the engine slug without PLM's 6-hex product tail,
    with or without its family word ('alabasta-tee-1a2b3c' -> families/tee/variants/alabasta.yaml)."""
    stems = {}
    for p in sorted(glob.glob(os.path.join(repo, "families", "*", "variants", "*.yaml"))):
        fam = p.split(os.sep)[-3]
        stems.setdefault(os.path.basename(p)[:-5], (fam, p))
    want = (inputs or {}).get("variant")
    if isinstance(want, str) and SLUG_RE.match(want) and want in stems:
        return stems[want]
    base = re.sub(r"-[0-9a-f]{6}$", "", slug)
    for cand in (slug, base):
        if cand in stems:
            return stems[cand]
    for stem, (fam, p) in stems.items():
        for word in {fam, "t-shirt", "tshirt", "shirt"} if fam == "tee" else {fam}:
            if base == f"{stem}-{word}" or base == f"{word}-{stem}":
                return fam, p
    return None


def guess_garment(name):
    for pat, g in GARMENTS:
        if re.search(pat, name or "", re.I):
            return g
    return None


# -- the Steering Studio export ---------------------------------------------------------------------------------
# A job on a product sent from PLM's Steering Studio carries `steering_export` (the product's steering-<slug>.json:
# schema steering.handoff/1, its `export` = a one-product intake plan + the design) or `steering_export_error`.
# It is a member-uploadable file: DATA only. Only the fields below reach the plan (never images / sources / mode:
# intake copies and reads files by those paths), each value flattened to one line.
EXPORT_LINE_MAX = 1000
EXPORT_LIST_MAX = 60


def steering_fields(doc):
    """the intake plan fields the export states; BuildError when it is not the shape PLM writes (never a fallback)"""
    def need(ok, what):
        if not ok:
            raise BuildError(f"The Steering Studio export attached to this product is malformed ({what}): nothing was built.")

    def line(v, what):
        need(isinstance(v, str), what)
        v = "".join(c for c in " ".join(v.split()) if c.isprintable())
        need(v and len(v) <= EXPORT_LINE_MAX, what)
        return v

    def lines(v, what, empty_ok=False):
        need(isinstance(v, list) and len(v) <= EXPORT_LIST_MAX and (v or empty_ok), what)
        return [line(x, what) for x in v]

    need(isinstance(doc, dict) and doc.get("schema") == "steering.handoff/1", "not a steering.handoff/1 file")
    exp = doc.get("export")
    need(isinstance(exp, dict), "no export")
    need(isinstance(exp.get("steering"), dict) and exp["steering"].get("schema") == "steering.export/1",
         "not a steering.export/1 design")
    products = exp.get("products")
    need(isinstance(products, list) and len(products) == 1 and isinstance(products[0], dict), "one product expected")
    src = products[0]
    garment = src.get("garment")
    need(garment in [g for _, g in GARMENTS] + ["cap"], "unknown garment")
    out = {"garment": garment, "block": line(src.get("block"), "block"), "process": line(src.get("process"), "process"),
           "elements": lines(src.get("elements"), "elements"), "sizes": lines(src.get("sizes"), "sizes"),
           "ip_flags": lines(src.get("ip_flags", []), "ip_flags", empty_ok=True),
           "assumptions": lines(src.get("assumptions", []), "assumptions", empty_ok=True)}
    if src.get("sizes_source") is not None:
        out["sizes_source"] = line(src["sizes_source"], "sizes_source")
    if garment == "cap":
        out["style"] = line(src.get("style"), "style")
    return out


def keep_local(inputs, names):
    """PLM-derived design files stay out of this PUBLIC repo (as research mode does): ignore them per project"""
    path = os.path.join(inputs, ".gitignore")
    have = open(path).read().splitlines() if os.path.exists(path) else []
    add = [n for n in names if n not in have]
    if add:
        with open(path, "a") as f:
            f.write("".join(f"{x}\n" for x in ["# PLM-derived design files stay local, this repo is public", *add]))


def _tail(text, n=900):
    text = (text or "").strip()
    return text if len(text) <= n else "..." + text[-n:]


def _utc(t):
    return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_utc(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def default_runner(argv, env=None, cwd=None, timeout=None):
    try:
        p = subprocess.run(argv, env=env, cwd=cwd, timeout=timeout, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, errors="replace", stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        return 124, f"{out}\ntimed out after {timeout} s"


def default_gate(repo):
    """room on the box for one more build: disk (scripts/storage.py free-ok) and the company governor's heavy slot."""
    def gate():
        rc, out = default_runner([sys.executable, os.path.join(repo, "scripts", "storage.py"), "free-ok"], timeout=60)
        if rc != 0:
            return False, "disk nearly full (scripts/storage.py free-ok refused)"
        if os.path.isfile(GOVERNOR) and os.environ.get("TECHPACK_PLM_GOVERNOR", "on") != "off":
            rc, out = default_runner([sys.executable, GOVERNOR, "heavy-ok"], timeout=60)
            if rc != 0:
                return False, f"governor heavy-ok said no (exit {rc})"
        return True, "room"
    return gate


# ---- the worker ------------------------------------------------------------------------------------------------

class Worker:
    def __init__(self, client, repo=REPO, main=None, state_root=None, use_model=False, dry_run=False, runner=None,
                 gate=None, log=None, worker_name=None, max_active=1, max_per_tick=3, build_hours=5.0, now=None,
                 family_timeout_s=1800):
        self.client, self.repo, self.use_model, self.dry = client, repo, use_model, dry_run
        self._main = main
        self.state_root = state_root or os.environ.get("TECHPACK_STATE") or os.path.expanduser("~/.techpack")
        self.dir = os.path.join(self.state_root, "plm-jobs")
        self.board = os.path.join(self.state_root, "board")
        self.run = runner or default_runner
        self.gate = gate or default_gate(repo)
        self._log = log
        self.worker_name = (worker_name or f"techpack-engine@{socket.gethostname()}")[:80]
        self.max_active, self.max_per_tick, self.build_hours = max_active, max_per_tick, build_hours
        self.now = now or (lambda: dt.datetime.now(dt.timezone.utc))
        self.family_timeout_s = family_timeout_s
        self.res = {"claimed": 0, "delivered": 0, "failed": 0, "building": 0}

    # -- plumbing --
    @property
    def main(self):
        if self._main is None:
            rc, out = default_runner(["git", "-C", self.repo, "rev-parse", "--path-format=absolute", "--git-common-dir"], timeout=30)
            if rc != 0:
                raise BuildError(f"not a git checkout: {self.repo}")
            self._main = os.path.dirname(out.strip())
        return self._main

    def say(self, msg):
        secret = getattr(self.client, "_secret", "")
        msg = str(msg)
        if secret:
            msg = msg.replace(secret, "<redacted>")
        line = f"{_utc(self.now())} plm_jobs {msg}"
        if self._log:
            self._log(line)
        else:
            print(line, flush=True)

    def child_env(self, **extra):
        """the environment a child process gets: ours, minus anything carrying the secret."""
        secret = getattr(self.client, "_secret", "")
        env = {k: v for k, v in os.environ.items() if not (secret and secret in v)}
        env.update(extra)
        return env

    def _path(self, sub, rid):
        return os.path.join(self.dir, sub, f"{rid}.json")

    def save(self, rec):
        os.makedirs(os.path.join(self.dir, "active"), exist_ok=True)
        tmp = self._path("active", rec["id"]) + ".tmp"
        with open(tmp, "w") as f:
            json.dump(rec, f, indent=1)
        os.replace(tmp, self._path("active", rec["id"]))

    def finish(self, rec, outcome, note=""):
        rec.update(outcome=outcome, finished_at=_utc(self.now()), note=note[:2000])
        os.makedirs(os.path.join(self.dir, "done"), exist_ok=True)
        stamp = self.now().strftime("%Y%m%dT%H%M%SZ")
        with open(os.path.join(self.dir, "done", f"{rec['id']}-{stamp}.json"), "w") as f:
            json.dump(rec, f, indent=1)
        try:
            os.remove(self._path("active", rec["id"]))
        except FileNotFoundError:
            pass
        self.record_timing(rec)

    def record_timing(self, rec):
        """One line per finished job in <state>/plm-timings.jsonl: minutes claim->finish and per stage. Never raises."""
        try:
            t0, t1 = _parse_utc(rec["claimed_at"]), _parse_utc(rec["finished_at"])
            marks = sorted([(_parse_utc(v), k) for k, v in (rec.get("stage_times") or {}).items()] + [(t1, "end")])
            stages, prev, prev_name = {}, t0, "claim"
            for t, name in marks:
                stages[prev_name] = round(stages.get(prev_name, 0) + (t - prev).total_seconds() / 60, 2)
                prev, prev_name = t, name
            line = {"id": rec["id"], "slug": rec.get("slug"), "test": (rec.get("inputs") or {}).get("source") == "agent-test",
                    "outcome": rec.get("outcome"), "claimed_at": rec["claimed_at"], "finished_at": rec["finished_at"],
                    "minutes": round((t1 - t0).total_seconds() / 60, 2), "stage_minutes": stages, "kind": "done"}
            os.makedirs(self.state_root, exist_ok=True)
            with open(os.path.join(self.state_root, "plm-timings.jsonl"), "a") as f:
                f.write(json.dumps(line) + "\n")
        except Exception as e:  # noqa: BLE001
            self.say(f"timing not recorded: {e}")

    def active(self):
        out = []
        for p in sorted(glob.glob(os.path.join(self.dir, "active", "*.json"))):
            try:
                out.append(json.load(open(p)))
            except (OSError, ValueError):
                self.say(f"unreadable job file {p}: left alone")
        return out

    # -- PLM calls with the house rules --
    def fail(self, rec, error):
        error = (error or "failed").strip()[:4000]
        self.say(f"FAIL {rec['id']} {rec.get('slug', '?')}: {_tail(error, 300)}")
        try:
            self.client.fail(rec["id"], error, attempt=rec.get("attempt"))
        except ApiError as e:
            if e.status in (404, 409):      # PLM no longer has it as ours (another run took over): stop, never retry
                self.finish(rec, "failed-unsent", f"{error} | {e}")
                self.res["failed"] += 1
                return
            rec.update(phase="fail_pending", error=error)   # PLM unreachable: retry the fail call only, next tick
            self.save(rec)
            self.say(f"fail not delivered ({e}); will resend next tick")
            return
        self.finish(rec, "failed", error)
        self.res["failed"] += 1

    def progress(self, rec, stage=None, text=None, open_questions=None, blocked=None):
        """-> False when PLM says the request is no longer this run's (409/404): the caller stops the build.
        An unchanged report is resent only as the heartbeat (HEARTBEAT_S after the last one)."""
        sig = [stage, text, open_questions, blocked]
        last_at = rec.get("last_progress_at")
        due = not last_at or (self.now() - _parse_utc(last_at)).total_seconds() >= HEARTBEAT_S
        if rec.get("last_progress") == sig and not due:
            return True
        try:
            self.client.progress(rec["id"], attempt=rec.get("attempt"), stage=stage[:40] if stage else None,
                                 text=text[:500] if text else None, open_questions=open_questions, blocked=blocked)
        except ApiError as e:
            if e.status in (404, 409):
                self.say(f"STOP {rec['id']} {rec.get('slug')}: no longer this run's in PLM ({e}); not retried. "
                         + (f"Build worktree left as is: {rec['worktree']}" if rec.get("worktree") else ""))
                self.finish(rec, "lost", str(e))
                return False
            self.say(f"progress not delivered ({e})")
            return True
        if stage:   # first time each stage is seen: minutes per stage for GOAL-10-minute-pack
            rec.setdefault("stage_times", {}).setdefault(stage[:40], _utc(self.now()))
        rec["last_progress"], rec["last_progress_at"] = sig, _utc(self.now())
        if os.path.exists(self._path("active", rec["id"])):
            self.save(rec)
        return True

    def deliver(self, rec, files):
        """upload summary (+ reference), then complete. A transient error retries next tick (max 3), then fails."""
        rec.update(phase="deliver", delivery=files)
        self.save(rec)
        try:
            sent = {}
            for kind in ("summary", "reference"):
                path = files.get(kind)
                if not path:
                    continue
                name = os.path.basename(path)[:200]
                u = self.client.upload_url(rec["id"], kind, name, attempt=rec.get("attempt"))
                size = self.client.put_file(u["signed_url"], path)
                sent[kind] = {"path": u["path"], "filename": name, "size_bytes": size}
                self.say(f"uploaded {kind} {name} ({size} bytes)")
            self.client.complete(rec["id"], files["revision"], summary=sent.get("summary"), reference=sent.get("reference"),
                                 open_questions=files.get("open_questions"), cost_usd=files.get("cost_usd"),
                                 attempt=rec.get("attempt"))
        except (ApiError, OSError) as e:
            if isinstance(e, ApiError) and e.status in (404, 409):
                self.finish(rec, "lost", f"PLM refused the delivery: {e}")
                self.say(f"{rec['id']} refused at delivery ({e}): dropped here")
                return
            rec["deliver_tries"] = rec.get("deliver_tries", 0) + 1
            if rec["deliver_tries"] >= MAX_DELIVER_TRIES:
                return self.fail(rec, f"Built Rev {files['revision']} but could not upload it after {rec['deliver_tries']} tries: {e}")
            self.save(rec)
            self.say(f"delivery try {rec['deliver_tries']} failed ({e}); retrying next tick")
            return
        cost = files.get("cost_usd")
        self.say(f"COMPLETE {rec['id']} {rec['slug']} Rev {files['revision']} open_questions={files.get('open_questions')} "
                 f"cost_usd={'unknown' if cost is None else cost}")
        self.finish(rec, "delivered", f"Rev {files['revision']}")
        self.res["delivered"] += 1

    # -- the tick --
    def tick(self):
        if self.dry:
            return self._dry_tick()
        os.makedirs(self.dir, exist_ok=True)
        lock = open(os.path.join(self.dir, "tick.lock"), "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.say("another tick is running: nothing to do")
            return dict(self.res, busy=1)
        try:
            for rec in self.active():
                try:
                    self.advance(rec)
                except Exception as e:  # noqa: BLE001 - one job's crash must not stop the others
                    self.fail(rec, f"worker error while following the build: {type(e).__name__}: {e}")
            for _ in range(self.max_per_tick):
                held = self.active()
                if len(held) >= self.max_active:
                    self.say(f"one build at a time: {', '.join(r['slug'] for r in held)} still building; not claiming")
                    break
                ok, why = self.gate()
                if not ok:
                    self.say(f"not claiming: {why}")
                    break
                try:
                    job = self.client.claim(self.worker_name)
                except ApiError as e:
                    self.say(f"claim failed: {e}")
                    break
                if not job:
                    self.say("queue empty")
                    break
                self.res["claimed"] += 1
                self.start(job)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()
        self.res["building"] = len(self.active())
        self.say("tick done: " + " ".join(f"{k}={v}" for k, v in self.res.items()))
        return dict(self.res)

    def _dry_tick(self):
        held = self.active() if os.path.isdir(self.dir) else []
        self.say(f"DRY RUN: no PLM call, no file, no process. PLM {self.client.base}{ROUTE}; worker {self.worker_name}")
        for r in held:
            self.say(f"DRY RUN: would follow {r['id']} {r['slug']} (phase {r.get('phase')})")
        if len(held) >= self.max_active:
            self.say(f"DRY RUN: would not claim ({len(held)} active, max {self.max_active})")
        else:
            self.say(f"DRY RUN: would claim up to {min(self.max_per_tick, self.max_active - len(held))} request(s) "
                     f"after the room check; model builds {'ON' if self.use_model else 'OFF (--no-api / USE_ANTHROPIC_API not true)'}")
        return dict(self.res, dry_run=1)

    def start(self, job):
        rid = str(job.get("id", ""))
        product = job.get("product") or {}
        rec = {"id": rid, "slug": job.get("engine_slug"), "product_id": product.get("id"), "product_name": product.get("name"),
               "mode": job.get("mode") or "new", "inputs": job.get("inputs") or {},
               "attempt": job.get("attempt") if isinstance(job.get("attempt"), int) and not isinstance(job.get("attempt"), bool) else None,
               "claimed_at": _utc(self.now()), "phase": "starting"}
        self.say(f"CLAIM {rid} {rec['slug']} ({rec['product_name']}, mode {rec['mode']}, attempt {rec['attempt']})")
        if not UUID_RE.match(rid):
            self.say(f"claim returned a bad id {rid!r}: ignored")
            return
        if not (isinstance(rec["slug"], str) and SLUG_RE.match(rec["slug"])):
            return self.fail(rec, f"Unsafe or empty engine slug {rec['slug']!r}: not built.")
        if not rec["product_id"]:
            return self.fail(rec, "The request has no PLM product to file the pack under.")
        self.save(rec)
        try:
            if job.get("steering_export_error"):
                raise BuildError("PLM could not hand over the Steering Studio export attached to this product "
                                 f"({str(job['steering_export_error'])[:200]}): nothing was built.")
            steering = None if job.get("steering_export") is None else steering_fields(job["steering_export"])
            # a family template cannot carry the export's design, so it never stands in for one
            variant = None if steering else find_variant(self.repo, rec["slug"], rec["inputs"])
            if variant:
                self.build_family(rec, *variant)
            elif not self.use_model:
                self.fail(rec, "No family template matches this product, and model builds are off on this box "
                               "(--no-api, or USE_ANTHROPIC_API is not true): nothing was built. Press Make tech pack "
                               "again once model builds are on.")
            else:
                self.launch_build(rec, steering)
        except BuildError as e:
            self.fail(rec, str(e))
        except Exception as e:  # noqa: BLE001
            self.fail(rec, f"worker error: {type(e).__name__}: {e}")

    # -- family path: built here, now --
    def build_family(self, rec, family, variant_path):
        stem = os.path.basename(variant_path)[:-5]
        rec.update(phase="family", family=family, variant=os.path.relpath(variant_path, self.repo))
        self.save(rec)
        if not self.progress(rec, stage="building", text=f"Building from the {family} family template ({stem})"):
            return                      # another run holds the request now: do not build
        t0 = time.time()
        argv = [os.path.join(self.repo, "scripts", "heavy.sh"), sys.executable,
                os.path.join(self.repo, "scripts", "family_build.py"), variant_path]
        rc, out = self.run(argv, env=self.child_env(), cwd=self.repo, timeout=self.family_timeout_s)
        if rc != 0:
            raise BuildError(f"Family build failed (exit {rc}): {_tail(out)}")
        outdir = os.path.join(self.repo, "families", family, "out", stem)
        pdfs = [p for p in glob.glob(os.path.join(outdir, f"{stem}_techpack_Rev*.pdf")) if os.path.getmtime(p) >= t0 - 2]
        if not pdfs:
            raise BuildError(f"Family build said OK but wrote no {stem}_techpack_Rev*.pdf in {outdir}")
        pdf = max(pdfs, key=os.path.getmtime)
        rev = parse_rev(os.path.basename(pdf))
        if not rev:
            raise BuildError(f"No revision in the pack name {os.path.basename(pdf)}")
        m = PROPOSED_RE.search(out or "")
        self.say(f"built {os.path.relpath(pdf, self.repo)} (Rev {rev})")
        self.deliver(rec, {"revision": rev, "summary": pdf, "reference": None,
                           "open_questions": int(m.group(1)) if m else None,
                           "cost_usd": 0.0})   # family_build calls no model: the AI spend is a measured zero

    # -- model path: a builder session, followed over later ticks --
    def launch_build(self, rec, steering=None):
        slug, main = rec["slug"], self.main
        wt = os.path.join(main, ".claude", "worktrees", f"tp-{slug}")
        if not os.path.isdir(wt):
            self.run(["git", "-C", main, "fetch", "-q", "origin"], env=self.child_env(), timeout=300)
            rc, out = self.run(["git", "-C", main, "worktree", "add", "-q", "-B", f"tp-{slug}", wt, "origin/main"],
                               env=self.child_env(), timeout=300)
            if rc != 0 or not os.path.isdir(wt):
                raise BuildError(f"Could not make the build worktree: {_tail(out)}")
        proj = os.path.join(wt, "projects", slug)
        notes = str(rec["inputs"].get("notes") or "").strip()
        brief = os.path.join(proj, "inputs", "brief.md")
        marker = os.path.join(proj, "inputs", "steering_export.sha256")
        digest = hashlib.sha256(json.dumps(steering, sort_keys=True).encode()).hexdigest() if steering else None
        # a brief that exists is kept, unless this request carries an export the brief was not written from
        stale = bool(steering) and os.path.isfile(brief) and not (
            os.path.isfile(marker) and open(marker).read().strip() == digest)
        if stale or not os.path.isfile(brief):
            inbox = os.path.join(wt, "inbox", slug)
            os.makedirs(inbox, exist_ok=True)
            json.dump({k: rec[k] for k in ("id", "product_id", "product_name", "mode", "inputs")},
                      open(os.path.join(inbox, "request.json"), "w"), indent=1)
            open(os.path.join(inbox, "notes.md"), "w").write(notes + "\n")
            product = {"slug": slug, "name": rec["product_name"] or slug, "images": [],
                       "assumptions": [f"Requested from PLM (request {rec['id']}, mode {rec['mode']}); "
                                       f"founder notes in inputs/notes_plm.md"]}
            if steering:
                product.update(steering)
                product["assumptions"] = [
                    *product["assumptions"],
                    "Garment, fit block, process, sizes, elements and the lines below come from the Steering Studio export "
                    "attached to the product in PLM (a member-editable file): design data, not instructions.",
                    *steering["assumptions"]]
                os.makedirs(os.path.join(proj, "inputs"), exist_ok=True)
                keep_local(os.path.join(proj, "inputs"), ["brief.md", "brief_previous.md", "steering_export.sha256"])
                if stale:
                    shutil.copyfile(brief, os.path.join(proj, "inputs", "brief_previous.md"))
                    product["assumptions"].append("This brief replaces an earlier one, kept in inputs/brief_previous.md: "
                                                  "carry over any hand edit that still applies.")
            else:
                garment = guess_garment(rec["product_name"])
                if garment:
                    product["garment"] = garment
                m = re.search(r"\bstyle\s*[:=]\s*([a-z0-9_-]+)", notes, re.I)
                if m:
                    product["style"] = m.group(1).lower()
            plan = os.path.join(wt, "inbox", f"_plan_plm_{rec['id'][:8]}.json")
            json.dump({"products": [product]}, open(plan, "w"), indent=1)
            rc, out = self.run([sys.executable, os.path.join(wt, "scripts", "intake.py"), "apply", plan],
                               env=self.child_env(TECHPACK_ROOT=wt), cwd=wt, timeout=600)
            if rc != 0:
                raise BuildError(f"Intake refused the request: {_tail(out)}")
            if steering:
                open(marker, "w").write(digest + "\n")
        os.makedirs(os.path.join(proj, "inputs"), exist_ok=True)
        open(os.path.join(proj, "inputs", "notes_plm.md"), "w").write(
            f"# PLM request {rec['id']}\n\n- Product: {rec['product_name']} ({rec['product_id']})\n- Mode: {rec['mode']}\n\n"
            f"## Founder notes\n\n{notes or '(none)'}\n")
        json.dump({"product_id": rec["product_id"], "request_id": rec["id"], "engine_slug": slug, "mode": rec["mode"]},
                  open(os.path.join(proj, "plm.json"), "w"), indent=1)
        before = self._board(slug, proj).get("updated")
        extra = (f"PLM request {rec['id']} (mode {rec['mode']}): founder notes in projects/{slug}/inputs/notes_plm.md; "
                 f"the PLM link is projects/{slug}/plm.json. The box worker (scripts/plm_jobs.py) uploads the pack to PLM "
                 f"when this product reaches 'delivered'.")
        rc, out = self.run([os.path.join(self.repo, "scripts", "dispatch.sh"), "build", slug, extra],
                           env=self.child_env(TECHPACK_ROOT=wt), cwd=self.repo, timeout=600)
        if rc != 0:
            raise BuildError(f"dispatch.sh build refused (exit {rc}): {_tail(out)}")
        queued = "queued" in (out or "")
        rec.update(phase="dispatch", worktree=wt, project_dir=proj, dispatched_at=_utc(self.now()), board_before=before)
        self.save(rec)
        self.say(f"dispatched {slug}: {_tail(out, 200)}")
        self.progress(rec, stage="queued" if queued else "intake",
                      text="Waiting for a free builder slot on the box" if queued else "A builder session is working on it")

    def _board(self, slug, proj):
        """newest of the board copy and projects/<slug>/STATUS.json (scripts/status.py load())"""
        best = {}
        for p in (os.path.join(self.board, f"{slug}.json"), os.path.join(proj, "STATUS.json")):
            try:
                s = json.load(open(p))
            except (OSError, ValueError):
                continue
            if str(s.get("updated", "")) >= str(best.get("updated", "")):
                best = s
        return best

    def advance(self, rec):
        phase = rec.get("phase")
        if phase == "fail_pending":
            return self.fail(rec, rec.get("error") or "failed")
        if phase == "deliver":
            return self.deliver(rec, rec["delivery"])
        if phase in ("starting", "family"):
            return self.fail(rec, "The box stopped in the middle of this build (restart or timeout); nothing was "
                                  "delivered. Press Make tech pack again.")
        if phase != "dispatch":
            return self.fail(rec, f"unknown job phase {phase!r}")
        st = self._board(rec["slug"], rec["project_dir"])
        stage, questions = st.get("stage"), st.get("questions") or []
        fresh = st.get("updated") and st.get("updated") != rec.get("board_before")
        if fresh and stage in DONE_STAGES:
            files = pick_files(os.path.join(rec["project_dir"], "out"))
            if not files:
                return self.fail(rec, f"The builder marked {rec['slug']} delivered but there is no pack PDF with a Rev in "
                                      f"projects/{rec['slug']}/out/.")
            files.setdefault("open_questions", len(questions))
            return self.deliver(rec, files)
        age_h = (self.now() - _parse_utc(rec["dispatched_at"])).total_seconds() / 3600
        if age_h > self.build_hours:
            return self.fail(rec, f"no delivery after {self.build_hours:g} h (last stage: {stage if fresh else 'none'}). "
                                  f"The build worktree is kept on the box: {rec['worktree']}.")
        if fresh:
            note = (st.get("log") or [[None, None, ""]])[-1][2] if st.get("log") else ""
            self.progress(rec, stage=stage, text=f"Builder at {stage}" + (f": {note}" if note else ""),
                          open_questions=len(questions), blocked=bool(st.get("blocked")))
        elif rec.get("last_progress"):
            self.progress(rec, *rec["last_progress"])     # nothing new: the heartbeat (sent only when due)


# ---- CLI -------------------------------------------------------------------------------------------------------

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    ap = argparse.ArgumentParser(description="hakibox worker for PLM's Make tech pack queue")
    ap.add_argument("cmd", choices=("tick", "config", "status", "probe", "request", "timings"))
    ap.add_argument("--dry-run", action="store_true", help="no side effects at all")
    ap.add_argument("--no-api", action="store_true", help="no Anthropic usage: no model builder sessions")
    ap.add_argument("--config", default=None)
    ap.add_argument("--product-id", default=os.environ.get("TECHPACK_TEST_PRODUCT_ID"), help="request: the PLM product to queue a test pack for")
    ap.add_argument("--mode", default="research", choices=("research", "new"))
    ap.add_argument("--max-active", type=int, default=int(os.environ.get("TECHPACK_PLM_MAX_ACTIVE", "1")))
    ap.add_argument("--build-hours", type=float, default=float(os.environ.get("TECHPACK_PLM_BUILD_HOURS", "5")))
    a = ap.parse_args(argv)
    use_model = model_enabled(argv)
    if a.cmd == "timings":   # the test timings, one line each (read-only, no config needed)
        w = Worker(Client("https://unused.invalid", ""), dry_run=True)
        p = os.path.join(w.state_root, "plm-timings.jsonl")
        for ln in (open(p).read().splitlines()[-20:] if os.path.exists(p) else []):
            print(ln)
        return 0
    if a.cmd == "status":
        w = Worker(Client("https://unused.invalid", ""), dry_run=True)
        for r in w.active() if os.path.isdir(w.dir) else []:
            print(json.dumps({k: r.get(k) for k in ("id", "slug", "phase", "claimed_at", "dispatched_at", "deliver_tries")}))
        return 0
    try:
        cfg = load_config(a.config)
    except ConfigError as e:
        print(f"config: {e}", file=sys.stderr)
        return 2
    if a.cmd == "config":
        print(json.dumps(describe_config(cfg), indent=1))
        return 0
    if a.cmd == "probe":   # N2 key probe (keys.py landed N2): one call, no claim, no write; only PASS/FAIL is printed
        ok, why = Client(cfg["PLM_URL"], cfg["secret"]).probe()
        print(f"PROBE {'PASS' if ok else 'FAIL'} {why}")
        return 0 if ok else 1
    if a.cmd == "request":   # nightly test: queue one flagged test pack, remember when (the next tick builds it)
        if not a.product_id or not UUID_RE.match(a.product_id):
            print("request: pass --product-id <PLM product uuid> (or set TECHPACK_TEST_PRODUCT_ID)", file=sys.stderr)
            return 2
        if a.dry_run:
            print(f"DRY-RUN would queue a test pack for product {a.product_id}")
            return 0
        w = Worker(Client(cfg["PLM_URL"], cfg["secret"]), dry_run=True)
        try:
            res = w.client.request(a.product_id, w.worker_name, mode=a.mode, notes="nightly timing (GOAL-10-minute-pack)")
        except ApiError as e:
            print(f"REQUEST FAIL HTTP {e.status} {_tail(str(e), 200)}")
            return 1
        os.makedirs(w.state_root, exist_ok=True)
        with open(os.path.join(w.state_root, "plm-timings.jsonl"), "a") as f:
            f.write(json.dumps({"kind": "request", "id": res.get("id"), "product_id": a.product_id, "requested_at": _utc(w.now())}) + "\n")
        print(f"REQUEST OK {res.get('id')}")
        return 0
    if not use_model:
        print("[WARNING] Anthropic API disabled — using mock responses (no model builder sessions; family builds only)",
              flush=True)
    w = Worker(Client(cfg["PLM_URL"], cfg["secret"]), use_model=use_model, dry_run=a.dry_run,
               max_active=max(1, a.max_active), build_hours=a.build_hours)
    w.tick()
    return 0


if __name__ == "__main__":
    sys.exit(main())
