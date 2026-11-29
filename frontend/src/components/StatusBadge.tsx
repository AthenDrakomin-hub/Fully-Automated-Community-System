import type { AccountStatus } from "../types";

const CONFIG: Record<AccountStatus, { dot: string; label: string }> = {
  online:        { dot: "bg-emerald-400", label: "在线" },
  offline:       { dot: "bg-slate-600",   label: "离线" },
  circuit_open:  { dot: "bg-red-500",     label: "熔断中" },
  rate_limited:  { dot: "bg-amber-400",   label: "限流" },
};

export default function StatusBadge({ status }: { status: AccountStatus }) {
  const { dot, label } = CONFIG[status];
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`inline-block h-2 w-2 rounded-full ${dot} ${status === "online" ? "animate-pulse" : ""}`} />
      <span className="text-sm text-slate-300">{label}</span>
    </span>
  );
}
