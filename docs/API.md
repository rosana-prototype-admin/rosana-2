# Rosana API

The backend exposes a Django REST Framework API under `/api/`. Except where
noted, endpoints require a JWT access token:

```text
Authorization: Bearer <access-token>
```

## Operational endpoints

These endpoints do not require authentication:

- `GET /health/` — process liveness.
- `GET /health/ready/` — application and PostgreSQL readiness.

## Authentication

- `POST /api/auth/register/` — create a user account.
- `POST /api/auth/token/` — obtain access and refresh tokens.
- `POST /api/auth/token/refresh/` — rotate a refresh token.
- `POST /api/auth/token/blacklist/` — blacklist a refresh token.
- `GET/PATCH /api/auth/me/` — read or update the authenticated user's profile and preferences.
- `GET /api/auth/users/` — authenticated directory search for invitations.

## Core application resources

- `GET/POST /api/opportunities/`
- `GET/PATCH/DELETE /api/opportunities/<id>/`
- `POST /api/opportunities/<id>/clone/`
- `GET/POST /api/opportunities/<id>/members/`
- `PATCH/DELETE /api/opportunities/<id>/members/<user-id>/`
- `GET/POST /api/opportunities/<id>/projects/`
- `GET/PATCH/DELETE /api/projects/<id>/`
- `GET/POST /api/projects/<id>/sites/`
- `GET/PATCH/DELETE /api/sites/<id>/`
- `GET /api/sites/<id>/strategies/` — list/provision strategies for a site.
- `GET/PATCH/DELETE /api/strategies/<id>/` — read or update a strategy.

## Supporting resources

- Groups and memberships: `/api/groups/`
- `DELETE /api/groups/<id>/` archives a Group and its subgroups; it no longer permanently deletes them.
- `POST /api/groups/<id>/restore/` restores an archived Group tree for platform administrators.
- `POST /api/groups/<id>/set-admin/` transfers administration to an active, email-verified group member. The outgoing administrator remains a regular member, and the transfer is recorded in the audit log.
- Group member responses use `rosana_role` for Rosana's system designation (`admin` or `member`) and `organizational_roles` for free-form organizational titles.
- `GET /api/groups/permission-definitions/` returns the categorized group-permission catalog.
- Group member responses include a boolean `permissions` map. Group administrators resolve to all permissions and have `permissions_locked: true`.
- Group invitations may include `permissions`; those permissions are copied to the membership when accepted. Join requests never carry permissions and create members with all permissions disabled.
- A member needs `add_new_user` to invite users, `change_user_permissions` to assign or edit permissions, `delete_user` to remove members, and `approve_new_user` to approve join requests.
- Group permissions are enforced for group renaming, Opportunity/Project/Site/Strategy create and modify/delete actions, comments, comment moderation, and custom CMF create/modify/delete actions. Legacy direct Opportunity roles remain supported for records not accessed through a Group membership.
- Notifications: `/api/notifications/`
- Comments and votes: `/api/projects/<id>/comments/` and `/api/comments/`
- Focus areas and intervention types: `/api/focus-areas/` and `/api/intervention-types/`
- Jurisdictions: `/api/jcodes/` and `/api/country-codes/`
- CMFs: `/api/cmfs/`
- Crash/casualty conversion tables: `/api/crash-conversion-tables/`
- Analytics foundation:
  - `GET/POST /api/sites/<site-id>/baselines/` lists or creates versioned Site BCC baselines.
  - `GET /api/baselines/<baseline-id>/` retrieves a baseline and its provenance.
  - `GET/POST /api/sites/<site-id>/scenarios/` lists or evaluates P0 scenario runs.
  - `GET /api/sites/<site-id>/scenarios/compare/?run_ids=<id>,<id>` compares completed runs using the same baseline.
  - `GET /api/scenarios/<scenario-id>/` retrieves a stored result.
  - `POST /api/scenarios/<scenario-id>/sensitivity/` evaluates explicit one-at-a-time parameter values without saving new runs.
  - `POST /api/scenarios/<scenario-id>/uncertainty/` evaluates explicit low/high parameter intervals without saving new runs.

The initial scenario operation accepts a baseline, one Strategy, and explicit
`inputs`. When a Strategy has a catalog CMF, it is used by default; the request
can provide `ti0` and `ti1` for nonconstant catalog functions. Set
`use_catalog_cmf: false` and provide `cmf0`/`cmf1` to use an explicit override,
for example `{"ir0": 0, "ir1": 1, "use_catalog_cmf": false, "cmf0": 1,
"cmf1": 0.8}`. It returns the full BCC/ACC/CCC/PCC tensors plus CMF provenance,
unavailable categories, and warnings.
`severity_only: true` enables the specified
severity-only N conservation rule; it is not applied to prevention or combined
strategies.

Scenario outputs also include an `economic` summary when cost inputs are
provided. It reports nominal lifecycle cost as project cost plus installation
cost plus annual maintenance multiplied by service life, along with avoided
human and vehicle outcomes and cost per avoided human outcome. No injury-value
table, benefit valuation, or discount rate is assumed: `benefit_valuation` is
`not_supplied` and `discounting` is `not_applied` until approved economic
datasets and assumptions are configured.

