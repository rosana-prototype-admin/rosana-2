import client from './client'

export async function listScenarios(siteId) {
  const { data } = await client.get(`/sites/${siteId}/scenarios/`)
  return data
}

export async function createScenario(siteId, payload) {
  const { data } = await client.post(`/sites/${siteId}/scenarios/`, payload)
  return data
}

export async function getScenario(id) {
  const { data } = await client.get(`/scenarios/${id}/`)
  return data
}

export async function compareScenarios(siteId, runIds) {
  const { data } = await client.get(`/sites/${siteId}/scenarios/compare/`, {
    params: { run_ids: runIds.join(',') },
  })
  return data
}

export async function runScenarioSensitivity(id, parameters) {
  const { data } = await client.post(`/scenarios/${id}/sensitivity/`, { parameters })
  return data
}

export async function runScenarioUncertainty(id, parameters) {
  const { data } = await client.post(`/scenarios/${id}/uncertainty/`, { parameters })
  return data
}
