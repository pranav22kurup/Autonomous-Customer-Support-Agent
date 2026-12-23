import React, { useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  LayoutDashboard,
  Menu,
  ShieldCheck,
  Ticket,
  CheckSquare,
  Cpu,
  X,
} from "lucide-react";
import { api } from "../services/api";
import type { HealthInfo } from "../types";

export const Layout: React.FC = () => {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [pendingCount, setPendingCount] = useState<number>(0);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    let active = true;
    const load = async () => {
      const [healthRes, metricsRes] = await Promise.allSettled([
        api.health(),
        api.dashboardMetrics(),
      ]);
      if (!active) return;
      if (healthRes.status === "fulfilled") {
        setHealth(healthRes.value);
      } else {
        setHealth(null);
      }
      if (metricsRes.status === "fulfilled") {
        setPendingCount(metricsRes.value.pending_approvals);
      }
    };
    void load();
    const timer = window.setInterval(load, 15000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const navClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center justify-between gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
      isActive
        ? "bg-indigo-600 text-white shadow-sm"
        : "text-slate-300 hover:bg-slate-800 hover:text-white"
    }`;

  const sidebarContent = (
    <>
      <div className="px-5 py-5 border-b border-slate-800 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-indigo-600 flex items-center justify-center shrink-0">
            <ShieldCheck className="w-5 h-5 text-white" />
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-tight">SupportOps AI</h1>
            <p className="text-[11px] text-slate-400">Autonomous Agent Console</p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          className="md:hidden p-1 text-slate-400 hover:text-white"
          aria-label="Close navigation"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      <nav className="flex-1 p-3 space-y-1">
        <NavLink to="/" end className={navClass} onClick={() => setMobileOpen(false)}>
          <span className="flex items-center gap-2.5">
            <LayoutDashboard className="w-4 h-4" />
            Dashboard
          </span>
        </NavLink>
        <NavLink to="/tickets" className={navClass} onClick={() => setMobileOpen(false)}>
          <span className="flex items-center gap-2.5">
            <Ticket className="w-4 h-4" />
            Tickets
          </span>
        </NavLink>
        <NavLink to="/approvals" className={navClass} onClick={() => setMobileOpen(false)}>
          <span className="flex items-center gap-2.5">
            <CheckSquare className="w-4 h-4" />
            Approval Queue
          </span>
          {pendingCount > 0 && (
            <span className="px-1.5 py-0.5 text-[11px] font-semibold rounded-full bg-amber-500 text-slate-950 tabular-nums">
              {pendingCount}
            </span>
          )}
        </NavLink>
      </nav>

      <div className="p-4 border-t border-slate-800 space-y-2">
        <div className="flex items-center gap-2 text-xs text-slate-300" title={health ? `${health.llm_provider} · ${health.llm_model}` : ""}>
          <Cpu className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
          <span className="truncate font-mono">
            {health ? `${health.llm_provider} · ${health.llm_model}` : "Connecting..."}
          </span>
        </div>
        <div className="flex items-center gap-2 text-[11px] text-slate-400">
          <span
            className={`w-2 h-2 rounded-full shrink-0 ${health ? "bg-emerald-400" : "bg-rose-400"}`}
          />
          <span>{health ? "Backend Online" : "Backend Unreachable"}</span>
        </div>
      </div>
    </>
  );

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-slate-50">
      {/* Mobile top bar */}
      <header className="md:hidden sticky top-0 z-30 flex items-center justify-between px-4 py-3 bg-slate-900 text-white border-b border-slate-800">
        <div className="flex items-center gap-2">
          <div className="w-7 h-7 rounded-lg bg-indigo-600 flex items-center justify-center">
            <ShieldCheck className="w-4 h-4 text-white" />
          </div>
          <span className="text-sm font-bold tracking-tight">SupportOps AI</span>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          className="p-1.5 rounded-lg text-slate-200 hover:bg-slate-800"
          aria-label="Open navigation"
        >
          <Menu className="w-5 h-5" />
        </button>
      </header>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 md:hidden flex">
          <div
            className="fixed inset-0 bg-slate-900/60"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative w-64 max-w-[80vw] bg-slate-900 text-white flex flex-col h-full shadow-xl">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Desktop sticky sidebar */}
      <aside className="hidden md:flex md:flex-col w-60 shrink-0 bg-slate-900 text-white border-r border-slate-800 sticky top-0 h-screen">
        {sidebarContent}
      </aside>

      <main className="flex-1 min-w-0 overflow-x-hidden">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-5 sm:py-6">
          <Outlet />
        </div>
      </main>
    </div>
  );
};
