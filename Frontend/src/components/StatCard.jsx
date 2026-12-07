const ICON_MAP = {
  '⌂': <i className="fa-solid fa-house" />,
  '▤': <i className="fa-solid fa-building" />,
  '♧': <i className="fa-solid fa-user" />,
  '♙': <i className="fa-solid fa-key" />,
  '▣': <i className="fa-solid fa-money-bill-wave" />,
  '▦': <i className="fa-regular fa-calendar-check" />,
  '◇': <i className="fa-solid fa-vault" />,
  '◷': <i className="fa-regular fa-clock" />,
}

export default function StatCard({ label, value, icon, index }) {
  const iconElement = ICON_MAP[icon] || <span aria-hidden="true">{icon}</span>
  return (
    <article className={`stat-card stat-color-${index % 6}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      <span className="stat-icon" aria-hidden="true">{iconElement}</span>
    </article>
  )
}
