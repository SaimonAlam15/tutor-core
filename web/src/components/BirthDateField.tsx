/** Asked without saying why an answer matters, so it doesn't invite a made-up one. */
export function BirthDateField({
  value,
  onChange,
  label = "Date of birth",
}: {
  value: string;
  onChange: (value: string) => void;
  label?: string;
}) {
  return (
    <label>
      {label}
      <input
        type="date"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        max={new Date().toISOString().slice(0, 10)}
        autoComplete="off"
        required
      />
    </label>
  );
}
