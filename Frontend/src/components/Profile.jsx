import { useState } from 'react'
import { api } from '../services/api.js'
import Avatar from './Avatar.jsx'
import Field from './Field.jsx'

export default function Profile({ user, onSaved, onNotify }) {
  const [photo, setPhoto] = useState(null)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  async function saveProfile(event) {
    event.preventDefault()
    const formData = new FormData(event.currentTarget)
    if (photo) formData.set('profile_photo', photo)
    else formData.delete('profile_photo')
    setSaving(true)
    setError('')
    try {
      const result = await api('/api/auth/profile/', { method: 'PATCH', body: formData })
      onSaved(result.user)
      setPhoto(null)
      onNotify(result.email_verification_sent === undefined
        ? 'Profile updated.'
        : result.email_verification_sent
          ? 'Profile updated. Verify your new email address before signing in again.'
          : 'Profile updated, but the verification email could not be sent. Please request another one.')
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="page-wrap profile-page">
      <div className="page-heading">
        <div><p className="eyebrow">ACCOUNT</p><h1>My profile</h1><p className="muted">Update your details and profile photo.</p></div>
      </div>
      <form className="panel profile-form" onSubmit={saveProfile}>
        {error && <p className="toast error" role="alert">{error}</p>}
        <div className="profile-photo-card">
          <label className="profile-avatar-picker" htmlFor="profile-photo-input">
            <Avatar name={user.name} photoUrl={user.profile_photo_url} className="profile-avatar profile-avatar-large" />
            <span>Click photo to change</span>
          </label>
          <label className="field">
            <span>Profile photo</span>
            <input id="profile-photo-input" name="profile_photo" type="file" accept="image/*" onChange={event => setPhoto(event.target.files?.[0] || null)} />
            {photo && <small className="profile-photo-selected">{photo.name}</small>}
            <small>Choose a photo, then click Save profile to upload it.</small>
          </label>
        </div>
        <Field label="First name" name="first_name" defaultValue={user.first_name || ''} />
        <Field label="Last name" name="last_name" defaultValue={user.last_name || ''} />
        <Field label="Email" name="email" type="email" defaultValue={user.email || ''} required />
        <Field label="Phone" name="phone" type="tel" defaultValue={user.phone || ''} />
        <Field label="County" name="county" defaultValue={user.county || ''} />
        <div className="profile-form-actions">
          <button className="button button-dark" disabled={saving}>{saving ? 'Saving…' : 'Save profile'}</button>
        </div>
      </form>
    </section>
  )
}
