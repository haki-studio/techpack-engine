"""engine/storage_upload.py (LESSONS E18): PDFs to the private `techpacks` bucket. The HTTP layer is mocked; no test
sends anything. Covers path building + org prefix, 100 MB and non-PDF refusal, default-off, dry-run, missing env,
the key never in output, and the project wiring (upload only after build())."""
import os
import re
import sys
import urllib.error

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "engine"))
import storage_upload as SU

ORG = "f6d50c4d-8085-4c7b-afac-2ed2b6387b52"
KEY = "sk-test-SERVICE-ROLE-do-not-print-123"
ENV = {"SUPABASE_URL": "https://example.supabase.co", "SUPABASE_SERVICE_ROLE_KEY": KEY}


def pdf(tmp_path, name="Konpeito jeans - Rev B8 - FACTORY BRIEF.pdf", body=b"%PDF-1.7\n1 0 obj\n%%EOF\n"):
    p = tmp_path / name
    p.write_bytes(body)
    return str(p)


class Resp:
    status = 200
    def __enter__(self): return self
    def __exit__(self, *a): return False


@pytest.fixture
def sent(monkeypatch):
    calls = []
    def fake(req, timeout):
        calls.append(req)
        return Resp()
    monkeypatch.setattr(SU, "_send", fake)
    return calls


def test_constants_match_the_bucket_policy():
    assert SU.BUCKET == "techpacks" and SU.ORG_ID == ORG
    assert SU.MAX_BYTES == 100 * 1024 * 1024 and SU.CONTENT_TYPE == "application/pdf"


def test_object_path_has_org_prefix_slug_and_clean_name(tmp_path):
    p = pdf(tmp_path)
    assert SU.object_path("konpeito-jeans", p) == f"{ORG}/konpeito-jeans/Konpeito-jeans-Rev-B8-FACTORY-BRIEF.pdf"
    assert SU.object_path("pixel-sky-fleece", "out/HAKI_HK-FL-PIXSKY_TECHPACK_RevG.pdf") == \
        f"{ORG}/pixel-sky-fleece/HAKI_HK-FL-PIXSKY_TECHPACK_RevG.pdf"


@pytest.mark.parametrize("slug", ["", "Konpeito", "../etc", "a/b", "konpeito_jeans", "-x", "x-"])
def test_bad_slug_refused(tmp_path, slug):
    with pytest.raises(SU.UploadError):
        SU.object_path(slug, pdf(tmp_path))


def test_non_pdf_refused_by_extension_and_by_magic(tmp_path, sent):
    up = SU.Uploader(SU.LIVE, ENV)
    png = tmp_path / "brief.png"; png.write_bytes(b"\x89PNG....")
    with pytest.raises(SU.UploadError, match="not a .pdf"):
        up.run("konpeito-jeans", [str(png)])
    fake = pdf(tmp_path, "fake.pdf", b"PK\x03\x04 a zip named .pdf")
    with pytest.raises(SU.UploadError, match="no %PDF- header"):
        up.run("konpeito-jeans", [fake])
    assert sent == []


def test_over_100mb_refused_and_nothing_sent(tmp_path, sent):
    good = pdf(tmp_path, "brief.pdf")
    big = tmp_path / "full.pdf"
    with open(big, "wb") as f:                      # sparse file: 100 MB + 1 byte without writing it
        f.write(b"%PDF-1.7\n"); f.truncate(SU.MAX_BYTES + 1)
    with pytest.raises(SU.UploadError, match="over the 100 MB limit"):
        SU.Uploader(SU.LIVE, ENV).run("konpeito-jeans", [good, str(big)])
    assert sent == [], "a refused file must stop the whole upload: the good file before it is not sent either"
    with open(big, "r+b") as f:
        f.truncate(SU.MAX_BYTES)                    # exactly 100 MB is allowed
    SU.check_file(str(big))


def test_default_is_off(tmp_path, sent, capsys):
    assert SU.mode_from(env={}) == SU.OFF
    assert SU.mode_from(env={"TECHPACK_UPLOAD": "0"}) == SU.OFF
    up = SU.from_argv([], env=dict(ENV))           # env present but no flag: still off
    assert up.mode == SU.OFF and up.run("konpeito-jeans", [pdf(tmp_path)]) == []
    assert sent == [] and "off" in capsys.readouterr().out


def test_flag_and_env_var_turn_it_on():
    assert SU.from_argv(["--upload"], env=dict(ENV)).mode == SU.LIVE
    assert SU.from_argv([], env=dict(ENV, TECHPACK_UPLOAD="1")).mode == SU.LIVE
    assert SU.from_argv(["--upload", "--dry-run"], env=dict(ENV)).mode == SU.DRY      # dry-run wins


