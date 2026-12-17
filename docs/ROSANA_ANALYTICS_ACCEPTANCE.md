# Rosana analytics acceptance fixture

This fixture records the first executable end-to-end acceptance case. It is
based on Example C, “Expand motorcycle helmet usage,” in the supplied Rosana
Developer Manual CMF Application Rev1G Cohort.

## Inputs

| Input | Value |
| --- | ---: |
| Annual motorcyclist BCC | 100.000 |
| Applicable fraction (AF) | 0.40 |
| Existing implementation rate (IR₀) | 0.60 |
| Proposed implementation rate (IR₁) | 0.95 |
| Constant helmet CMF | 0.50 |
| Severity-only N conservation | enabled |
| Numerical tolerance | 1e-9 |

The 100 casualties occupy one Mode 2 / severity B / first-cohort primary
cell. All other human primary cells and vehicle cells are known zero for the
fixture. The CMF is represented through the same catalog coefficient path used
by a Strategy; it is deliberately fixture-local and does not replace the
imported motorcycle-helmet catalog.

## Expected result

`F₀ = 0.70`, `F₁ = 0.525`, and `ECMF = 0.75`.

| Result | Expected |
| --- | ---: |
| BCC | 100.000 |
| ACC | 40.000 |
| CCC | -10.000 |
| PCC | 90.000 |
| CCC in N from severity conservation | +10.000 |

The Iowa workbook importer has a separate parser test for its current
aggregate-row layout. A production Iowa snapshot is intentionally not added
to this repository: its authoritative expected output and reviewer approval
were not present in the supplied materials. The deployed import command should
therefore continue to be validated with the actual workbook paths before
using an Iowa run as a sign-off fixture.

Run the executable check from `backend/` with:

```bash
python manage.py check_analytics_acceptance
```
