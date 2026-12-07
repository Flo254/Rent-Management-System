import { useState } from 'react'

export default function Avatar({ name = '', photoUrl = '', className = '' }) {
  const [failedPhotoUrl, setFailedPhotoUrl] = useState('')
  const initial = name.trim().charAt(0).toUpperCase() || '?'
  const showPhoto = photoUrl && failedPhotoUrl !== photoUrl

  return (
    <span className={`user-avatar ${className}`} role="img" aria-label={`${name || 'User'} profile photo`}>
      {showPhoto
        ? <img src={photoUrl} alt="" onError={() => setFailedPhotoUrl(photoUrl)} />
        : initial}
    </span>
  )
}
