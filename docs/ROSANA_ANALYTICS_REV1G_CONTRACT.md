# Rosana analytics contract: Revision 1G

This document records the implementation contract used by the backend count
engine. The external Rev1G Developer Manual remains the normative source for
the calculation examples and intervention semantics.

## Array shapes

- Runtime results (`BCC`, `ACC`, `CCC`, `PCC`): `(6, 8, 36)` = mode × severity × cohort.
- Spreadsheet preparation: `(6, 8, 48)` = mode × severity × flattened age/gender grid.
- Human primary cells: `(5, 6, 35)` = modes 1–5 × `KABCUN` × independent cohorts 1–35.
- Vehicle primary cells: `(5,)` = modes 1–5 × `V` at cohort 0.
- Severity codes: `K`, `A`, `B`, `C`, `U`, `N`, `V`.

Runtime indices 0 are derived totals. Human detail cells are mode 1–5,
severity 1–6, cohort 1–35. Vehicle counts exist only at `[mode, 7, 0]`;
all other vehicle demographic cells are structural zeroes. The runtime cohort
crosswalk is `d = 5 * (age - 1) + gender`, with age 1–7 and gender 1–5.

## Values and validation

- `null` means unavailable and propagates through incomplete sums.
- `0` means a known zero and remains distinct from `null`.
- Baseline and factor values must be finite and non-negative; signed `CCC`
  cells are permitted.
- Aggregates are rebuilt from independent primary cells and are never treated
  as additional inputs.
- Validation uses relative and absolute tolerance `1e-9`.
- Vehicle primary records must use `age=0` and `gender=0`.
- Source aggregates are retained independently for reconciliation and provenance.

## Calculation contract

`ACC = BCC × AF` and `CCC = ACC × (ECMF - 1)`, with `PCC = BCC + CCC`.
`ECMF = F1 / F0`, where `F0 = 1 + IR0 × (CMF0 - 1)` and
`F1 = 1 + IR1 × (CMF1 - 1)` for active treatment; a zero-coverage state uses
factor 1 and does not require an active CMF value.

Human and vehicle factors are evaluated separately. Severity-only changes
derive `ΔN` as the negative of the `K/A/B/C/U` changes. Prevention and combined
effects require an independently supported `N` change; they must not infer it
from severity conservation. Missing `N` and `V` values remain unavailable.

## Versioning and migration boundary

`BaselineDataset` metadata is versioned. New independent values are stored in
`BaselineCount`; source totals and other reconciliation evidence are stored in
`BaselineSourceAggregate`. A validated baseline is immutable at the model
application layer; corrections require a new version. Existing JSON fields
remain readable and are marked as legacy by the additive migration. The old
combined Site representation is not silently converted into Rev1G cells.

The first prototype scope is one supplied Site-level baseline, one Strategy,
and one explicitly approved CMF. The backend calculation is server-side.
