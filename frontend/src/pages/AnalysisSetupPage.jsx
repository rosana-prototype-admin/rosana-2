import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { getBaselineValidation, listBaselines } from '../api/baselines'
import { listCmfs } from '../api/cmfs'
import { createScenario } from '../api/scenarios'
import { listStrategies } from '../api/strategies'
import { apiErrorMessage } from '../utils/apiError'
import { formatDate } from '../utils/formatDate'
import '../styles/editorForm.css'

const INITIAL_VALUES = {
  projectCost: '',
  installationCost: '',
  maintenanceCost: '',
  serviceLife: '',
  ir0: '0',
  ir1: '1',
  cmf0: '1',
  cmf1: '1',
  ti0: '',
  ti1: '',
  useCatalogCmf: true,
  useCatalogApplicability: false,
  human_af: '1',
  vehicle_af: '1',
  vehicle_ecmf: '',
  severityOnly: false,
  conserveN: true,
}

const DEFAULT_PARAMETERS = [
  { key: 'ir0', label: 'Existing implementation rate', units: 'fraction', required: true, default: 0, minimum: 0, maximum: 1 },
  { key: 'ir1', label: 'Proposed implementation rate', units: 'fraction', required: true, default: 1, minimum: 0, maximum: 1 },
  { key: 'human_af', label: 'Human applicable fraction', units: 'fraction', required: true, default: 1, minimum: 0, maximum: 1 },
  { key: 'vehicle_af', label: 'Vehicle applicable fraction', units: 'fraction', required: true, default: 1, minimum: 0, maximum: 1 },
]

const MODES = [1, 2, 3, 4, 5]
const MODE_LABELS = {
  1: 'Motor vehicle occupants',
  2: 'Motorcyclists',
  3: 'Bicyclists',
  4: 'Pedestrians',
  5: 'Other road users',
}

const RESULT_LEVELS = [
  { key: 'K', label: 'Fatalities', index: 1 },
  { key: 'A', label: 'Serious injuries', index: 2 },
  { key: 'B', label: 'Minor injuries', index: 3 },
  { key: 'C', label: 'Possible injuries', index: 4 },
  { key: 'U', label: 'Unspecified injuries', index: 5 },
  { key: 'N', label: 'No reported injury', index: 6 },
  { key: 'V', label: 'Damaged vehicles', index: 7 },
]

const RESULT_METRICS = [
  { key: 'bcc', label: 'Baseline (BCC)' },
  { key: 'acc', label: 'After applicable fraction (ACC)' },
  { key: 'ccc', label: 'Change (CCC)' },
  { key: 'pcc', label: 'Proposed (PCC)' },
]

function formatCount(value, status) {
  if (status === 'unavailable' || value === null || value === undefined) return 'Unavailable'
  return Number.isInteger(Number(value)) ? String(Number(value)) : String(value)
}

function validationLabel(status) {
  if (status === 'valid') return 'Ready'
  if (status === 'legacy') return 'Legacy baseline'
  return 'Needs review'
}

function formatResult(value) {
  if (value === null || value === undefined) return 'Unavailable'
  const number = Number(value)
  if (!Number.isFinite(number)) return 'Unavailable'
  return Number.isInteger(number)
    ? number.toLocaleString()
    : number.toLocaleString(undefined, { maximumFractionDigits: 3 })
}

function formatFactor(value) {
  if (Array.isArray(value) || (value && typeof value === 'object')) return 'Mode/level-specific'
  return formatResult(value)
}

function resultValue(runtime, modeIndex, levelIndex) {
  return runtime?.[modeIndex]?.[levelIndex]?.[0]
}

