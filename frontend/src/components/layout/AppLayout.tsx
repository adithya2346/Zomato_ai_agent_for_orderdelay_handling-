import { useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  BarChart3,
  Bot,
  Menu,
  Moon,
  PackageSearch,
  ShieldCheck,
  Sun,
  X,
} from "lucide-react";
import { orderPulseApi } from "../../api/client";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: Activity },
  { to: "/orders", label: "Live Orders", icon: PackageSearch },
  { to: "/investigations", label: "AI Agent Console", icon: Bot },
  { to: "/resolutions", label: "Resolutions & Alerts", icon: ShieldCheck },
  { to: "/analytics", label: "Analytics & ML", icon: BarChart3 },
];

export function AppLayout() {
  const [dark, setDark] = useState(() => localStorage.getItem("op_theme") === "dark");
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("op_theme", dark ? "dark" : "light");
  }, [dark]);

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: orderPulseApi.getHealth,
    refetchInterval: 30000,
    retry: 1,
  });

  const isHealthy = healthQuery.data?.status === "healthy";

  const navContent = (
    <nav className="flex flex-col gap-1 p-3">
      {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
        <NavLink
          key={to}
          to={to}
          end={to === "/"}
          onClick={() => setMobileOpen(false)}
          className={({ isActive }) =>
            `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-colors ${
              isActive
                ? "bg-brand-500 text-white shadow-sm"
                : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800/80"
            }`
          }
        >
          <Icon className="h-4 w-4 shrink-0" />
          <span>{label}</span>
        </NavLink>
      ))}
    </nav>
  );

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-slate-950/60" onClick={() => setMobileOpen(false)} />
          <aside className="relative z-10 w-64 bg-white shadow-xl dark:bg-slate-900">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-4 dark:border-slate-800">
              <span className="text-base font-bold tracking-tight text-brand-500">OrderPulse</span>
              <button onClick={() => setMobileOpen(false)} aria-label="Close navigation">
                <X className="h-5 w-5" />
              </button>
            </div>
            {navContent}
          </aside>
        </div>
      )}

      <div className="flex">
        {/* Desktop Sidebar */}
        <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 lg:block">
          <div className="sticky top-0 flex h-screen flex-col justify-between">
            <div>
              <div className="flex items-center gap-2.5 border-b border-slate-200 px-5 py-4 dark:border-slate-800">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-500 font-bold text-white">
                  Z
                </div>
                <div>
                  <div className="text-sm font-bold tracking-tight">Zomato OrderPulse</div>
                  <div className="text-[11px] text-slate-500 dark:text-slate-400">
                    Risk & Resolution AI
                  </div>
                </div>
              </div>
              {navContent}
            </div>

            <div className="border-t border-slate-200 p-4 dark:border-slate-800">
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-500 dark:text-slate-400">API Status</span>
                <span
                  className={`inline-flex items-center gap-1.5 font-medium ${
                    isHealthy ? "text-emerald-600 dark:text-emerald-400" : "text-amber-600"
                  }`}
                >
                  <span
                    className={`h-2 w-2 rounded-full ${
                      isHealthy ? "bg-emerald-500" : "bg-amber-500"
                    }`}
                  />
                  {isHealthy ? "Connected" : "Checking"}
                </span>
              </div>
            </div>
          </div>
        </aside>

        {/* Main Content */}
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200 bg-white/90 px-4 py-3 backdrop-blur dark:border-slate-800 dark:bg-slate-900/90 lg:px-8">
            <div className="flex items-center gap-3">
              <button
                onClick={() => setMobileOpen(true)}
                className="rounded-lg p-1.5 hover:bg-slate-100 dark:hover:bg-slate-800 lg:hidden"
                aria-label="Open navigation"
              >
                <Menu className="h-5 w-5" />
              </button>
              <h1 className="text-sm font-semibold text-slate-700 dark:text-slate-200">
                Delivery Risk Intelligence & Autonomous Resolution
              </h1>
            </div>

            <button
              onClick={() => setDark((d) => !d)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
              aria-label="Toggle theme"
            >
              {dark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
              <span>{dark ? "Light" : "Dark"}</span>
            </button>
          </header>

          <main className="mx-auto w-full max-w-7xl flex-1 p-4 lg:p-8">
            <Outlet />
          </main>
        </div>
      </div>
    </div>
  );
}
