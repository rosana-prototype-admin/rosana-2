import client from './client'

export async function listBaselines(siteId) {
  const { data } = await client.get(`/sites/${siteId}/baselines/`)
  return data
}

export async function getBaselineValidation(baselineId) {
  const { data } = await client.get(`/baselines/${baselineId}/validation/`)
  return data
}