Sensitivity requests use `{"parameters": {"ir1": [0.5, 0.75, 1.0]}}` and
return one case per value with outcome totals, economic summary, warnings, and
the source run fingerprint. Values are validated by the same Strategy and CMF
rules as a normal scenario run; sensitivity cases are exploratory and are not
persisted as ScenarioRun records.

Uncertainty requests use `{"parameters": {"ir1": {"low": 0.5, "high": 1.0}}}`.
The response uses the two endpoint results to produce low/high outcome and
economic ranges. It reports `probability_model: "not_supplied"`; these are
deterministic endpoint intervals, not confidence or credible intervals.

Each stored scenario also includes a `calculation_fingerprint` and a
`reproducibility` report. The report compares the stored baseline, Strategy,
catalog/custom CMF coefficients and metadata, selected CMF IDs, and calculation
inputs with the current records. Its status is `current`, `stale`, or
`not_tracked`; stale runs include `changed_components` so consumers can require
a rerun before presenting the result as current.

CMF responses include a `validation` report with structural coefficient checks,
lookup-code checks for all five ModCode fields, and evidence warnings. A CMF
with `validation.status: "invalid"` is incomplete for analysis. An
`evidence.status` of `illustrative` or `unknown` is reported as a warning and
must not be represented to users as validated research evidence. Scenario
creation rejects a catalog CMF whose structural validation is invalid.

CMF metadata may optionally include `applicability_factors`, a 5×7 matrix in
`K/A/B/C/U/N/V` order. Set `inputs.use_catalog_applicability` to `true` to use
that explicit mode/level matrix as the AF source. The engine applies the same
factor across the seven age groups and five genders because joint ModCode,
age, and gender distributions are not inferred. Otherwise the supplied
`human_af` and `vehicle_af` values remain authoritative.

Strategy responses expose the selected CMF's `parameter_metadata`. Each
parameter declares its key, label, units, required flag, default, and optional
numeric bounds. The Analysis Setup screen renders these declarations rather
than assuming every Strategy uses the same inputs. The scenario endpoint
rejects missing required parameters, out-of-range values, and undeclared
Strategy parameters. CMF metadata also reports `evidence_status`,
`reference_condition`, and `calibration_domain`; these are provenance fields,
not claims that an illustrative CMF is validated.

The scenario comparison response preserves each run's strategy, baseline,
calculation fingerprint, warnings, and reproducibility-relevant identity. It
also aggregates BCC and PCC by severity (`K/A/B/C/U/N/V`) and reports avoided
counts and reduction rates. Null or unavailable cells remain null in the
aggregate rather than being treated as zero; vehicle totals are reported in
vehicles and human levels in persons.

Baseline `validation.n_v` reports optional no-injury (`N`) and damaged-vehicle
(`V`) completeness without treating a missing value as zero. A cell with
`count: 0` is reported as `known_zero`; a null or unavailable cell is reported
as `unavailable`. For vehicle data, `status: "source_total_only"` means a
mode-level V total exists in `source_aggregates`, but no age/gender allocation
was supplied. `source_total`, `allocated_total`, and
`allocation_difference` are included when applicable. These N/V warnings do
not block analysis when required K/A/B/C cells are complete, but consumers
should label affected N/V results as partial.

## Error handling

Validation errors are returned with HTTP 400 and field names where possible.
Unauthenticated requests return 401, forbidden actions return 403, and an
object outside the caller's visibility is generally returned as 404 to avoid
revealing its existence.

The existing endpoint shapes remain unchanged during the foundation milestone.
New API areas may use `/api/v1/` when a versioned contract is needed.

Account onboarding details:

- `POST /api/auth/register/` creates an inactive account and sends a verification email.
- `POST /api/auth/verify-email/` accepts the `uid` and `token` from that email and activates the account.
- `POST /api/auth/password-reset/` requests a password reset email without revealing whether an account exists.
- `POST /api/auth/password-reset/confirm/` accepts the reset `uid`, `token`, and `new_password`.

Platform administration details:

- `GET /api/auth/admin/users/` lists users for platform staff, with optional `q`, `is_active`, `email_verified`, and `subscription_type` filters.
- `GET/PATCH /api/auth/admin/users/<id>/` reads or updates account profile and lifecycle fields for platform staff.
- `POST /api/auth/admin/users/<id>/resend-verification/` resends verification mail for an unverified account.
- `POST /api/auth/admin/users/<id>/send-password-reset/` sends a password-reset email for an active, verified account.
- `GET /api/auth/admin/groups/` lists company groups with members and subscription summaries.
- `GET/PATCH /api/auth/admin/groups/<group-id>/subscription/` reads or updates the company's dated subscription and seat limit.
- `GET/POST /api/auth/admin/groups/<group-id>/contracts/` lists or creates company contract records.
- `GET/PATCH /api/auth/admin/groups/<group-id>/contracts/<contract-id>/` reads or updates one company contract.
- `GET/POST /api/auth/admin/groups/<group-id>/seats/` lists or assigns seats to company members.
- `DELETE /api/auth/admin/groups/<group-id>/seats/<seat-id>/` releases a seat without deleting its history.
- These endpoints require a Django `is_staff` user. The `subscription_type` value does not grant administrative access.
- Company subscriptions are owned by Groups; the legacy per-user `subscription_type` field is retained only for compatibility and is not assigned from account management.
- Administrative requests also require the staff user to be active, and the last active platform administrator cannot be disabled or demoted.
