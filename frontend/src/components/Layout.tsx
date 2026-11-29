import { NavLink, Outlet } from "react-router-dom";
import {
  LayoutDashboard,
  Users,
  Globe2,
  FileText,
  ScrollText,
  Zap,
} from "lucide-react";

const NAV = [
  { to: "/dashboard", label: "总览看板", icon: LayoutDashboard },
  { to: "/accounts",  label: "账号矩阵", icon: Users },
  { to: "/proxies",   label: "代理网络", icon: Globe2 },
  { to: "/personas",  label: "人设配置", icon: FileText },
  { to: "/logs",      label: "实时日志", icon: ScrollText },
];

export default function Layout() {
  return (
    <div className="flex h-screen overflow-hidden bg-slate-950">
      {/* ── Sidebar ── */}
      <aside className="flex w-56 flex-col border-r border-slate-800 bg-slate-900">
        {/* Logo */}
        <div className="flex items-center gap-2 px-5 py-5 border-b border-slate-800">
          <Zap size={20} className="text-indigo-400" />
          <span className="font-semibold text-sm text-slate-100 leading-tight">
            Lark Matrix<br />
            <span className="text-xs font-normal text-slate-500">Admin Console</span>
          </span>
        </div>

        {/* Navigation */}
        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                [
                  "flex items-center gap-3 px-3 py-2 rounded-lg text-sm transition-colors",
                  isActive
                    ? "bg-indigo-600 text-white"
                    : "text-slate-400 hover:bg-slate-800 hover:text-slate-100",
                ].join(" ")
              }
            >
              <Icon size={16} />
              {label}
            </NavLink>
          ))}
        </nav>

        {/* Footer */}
        <div className="px-5 py-4 border-t border-slate-800">
          <p className="text-xs text-slate-600">v0.1.0 · Windows 11 Local</p>
        </div>
      </aside>

      {/* ── Main content ── */}
      <main className="flex-1 overflow-y-auto">
        <Outlet />
      </main>
    </div>
  );
}
