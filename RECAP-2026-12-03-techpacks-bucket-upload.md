# RECAP 2026-12-03 — techpacks bucket upload (mission techpack-signal)

## What
- `engine/storage_upload.py`: uploads built PDFs to the PRIVATE Supabase Storage bucket `techpacks` at
  `f6d50c4d-8085-4c7b-afac-2ed2b6387b52/<product-slug>/<file>.pdf` (org prefix required by the bucket policy, plm#2818 / migration 1693).
- Wired into `projects/konpeito-jeans/kjfactory.py` and `projects/pixel-sky-fleece/pack.py` `__main__`: flags parsed
  before `build()` (missing env = exit 2 before any work), upload after `build()` (every leak / one-page gate asserts inside it).
- LESSONS E18 + `tests/test_storage_upload.py` (24 tests, HTTP mocked; 6 mutations proven red).

## Decisions
- "Full tech pack" = the INTERNAL full pack (konpeito `... - INTERNAL.pdf`, pixel-sky `HAKI_..._TECHPACK_RevG.pdf`),
  not the factory SUMMARY / RFQ copy. One-line change per project if the lead wants the factory copy instead.
- Object names = file basename with spaces etc. turned into `-` (Rev stays in the name, so each rev is its own object;
  upsert replaces a rebuild of the same rev).
- Every file is checked (exists, `.pdf`, `%PDF-` header, <= 100 MB) before ANY request: a refusal sends nothing.
- `--dry-run` wins over `--upload` and needs no env. `TECHPACK_UPLOAD=1` = same as `--upload`.
- urllib only (no new dependency).

## Pending
- Merge only after plm#2818 (migration 1693) is applied; CTO sign-off pending.
- First live run: `SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... python3 kjfactory.py --upload` (from env.sh), then
  confirm the objects in the bucket and an anon-key probe that they are NOT readable.
