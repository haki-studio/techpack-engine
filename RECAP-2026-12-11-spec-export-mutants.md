# RECAP 2026-12-11: spec_export mutant tests (stacked on #78)

## What and why
#78 (engine/spec_export.py) was approved at 13701e6d, but its reviewer found 4 of 11 mutants survived its tests. This PR adds the
asserts that kill them. Above all it covers the element `proposed` flag: every alabasta and cursed-flame placement number is
proposed, and a downstream reader that trusts `proposed: false` would take a guess as a fact.

## Tests added (tests/test_spec_export.py: 10 -> 21)
- placement top_mm / centre_from_cf_mm = the decoration's cm values x 10. first-son-of-the-sea is pinned to (-5.0, 200.0) mm;
  its centre is non-zero, so a lost x10 on the centre is caught. The test also checks a plausible range.
- The label types are exact, including "size".
- `proposed` is True for alabasta and cursed-flame-sample and equals placement_proposed(). A confirmed placement exports False.
- A hang_tag listed twice gives one record.

## Behaviours to know (from #78)
- **A spec_export error now fails the whole family pack build, after the PDF is written.** build.py calls
  spec_export.write(export_spec(spec)) after rendering. An exception there makes build() fail even though the PDF
  already exists on disk. Treat a red build as "pack not delivered", and check the PDF timestamp before reusing it.
- **A hang_tag listed twice gave two records** (once under labels:, once at the top level). This is fixed here with a one-line guard:
  the top-level hang_tag is skipped when labels: already produced a hangtag record.

## Evidence
All 4 surviving mutants pass #78's own 10 tests. Each one fails the new tests (counts are in the PR body). Restored: 21 passed.