function ScenarioResults({ scenario }) {
  const outputs = scenario?.outputs
  if (!outputs) return null
  const reproducibility = scenario.reproducibility

  return (
    <section className="editor-card analysis-results-panel" aria-labelledby="analysis-results-heading">
      <div className="analysis-section-heading">
        <div>
          <h2 id="analysis-results-heading">Analysis results</h2>
          <p className="analysis-select-help">Stored scenario run #{scenario.id}</p>
        </div>
        <span className="analysis-validation-badge analysis-validation-valid">{scenario.status}</span>
      </div>

      <div className="analysis-result-factors" aria-label="Scenario factors">
        <span>CMF: <strong>{outputs.cmf_title || outputs.cmf_source}</strong></span>
        <span>ECMF: <strong>{formatFactor(outputs.effective_cmf)}</strong></span>
        <span>F0: <strong>{formatFactor(outputs.f0)}</strong></span>
        <span>F1: <strong>{formatFactor(outputs.f1)}</strong></span>
        <span>Vehicle ECMF: <strong>{formatFactor(outputs.vehicle_effective_cmf)}</strong></span>
      </div>

      {outputs.economic && (
        <div className="analysis-result-factors" aria-label="Lifecycle cost summary">
          <span>Lifecycle cost: <strong>{formatResult(outputs.economic.lifecycle_cost)} {outputs.economic.currency}</strong></span>
          <span>Human outcomes avoided: <strong>{formatResult(outputs.economic.avoided_human_total)}</strong></span>
          <span>Vehicle outcomes avoided: <strong>{formatResult(outputs.economic.avoided_vehicle_total)}</strong></span>
          <span>Cost per avoided human outcome: <strong>{formatResult(outputs.economic.cost_per_avoided_human)} {outputs.economic.currency}</strong></span>
        </div>
      )}

      {reproducibility && (
        <div className={reproducibility.status === 'stale' ? 'analysis-baseline-warning' : 'analysis-select-help'} role="status">
          <strong>Reproducibility: {reproducibility.status.replace('_', ' ')}</strong>
          {reproducibility.status === 'stale' && (
            <span> — changed: {reproducibility.changed_components.join(', ') || 'source data'}.</span>
          )}
          {reproducibility.status === 'current' && <span> — stored fingerprint matches the current source data.</span>}
          {reproducibility.status === 'not_tracked' && <span> — this run predates calculation snapshots.</span>}
        </div>
      )}

      <div className="analysis-results-table-wrapper">
        <table className="analysis-results-table">
          <caption>Mode totals by casualty and damage level</caption>
          <thead>
            <tr>
              <th scope="col">Result</th>
              <th scope="col">Mode</th>
              {RESULT_LEVELS.map((level) => <th scope="col" key={level.key}>{level.key}</th>)}
            </tr>
          </thead>
          <tbody>
            {RESULT_METRICS.flatMap((metric) => (
              [
                { index: 0, label: 'All modes' },
                ...MODES.map((mode) => ({ index: mode, label: MODE_LABELS[mode] })),
              ].map((mode) => (
                <tr key={`${metric.key}-${mode.index}`}>
                  {mode.index === 0 && <th scope="rowgroup" rowSpan={6}>{metric.label}</th>}
                  <th scope="row">{mode.label}</th>
                  {RESULT_LEVELS.map((level) => (
                    <td key={level.key}>{formatResult(resultValue(outputs[metric.key], mode.index, level.index))}</td>
                  ))}
                </tr>
              ))
            ))}
          </tbody>
        </table>
      </div>

      {(scenario.warnings?.length > 0 || outputs.unavailable_categories?.length > 0) && (
        <div className="analysis-baseline-warning" role="status">
          <strong>Warnings</strong>
          <ul>
            {scenario.warnings?.map((warning) => <li key={warning}>{warning}</li>)}
            {outputs.unavailable_categories?.map((category) => (
              <li key={`unavailable-${category}`}>{category} remains unavailable in the output.</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

export default function AnalysisSetupPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [values, setValues] = useState(INITIAL_VALUES)
  const [customCmfs, setCustomCmfs] = useState([])
  const [selectedCmfIds, setSelectedCmfIds] = useState([])
  const [isLoadingCmfs, setIsLoadingCmfs] = useState(true)
  const [cmfError, setCmfError] = useState('')
  const [baselines, setBaselines] = useState([])
  const [selectedBaselineId, setSelectedBaselineId] = useState('')
  const [baselineValidation, setBaselineValidation] = useState(null)
  const [isLoadingBaseline, setIsLoadingBaseline] = useState(true)
  const [baselineError, setBaselineError] = useState('')
  const [strategies, setStrategies] = useState([])
  const [selectedStrategyId, setSelectedStrategyId] = useState('')
  const [isLoadingStrategies, setIsLoadingStrategies] = useState(true)
  const [strategyError, setStrategyError] = useState('')
  const [scenario, setScenario] = useState(null)
  const [isRunningScenario, setIsRunningScenario] = useState(false)
  const [scenarioError, setScenarioError] = useState('')

  useEffect(() => {
    let cancelled = false
    async function loadCmfs() {
      try {
        const data = await listCmfs()
        if (!cancelled) {
          const availableCmfs = data.filter((cmf) => !cmf.is_builtin)
          setCustomCmfs(availableCmfs)
          setSelectedCmfIds((current) => current.filter((cmfId) => availableCmfs.some((cmf) => cmf.id === cmfId)))
          setCmfError('')
        }
      } catch {
        if (!cancelled) setCmfError('Unable to load your custom CMFs. Please try again.')
      } finally {
        if (!cancelled) setIsLoadingCmfs(false)
      }
    }
    loadCmfs()
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function loadBaselines() {
      setIsLoadingBaseline(true)
      try {
        const data = await listBaselines(id)
        if (!cancelled) {
          setBaselines(data)
          setSelectedBaselineId((current) => (
            data.some((baseline) => String(baseline.id) === String(current))
              ? current
              : String(data[0]?.id ?? '')
          ))
          setBaselineValidation(data[0]?.validation ?? null)
          setBaselineError('')
        }
      } catch {
        if (!cancelled) setBaselineError('Unable to load baseline data. Please try again.')
      } finally {
        if (!cancelled) setIsLoadingBaseline(false)
      }
    }
    loadBaselines()
    return () => {
      cancelled = true
    }
  }, [id])

  useEffect(() => {
    if (!selectedBaselineId) return undefined
    let cancelled = false
    async function loadValidation() {
      try {
        const data = await getBaselineValidation(selectedBaselineId)
        if (!cancelled) setBaselineValidation(data)
      } catch {
        if (!cancelled) setBaselineError('Unable to load baseline validation. Please try again.')
      }
    }
    loadValidation()
    return () => {
      cancelled = true
    }
  }, [selectedBaselineId])

  useEffect(() => {
    let cancelled = false
    async function loadStrategies() {
      setIsLoadingStrategies(true)
      try {
        const data = await listStrategies(id)
        if (!cancelled) {
          setStrategies(data)
          setSelectedStrategyId((current) => (
            data.some((strategy) => String(strategy.id) === String(current))
              ? current
              : String(data.find((strategy) => strategy.selected)?.id ?? data[0]?.id ?? '')
          ))
          setStrategyError('')
        }
      } catch (error) {
        if (!cancelled) setStrategyError(apiErrorMessage(error, 'Unable to load strategies. Please try again.'))
      } finally {
        if (!cancelled) setIsLoadingStrategies(false)
      }
    }
    loadStrategies()
    return () => {
      cancelled = true
    }
  }, [id])

  const selectedBaseline = baselines.find((baseline) => String(baseline.id) === String(selectedBaselineId))
  const validation = baselineValidation || selectedBaseline?.validation
  const vehicleRows = selectedBaseline?.counts?.filter((row) => row.severity === 'V') ?? []
  const vehicleByMode = Object.fromEntries(vehicleRows.map((row) => [row.mode, row]))
  const selectedStrategy = strategies.find((strategy) => String(strategy.id) === String(selectedStrategyId))
  const selectedCmf = selectedStrategy?.intervention_type?.cmf
  const parameterMetadata = selectedCmf?.parameter_metadata?.length
    ? selectedCmf.parameter_metadata
    : (selectedCmf ? DEFAULT_PARAMETERS : [])
  const canRunAnalysis = Boolean(
    selectedBaseline
      && validation?.status === 'valid'
      && selectedStrategyId
      && (!values.useCatalogCmf || selectedStrategy?.intervention_type?.cmf)
      && (!values.useCatalogCmf || selectedCmf?.validation?.status === 'valid')
      && !isRunningScenario,
  )

  function handleChange(event) {
    const { name, value, type, checked } = event.target
    setValues((current) => ({ ...current, [name]: type === 'checkbox' ? checked : value }))
  }

  async function handleSubmit(event) {
    event.preventDefault()
    if (!canRunAnalysis) return

    const numberValue = (value) => Number(value)
    const inputs = {
      use_catalog_cmf: values.useCatalogCmf,
      use_catalog_applicability: values.useCatalogApplicability,
      severity_only: values.severityOnly,
      conserve_n: values.conserveN,
      project_cost: numberValue(values.projectCost),
      installation_cost: numberValue(values.installationCost),
      maintenance_cost: numberValue(values.maintenanceCost),
      service_life: numberValue(values.serviceLife),
      selected_cmf_ids: selectedCmfIds,
    }
    parameterMetadata.forEach((parameter) => {
      const value = values[parameter.key] === undefined ? parameter.default : values[parameter.key]
      if (value !== undefined && value !== '') inputs[parameter.key] = numberValue(value)
    })
    if (!values.useCatalogCmf) {
      inputs.cmf0 = numberValue(values.cmf0)
      inputs.cmf1 = numberValue(values.cmf1)
    }
    if (values.useCatalogCmf) {
      delete inputs.cmf0
      delete inputs.cmf1
    }
    if (!values.useCatalogCmf && values.vehicle_ecmf !== '') {
      inputs.vehicle_ecmf = numberValue(values.vehicle_ecmf)
    }

    setScenarioError('')
    setScenario(null)
    setIsRunningScenario(true)
    try {
      const result = await createScenario(id, {
        baseline: selectedBaselineId,
        strategy: selectedStrategyId,
        inputs,
      })
      setScenario(result)
    } catch (error) {
      setScenarioError(apiErrorMessage(error, 'Unable to run this analysis. Please review the inputs and try again.'))
    } finally {
      setIsRunningScenario(false)
    }
  }

  return (
    <main className="editor-page">
      <button type="button" className="editor-back" onClick={() => navigate(`/sites/${id}`)}>
        ← Back to Site Editor
      </button>

      <form className="editor-card analysis-setup-card" onSubmit={handleSubmit}>
        <div className="editor-title-row">
          <h1>Analysis Setup</h1>
        </div>

        <section className="analysis-baseline-panel" aria-labelledby="analysis-baseline-heading">
          <div className="analysis-section-heading">
            <div>
              <h2 id="analysis-baseline-heading">Baseline data</h2>
              <p className="analysis-select-help">Rev1G independent cells are used for the analysis.</p>
            </div>
            {validation && (
              <span className={`analysis-validation-badge analysis-validation-${validation.status}`}>
                {validationLabel(validation.status)}
              </span>
            )}
          </div>

          {baselineError && <p className="form-error" role="alert">{baselineError}</p>}
          {isLoadingBaseline ? (
            <p className="text-sm">Loading baseline data…</p>
          ) : baselines.length === 0 ? (
            <p className="text-sm">No baseline data is available for this site yet.</p>
          ) : (
            <>
              <label className="editor-field">
                <span className="label">Baseline version</span>
                <select
                  value={selectedBaselineId}
                  onChange={(event) => {
                    const nextId = event.target.value
                    setSelectedBaselineId(nextId)
                    setBaselineValidation(
                      baselines.find((baseline) => String(baseline.id) === nextId)?.validation ?? null,
                    )
                  }}
                >
                  {baselines.map((baseline) => (
                    <option value={baseline.id} key={baseline.id}>
                      {baseline.dataset_key} · version {baseline.version}
                    </option>
                  ))}
                </select>
              </label>

              {validation && (
                <div className="analysis-baseline-summary">
                  <div className="analysis-baseline-metrics">
                    <div>
                      <span className="analysis-metric-label">Required K/A/B/C cells</span>
                      <strong>{validation.required_cells.available} / {validation.required_cells.total}</strong>
                    </div>
                    <div>
                      <span className="analysis-metric-label">Independent cells</span>
                      <strong>{validation.counts.total}</strong>
                    </div>
                    <div>
                      <span className="analysis-metric-label">Source aggregates</span>
                      <strong>{validation.source_aggregates.total} / {validation.source_aggregates.expected}</strong>
                    </div>
                  </div>

                  <div className="analysis-unavailable-summary" aria-label="Unavailable baseline counts">
                    {['U', 'N', 'V'].map((severity) => (
                      <span key={severity}>
                        {severity}: {validation.unavailable_by_severity?.[severity] ?? 0} unavailable
                      </span>
                    ))}
                  </div>

                  {validation.n_v && (
                    <div className="analysis-unavailable-summary" aria-label="No-injury and damaged-vehicle completeness">
                      <span>
                        N allocation: {validation.n_v.N.status} ({validation.n_v.N.available} / {validation.n_v.N.total})
                      </span>
                      <span>
                        V allocation: {validation.n_v.V.status} ({validation.n_v.V.available} / {validation.n_v.V.total})
                      </span>
                      {validation.n_v.V.source_total !== null && validation.n_v.V.source_total !== undefined && (
                        <span>V source total: {formatResult(validation.n_v.V.source_total)}</span>
                      )}
                    </div>
                  )}

                  <div className="analysis-baseline-table-wrapper">
                    <table className="analysis-baseline-table">
                      <caption>Vehicle totals by travel mode</caption>
                      <thead>
                        <tr>
                          <th scope="col">Mode</th>
                          <th scope="col">Count</th>
                          <th scope="col">Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {MODES.map((mode) => {
                          const row = vehicleByMode[mode]
                          return (
                            <tr key={mode}>
                              <th scope="row">{MODE_LABELS[mode]}</th>
                              <td>{formatCount(row?.count, row?.status)}</td>
                              <td>{row?.status === 'unavailable' || row?.count == null ? 'Unavailable' : row.status}</td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>

                  {validation.issues?.length > 0 && (
                    <div className="analysis-baseline-warning" role="status">
                      <strong>Baseline needs attention before analysis:</strong>
                      <ul>
                        {validation.issues.map((issue) => <li key={issue}>{issue}</li>)}
                      </ul>
                    </div>
                  )}
                  {validation.n_v_warnings?.length > 0 && (
                    <div className="analysis-baseline-warning" role="status">
                      <strong>Partial N/V data:</strong>
                      <ul>
                        {validation.n_v_warnings.map((warning) => <li key={warning}>{warning}</li>)}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </section>

        <section className="analysis-strategy-panel" aria-labelledby="analysis-strategy-heading">
          <div className="analysis-section-heading">
            <div>
              <h2 id="analysis-strategy-heading">Strategy</h2>
              <p className="analysis-select-help">Choose the intervention represented by this scenario run.</p>
            </div>
          </div>
          {strategyError && <p className="form-error" role="alert">{strategyError}</p>}
          {isLoadingStrategies ? (
            <p className="text-sm">Loading strategies…</p>
          ) : strategies.length === 0 ? (
            <p className="text-sm">No strategies are available for this site yet.</p>
          ) : (
            <>
              <label className="editor-field">
                <span className="label">Analysis strategy</span>
                <select value={selectedStrategyId} onChange={(event) => setSelectedStrategyId(event.target.value)}>
                  {strategies.map((strategy) => (
                    <option value={strategy.id} key={strategy.id}>
                      {strategy.intervention_type?.name || `Strategy ${strategy.id}`}
                    </option>
                  ))}
                </select>
              </label>
              {selectedStrategy?.intervention_type?.cmf?.title && (
                <>
                  <p className="analysis-select-help">CMF: {selectedCmf.title}</p>
                  {selectedCmf.validation && (
                    <p className={selectedCmf.validation.status === 'valid' ? 'analysis-select-help' : 'form-error'} role="status">
                      CMF validation: {selectedCmf.validation.status}
                      {selectedCmf.validation.issues?.length > 0 ? ` — ${selectedCmf.validation.issues[0]}` : ''}
                    </p>
                  )}
                  <p className="analysis-select-help">
                    Evidence status: {selectedCmf.evidence_status || 'unknown'}
                    {selectedCmf.reference_condition ? ` · Reference: ${selectedCmf.reference_condition}` : ''}
                  </p>
                  {selectedCmf.applicability_factors?.length > 0 && (
                    <label className="analysis-checkbox-field">
                      <input
                        type="checkbox"
                        name="useCatalogApplicability"
                        checked={values.useCatalogApplicability}
                        onChange={handleChange}
                      />
                      <span>Use this CMF&apos;s explicit mode/level applicability factors</span>
                    </label>
                  )}
                </>
              )}
              {values.useCatalogCmf && !selectedStrategy?.intervention_type?.cmf && (
                <p className="form-error" role="alert">This Strategy has no catalog CMF. Select the explicit CMF override below.</p>
              )}
            </>
          )}
        </section>

        <label className="editor-field">
          <span className="label">Project cost</span>
          <span className="analysis-currency-input">
            <span>$</span>
            <input type="number" name="projectCost" value={values.projectCost} onChange={handleChange} min="0" step="0.01" required />
          </span>
        </label>

        <label className="editor-field">
          <span className="label">Installation cost (one-time)</span>
          <span className="analysis-currency-input">
            <span>$</span>
            <input type="number" name="installationCost" value={values.installationCost} onChange={handleChange} min="0" step="0.01" required />
          </span>
        </label>

        <label className="editor-field">
          <span className="label">Maintenance &amp; Ops (yearly)</span>
          <span className="analysis-currency-input">
            <span>$</span>
            <input type="number" name="maintenanceCost" value={values.maintenanceCost} onChange={handleChange} min="0" step="0.01" required />
          </span>
        </label>

        <label className="editor-field">
          <span className="label">Service life (years)</span>
          <input type="number" name="serviceLife" value={values.serviceLife} onChange={handleChange} min="0" step="any" required />
        </label>

        <section className="analysis-input-panel" aria-labelledby="analysis-input-heading">
          <div className="analysis-section-heading">
            <div>
              <h2 id="analysis-input-heading">Calculation inputs</h2>
              <p className="analysis-select-help">These values are sent to the server-side Rev1G calculation engine.</p>
            </div>
          </div>
          {values.useCatalogCmf && parameterMetadata.length > 0 && (
            <div className="analysis-input-grid">
              {parameterMetadata.map((parameter) => (
                <label className="editor-field" key={parameter.key}>
                  <span className="label">{parameter.label}{parameter.required ? ' *' : ''}</span>
                  <input
                    type="number"
                    name={parameter.key}
                    value={values[parameter.key] === undefined ? (parameter.default ?? '') : values[parameter.key]}
                    onChange={handleChange}
                    min={parameter.minimum ?? undefined}
                    max={parameter.maximum ?? undefined}
                    step="any"
                    required={Boolean(parameter.required)}
                  />
                  {parameter.help_text && <span className="analysis-select-help">{parameter.help_text}</span>}
                </label>
              ))}
            </div>
          )}
          <label className="analysis-checkbox-field">
            <input type="checkbox" name="useCatalogCmf" checked={values.useCatalogCmf} onChange={handleChange} />
            <span>Use the selected Strategy&apos;s catalog CMF</span>
          </label>
          {!values.useCatalogCmf && (
            <div className="analysis-input-grid">
              <label className="editor-field">
                <span className="label">Existing CMF override (CMF0)</span>
                <input type="number" name="cmf0" value={values.cmf0} onChange={handleChange} min="0" step="any" required />
              </label>
              <label className="editor-field">
                <span className="label">Proposed CMF override (CMF1)</span>
                <input type="number" name="cmf1" value={values.cmf1} onChange={handleChange} min="0" step="any" required />
              </label>
              <label className="editor-field">
                <span className="label">Vehicle ECMF override (optional)</span>
                <input type="number" name="vehicle_ecmf" value={values.vehicle_ecmf} onChange={handleChange} min="0" step="any" />
              </label>
            </div>
          )}
          <label className="analysis-checkbox-field">
            <input type="checkbox" name="severityOnly" checked={values.severityOnly} onChange={handleChange} />
            <span>Severity-only intervention</span>
          </label>
          <label className="analysis-checkbox-field">
            <input type="checkbox" name="conserveN" checked={values.conserveN} onChange={handleChange} disabled={!values.severityOnly} />
            <span>Conserve no-injury counts for severity-only calculations</span>
          </label>
        </section>

        <section className="analysis-cmf-selection" aria-labelledby="analysis-cmf-selection-heading">
          <p id="analysis-cmf-selection-heading" className="label">
            Select which custom CMFs to include in your analysis
          </p>
          {cmfError && <p className="form-error" role="alert">{cmfError}</p>}
          {isLoadingCmfs ? (
            <p className="text-sm">Loading custom CMFs…</p>
          ) : customCmfs.length === 0 ? (
            <p className="text-sm">No custom CMFs are available to you yet.</p>
          ) : (
            <div className="analysis-cmf-selection-table-wrapper">
              <table className="analysis-cmf-selection-table">
                <thead>
                  <tr>
                    <th scope="col">Include</th>
                    <th scope="col">Title</th>
                    <th scope="col">Author</th>
                    <th scope="col">Date Last Modified</th>
                    <th scope="col">Date Created</th>
                  </tr>
                </thead>
                <tbody>
                  {customCmfs.map((cmf) => (
                    <tr key={cmf.id}>
                      <td>
                        <input
                          type="checkbox"
                          checked={selectedCmfIds.includes(cmf.id)}
                          onChange={() => setSelectedCmfIds((current) => (
                            current.includes(cmf.id)
                              ? current.filter((cmfId) => cmfId !== cmf.id)
                              : [...current, cmf.id]
                          ))}
                          aria-label={`Include ${cmf.title}`}
                        />
                      </td>
                      <th scope="row">{cmf.title}</th>
                      <td>{cmf.author?.username || '—'}</td>
                      <td>{formatDate(cmf.modified_at)}</td>
                      <td>{formatDate(cmf.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="analysis-cmf-selection-actions">
            <button type="button" onClick={() => setSelectedCmfIds(customCmfs.map((cmf) => cmf.id))}>
              Select All
            </button>
            <button type="button" onClick={() => setSelectedCmfIds([])}>
              Select None
            </button>
          </div>
        </section>

        {scenarioError && <p className="form-error" role="alert">{scenarioError}</p>}
        <button type="submit" className="editor-save" disabled={!canRunAnalysis}>
          {isRunningScenario ? 'Running Analysis…' : canRunAnalysis ? 'Run Analysis' : 'Baseline review required'}
        </button>
      </form>

      <ScenarioResults scenario={scenario} />
    </main>
  )
}
