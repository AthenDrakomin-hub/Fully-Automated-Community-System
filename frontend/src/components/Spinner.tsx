interface Props {
  message?: string;
  size?: "sm" | "md";
}

export default function Spinner({ message, size = "md" }: Props) {
  const dim = size === "sm" ? "h-4 w-4 border-2" : "h-7 w-7 border-2";
  return (
    <div className="flex flex-col items-center gap-3 text-slate-500">
      <span
        className={`${dim} rounded-full border-slate-700 border-t-indigo-500 animate-spin`}
      />
      {message && <p className="text-sm">{message}</p>}
    </div>
  );
}
