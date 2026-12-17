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
