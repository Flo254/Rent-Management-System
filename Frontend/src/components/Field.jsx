export default function Field({ label, name, type = 'text', required = false, ...props }) {
  return (
    <label className="field">
      <span>{label}</span>
      <input name={name} type={type} required={required} {...props} />
    </label>
  )
}
