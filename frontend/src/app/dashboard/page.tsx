"use client";

import { useQuery } from "@tanstack/react-query";
import { Activity, Eye, AlertTriangle, CheckCircle } from "lucide-react";

async function fetchAlertSummary() {
  const res = await fetch("/api/monitor/v1/alerts/summary");
  if (!res.ok) throw new Error("Failed to fetch");
  return res.json();
}

export default function DashboardPage() {
  const { data: alerts, isLoading, error } = useQuery({
    queryKey: ["alerts", "summary"],
    queryFn: fetchAlertSummary,
    refetchInterval: 30000,
  });

  const totalMonitors = alerts?.length ?? 0;
  const changedToday = alerts?.filter((a: any) => a.changes_last_24h > 0).length ?? 0;
  const failedRecently = alerts?.filter((a: any) => a.last_run_status === "failed").length ?? 0;
  const activeMonitors = alerts?.filter((a: any) => a.last_run_status !== "failed").length ?? 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Dashboard</h1>
        <p className="text-muted-foreground">Overview of your monitoring activity</p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard icon={<Eye className="h-4 w-4" />} label="Total Monitors" value={totalMonitors} />
        <StatCard icon={<Activity className="h-4 w-4" />} label="Changed Today" value={changedToday} color="blue" />
        <StatCard icon={<CheckCircle className="h-4 w-4" />} label="Active" value={activeMonitors} color="green" />
        <StatCard icon={<AlertTriangle className="h-4 w-4" />} label="Failed" value={failedRecently} color="red" />
      </div>

      <div>
        <h2 className="text-lg font-semibold mb-3">Recent Changes</h2>
        {isLoading && <p className="text-muted-foreground text-sm">Loading...</p>}
        {error && <p className="text-destructive text-sm">Failed to load — is Monitor API running?</p>}
        {alerts?.length === 0 && (
          <p className="text-muted-foreground text-sm">No monitors yet. Create one to get started.</p>
        )}
        <div className="space-y-2">
          {alerts
            ?.filter((a: any) => a.changes_last_24h > 0)
            .map((alert: any) => (
              <AlertRow key={alert.monitor_id} alert={alert} />
            ))}
        </div>
      </div>
    </div>
  );
}

function StatCard({
  icon,
  label,
  value,
  color,
}: {
  icon: React.ReactNode;
  label: string;
  value: number;
  color?: string;
}) {
  const colorClass =
    color === "blue"
      ? "text-blue-600"
      : color === "green"
      ? "text-green-600"
      : color === "red"
      ? "text-destructive"
      : "text-foreground";
  return (
    <div className="rounded-lg border bg-card p-4 shadow-sm">
      <div className="flex items-center justify-between">
        <p className="text-sm text-muted-foreground">{label}</p>
        <span className="text-muted-foreground">{icon}</span>
      </div>
      <p className={`mt-2 text-2xl font-bold ${colorClass}`}>{value}</p>
    </div>
  );
}

function AlertRow({ alert }: { alert: any }) {
  return (
    <div className="flex items-center justify-between rounded-lg border bg-card p-3">
      <div>
        <p className="font-medium text-sm">{alert.monitor_name}</p>
        <p className="text-xs text-muted-foreground truncate max-w-xs">{alert.url}</p>
      </div>
      <span className="inline-flex items-center rounded-full bg-blue-50 px-2 py-0.5 text-xs font-medium text-blue-700">
        {alert.changes_last_24h} change{alert.changes_last_24h !== 1 ? "s" : ""} today
      </span>
    </div>
  );
}
