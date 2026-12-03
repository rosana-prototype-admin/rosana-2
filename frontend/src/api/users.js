import client from './client'

export async function updateCurrentUser(payload) {
  const { data } = await client.patch('/auth/me/', payload)
  return data
}

export async function getMyEntitlements() {
  const { data } = await client.get('/auth/me/entitlements/')
  return data.entitlements || []
}

export async function changeCurrentPassword(payload) {
  const { data } = await client.post('/auth/change-password/', payload)
  return data
}

export async function revokeAllSessions() {
  const { data } = await client.post('/auth/sessions/revoke-all/')
  return data
}

export async function deactivateCurrentAccount(payload) {
  const { data } = await client.post('/auth/deactivate/', payload)
  return data
}

// Directory search for finding users to invite. Regular users must provide a
// group, opportunity, or shared-jurisdiction scope.
export async function searchUsers({ q, jcode, groupId, opportunityId } = {}) {
  const params = {}
  if (q) params.q = q
  if (jcode) params.jcode = jcode
  if (groupId) params.group_id = groupId
  if (opportunityId) params.opportunity_id = opportunityId
  const { data } = await client.get('/auth/users/', { params })
  return data
}
