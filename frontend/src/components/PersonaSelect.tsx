interface Props {
  options: { value: string; label: string }[];
  value: string;
  onChange: (v: string) => void;
  disabled?: boolean;
}

export default function PersonaSelect({ options, value, onChange, disabled }: Props) {
  return (
    <select
      disabled={disabled}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="rounded-md border border-slate-700 bg-slate-800 px-2.5 py-1.5
                 text-sm text-slate-200 focus:outline-none focus:ring-2
                 focus:ring-indigo-500 disabled:opacity-40 disabled:cursor-not-allowed"
    >
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}
