import { useState } from 'react'

export default function PropertyPhoto({ src, alt, className = '' }) {
  const [failedSrc, setFailedSrc] = useState('')

  if (!src || failedSrc === src) {
    return <span className={`${className} image-unavailable`} role="img" aria-label={`${alt} unavailable`}>
      Property photo unavailable
    </span>
  }

  return <img src={src} alt={alt} className={className} onError={() => setFailedSrc(src)} />
}
