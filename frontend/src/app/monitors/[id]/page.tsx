"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, CheckCircle, XCircle, AlertCircle, Clock } from "lucide-react";

const getApiKey = () =>
  typeof window !== "undefined" ? localStorage.getItem("sm_api_key") || "" : "";

async function fetchMonitor(id: string) {
  const res = await fetch(`/api/monitor/v1/monitors/${id}`, {
    headers: { "X-API-Key": getApiKey() },
  });
  if (!res.ok) throw new Error("Monitor not found");
  return res.json();
}

async function fetchRuns(id: string) {
  const res = await fetch(`/api/monitor/v1/monitors/${id}/runs?limit=50`, {
    headers: { "X-API-Key": getApiKey() },
  });
  if (!res.ok) throw new Error("Failed to fetch runs");
  return res.json();
}

function timeAgo(date: string) {
  const diff = Date.now() - new Date(date).getTime();
  const m = Math.floor(diff / 60000);
  const h = Math.floor(m / 60);
  const d = Math.floor(h / 24);
  if (d > 0) return `${d}d ago`;
  if (h > 0) return `${h}h ago`;
  if (m > 0) return `${m}m ago`;
  return "just now";
}

export default function MonitorDetailPage() {
  const params = useParams();
  const id = params.id as string;

  const { data: monitor, isLoading: monitorLoading } = useQuery({
    queryKey: ["monitor", id],
    queryFn: () => fetchMonitor(id),
  });

  const { data: runs, isLoading: runsLoading } = useQuery({
    queryKey: ["runs", id],
    queryFn: () => fetchRuns(id),
    refetchInterval: 15000,
  });

  if (monitorLoading) return <div className="text-muted-foreground text-sm">Loading...</div>;
  if (!monitor) return <div className="text-destructive text-sm">Monitor not found</div>;

  const changesTotal = runs?.filter((r: any) => r.changed).length ?? 0;

  return (
    <div className="space-y-6">
      <div>
        <Link
          href="/monitors"
          className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground mb-3"
        >
          <ArrowLeft className="h-4 w-4" /> Back to Monitors
        </Link>
        <div className="flex items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold">{monitor.name}</h1>
            <a
              href={monitor.url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-sm text-muted-foreground hover:underline break-all"
            >
              {monitor.url}
            </a>
          </div>
          <span
            className={`shrink-0 inline-flex rounded-full px-2.5 py-1 text-xs font-medium ${
              monitor.is_active ? "bg-green-50 text-green-700" : "bg-gray-100 text-gray-600"
            }`}
          >
            {monitor.is_active ? "Active" : "Paused"}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <InfoCard label="Schedule" value={monitor.schedule} mono />
        <InfoCard label="Detection" value={monitor.change_detection_mode} />
        <InfoCard
          label="Last Changed"
          value={monitor.last_changed_at ? timeAgo(monitor.last_changed_at) : "Never"}
        />
        <InfoCard label="Total Changes" value={String(changesTotal)} />
      </div>

      <div>
        <h2 className="text-lg font-semibold mb-3">
          Run History
          {runs && <span className="ml-2 text-sm font-normal text-muted-foreground">({runs.length} runs)</span>}
        </h2>
        {runsLoading && <p className="text-muted-foreground text-sm">Loading...</p>}
        <div className="space-y-2">
          {runs?.map((run: any) => <RunRow key={run.id} run={run} />)}
          {runs?.length === 0 && (
            <p className="text-muted-foreground text-sm">
              No runs yet. Trigger manually or wait for the schedule.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

function InfoCard({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="rounded-lg border bg-card p-3">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={`mt-1 font-medium text-sm truncate ${mono ? "font-mono" : ""}`}>{value}</p>
    </div>
  );
}

function RunRow({ run }: { run: any }) {
  const icon =
    run.status === "failed" ? (
      <XCircle className="h-4 w-4 text-destructive shrink-0" />
    ) : run.changed ? (
      <AlertCircle className="h-4 w-4 text-blue-500 shrink-0" />
    ) : (
      <CheckCircle className="h-4 w-4 text-green-500 shrink-0" />
    );

  return (
    <div className="flex items-start gap-3 rounded-lg border bg-card p-3">
      <div className="mt-0.5">{icon}</div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center justify-between gap-2">
          <span className="text-sm font-medium">
            {run.status === "failed" ? "Failed" : run.changed ? "Changed" : "No change"}
          </span>
          <div className="flex items-center gap-1 text-xs text-muted-foreground shrink-0">
            <Clock className="h-3 w-3" />
            {timeAgo(run.ran_at)}
          </div>
        </div>
        {run.error && <p className="text-xs text-destructive mt-0.5">{run.error}</p>}
        {run.extracted_value && !run.error && (
          <p className="text-xs text-muted-foreground mt-0.5 truncate">
            Value: {run.extracted_value}
          </p>
        )}
        {run.duration_ms && (
          <p className="text-xs text-muted-foreground">{run.duration_ms}ms</p>
        )}
      </div>
    </div>
  );
}
