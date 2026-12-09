import { useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  LayoutDashboard,
  Users,
  Globe2,
  FileText,
  ScrollText,
  Zap,
  Sun,
  Moon,
} from "lucide-react";
import { Button } from "./ui/button";
import { cn } from "../lib/utils";

const NAV = [
  { to: "/dashboard", label: "总览看板", icon: LayoutDashboard },
  { to: "/accounts", label: "账号矩阵", icon: Users },
  { to: "/proxies", label: "代理网络", icon: Globe2 },
  { to: "/personas", label: "人设配置", icon: FileText },
  { to: "/logs", label: "实时日志", icon: ScrollText },
];

type Theme = "light" | "dark";

function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => {
    const saved = localStorage.getItem("matrix-theme");
    if (saved === "light" || saved === "dark") return saved;
    return "dark"; // 控制台默认暗色
  });

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", theme === "dark");
    localStorage.setItem("matrix-theme", theme);
  }, [theme]);

  return { theme, toggle: () => setTheme((t) => (t === "dark" ? "light" : "dark")) };
}

export default function Layout() {
  const { theme, toggle } = useTheme();

  return (
    <div className="flex h-screen overflow-hidden bg-background">
      {/* ── 侧边栏 ── */}
      <aside className="flex w-56 shrink-0 flex-col border-r border-border bg-card">
        <div className="flex items-center gap-2.5 border-b border-border px-5 py-4">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10">
            <Zap size={16} className="text-primary" />
          </span>
          <span className="text-sm font-semibold leading-tight text-foreground">
            Lark Matrix
            <span className="block text-xs font-normal text-muted-foreground">
              Admin Console
            </span>
          </span>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors",
                  isActive
                    ? "bg-primary/10 font-medium text-primary"
                    : "text-muted-foreground hover:bg-accent hover:text-foreground"
                )
              }
            >
              <Icon size={16} />
              {label}
            </NavLink>
          ))}
        </nav>

        <div className="flex items-center justify-between border-t border-border px-4 py-3">
          <p className="text-xs text-muted-foreground">v0.1.0 · Win11</p>
          <Button
            variant="ghost"
            size="icon"
            onClick={toggle}
            className="text-muted-foreground hover:text-foreground"
            aria-label={theme === "dark" ? "切换到亮色" : "切换到暗色"}
            title={theme === "dark" ? "切换到亮色" : "切换到暗色"}
          >
            {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
          </Button>
        </div>
      </aside>

      {/* ── 主区 ── */}
      <main className="flex-1 overflow-y-auto">
        <Outlet />
      </main>
    </div>
  );
}
