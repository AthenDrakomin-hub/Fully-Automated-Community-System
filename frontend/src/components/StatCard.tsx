import type { LucideIcon } from "lucide-react";

interface Props {
  label: string;
  value: string | number;
  icon: LucideIcon;
  iconColor?: string;
  delta?: string;       // e.g. "+12 今日"
  deltaColor?: string;
}

export default function StatCard({
  label,
  value,
  icon: Icon,
  iconColor = "text-indigo-400",
  delta,
  deltaColor = "text-emerald-400",
}: Props) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900 p-5 flex items-start gap-4">
      <div className={`mt-0.5 rounded-lg bg-slate-800 p-2.5 ${iconColor}`}>
        <Icon size={18} />
      </div>
      <div className="flex-1 min-w-0">
        <p className="text-xs text-slate-500 uppercase tracking-wide">{label}</p>
        <p className="mt-1 text-2xl font-semibold text-slate-100 tabular-nums">
          {typeof value === "number" ? value.toLocaleString() : value}
        </p>
        {delta && (
          <p className={`mt-0.5 text-xs ${deltaColor}`}>{delta}</p>
        )}
      </div>
    </div>
  );
}
