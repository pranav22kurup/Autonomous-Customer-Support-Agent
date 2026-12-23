import React, { useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  LayoutDashboard,
  ShieldCheck,
  Ticket,
  CheckSquare,
  Cpu,
} from "lucide-react";
import { api } from "../services/api";
import type { HealthInfo } from "../types";

export const Layout: React.FC = () => {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [pendingCount, setPendingCount] = useState<number>(0);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const [h, m] = await Promise.all([api.health(), api.dashboardMetrics()]);
        if (!active) return;
        setHealth(h);
        setPendingCount(m.pending_approvals);
      } catch {
        // leave default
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

  return (
    <div className="min-h-screen flex bg-slate-50">
      <aside className="w-60 shrink-0 bg-slate-900 text-white flex flex-col border-r border-slate-800">
        <div className="px-5 py-5 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-indigo-600 flex items-center justify-center">
              <ShieldCheck className="w-5 h-5 text-white" />
            </div>
            <div>
              <h1 className="text-sm font-bold tracking-tight">SupportOps AI</h1>
              <p className="text-[11px] text-slate-400">Autonomous Agent Console</p>
            </div>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-1">
          <NavLink to="/" end className={navClass}>
            <span className="flex items-center gap-2.5">
              <LayoutDashboard className="w-4 h-4" />
              Dashboard
            </span>
          </NavLink>
          <NavLink to="/tickets" className={navClass}>
            <span className="flex items-center gap-2.5">
              <Ticket className="w-4 h-4" />
              Tickets
            </span>
          </NavLink>
          <NavLink to="/approvals" className={navClass}>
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
          <div className="flex items-center gap-2 text-xs text-slate-300">
            <Cpu className="w-3.5 h-3.5 text-indigo-400" />
            <span className="truncate font-mono">
              {health ? `${health.llm_provider} · ${health.llm_model}` : "Connecting..."}
            </span>
          </div>
          <div className="flex items-center gap-2 text-[11px] text-slate-400">
            <span
              className={`w-2 h-2 rounded-full ${health ? "bg-emerald-400" : "bg-rose-400"}`}
            />
            <span>{health ? "Backend Online" : "Backend Unreachable"}</span>
          </div>
        </div>
      </aside>

      <main className="flex-1 min-w-0 overflow-x-hidden">
        <div className="max-w-7xl mx-auto px-6 py-6">
          <Outlet />
        </div>
      </main>
    </div>
  );
};
