import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { getBaselineValidation, listBaselines } from '../api/baselines'
import { listCmfs } from '../api/cmfs'
import { formatDate } from '../utils/formatDate'
import '../styles/editorForm.css'

const INITIAL_VALUES = {
  projectCost: '',
  installationCost: '',
  maintenanceCost: '',
  serviceLife: '',
}

const MODES = [1, 2, 3, 4, 5]
const MODE_LABELS = {
  1: 'Motor vehicle occupants',
  2: 'Motorcyclists',
  3: 'Bicyclists',
  4: 'Pedestrians',
  5: 'Other road users',
}

function formatCount(value, status) {
  if (status === 'unavailable' || value === null || value === undefined) return 'Unavailable'
  return Number.isInteger(Number(value)) ? String(Number(value)) : String(value)
}

function validationLabel(status) {
  if (status === 'valid') return 'Ready'
  if (status === 'legacy') return 'Legacy baseline'
  return 'Needs review'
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

  const selectedBaseline = baselines.find((baseline) => String(baseline.id) === String(selectedBaselineId))
  const validation = baselineValidation || selectedBaseline?.validation
  const vehicleRows = selectedBaseline?.counts?.filter((row) => row.severity === 'V') ?? []
  const vehicleByMode = Object.fromEntries(vehicleRows.map((row) => [row.mode, row]))
  const canRunAnalysis = Boolean(selectedBaseline && validation?.status === 'valid')

  function handleChange(event) {
    const { name, value } = event.target
    setValues((current) => ({ ...current, [name]: value }))
  }

  function handleSubmit(event) {
    event.preventDefault()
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
                </div>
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

        <button type="submit" className="editor-save" disabled={!canRunAnalysis}>
          {canRunAnalysis ? 'Run Analysis' : 'Baseline review required'}
        </button>
      </form>
    </main>
  )
}
