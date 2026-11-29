import { ReactNode } from "react";
import { AlertTriangle } from "lucide-react";
import Modal from "./Modal";

interface Props {
  open: boolean;
  title: string;
  body: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export default function ConfirmDialog({
  open,
  title,
  body,
  confirmLabel = "确认",
  cancelLabel = "取消",
  danger = false,
  busy = false,
  onConfirm,
  onCancel,
}: Props) {
  return (
    <Modal
      open={open}
      title={title}
      onClose={onCancel}
      footer={
        <>
          <button
            onClick={onCancel}
            className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5
                       text-sm text-slate-300 hover:bg-slate-700"
          >
            {cancelLabel}
          </button>
          <button
            onClick={onConfirm}
            disabled={busy}
            className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium
                       transition-colors disabled:opacity-50
                       ${
                         danger
                           ? "bg-red-600 text-white hover:bg-red-500"
                           : "bg-indigo-600 text-white hover:bg-indigo-500"
                       }`}
          >
            {busy && (
              <span className="h-3 w-3 rounded-full border border-white/40 border-t-white animate-spin" />
            )}
            {confirmLabel}
          </button>
        </>
      }
    >
      <div className="flex gap-3">
        {danger && (
          <AlertTriangle size={20} className="shrink-0 text-red-400 mt-0.5" />
        )}
        <div className="text-sm text-slate-400">{body}</div>
      </div>
    </Modal>
  );
}
