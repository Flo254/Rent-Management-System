import PropertyPhoto from './PropertyPhoto.jsx'

export default function PropertyCard({ property, onOpen }) {
  const vacantUnits = property.units?.filter(unit => !unit.is_occupied) || []
  const availableUnits = property.vacant_units ?? vacantUnits.length
  const rents = vacantUnits.map(unit => Number(unit.monthly_rent)).filter(Number.isFinite)
  const lowestRent = rents.length
    ? Math.min(...rents)
    : null

  return (
    <article className="property-card">
      <button className="property-image" onClick={() => onOpen(property)} aria-label={`View ${property.name}`}>
        {property.images?.[0]?.image_url
          ? <PropertyPhoto src={property.images[0].image_url} alt={property.name} />
          : <div className="image-placeholder"><span>⌂</span><small>{property.town || 'KENYA'}</small></div>}
        <span className="availability">{availableUnits} available</span>
      </button>
      <div className="property-info">
        <div className="card-title-row"><h3>{property.name}</h3><span className="card-arrow">↗</span></div>
        <p className="muted">{[property.location, property.town, property.county].filter(Boolean).join(', ')}</p>
        {lowestRent !== null && <p className="property-price">From KSh {lowestRent.toLocaleString()} / month</p>}
        <div className="card-meta">
          <span>{property.units?.length || 0} units</span>
          <button onClick={() => onOpen(property)}>View property <span aria-hidden="true">→</span></button>
        </div>
      </div>
    </article>
  )
}
