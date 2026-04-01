"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2, RefreshCw, ExternalLink } from "lucide-react";
import Link from "next/link";

const getApiKey = () =>
  typeof window !== "undefined"
    ? localStorage.getItem("sm_api_key") || ""
    : "";

async function fetchMonitors() {
  const res = await fetch("/api/monitor/v1/monitors/", {
    headers: { "X-API-Key": getApiKey() },
  });
  if (!res.ok) throw new Error("Failed to fetch monitors");
  return res.json();
}

async function createMonitor(data: CreateMonitorData) {
  const res = await fetch("/api/monitor/v1/monitors/", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-API-Key": getApiKey() },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Failed to create monitor");
  }
  return res.json();
}

async function deleteMonitor(id: string) {
  const res = await fetch(`/api/monitor/v1/monitors/${id}`, {
    method: "DELETE",
    headers: { "X-API-Key": getApiKey() },
  });
  if (!res.ok) throw new Error("Failed to delete");
}

async function triggerRun(id: string) {
  const res = await fetch(`/api/monitor/v1/monitors/${id}/run`, {
    method: "POST",
    headers: { "X-API-Key": getApiKey() },
  });
  if (!res.ok) throw new Error("Failed to trigger run");
  return res.json();
}

interface CreateMonitorData {
  name: string;
  url: string;
  schedule: string;
  change_detection_mode: string;
  change_threshold?: number;
}

export default function MonitorsPage() {
  const [showForm, setShowForm] = useState(false);
  const queryClient = useQueryClient();

  const { data: monitors, isLoading, error } = useQuery({
    queryKey: ["monitors"],
    queryFn: fetchMonitors,
    refetchInterval: 15000,
  });

  const deleteMutation = useMutation({
    mutationFn: deleteMonitor,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["monitors"] }),
  });

  const runMutation = useMutation({
    mutationFn: triggerRun,
  });

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Monitors</h1>
          <p className="text-muted-foreground">Track changes on web pages automatically</p>
        </div>
        <button
          onClick={() => setShowForm(!showForm)}
          className="inline-flex items-center gap-2 rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90"
        >
          <Plus className="h-4 w-4" /> New Monitor
        </button>
      </div>

      {showForm && (
        <CreateMonitorForm
          onCreated={() => {
            setShowForm(false);
            queryClient.invalidateQueries({ queryKey: ["monitors"] });
          }}
          onCancel={() => setShowForm(false)}
        />
      )}

      {isLoading && <p className="text-muted-foreground text-sm">Loading monitors...</p>}
      {error && <p className="text-destructive text-sm">Failed to load — is Monitor API running on :8003?</p>}

      <div className="space-y-3">
        {monitors?.map((monitor: any) => (
          <MonitorRow
            key={monitor.id}
            monitor={monitor}
            onDelete={() => deleteMutation.mutate(monitor.id)}
            onRun={() => runMutation.mutate(monitor.id)}
            runLoading={runMutation.isPending}
          />
        ))}
        {monitors?.length === 0 && (
          <div className="rounded-lg border border-dashed p-8 text-center">
            <p className="text-muted-foreground">No monitors yet. Create one to start tracking changes.</p>
          </div>
        )}
      </div>
    </div>
  );
}

function MonitorRow({
  monitor,
  onDelete,
  onRun,
  runLoading,
}: {
  monitor: any;
  onDelete: () => void;
  onRun: () => void;
  runLoading: boolean;
}) {
  return (
    <div className="flex items-center justify-between rounded-lg border bg-card p-4 shadow-sm">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 flex-wrap">
          <Link href={`/monitors/${monitor.id}`} className="font-medium hover:underline text-sm">
            {monitor.name}
          </Link>
          <span
            className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${
              monitor.is_active ? "bg-green-50 text-green-700" : "bg-gray-100 text-gray-600"
            }`}
          >
            {monitor.is_active ? "Active" : "Paused"}
          </span>
          <span className="inline-flex rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground font-mono">
            {monitor.change_detection_mode}
          </span>
        </div>
        <p className="text-xs text-muted-foreground truncate mt-0.5">{monitor.url}</p>
        <p className="text-xs text-muted-foreground">
          {monitor.schedule} ·{" "}
          {monitor.last_run_at
            ? `Last run: ${new Date(monitor.last_run_at).toLocaleString()}`
            : "Never run"}
        </p>
      </div>
      <div className="flex items-center gap-1 ml-4">
        <a
          href={monitor.url}
          target="_blank"
          rel="noopener noreferrer"
          className="rounded p-1.5 hover:bg-accent text-muted-foreground"
          title="Open URL"
        >
          <ExternalLink className="h-3.5 w-3.5" />
        </a>
        <button
          onClick={onRun}
          disabled={runLoading}
          className="rounded p-1.5 hover:bg-accent text-muted-foreground disabled:opacity-50"
          title="Run now"
        >
          <RefreshCw className="h-3.5 w-3.5" />
        </button>
        <button
          onClick={onDelete}
          className="rounded p-1.5 hover:bg-destructive/10 text-destructive"
          title="Delete"
        >
          <Trash2 className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}

function CreateMonitorForm({
  onCreated,
  onCancel,
}: {
  onCreated: () => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [schedule, setSchedule] = useState("0 */6 * * *");
  const [mode, setMode] = useState("content_hash");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      await createMonitor({ name, url, schedule, change_detection_mode: mode });
      onCreated();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="rounded-lg border bg-card p-4 space-y-4 shadow-sm">
      <h3 className="font-semibold text-sm">New Monitor</h3>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
            Name
          </label>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            className="mt-1 w-full rounded-md border px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
            placeholder="Price Monitor"
          />
        </div>
        <div>
          <label className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
            URL
          </label>
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            required
            type="url"
            className="mt-1 w-full rounded-md border px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
            placeholder="https://example.com/price"
          />
        </div>
        <div>
          <label className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
            Schedule (cron)
          </label>
          <input
            value={schedule}
            onChange={(e) => setSchedule(e.target.value)}
            required
            className="mt-1 w-full rounded-md border px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-ring"
            placeholder="0 */6 * * *"
          />
          <p className="text-xs text-muted-foreground mt-0.5">
            Examples: every 6h = "0 */6 * * *", daily = "0 9 * * *"
          </p>
        </div>
        <div>
          <label className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
            Change Detection
          </label>
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value)}
            className="mt-1 w-full rounded-md border px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
          >
            <option value="content_hash">Content Hash (default)</option>
            <option value="exact">Exact Match</option>
            <option value="numeric_threshold">Numeric Threshold</option>
          </select>
        </div>
      </div>
      <div className="flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="rounded-md border px-4 py-2 text-sm hover:bg-accent"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={loading}
          className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
        >
          {loading ? "Creating..." : "Create Monitor"}
        </button>
      </div>
    </form>
  );
}