def test_dry_run_prints_paths_sends_nothing_needs_no_env(tmp_path, sent, capsys):
    a, b = pdf(tmp_path, "Konpeito jeans - Rev B8 - INTERNAL.pdf"), pdf(tmp_path)
    plan = SU.from_argv(["--dry-run"], env={}).run("konpeito-jeans", [a, b])
    out = capsys.readouterr().out
    assert [o for _, o in plan] == [f"{ORG}/konpeito-jeans/Konpeito-jeans-Rev-B8-INTERNAL.pdf",
                                    f"{ORG}/konpeito-jeans/Konpeito-jeans-Rev-B8-FACTORY-BRIEF.pdf"]
    assert out.count("DRY-RUN would upload") == 2 and f"techpacks/{ORG}/konpeito-jeans/" in out
    assert sent == []


@pytest.mark.parametrize("env,missing", [({}, "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY"),
                                         ({"SUPABASE_URL": "https://x.supabase.co"}, "SUPABASE_SERVICE_ROLE_KEY"),
                                         ({"SUPABASE_SERVICE_ROLE_KEY": KEY}, "SUPABASE_URL")])
def test_upload_without_env_exits_nonzero_before_the_build(env, missing, capsys):
    with pytest.raises(SystemExit) as e:
        SU.from_argv(["--upload"], env=env)
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert missing in err and KEY not in err


def test_anon_key_variable_is_not_read(capsys):
    with pytest.raises(SystemExit):
        SU.from_argv(["--upload"], env={"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_ANON_KEY": "anon",
                                        "NEXT_PUBLIC_SUPABASE_ANON_KEY": "anon"})


def test_upload_request_shape(tmp_path, sent, capsys):
    a, b = pdf(tmp_path, "Konpeito jeans - Rev B8 - INTERNAL.pdf"), pdf(tmp_path)
    SU.Uploader(SU.LIVE, ENV).run("konpeito-jeans", [a, b])
    assert len(sent) == 2
    r = sent[1]
    assert r.get_method() == "POST"
    assert r.full_url == f"https://example.supabase.co/storage/v1/object/techpacks/{ORG}/konpeito-jeans/Konpeito-jeans-Rev-B8-FACTORY-BRIEF.pdf"
    h = {k.lower(): v for k, v in r.header_items()}
    assert h["content-type"] == "application/pdf" and h["x-upsert"] == "true"
    assert h["authorization"] == f"Bearer {KEY}" and h["apikey"] == KEY
    assert r.data.startswith(b"%PDF-")
    out = capsys.readouterr()
    assert KEY not in out.out + out.err


def test_http_error_is_clean_and_never_shows_the_key(tmp_path, monkeypatch, capsys):
    def boom(req, timeout):
        import io
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(f'{{"error":"bad {KEY}"}}'.encode()))
    monkeypatch.setattr(SU, "_send", boom)
    up = SU.Uploader(SU.LIVE, ENV)
    with pytest.raises(SystemExit) as e:
        up.finish("konpeito-jeans", [pdf(tmp_path)])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert "HTTP 403" in err and KEY not in err and "<redacted>" in err


def test_http_url_refused():
    with pytest.raises(SU.UploadError, match="https"):
        SU.credentials({"SUPABASE_URL": "http://x.supabase.co", "SUPABASE_SERVICE_ROLE_KEY": KEY})


def test_cli_main(tmp_path, sent, capsys, monkeypatch):
    for k in ENV: monkeypatch.delenv(k, raising=False)
    monkeypatch.delenv("TECHPACK_UPLOAD", raising=False)
    assert SU.main(["--product", "konpeito-jeans", "--dry-run", pdf(tmp_path)]) == 0
    assert SU.main(["--product", "konpeito-jeans", "--upload", pdf(tmp_path)]) == 2
    assert sent == []


@pytest.mark.parametrize("script,slug", [("projects/konpeito-jeans/kjfactory.py", "konpeito-jeans"),
                                         ("projects/pixel-sky-fleece/pack.py", "pixel-sky-fleece")])
def test_projects_upload_full_pack_and_brief_after_build(script, slug):
    """wiring: flags parsed before build() (env error before any work), upload after build() (gates assert inside it),
    both the full pack and the factory brief named"""
    src = open(os.path.join(ROOT, script)).read()
    main = src[src.index('if __name__ == "__main__":'):]
    i_args, i_build, i_up = main.index("SU.from_argv(sys.argv[1:])"), main.index("build()"), main.index(".finish(")
    assert i_args < i_build < i_up, main
    assert "brief_paths(" in main[i_up:]
    assert f'"{slug}"' in src
    assert "import storage_upload as SU" in src
    assert re.search(r"--upload", src.split('"""')[1])            # documented in the usage docstring
