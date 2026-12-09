import { useMemo, useState } from "react";
import { Eye, Pencil, Code } from "lucide-react";
import { inputCls } from "./FormField";

type Mode = "edit" | "preview";

// ── Tiny Markdown → HTML (headings, bold, italic, code, lists, links) ─────
function escapeHtml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function mdToHtml(src: string): string {
  const lines = escapeHtml(src).split("\n");
  const out: string[] = [];
  let inCode = false;
  let inUl = false;

  const closeUl = () => {
    if (inUl) {
      out.push("</ul>");
      inUl = false;
    }
  };

  for (const raw of lines) {
    // fenced code blocks
    if (/^```/.test(raw.trim())) {
      closeUl();
      inCode = !inCode;
      continue;
    }
    if (inCode) {
      out.push(`<code>${raw}</code>`);
      continue;
    }

    const line = raw;
    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      closeUl();
      const level = heading[1].length;
      out.push(`<h${level + 1}>${inline(heading[2])}</h${level + 1}>`);
      continue;
    }

    const ulItem = line.match(/^\s*[-*]\s+(.*)$/);
    if (ulItem) {
      if (!inUl) {
        out.push("<ul>");
        inUl = true;
      }
      out.push(`<li>${inline(ulItem[1])}</li>`);
      continue;
    }

    closeUl();
    if (line.trim() === "") {
      out.push("<br/>");
      continue;
    }
    out.push(`<p>${inline(line)}</p>`);
  }
  closeUl();
  if (inCode) out.push("</code>");
  return out.join("");
}

function inline(s: string): string {
  return s
    .replace(/`([^`]+)`/g, "<code class='rounded bg-secondary px-1 text-primary'>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong class='text-foreground'>$1</strong>")
    .replace(/(^|[^*])\*([^*]+)\*/g, "$1<em>$2</em>")
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, "<a class='text-primary underline'>$1</a>");
}

// ── Component ───────────────────────────────────────────────────────────────

interface Props {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  minRows?: number;
}

export default function MarkdownEditor({
  value,
  onChange,
  placeholder,
  minRows = 10,
}: Props) {
  const [mode, setMode] = useState<Mode>("edit");
  const [showHtml, setShowHtml] = useState(false);

  const html = useMemo(() => (mode === "preview" ? mdToHtml(value) : ""), [mode, value]);

  return (
    <div>
      {/* Toolbar */}
      <div className="mb-2 flex items-center justify-between">
        <div className="flex items-center gap-1 text-xs text-muted-foreground">
          <span className="font-mono">Markdown</span>
          <span className="mx-1 text-muted-foreground/70">·</span>
          <span>支持 #标题 / **加粗** / `代码` / -列表 / [链接](url)</span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowHtml((v) => !v)}
            className={`flex items-center gap-1 rounded-md border px-2 py-1 text-xs transition-colors
                       ${showHtml
                         ? "border-primary bg-primary/30 text-primary"
                         : "border-border bg-secondary text-muted-foreground hover:bg-muted"}`}
            title="查看原始 HTML 输出"
          >
            <Code size={12} />
            HTML
          </button>
          <button
            type="button"
            onClick={() => setMode((m) => (m === "edit" ? "preview" : "edit"))}
            className="flex items-center gap-1 rounded-md border border-border bg-secondary
                       px-2 py-1 text-xs text-foreground/85 hover:bg-muted"
          >
            {mode === "edit" ? (
              <>
                <Eye size={12} />
                预览
              </>
            ) : (
              <>
                <Pencil size={12} />
                编辑
              </>
            )}
          </button>
        </div>
      </div>

      {showHtml && (
        <pre className="mb-3 max-h-40 overflow-auto rounded-md border border-border bg-background p-3 text-xs text-success">
          {mdToHtml(value)}
        </pre>
      )}

      {mode === "edit" ? (
        <textarea
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          rows={minRows}
          spellCheck={false}
          className={`${inputCls} font-mono leading-relaxed`}
        />
      ) : (
        <div
          className={`max-h-96 overflow-y-auto rounded-md border border-border bg-background
                       px-4 py-3 text-sm text-foreground/85
                       [&_h2]:mt-3 [&_h2]:text-lg [&_h2]:font-semibold [&_h2]:text-foreground
                       [&_h3]:mt-2 [&_h3]:text-base [&_h3]:font-semibold [&_h3]:text-foreground
                       [&_p]:my-1.5
                       [&_ul]:my-2 [&_ul]:list-disc [&_ul]:pl-5
                       [&_li]:my-0.5`}
        >
          {html ? (
            <div dangerouslySetInnerHTML={{ __html: html }} />
          ) : (
            <p className="text-muted-foreground/70">（空内容）</p>
          )}
        </div>
      )}
    </div>
  );
}
