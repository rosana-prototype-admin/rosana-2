import { useEffect, useState } from 'react'
import UserSearchField from './UserSearchField'
import '../styles/dialog.css'
import '../styles/editorForm.css'
import '../styles/formFeedback.css'

/**
 * mode: 'invite' | 'edit'
 * - invite: search for a user (must pick an actual suggestion -- the Group
 *   members API takes a numeric user_id, not a username/email identifier
 *   like Opportunity's invite does) plus a free-text organizational role,
 *   then calls onSubmit({ userId, organizationalRole }).
 * - edit: shows the fixed member (memberLabel) and just the organizational
 *   role input, then calls onSubmit({ organizationalRole }).
 */
export default function GroupMemberDialog({
  isOpen,
  mode,
  memberLabel,
  initialRosanaRole = 'commenter',
  initialProductRoles = ['commenter'],
  initialRole = '',
  initialTitle = '',
  initialOrganizationalRole = 'unspecified',
  initialStatus = 'good_standing',
  initialPermissions = {},
  permissionEntitlements = {},
  effectivePermissions = {},
  permissionDefinitions = [],
  showPermissions = false,
  canEditRosanaRole = false,
  permissionsLocked = false,
  groupId,
  isBusy = false,
  error,
  onSubmit,
  onCancel,
}) {
  const [query, setQuery] = useState('')
  const [selectedUser, setSelectedUser] = useState(null)
  const [rosanaRole, setRosanaRole] = useState(initialRosanaRole)
  const [productRoles, setProductRoles] = useState(initialProductRoles)
  const [organizationalRole, setOrganizationalRole] = useState(initialRole)
  const [organizationalTitle, setOrganizationalTitle] = useState(initialTitle)
  const [organizationalCategory, setOrganizationalCategory] = useState(initialOrganizationalRole)
  const [status, setStatus] = useState(initialStatus)
  const [permissions, setPermissions] = useState(initialPermissions)

  useEffect(() => {
    function resetForm() {
      if (isOpen) {
        setQuery('')
        setSelectedUser(null)
        setRosanaRole(initialRosanaRole)
        setProductRoles(initialProductRoles)
        setOrganizationalRole(initialRole)
        setOrganizationalTitle(initialTitle)
        setOrganizationalCategory(initialOrganizationalRole)
        setStatus(initialStatus)
        setPermissions(initialPermissions)
      }
    }
    resetForm()
  }, [isOpen, initialRosanaRole, initialProductRoles, initialRole, initialTitle, initialOrganizationalRole, initialStatus, initialPermissions])

  useEffect(() => {
    if (!isOpen) return undefined
    function handleKeyDown(event) {
      if (event.key === 'Escape') onCancel()
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [isOpen, onCancel])

  if (!isOpen) return null

  function handleQueryChange(value) {
    setQuery(value)
    setSelectedUser(null)
  }

  function handleSubmit(event) {
    event.preventDefault()
    onSubmit(mode === 'invite'
      ? { userId: selectedUser.id, organizationalRole: organizationalRole.trim(), rosanaRole, productRoles, permissions }
      : { organizationalRole: organizationalRole.trim(), organizationalTitle: organizationalTitle.trim(), organizationalCategory, status, rosanaRole, productRoles, permissions })
  }

  return (
    <div className="dialog-overlay" onClick={onCancel}>
      <form
        className="dialog-card group-member-dialog"
        onClick={(event) => event.stopPropagation()}
        onSubmit={handleSubmit}
        noValidate
      >
        <h3>{mode === 'invite' ? 'Invite a user' : `Edit organizational role for ${memberLabel}`}</h3>

        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}

        {mode === 'invite' && (
          <label className="editor-field">
            <span className="label">Name, username, or email</span>
            <UserSearchField
              value={query}
              onChange={handleQueryChange}
              onSelectUser={setSelectedUser}
              groupId={groupId}
              placeholder="Start typing to search…"
              autoFocus
            />
          </label>
        )}

        {(mode === 'edit' || mode === 'invite') && (
          <label className="editor-field">
            <span className="label">Product roles</span>
            {['financial_admin', 'technical_admin', 'technical_user', 'commenter'].map((role) => (
              <label className="permission-option" key={role}>
                <input
                  type="checkbox"
                  checked={productRoles.includes(role)}
                  onChange={(event) => setProductRoles((current) => event.target.checked
                    ? [...new Set([...current, role])]
                    : current.filter((item) => item !== role))}
                  disabled={!canEditRosanaRole}
                />
                {role.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())}
              </label>
            ))}
            {!canEditRosanaRole && <span className="text-sm">Only the group administrator can assign this role.</span>}
          </label>
        )}

        <label className="editor-field">
          <span className="label">Organizational Role</span>
          <input
            type="text"
            value={organizationalRole}
            onChange={(event) => setOrganizationalRole(event.target.value)}
            placeholder="e.g. Coordinator"
          />
        </label>

        <label className="editor-field">
          <span className="label">Organizational title</span>
          <input type="text" value={organizationalTitle} onChange={(event) => setOrganizationalTitle(event.target.value)} placeholder="e.g. Program Director" />
        </label>
        <label className="editor-field">
          <span className="label">Organizational category</span>
          <select value={organizationalCategory} onChange={(event) => setOrganizationalCategory(event.target.value)}>
            {['unspecified', 'government', 'ngo', 'private_sector', 'academic', 'community'].map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}
          </select>
        </label>
        {mode === 'edit' && <label className="editor-field">
          <span className="label">Membership status</span>
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            {['good_standing', 'watch_concern', 'archived', 'banned_human', 'banned_bot'].map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}
          </select>
        </label>}

        {showPermissions && (
          <fieldset className="editor-field" disabled={permissionsLocked}>
            <legend className="label">Permissions</legend>
            {Object.entries(
              permissionDefinitions.reduce((categories, definition) => {
                const category = categories[definition.category] || []
                category.push(definition)
                return { ...categories, [definition.category]: category }
              }, {}),
            ).map(([category, definitions]) => (
              <div key={category} className="permission-group">
                <strong>{category}</strong>
                {definitions.map((definition) => (
                  <div key={definition.code}>
                    <label className="permission-option">
                      <input
                        type="checkbox"
                        checked={Boolean(permissions[definition.code])}
                        onChange={(event) => setPermissions((current) => ({
                          ...current,
                          [definition.code]: event.target.checked,
                        }))}
                      />
                      {definition.label}
                    </label>
                    {permissions[definition.code] && permissionEntitlements[definition.code] === false && (
                      <span className="text-sm">
                        Assigned, but unavailable under the current subscription plan.
                      </span>
                    )}
                    {permissions[definition.code] && effectivePermissions[definition.code] === false && permissionEntitlements[definition.code] !== false && (
                      <span className="text-sm">
                        Assigned, but not currently effective for this user.
                      </span>
                    )}
                  </div>
                ))}
              </div>
            ))}
            {permissionsLocked && <span className="text-sm">The group administrator always has all permissions.</span>}
          </fieldset>
        )}

        <div className="dialog-actions">
          <button type="button" className="dialog-button dialog-button-cancel" onClick={onCancel} disabled={isBusy}>
            Cancel
          </button>
          <button
            type="submit"
            className="dialog-button dialog-button-primary"
            disabled={isBusy || (mode === 'invite' && !selectedUser)}
          >
            {isBusy ? 'Saving…' : mode === 'invite' ? 'Invite' : 'Save'}
          </button>
        </div>
      </form>
    </div>
  )
}
