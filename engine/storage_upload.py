"""Upload a built pack's PDFs (the full tech pack + the one-page factory brief) to the PRIVATE Supabase Storage bucket
`techpacks` (plm#2818, migration 1693). LESSONS E18.

OFF by default. A build uploads only with `--upload` (or TECHPACK_UPLOAD=1); `--dry-run` prints the bucket paths it
would write and sends nothing (dry-run wins over --upload). The project calls this AFTER its gates (leak gate, one-page
gate) have passed, so only files that passed are ever uploaded:

    import storage_upload as SU
    up = SU.from_argv(sys.argv[1:])          # checks env up front when uploading: missing env = exit 2 before the build
    ... build + gates ...
    up.finish("konpeito-jeans", [FULL_PDF, BRIEF_PDF])   # exit 2 on any refusal

Object path: <bucket>/<ORG_ID>/<product-slug>/<file>.pdf (the bucket policy needs the org-id prefix). PDF only
(application/pdf, %PDF- magic), at most 100 MB, x-upsert: true so a rebuild replaces the file.

Security: server-side only, with the SERVICE-ROLE key read from the environment (SUPABASE_URL,
SUPABASE_SERVICE_ROLE_KEY). The key goes into an in-process HTTP header only: never argv, never printed, never logged
(error messages carry the HTTP status and the object path, never the key or request headers).

Standalone: python3 engine/storage_upload.py --product <slug> <a.pdf> [<b.pdf> ...] [--upload | --dry-run]
"""
import argparse
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

BUCKET = "techpacks"
ORG_ID = "f6d50c4d-8085-4c7b-afac-2ed2b6387b52"
MAX_BYTES = 100 * 1024 * 1024
CONTENT_TYPE = "application/pdf"
ENV_URL, ENV_KEY, ENV_FLAG = "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "TECHPACK_UPLOAD"
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
OFF, DRY, LIVE = "off", "dry-run", "upload"


class UploadError(Exception):
    """refused or failed upload; the message never contains the key"""


def object_name(path):
    """the file's bucket name: basename with every char outside [A-Za-z0-9._-] turned into '-' (no spaces in keys)"""
    base = os.path.basename(path)
    stem, ext = os.path.splitext(base)
    if ext.lower() != ".pdf":
        raise UploadError(f"{base}: not a .pdf (the techpacks bucket takes PDF only)")
    stem = re.sub(r"-{2,}", "-", re.sub(r"[^A-Za-z0-9._-]", "-", stem)).strip("-.")
    if not stem:
        raise UploadError(f"{base}: empty file name after cleaning")
    return stem + ".pdf"


def object_path(slug, path):
    """<ORG_ID>/<slug>/<file>.pdf: the path inside the bucket"""
    if not SLUG_RE.match(slug or ""):
        raise UploadError(f"product slug {slug!r} is not kebab-case [a-z0-9-]")
    return f"{ORG_ID}/{slug}/{object_name(path)}"


def check_file(path):
    """refuse anything that is not a real PDF of at most 100 MB; returns its size"""
    if not os.path.isfile(path):
        raise UploadError(f"{path}: file not found")
    object_name(path)
    size = os.path.getsize(path)
    if size > MAX_BYTES:
        raise UploadError(f"{path}: {size / 1e6:.1f} MB is over the 100 MB limit")
    if size == 0:
        raise UploadError(f"{path}: empty file")
    with open(path, "rb") as f:
        if f.read(5) != b"%PDF-":
            raise UploadError(f"{path}: not a PDF (no %PDF- header)")
    return size


def mode_from(upload=False, dry_run=False, env=None):
    env = os.environ if env is None else env
    if dry_run:
        return DRY
    if upload or env.get(ENV_FLAG, "").strip() == "1":
        return LIVE
    return OFF


