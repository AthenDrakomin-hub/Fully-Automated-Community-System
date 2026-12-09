import type { AccountStatus } from "../types";

const CONFIG: Record<AccountStatus, { dot: string; label: string }> = {
  online:        { dot: "bg-success", label: "在线" },
  offline:       { dot: "bg-muted",   label: "离线" },
  circuit_open:  { dot: "bg-destructive",     label: "熔断中" },
  rate_limited:  { dot: "bg-warning",   label: "限流" },
};

export default function StatusBadge({ status }: { status: AccountStatus }) {
  const { dot, label } = CONFIG[status];
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`inline-block h-2 w-2 rounded-full ${dot} ${status === "online" ? "animate-pulse" : ""}`} />
      <span className="text-sm text-foreground/85">{label}</span>
    </span>
  );
}
