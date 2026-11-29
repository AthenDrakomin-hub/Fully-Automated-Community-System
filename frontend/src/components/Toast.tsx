import { useEffect, useState } from "react";
import { CheckCircle2, XCircle, Info, X } from "lucide-react";
import { onToast, ToastMsg } from "../api/mock";

// ─── Toast bus + host ────────────────────────────────────────────────────────
// Mount <ToastHost /> once near the root of the app. The mock layer (via
// onAppToast) pushes toasts; this component renders a transient stack in the
// top-right corner.

interface Hosted {
  msg: ToastMsg;
  leaving: boolean;
}

const KIND_STYLES: Record<ToastMsg["kind"], { icon: typeof CheckCircle2; ring: string; bg: string; text: string }> = {
  success: { icon: CheckCircle2, ring: "border-emerald-700/60", bg: "bg-emerald-900/40", text: "text-emerald-400" },
  error: { icon: XCircle, ring: "border-red-700/60", bg: "bg-red-900/40", text: "text-red-400" },
  info: { icon: Info, ring: "border-sky-700/60", bg: "bg-sky-900/40", text: "text-sky-400" },
};

export default function ToastHost() {
  const [items, setItems] = useState<Hosted[]>([]);

  useEffect(() => {
    const off = onToast((msg) => {
      setItems((prev) => [...prev, { msg, leaving: false }]);
      // Mark leaving, then remove.
      setTimeout(() => {
        setItems((prev) =>
          prev.map((it) => (it.msg.id === msg.id ? { ...it, leaving: true } : it))
        );
      }, 2600);
      setTimeout(() => {
        setItems((prev) => prev.filter((it) => it.msg.id !== msg.id));
      }, 3000);
    });
    return off;
  }, []);

  return (
    <div className="pointer-events-none fixed right-4 top-4 z-50 flex flex-col gap-2 w-80">
      {items.map(({ msg, leaving }) => {
        const cfg = KIND_STYLES[msg.kind];
        const Icon = cfg.icon;
        return (
          <div
            key={msg.id}
            className={`pointer-events-auto flex items-start gap-3 rounded-lg border ${cfg.ring} ${cfg.bg}
                         px-4 py-3 text-sm shadow-lg transition-all duration-300
                         ${leaving ? "translate-x-4 opacity-0" : "translate-x-0 opacity-100"}`}
          >
            <Icon size={18} className={`${cfg.text} mt-0.5 shrink-0`} />
            <p className={`flex-1 ${cfg.text}`}>{msg.text}</p>
            <button
              onClick={() =>
                setItems((prev) => prev.filter((it) => it.msg.id !== msg.id))
              }
              className="shrink-0 text-slate-500 hover:text-slate-300"
              aria-label="关闭"
            >
              <X size={14} />
            </button>
          </div>
        );
      })}
    </div>
  );
}
