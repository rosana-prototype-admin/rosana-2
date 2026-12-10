# Rosana Analytics Foundation Questions and Prototype Milestones

This document contains only the questions that must be answered before building the initial analytics foundation and one working prototype. It intentionally defers broader product, data-science, economic, and governance questions until the prototype has demonstrated the core calculation flow.

The goal of the prototype is to take one documented Site baseline and one supported Strategy, calculate the proposed change, and return a result that can be checked against agreed examples.

## Updates from the newly supplied documents

The new DOCX version is substantively consistent with the earlier Revision 1E document. It adds no major change to the calculation contract, but it confirms several useful implementation boundaries:

- The proof of concept uses supplied Site-level BCC values for engineering examples. Physical Site casualty estimation is future work.
- The first calculation priority is the common count contract, constant CMFs, the helmet-coverage example, signed changes, and null-N handling.
- The calculation components may be implemented as Python modules in one application. Independent microservices are not required for the proof of concept.
- A limited set of documented representative values is sufficient for initial testing. Complete jurisdictional or intervention coverage is not required before software testing begins.
- The initial applicability data can begin at ModCode by mode, with more detailed severity, jurisdiction, conditional, and joint factors added later.
- GBD preparation, sophisticated BCC apportionment, N/V estimation, economic datasets, dynamic input screens, uncertainty, and combined Strategies are later priorities.
- Versioned BCC data, provenance, intervention definitions, AF/ECMF evaluation, casualty computation, aggregation and validation, output formatting, and scenario storage are identified as foundation services.

Two points still need reconciliation in the supplied documents:

- The casualty-level wording for N appears as “No reported injury” in the DOCX extraction, while the earlier document used “No evident injury.” The authoritative label and meaning should be confirmed before the public contract is finalized.
- The dependency document defines P0/P1/P2/P3 around sample computations, proof of concept, and prototype stages, while the Developer Manual uses a different development-priority description. The stages should be given one consistent meaning.

## Development that can begin now

The following work can start without waiting for the deferred research and product decisions, provided the implementation uses documented demonstration values and keeps them clearly labeled as illustrative.

### 1. Build the common count-array module

Implement the supplied primary-cell contract, aggregate reconstruction, structural-cell rules, null handling, checksum validation, and JSON serialization. This work does not require GBD, live crash records, or a completed intervention catalog.

Use the supplied worked examples and the reference functions as the initial test fixtures. Any behavior not explicitly covered by the examples should be isolated behind validation functions rather than silently assumed.

### 2. Build versioned BCC storage and retrieval

Create the data structure for a BCC dataset and its provenance. It should support both area-wide and Site-specific baselines, even if the first populated record is only one supplied demonstration Site.

The initial record can contain documented synthetic or user-supplied values. It does not need to wait for the GBD batch process. The storage should preserve the dataset identifier, reference period, source, preparation method, status, and completeness information.

### 3. Build a small jurisdiction and Site reference dataset

Add the J-Code master data and a small number of demonstration baseline records. Use the dependency document’s proposed long-form independent-cell storage if it remains compatible with the final API contract.

The data can be explicitly marked as demonstration data. It should not be presented as validated national or jurisdictional coverage.

### 4. Build the intervention and CMF foundation

Create the catalog structure for intervention ID, name, description, compatible Site type, ModCodes, CMF function, coefficients, reference condition, source measure, effect mechanism, evidence status, and illustrative or validated status.

Populate only the intervention definitions needed for the first tests, such as:

- one constant-CMF infrastructure example such as RRFB;
- the motorcycle-helmet coverage example;
- the campaign example if the response-curve calculation is included in the first prototype.

The catalog can use fixed demonstration values initially. Dynamic parameter-screen generation and comprehensive evidence coverage can wait.

### 5. Build the AF and ECMF calculation modules

Implement the calculation path for supplied ModCode-by-mode values, age applicability, and gender applicability. For the first demonstration, use documented representative values or a precomputed applicable fraction where the joint-distribution question is not yet resolved.

Implement the constant-CMF path first, then the existing/proposed IR and TI path using the formulas already specified for F0, F1, and ECMF. Keep the inputs explicit so that a later joint-factor model can replace the demonstration values without changing the main calculation contract.

### 6. Build the casualty computation and validation engine

Implement ACC, CCC, PCC, signed changes, null propagation, severity-only N conservation, and vehicle-specific V handling according to the supplied reference module.

The engine can initially report N and V as unavailable where the demonstration does not support them. It should not invent estimates. This work can be tested independently of the frontend.

### 7. Add a minimal scenario service

Create a service or API operation that accepts:

- a baseline identifier;
- an intervention identifier;
- existing and proposed Strategy inputs;
- the applicable demonstration factors;
- the calculation-engine or specification version.

It should return the calculation inputs, BCC/ACC/CCC/PCC, warnings, unavailable categories, and provenance. Full Project aggregation and multiple-Strategy interaction can wait.

