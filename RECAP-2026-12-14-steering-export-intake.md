# Recap 2026-12-14: tech-pack worker reads the Steering Studio export

- Problem: a Steering Studio "Send to tech pack" was built from the product name only; the attached
  steering-<slug>.json was never read (the box cannot read PLM storage).
- Fix, two PRs: PLM's claim response carries the export (`steering_export` / `steering_export_error`);
  `scripts/plm_jobs.py` turns it into the intake plan. LESSONS E18.
- Choices: only garment/block/process/sizes/elements/ip_flags/assumptions are copied (export is
  member-editable data); a family template is never used for an export; a brief not written from this
  export is replaced and kept as inputs/brief_previous.md; the derived brief is gitignored per project
  (public repo, same rule as research mode).
- Order: either PR can merge first. No restart: techpack-plm is a oneshot on a timer; the
  ~/techpack-engine checkout has to be updated to the merged main.
