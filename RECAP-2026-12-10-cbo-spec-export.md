# RECAP 2026-12-10 - spec_export.json (logo-area + label facts as data)

## What
- `engine/spec_export.py`: pure `export_spec(spec)` + CLI -> `<out>/spec_export.json` (schema_version 1: style, generated_at, elements[], panels[], labels[]).
- Wired into `engine/family/build.py::build()`: every family build (tee, thermal) now also writes `families/<family>/out/<slug>/spec_export.json`. No other output changes.
- `--project projects/<style>`: labels only (main + care by the shell fibre, via labelsheet.garment_shell). Bespoke projects draw elements/panels in their own builders, so `elements_status` says "not exported" instead of an empty list pretending to be data.

## Decisions
- Element area = art box w x h (the box the placement page draws); panel = TeeFlat body polygon (front / back) per size; share = ratio. Basis string is in the JSON (`area_basis`).
- Main label art is outlined (no fonts/text): `text_extractable: false`, never invented. Care label fonts/wording are read from the PDF in assets/labels.
- Hang tag has no artwork in the pack (Haki supplies it): recorded as supplier + attach method only.

## Real specs now exported
tee: alabasta, first-son-of-the-sea-tee, from-the-shadows; thermal: cursed-flame-sample (4 full). Labels-only: any projects/<style> with a SHELL_MAT.

## Caveats
- tests/test_koi_care_label.py::test_koi_labels_page_is_amber_not_missing_not_green fails on origin/main already (not touched).
- Cap family has no page set yet, so no export.