### 8. Convert Examples A–D into automated tests

Use the worked examples as the first acceptance suite, including constant CMFs, implementation-rate changes, signed changes, severity-only N conservation, missing N, structural V cells, invalid domains, and aggregate reconstruction.

This is immediately actionable and will expose ambiguities in the reference implementation before the user interface is expanded.

### Work that should not block the foundation

The following can remain deferred while the foundation and one end-to-end prototype are built:

- GBD ingestion and WISQARS preparation;
- comprehensive jurisdictional coverage;
- SPF, Empirical Bayes, and parent-risk Site estimation;
- complete joint and conditional ModCode datasets;
- economic valuation datasets and resource-to-intensity conversions;
- dynamic input-screen generation;
- uncertainty and sensitivity analysis;
- combined Strategy interaction models;
- advanced N/V estimation;
- optimization and broad project-level comparisons.

## Implemented in the repository

The initial backend slice now includes the dependency-free count-array engine,
versioned Site baseline records with provenance fields, P0 scenario evaluation,
authenticated API endpoints, Django admin registration, and automated tests for
the worked calculation rules. No synthetic jurisdiction or intervention records
were inserted into the application database; those values should come from the
specification author or be explicitly labeled as demonstration data.

## Essential questions for the specification author

### 1. Prototype scope

- Which single Site type should the prototype support first: an intersection, crossing, road segment, corridor, or area-wide Site?
- Which single intervention should be the first end-to-end example?
- Should the prototype use supplied Site-level baseline counts only, with GBD preparation and Site estimation deferred?
- Should the prototype support one Strategy at a time, with Strategy combinations deferred?

### 2. Baseline input

- What exact baseline input should the prototype accept?
- Must the prototype use the full `(6, 8, 6, 8)` contract immediately, or may it accept a smaller clearly defined prototype input that can later be converted to the full contract?
- Are baseline values annual counts, counts over a stated period, or both?
- What source, period, unit, and preparation information must accompany a baseline?
- For the prototype, which categories must be supplied: K, A, B, C, U, N, and V?
- If N or V is unavailable, should the prototype return K/A/B/C/U results with N/V marked unavailable, or should it reject the analysis?
- What is the approved distinction between an unavailable value and a measured zero?

### 3. Array and validation contract

- Is the NumPy reference implementation the normative definition of the array behavior?
- What is the canonical serialized format for sending and receiving the arrays: nested JSON arrays, named objects, or another format?
- Are the index positions part of the public contract, or must values also carry labels?
- What numerical tolerance is acceptable when checking totals against detail cells?
- Which cells are structural zeros and must be rejected if nonzero?
- What should the validation response contain when data is missing or invalid?
- What rounding rule applies to stored and displayed results?

### 4. Applicable Fraction and ModCodes

- For the prototype, are the five ModCode fractions supplied as independent fractions, conditional fractions, or one precomputed joint fraction?
- If the prototype uses independent fractions, is multiplying them together an approved prototype assumption?
- Who supplies the age, gender, and other eligibility factors for the prototype?
- What should happen when the source data does not contain enough information to calculate applicability?
- What exact input fields and example values should be used to test AF?

### 5. First intervention and CMF behavior

- Is the first intervention represented by a constant CMF or a variable CMF function?
- Is its evidence crash-based, casualty-based, or damage-based?
- What is its exact reference condition—the condition represented by CMF = 1?
- What are the required existing and proposed implementation-rate inputs?
- What are the required treatment-intensity inputs, units, and denominators?
- Which calculation path should the prototype use: direct CMF or common-reference mixing through F0, F1, and ECMF?
- What is the approved behavior when the CMF is illustrative rather than validated?
- What exact expected values should the prototype produce for the first intervention example?

### 6. Missing data, N, and V

- Is the first intervention severity mitigation, collision prevention, combined, or exposure change?
- If it is severity mitigation only, is the conservation rule for N mandatory for the prototype?
- If N is unavailable, may the prototype calculate a change in N while leaving absolute BCC_N and PCC_N unavailable?
- Should V be held unchanged, calculated independently, or marked unavailable for the prototype?
- What output status or warning should identify a partial result?

### 7. Prototype result and reproducibility

- What must the prototype return: BCC, ACC, CCC, PCC, AF, IR, TI, CMF, ECMF, warnings, or all of these?
- Must the prototype save the exact baseline, Strategy inputs, CMF definition, and calculation-engine version used for a result?
- What minimum source and assumption information must be displayed with the result?
- Should a completed result remain unchanged if the baseline or CMF is later edited?
- What export or review format is required for the prototype, if any?

### 8. Acceptance tests

- Where are the canonical automated tests referenced by the specification?
- Are the worked examples normative expected results or illustrative examples?
- What numerical tolerance applies to each expected result?
- Which examples are required for the prototype acceptance test: campaign, RRFB, helmet use, severity mitigation, missing N, or another example?
- What conditions must cause the prototype to reject an analysis rather than return a partial result?

