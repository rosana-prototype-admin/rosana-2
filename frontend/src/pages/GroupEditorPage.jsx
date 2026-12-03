import { useCallback, useEffect, useMemo, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import {
  changeGroupMemberRoles,
  createGroup,
  getGroup,
  inviteGroupMember,
  listGroupMembers,
  listGroupPermissionDefinitions,
  listMyGroups,
  removeGroupMember,
  setGroupAdmin,
  updateGroup,
} from '../api/groups'
import DataTable from '../components/DataTable'
import ConfirmDialog from '../components/ConfirmDialog'
import GroupMemberDialog from '../components/GroupMemberDialog'
import AccessStatusCard from '../components/AccessStatusCard'
import { getMyEntitlements } from '../api/users'
import { useAuth } from '../hooks/useAuth'
import { formatDate } from '../utils/formatDate'
import '../styles/editorForm.css'
import '../styles/formFeedback.css'
import '../styles/actionToolbar.css'

// Excludes the group itself and all of its descendants from the parent
// picker -- a lighter-weight, client-side mirror of the same cycle check the
// backend (groups.serializers.GroupSerializer.validate) always re-enforces.
function collectExcludedIds(groups, groupId) {
  if (groupId == null) return new Set()
  const excluded = new Set([groupId])
  let frontier = [groupId]
  while (frontier.length > 0) {
    const children = groups.filter((group) => frontier.includes(group.parent)).map((group) => group.id)
    children.forEach((id) => excluded.add(id))
    frontier = children
  }
  return excluded
}

function memberLabel(member) {
  return `${member.first_name} ${member.last_name}`.trim() || member.username
}

export default function GroupEditorPage() {
  const { id } = useParams()
  const location = useLocation()
  const { user } = useAuth()
  const navigate = useNavigate()

  const [group, setGroup] = useState(null)
  const [allGroups, setAllGroups] = useState([])
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [name, setName] = useState('')
  const [parent, setParent] = useState('')
  const [baseline, setBaseline] = useState(null)

  const [saveError, setSaveError] = useState('')
  const [isSaving, setIsSaving] = useState(false)
  const [savedAt, setSavedAt] = useState(null)

  const [members, setMembers] = useState([])
  const [permissionDefinitions, setPermissionDefinitions] = useState([])
  const [isLoadingMembers, setIsLoadingMembers] = useState(false)
  const [memberError, setMemberError] = useState('')
  const [inviteSuccessMessage, setInviteSuccessMessage] = useState('')
  const [selectedMemberId, setSelectedMemberId] = useState(null)
  const [isMemberDialogOpen, setIsMemberDialogOpen] = useState(false)
  const [memberDialogMode, setMemberDialogMode] = useState('invite')
  const [isSubmittingMember, setIsSubmittingMember] = useState(false)
  const [memberDialogError, setMemberDialogError] = useState('')
  const [isRemoveMemberDialogOpen, setIsRemoveMemberDialogOpen] = useState(false)
  const [isRemovingMember, setIsRemovingMember] = useState(false)
  const [isTransferAdminDialogOpen, setIsTransferAdminDialogOpen] = useState(false)
  const [isTransferringAdmin, setIsTransferringAdmin] = useState(false)

  const [selectedSubgroupId, setSelectedSubgroupId] = useState(null)
  const [isCreatingSubgroup, setIsCreatingSubgroup] = useState(false)
  const [subgroupError, setSubgroupError] = useState('')
  const [entitlement, setEntitlement] = useState(null)

  // The /groups/new route has no :id parameter, so useParams() returns
  // undefined there rather than the string "new".
  const isNew = location.pathname === '/groups/new'

  const canManage = group && user && (group.admin?.id === user.id || user.is_staff)

  const loadMembers = useCallback(async () => {
    setIsLoadingMembers(true)
    try {
      const data = await listGroupMembers(id)
      setMembers(data)
      setMemberError('')
    } catch {
      setMemberError('Unable to load members. Please try again.')
    } finally {
      setIsLoadingMembers(false)
    }
  }, [id])

  useEffect(() => {
    listGroupPermissionDefinitions().then(setPermissionDefinitions).catch(() => setPermissionDefinitions([]))
  }, [])

  useEffect(() => {
    let cancelled = false

    async function load() {
      setIsLoading(true)
      setLoadError('')
      try {
        // A new top-level group does not require the existing-group catalog.
        // Keep the editor usable if that optional parent-picker request fails.
        let groupsData = []
        try {
          groupsData = await listMyGroups()
        } catch (err) {
          if (!isNew) throw err
        }
        const groupData = isNew
          ? {
            id: null,
            name: '',
            parent: null,
            admin: user,
            members: [],
            jcodes: [],
            created_at: null,
            modified_at: null,
          }
          : await getGroup(id)
        if (cancelled) return

        setGroup(groupData)
        setAllGroups(groupsData)
        setName(groupData.name)
        setParent(groupData.parent ?? '')
        setBaseline({ name: groupData.name, parent: groupData.parent })
      } catch (err) {
        if (!cancelled) {
          setLoadError(
            err.response?.status === 404
              ? 'Group not found.'
              : 'Unable to load this Group. You may not have access to it.',
          )
        }
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }

    load()
    return () => {
      cancelled = true
    }
  }, [id, isNew, user])

  useEffect(() => {
    let cancelled = false
    async function run() {
      if (!cancelled && !isNew) await loadMembers()
    }
    run()
    return () => {
      cancelled = true
    }
  }, [isNew, loadMembers])

  useEffect(() => {
    if (isNew || !id) return undefined
    let cancelled = false
    getMyEntitlements().then((records) => {
      if (!cancelled) setEntitlement(records.find((record) => String(record.group_id) === String(id)) || null)
    }).catch(() => {
      if (!cancelled) setEntitlement(null)
    })
    return () => { cancelled = true }
  }, [id, isNew])

  const excludedIds = useMemo(() => collectExcludedIds(allGroups, group?.id), [allGroups, group])
  const parentOptions = useMemo(
    () => allGroups.filter((candidate) => !excludedIds.has(candidate.id)),
    [allGroups, excludedIds],
  )
  const subgroups = useMemo(
    () => allGroups.filter((candidate) => candidate.parent === Number(id)),
    [allGroups, id],
  )

  const isDirty = baseline && (name !== baseline.name || Number(parent || 0) !== Number(baseline.parent || 0))

  function handleBack() {
    if (isDirty && !window.confirm('You have unsaved changes. Leave without saving?')) {
      return
    }
    navigate('/groups')
  }

  async function handleSave(event) {
    event.preventDefault()
    setSaveError('')

    if (!name.trim()) {
      setSaveError('Name is required.')
      return
    }

    setIsSaving(true)
    try {
      const payload = {
        name: name.trim(),
        parent: parent === '' ? null : Number(parent),
      }
      const updated = isNew ? await createGroup(payload) : await updateGroup(id, payload)
      if (isNew) {
        navigate(`/groups/${updated.id}`, { replace: true })
        return
      }
      setGroup((prev) => ({ ...prev, ...updated }))
      setBaseline({ name: updated.name, parent: updated.parent })
      setSavedAt(new Date())
    } catch (err) {
      const data = err.response?.data
      if (data && typeof data === 'object') {
        const firstError = Object.values(data).flat()[0]
        setSaveError(firstError || 'Unable to save changes. Please try again.')
      } else {
        setSaveError('Unable to save changes. Please try again.')
      }
    } finally {
      setIsSaving(false)
    }
  }

  useEffect(() => {
    if (!isDirty) return undefined
    function handleBeforeUnload(event) {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', handleBeforeUnload)
    return () => window.removeEventListener('beforeunload', handleBeforeUnload)
  }, [isDirty])

  const selectedMember = members.find((member) => member.id === selectedMemberId) || null
  const currentMember = members.find((member) => member.id === user?.id) || null
  const canEditPermissions = Boolean(canManage || currentMember?.permissions?.change_user_permissions)
  const canInvite = Boolean(canManage || currentMember?.permissions?.add_new_user)
  const canDeleteMembers = Boolean(canManage || currentMember?.permissions?.delete_user)
  const blankPermissions = useMemo(() => ({}), [])

  async function handleSubmitMemberDialog({ userId, rosanaRole, productRoles, organizationalRole, organizationalTitle, organizationalCategory, status, permissions }) {
    setMemberDialogError('')
    setIsSubmittingMember(true)
    try {
      if (memberDialogMode === 'invite') {
        await inviteGroupMember(id, {
          userId,
          rosanaRole,
          productRoles,
          organizationalRoles: organizationalRole ? [organizationalRole] : [],
          permissions: canEditPermissions ? permissions : {},
        })
        setIsMemberDialogOpen(false)
        // The invitee hasn't joined yet -- they still need to accept it from
        // their Notifications page -- so there's no new member to reload.
        setInviteSuccessMessage('Invitation sent.')
      } else {
        await changeGroupMemberRoles(
          id,
          selectedMember.id,
          rosanaRole,
          productRoles,
          organizationalRole ? [organizationalRole] : [],
          canEditPermissions ? permissions : {},
          organizationalTitle,
          organizationalCategory,
          status,
        )
        setIsMemberDialogOpen(false)
        await loadMembers()
      }
    } catch (err) {
      const data = err.response?.data
      const message = data?.detail
        || data?.rosana_role?.[0]
        || data?.organizational_roles?.[0]
        || data?.permissions?.[0]
        || data?.non_field_errors?.[0]
        || (typeof data === 'string' ? data : null)
        || 'Unable to save this member. Please try again.'
      setMemberDialogError(message)
    } finally {
      setIsSubmittingMember(false)
    }
  }

  async function handleConfirmRemoveMember() {
    if (!selectedMember) return
    setIsRemovingMember(true)
    try {
      await removeGroupMember(id, selectedMember.id)
      setSelectedMemberId(null)
      setIsRemoveMemberDialogOpen(false)
      await loadMembers()
    } catch {
      setMemberError('Unable to remove this member. Please try again.')
      setIsRemoveMemberDialogOpen(false)
    } finally {
      setIsRemovingMember(false)
    }
  }

  async function handleConfirmMakeAdmin() {
    if (!selectedMember) return
    setMemberError('')
    setIsTransferringAdmin(true)
    try {
      const updated = await setGroupAdmin(id, selectedMember.id)
      setGroup((prev) => ({ ...prev, ...updated }))
      setSelectedMemberId(null)
      setIsTransferAdminDialogOpen(false)
      await loadMembers()
    } catch (err) {
      const data = err.response?.data
      const message = Array.isArray(data?.user_id) ? data.user_id[0] : data?.detail
      setMemberError(message || 'Unable to transfer group administration. Please try again.')
    } finally {
      setIsTransferringAdmin(false)
    }
  }

  async function handleNewSubgroup() {
    setSubgroupError('')
    setIsCreatingSubgroup(true)
    try {
      const subgroup = await createGroup({ name: 'Untitled Group', parent: Number(id) })
      navigate(`/groups/${subgroup.id}`)
    } catch {
      setSubgroupError('Unable to create a new subgroup. Please try again.')
    } finally {
      setIsCreatingSubgroup(false)
    }
  }

  function handleEditSubgroup() {
    if (selectedSubgroupId) navigate(`/groups/${selectedSubgroupId}`)
  }

  const memberColumns = [
    { key: 'name', header: 'Name', sortValue: memberLabel, render: memberLabel },
    { key: 'email', header: 'Email' },
    {
      key: 'group_admin_status',
      header: 'Group Admin Status',
      render: (member) => (member.group_admin_status === 'admin' ? 'Admin' : 'Member'),
    },
    {
      key: 'rosana_role',
      header: 'Product roles',
      render: (member) => (member.product_roles || [member.rosana_role]).filter(Boolean).map((role) => role.replaceAll('_', ' ')).join(', '),
    },
    {
      key: 'organizational_roles',
      header: 'Organizational Role',
      render: (member) => member.organizational_roles.join(', ') || '—',
    },
    { key: 'organizational_title', header: 'Title', render: (member) => member.organizational_title || '—' },
    { key: 'status', header: 'Status', render: (member) => (member.status || 'good_standing').replaceAll('_', ' ') },
  ]

  const subgroupColumns = [
    { key: 'name', header: 'Name' },
    { key: 'members', header: 'Members', render: (subgroup) => subgroup.members.length },
    { key: 'modified_at', header: 'Last modified', render: (subgroup) => formatDate(subgroup.modified_at) },
  ]

  if (isLoading) {
    return (
      <main className="editor-page">
        <p className="text-sm">Loading Group…</p>
      </main>
    )
  }

  if (loadError) {
    return (
      <main className="editor-page">
        <p className="form-error" role="alert">
          {loadError}
        </p>
        <button type="button" className="editor-back" onClick={() => navigate('/groups')}>
          ← Back to Groups
        </button>
      </main>
    )
  }

  return (
    <main className="editor-page">
      <button type="button" className="editor-back" onClick={handleBack}>
        ← Back to Groups
      </button>

      <form className="editor-card" onSubmit={handleSave}>
        <div className="editor-title-row">
          <h1>{isNew ? 'New Group' : 'Group Editor'}</h1>
          {!isNew && !canManage && <span className="editor-readonly-badge">Read-only</span>}
        </div>

        {saveError && (
          <p className="form-error" role="alert">
            {saveError}
          </p>
        )}
        {savedAt && !isDirty && !saveError && <p className="form-success text-sm">Saved.</p>}

        <label className="editor-field">
          <span className="label">Name</span>
          <input
            type="text"
            value={name}
            onChange={(event) => setName(event.target.value)}
            disabled={!canManage}
            required
          />
        </label>

        <label className="editor-field">
          <span className="label">Parent group</span>
          <select value={parent} onChange={(event) => setParent(event.target.value)} disabled={!canManage}>
            <option value="">— None (top-level) —</option>
            {parentOptions.map((option) => (
              <option key={option.id} value={option.id}>
                {option.name}
              </option>
            ))}
          </select>
        </label>

        <dl className="editor-meta">
          <div>
            <dt className="label">Admin</dt>
            <dd>{memberLabel(group.admin)}</dd>
          </div>
          <div>
            <dt className="label">Created</dt>
            <dd>{formatDate(group.created_at)}</dd>
          </div>
          <div>
            <dt className="label">Last modified</dt>
            <dd>{formatDate(group.modified_at)}</dd>
          </div>
        </dl>

        {(canInvite || canEditPermissions || canManage) && (
          <button type="submit" className="editor-save" disabled={!isDirty || isSaving}>
            {isSaving ? 'Saving…' : 'Save'}
          </button>
        )}
      </form>

      {!isNew && entitlement && <AccessStatusCard entitlement={entitlement} groupId={id} compact />}

      {!isNew && <section className="editor-section">
        <div className="editor-section-header">
          <h2>Members</h2>
        </div>

        {memberError && (
          <p className="form-error" role="alert">
            {memberError}
          </p>
        )}
        {inviteSuccessMessage && <p className="form-success text-sm">{inviteSuccessMessage}</p>}

        {(canManage || canInvite || canEditPermissions || canDeleteMembers) && (
          <div className="action-toolbar">
            <button
              type="button"
              onClick={() => {
                setMemberDialogMode('invite')
                setMemberDialogError('')
                setInviteSuccessMessage('')
                setIsMemberDialogOpen(true)
              }}
              disabled={!canInvite}
            >
              Invite User
            </button>
            <button
              type="button"
              onClick={() => {
                setMemberDialogMode('edit')
                setMemberDialogError('')
                setInviteSuccessMessage('')
                setIsMemberDialogOpen(true)
              }}
              disabled={!selectedMember || selectedMember.group_admin_status === 'admin' || !canEditPermissions}
            >
              Edit Organizational Role
            </button>
            <button
              type="button"
              onClick={() => setIsRemoveMemberDialogOpen(true)}
              disabled={!selectedMember || selectedMember.group_admin_status === 'admin' || isRemovingMember || !canDeleteMembers}
            >
              Remove
            </button>
            <button
              type="button"
              onClick={() => setIsTransferAdminDialogOpen(true)}
              disabled={!canManage || !selectedMember || selectedMember.group_admin_status === 'admin' || isTransferringAdmin}
            >
              Transfer administration
            </button>
          </div>
        )}

        {isLoadingMembers ? (
          <p className="text-sm">Loading members…</p>
        ) : (
          <DataTable
            columns={memberColumns}
            rows={members}
            getRowId={(member) => member.id}
            selectedId={selectedMemberId}
            onSelectRow={setSelectedMemberId}
            emptyMessage="No members yet."
          />
        )}

        {currentMember && (
          <section className="group-own-permissions" aria-labelledby="own-permissions-heading">
            <div className="group-section-heading">
              <div>
                <h3 id="own-permissions-heading">Your group permissions</h3>
                <p className="text-sm">
                  {currentMember.permissions_locked
                    ? 'Group administrators always have all permissions.'
                    : 'These permissions apply to your work in this group.'}
                </p>
              </div>
            </div>
            <table className="group-permissions-table">
              <thead>
                <tr>
                  <th scope="col">Category</th>
                  <th scope="col">Type</th>
                  <th scope="col">Permission</th>
                  <th scope="col">Assigned</th>
                  <th scope="col">Effective</th>
                </tr>
              </thead>
              <tbody>
                {permissionDefinitions.map((permission) => (
                  <tr key={permission.code}>
                    <td>{permission.category}</td>
                    <td>{(permission.permission_type || 'product_capability').replaceAll('_', ' ')}</td>
                    <td>{permission.label}</td>
                    <td>{currentMember.permissions?.[permission.code] ? 'Yes' : 'No'}</td>
                    <td>{currentMember.effective_permissions?.[permission.code]
                      ? 'Yes'
                      : currentMember.permissions?.[permission.code] && currentMember.permission_entitlements?.[permission.code] === false
                        ? 'No — unavailable on plan'
                        : currentMember.permissions?.[permission.code]
                          ? 'No — role or access state'
                          : 'No'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}
      </section>}

      {!isNew && <section className="editor-section">
        <div className="editor-section-header">
          <h2>Subgroups</h2>
        </div>

        {subgroupError && (
          <p className="form-error" role="alert">
            {subgroupError}
          </p>
        )}

        {canManage && (
          <div className="action-toolbar">
            <button type="button" onClick={handleNewSubgroup} disabled={isCreatingSubgroup}>
              {isCreatingSubgroup ? 'Creating…' : 'New Subgroup'}
            </button>
            <button type="button" onClick={handleEditSubgroup} disabled={!selectedSubgroupId}>
              Edit
            </button>
          </div>
        )}

        <DataTable
          columns={subgroupColumns}
          rows={subgroups}
          getRowId={(subgroup) => subgroup.id}
          selectedId={selectedSubgroupId}
          onSelectRow={setSelectedSubgroupId}
          emptyMessage="No subgroups yet."
        />
      </section>}

      {!isNew && <GroupMemberDialog
        isOpen={isMemberDialogOpen}
        mode={memberDialogMode}
        groupId={id}
        memberLabel={selectedMember ? memberLabel(selectedMember) : ''}
        initialRosanaRole={memberDialogMode === 'edit' ? (selectedMember?.rosana_role ?? 'commenter') : 'commenter'}
        initialProductRoles={memberDialogMode === 'edit' ? (selectedMember?.product_roles ?? [selectedMember?.rosana_role ?? 'commenter']) : ['commenter']}
        initialRole={memberDialogMode === 'edit' ? (selectedMember?.organizational_roles[0] ?? '') : ''}
        initialTitle={memberDialogMode === 'edit' ? (selectedMember?.organizational_title ?? '') : ''}
        initialOrganizationalRole={memberDialogMode === 'edit' ? (selectedMember?.organizational_role ?? 'unspecified') : 'unspecified'}
        initialStatus={memberDialogMode === 'edit' ? (selectedMember?.status ?? 'good_standing') : 'good_standing'}
        initialPermissions={memberDialogMode === 'edit' ? (selectedMember?.permissions ?? blankPermissions) : blankPermissions}
        permissionEntitlements={selectedMember?.permission_entitlements ?? {}}
        effectivePermissions={selectedMember?.effective_permissions ?? {}}
        permissionDefinitions={permissionDefinitions}
        showPermissions={canEditPermissions}
        canEditRosanaRole={canManage}
        permissionsLocked={memberDialogMode === 'edit' && selectedMember?.permissions_locked}
        isBusy={isSubmittingMember}
        error={memberDialogError}
        onSubmit={handleSubmitMemberDialog}
        onCancel={() => setIsMemberDialogOpen(false)}
      />}

      {!isNew && <ConfirmDialog
        isOpen={isTransferAdminDialogOpen}
        title="Transfer group administration?"
        message={`This will make ${
          selectedMember ? memberLabel(selectedMember) : 'this member'
        } the group administrator. You will remain a regular member.`}
        confirmLabel="Transfer administration"
        isBusy={isTransferringAdmin}
        onConfirm={handleConfirmMakeAdmin}
        onCancel={() => setIsTransferAdminDialogOpen(false)}
      />}

      {!isNew && <ConfirmDialog
        isOpen={isRemoveMemberDialogOpen}
        title="Remove member?"
        message={`This will remove ${
          selectedMember ? memberLabel(selectedMember) : 'this member'
        } from the group. They will lose access immediately.`}
        confirmLabel="Remove"
        isDangerous
        isBusy={isRemovingMember}
        onConfirm={handleConfirmRemoveMember}
        onCancel={() => setIsRemoveMemberDialogOpen(false)}
      />}
    </main>
  )
}