def credentials(env=None):
    """(url, key) from the environment; UploadError naming the missing VARIABLES (never values)"""
    env = os.environ if env is None else env
    url, key = env.get(ENV_URL, "").strip(), env.get(ENV_KEY, "").strip()
    miss = [n for n, v in ((ENV_URL, url), (ENV_KEY, key)) if not v]
    if miss:
        raise UploadError(f"upload needs {' and '.join(miss)} in the environment (service-role key, server-side only)")
    if not url.startswith("https://"):
        raise UploadError(f"{ENV_URL} must be an https:// URL")
    return url.rstrip("/"), key


def _send(req, timeout):
    return urllib.request.urlopen(req, timeout=timeout)


def put(url, key, obj, path, timeout=300):
    """POST one PDF to the Storage object API with x-upsert; returns the HTTP status"""
    with open(path, "rb") as f:
        data = f.read()
    req = urllib.request.Request(
        f"{url}/storage/v1/object/{BUCKET}/{urllib.parse.quote(obj, safe='/')}", data=data, method="POST",
        headers={"Authorization": f"Bearer {key}", "apikey": key, "Content-Type": CONTENT_TYPE,
                 "x-upsert": "true", "Cache-Control": "no-cache"})
    try:
        with _send(req, timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        body = e.read(300).decode("utf-8", "replace") if hasattr(e, "read") else ""
        body = body.replace(key, "<redacted>") if key else body
        raise UploadError(f"{BUCKET}/{obj}: HTTP {e.code} {body}".strip()) from None
    except urllib.error.URLError as e:
        raise UploadError(f"{BUCKET}/{obj}: network error {e.reason}") from None


class Uploader:
    def __init__(self, mode, env=None):
        self.mode = mode
        self.env = os.environ if env is None else env
        if mode == LIVE:
            credentials(self.env)             # fail before the build, not after it

    def plan(self, slug, files):
        """[(local path, bucket object path)]; every file is checked before anything is sent (all or none refused)"""
        if not files:
            raise UploadError("nothing to upload")
        out = []
        for p in files:
            check_file(p)
            out.append((p, object_path(slug, p)))
        objs = [o for _, o in out]
        if len(set(objs)) != len(objs):
            raise UploadError(f"two files map to the same bucket path: {objs}")
        return out

    def run(self, slug, files):
        """off: does nothing. dry-run: prints the paths. upload: checks every file, then uploads each. Returns the plan."""
        if self.mode == OFF:
            print("storage upload: off (pass --upload or TECHPACK_UPLOAD=1 to send the PDFs to the techpacks bucket)")
            return []
        plan = self.plan(slug, files)
        if self.mode == DRY:
            for p, o in plan:
                print(f"DRY-RUN would upload {p} -> {BUCKET}/{o}")
            return plan
        url, key = credentials(self.env)
        for p, o in plan:
            st = put(url, key, o, p)
            print(f"uploaded {BUCKET}/{o} ({os.path.getsize(p) // 1024} kB, HTTP {st})")
        return plan

    def finish(self, slug, files):
        """run() for a build script: an upload error prints one line (never the key) and exits 2"""
        try:
            return self.run(slug, files)
        except UploadError as e:
            print(f"ERROR storage upload: {e}", file=sys.stderr)
            raise SystemExit(2)


def add_args(ap):
    ap.add_argument("--upload", action="store_true", help="upload the built PDFs to the private techpacks bucket")
    ap.add_argument("--dry-run", action="store_true", help="print the bucket paths the upload would write; send nothing")
    return ap


def from_argv(argv, env=None):
    """parse --upload / --dry-run from a build script's argv; exits 2 with a clear message when the upload cannot run"""
    a, _ = add_args(argparse.ArgumentParser(add_help=False)).parse_known_args(argv)
    try:
        return Uploader(mode_from(a.upload, a.dry_run, env), env)
    except UploadError as e:
        print(f"ERROR storage upload: {e}", file=sys.stderr)
        raise SystemExit(2)


def main(argv=None):
    ap = add_args(argparse.ArgumentParser(description=__doc__.split("\n\n")[0]))
    ap.add_argument("--product", required=True, help="product slug, e.g. konpeito-jeans")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args(argv)
    try:
        Uploader(mode_from(a.upload, a.dry_run)).run(a.product, a.files)
    except UploadError as e:
        print(f"ERROR storage upload: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