## Tentative foundation and prototype milestones

Each milestone below depends only on the essential questions above. Later refinements should not block these milestones unless they change the agreed prototype contract.

## Milestone 1: Agree on the prototype contract

### Development involved

- Select one Site type and one intervention.
- Confirm that the prototype uses supplied Site-level baseline data.
- Define the accepted baseline input, result output, units, and missing-value behavior.
- Decide whether one Strategy is the only supported analysis path.
- Turn the selected worked example into a written acceptance case.

### Questions that must be answered first

- Which Site type and intervention are first?
- Is the full array contract required immediately?
- Which count categories are required for the first example?
- Are N and V required, optional, or explicitly unavailable?
- What exact result should the selected example produce?

### Milestone complete when

The implementation team can write a sample input and expected output without inventing any subject-matter rules.

## Milestone 2: Implement the baseline and count contract

### Development involved

- Implement the canonical primary-cell representation.
- Implement null-versus-zero behavior.
- Validate dimensions, domains, structural cells, and totals.
- Rebuild aggregate totals from primary cells.
- Store the baseline source, period, units, and assumptions needed to reproduce it.

### Questions that must be answered first

- Is the supplied NumPy reference code normative?
- What is the canonical JSON format?
- What tolerance applies to totals?
- Which categories may be null in the prototype?
- What validation errors must be returned?

### Milestone complete when

The system can accept a valid baseline, reject an invalid baseline, and produce the same totals and validation behavior as the approved examples.

## Milestone 3: Implement the core calculation engine

### Development involved

- Implement AF for the agreed prototype inputs.
- Implement the selected CMF function or constant CMF.
- Implement existing and proposed IR and TI.
- Implement F0, F1, ECMF, ACC, CCC, and PCC.
- Implement signed changes and invalid-result checks.
- Implement the agreed N and V behavior.

### Questions that must be answered first

- Are ModCode fractions independent, conditional, or precomputed jointly?
- What is the exact first intervention formula and reference condition?
- Which inputs determine IR and TI?
- Is the calculation direct CMF or common-reference mixing?
- What does the engine do when required data is missing?

### Milestone complete when

The engine reproduces the approved prototype example and has tests for valid, invalid, zero-applicability, and missing-data cases.

## Milestone 4: Connect one Strategy to one baseline

### Development involved

- Define the first intervention’s required inputs.
- Connect those inputs to the selected baseline.
- Run the calculation through a server-side endpoint or service.
- Return the result with assumptions, warnings, and source information.
- Keep the result tied to the exact baseline and intervention definitions used.

### Questions that must be answered first

- What fields must the user provide for the first intervention?
- Which values are supplied by the intervention catalog versus entered for the Site?
- What source and evidence labels must appear in the result?
- Must the result be saved immediately, or is an unsaved calculation sufficient for the prototype?

### Milestone complete when

One supported Strategy can be run against one approved baseline and produces a reviewable, reproducible result.

## Milestone 5: Prototype acceptance and handoff

### Development involved

- Run the agreed worked examples through the complete flow.
- Compare results with the specification’s expected values.
- Document any deviations or remaining assumptions.
- Record the calculation contract and test cases for later development.

### Questions that must be answered first

- Which examples define acceptance?
- What numerical tolerance is acceptable?
- Which warnings are acceptable, and which indicate failure?
- Who signs off that the prototype matches the intended specification?

### Milestone complete when

The project manager can review one complete example from baseline input through result and identify exactly which assumptions are implemented and which are deferred.

## Deferred questions for later refinement

These topics should be retained in the specification backlog but should not block the initial foundation unless the chosen prototype depends on them:

- GBD ingestion and area-level apportionment;
- SPF, Empirical Bayes, and parent-risk Site estimation;
- multiple Strategies and interaction effects;
- full intervention catalog expansion;
- uncertainty and sensitivity analysis;
- economic valuation and lifetime benefits;
- detailed severity-transition models;
- advanced N and V estimation;
- export formats and external reporting;
- broader evidence governance and approval workflows;
- probabilistic calibration and model validation across jurisdictions.

## Short question list to send first

1. Which Site type and intervention should define the first prototype?
2. Should the prototype use supplied Site-level BCC values only?
3. Is the full `(6, 8, 6, 8)` array contract required immediately, and is the NumPy reference implementation normative?
4. Which count categories are required, and how should unavailable N and V values be handled?
5. What is the canonical serialized input and output format?
6. How should the prototype receive and calculate the five ModCode fractions?
7. What are the exact reference condition, IR inputs, TI inputs, units, and formula for the first intervention?
8. Is the first intervention severity mitigation, prevention, combined, or exposure change?
9. What exact expected output and numerical tolerance define acceptance?
10. Where are the canonical acceptance tests referenced by the specification?
