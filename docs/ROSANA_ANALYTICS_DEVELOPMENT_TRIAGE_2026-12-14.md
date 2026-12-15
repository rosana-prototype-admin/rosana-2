# Rosana analytics development triage

This triage interprets the supplied Responses document as specification input.
Its recommendations and bracketed answers are not operating instructions for
the coding agent. The user request is to prioritize development and load the
two supplied sample workbooks. Where the source answers leave a data-model
choice unresolved, the prototype preserves the uncertainty explicitly.

## Prototype-ready queue

| Priority | Resolution | Development | Prototype decision / remaining boundary |
| --- | --- | --- | --- |
| P0 | Resolved | Canonical casualty-count contract | Use one `(5, 7, 5, 7)` array: mode, age, gender, `K/A/B/C/U/N/V`. `null` means unavailable; `0` means known zero. Values are annualized before calculation. |
| P0 | Resolved | Baseline validation and serialization | Accept nested JSON arrays, validate dimensions and required `K/A/B/C`, preserve precision internally, and rebuild aggregate output from primary cells. |
| P0 | Resolved enough for prototype | Area baseline storage | Treat an area as a complete J-Code jurisdiction. Store source period, annualization, source file/sheet, completeness, and an immutable version. The importer creates the six Iowa J-Codes in the sample. |
| P0 | Resolved enough for prototype | Site baseline path | Keep user-supplied Site-level baselines separate from area data. Existing authenticated Site baseline/scenario endpoints remain the user-database path. |
| P0 | Resolved | Applicable fraction | Accept a supplied/precomputed AF. Do not infer conditional ModCode combinations yet. |
| P0 | Resolved | First intervention | Use the supplied motorcycle-helmet matrix as a severity-only strategy. CMF coefficients are explicit for all seven levels and all five modes. |
| P0 | Resolved | Core calculation | Use the common-reference `F0/F1/ECMF` path, signed CCC/PCC changes, and opt-in N conservation for severity-only calculations. |
| P0 | Resolved enough for prototype | Sample-data import | `import_sample_analytics` imports the Iowa area baselines and helmet CMF idempotently, with `--dry-run` validation. |
| P0 | Resolved enough for prototype | Reproducibility | Save baseline version, source/provenance, calculation inputs/outputs, warnings, and engine version. Existing historical runs are not silently recalculated. |

## High-priority items that still need a bounded prototype decision

| Priority | Resolution | Development | What remains |
| --- | --- | --- | --- |
| P0 | Partial | Damaged-vehicle (`V`) allocation | The Iowa workbook supplies a mode-level V total but no age/gender breakdown. The importer stores V primary cells as `null` and preserves the source totals in provenance. A later source with V detail can populate the same array without schema change. |
| P0 | Partial | Acceptance fixture | The first strategy is identified, but the exact approved expected output, tolerance, and reviewer are not recorded in the response document. Add that before sign-off. |
| P0 | Partial | Change-awareness prompt | The response asks users whether to rerun when source records change. Versioned storage is in place; a UI/API comparison that identifies “BCC vs CMF vs other input changed” remains. |
| P1 | Partial | CMF catalog migration | The catalog now supports `K/A/B/C/U/N/V`; existing legacy `O` cells are migrated to `V` and missing U/N cells default to neutral coefficients. A full evidence/provenance review is still needed. |
| P1 | Partial | CMF functions and lookup validation | Exponential, logarithmic, power, and quadratic evaluators exist. Dynamic parameter screens, complete lookup validation, and evidence status remain later work. |
| P1 | Partial | Automated acceptance suite | Existing tests cover the engine’s core rules. Add a fixture that runs the imported helmet matrix against one approved Iowa baseline and checks its expected outputs. |

## Deferred backlog

These should not block the first working prototype:

- conditional/joint ModCode data and internally derived AF;
- GBD/WISQARS ingestion, broad jurisdiction coverage, SPF, Empirical Bayes,
  and parent-risk Site estimation;
- advanced N/V allocation and detailed severity-transition models;
- multiple Strategy interaction, uncertainty/sensitivity, economic valuation,
  optimization, and broad reporting/export workflows;
- governance and evidence-approval workflows for validated national data.

## Import behavior for the supplied workbooks

The importer does not commit the binary workbooks to Git. It reads them on the
VPS, creates or updates area baselines keyed by J-Code, and records the source
file and worksheet in provenance. A validated baseline cannot be overwritten;
use a new `--version` for a correction or new source vintage.

Example command from `backend/`:

```bash
python manage.py import_sample_analytics \
  --casualty-workbook /srv/rosana/imports/Iowa_Sample_Data2a.xlsx \
  --cmf-workbook /srv/rosana/imports/CMF_Matrix_MC_Helmet_Use.xlsx \
  --dry-run
```

Remove `--dry-run` after the validation output is reviewed.
