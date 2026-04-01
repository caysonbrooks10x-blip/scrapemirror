"use client";

import { useState, useEffect } from "react";
import { CheckCircle } from "lucide-react";

export default function SettingsPage() {
  const [apiKey, setApiKey] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    setApiKey(localStorage.getItem("sm_api_key") || "");
  }, []);

  const handleSave = () => {
    localStorage.setItem("sm_api_key", apiKey);
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  return (
    <div className="space-y-6 max-w-lg">
      <div>
        <h1 className="text-2xl font-bold">Settings</h1>
        <p className="text-muted-foreground">Configure your ScrapeMirror instance</p>
      </div>

      <div className="rounded-lg border bg-card p-4 space-y-4">
        <h2 className="font-semibold text-sm">API Key</h2>
        <div>
          <label className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
            Key
          </label>
          <input
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            type="password"
            className="mt-1 w-full rounded-md border px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-ring"
            placeholder="sm_live_..."
          />
          <p className="text-xs text-muted-foreground mt-1">
            Stored in localStorage. Create keys via{" "}
            <code className="text-xs bg-muted px-1 rounded">
              POST /v1/projects/&#123;id&#125;/keys
            </code>
          </p>
        </div>
        <button
          onClick={handleSave}
          className="inline-flex items-center gap-2 rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90"
        >
          {saved && <CheckCircle className="h-4 w-4" />}
          {saved ? "Saved" : "Save Key"}
        </button>
      </div>

      <div className="rounded-lg border bg-card p-4">
        <h2 className="font-semibold text-sm mb-3">Service Endpoints</h2>
        <div className="space-y-2 text-sm">
          {[
            ["Scraping API", ":8001"],
            ["Crawler API", ":8002"],
            ["Monitor API", ":8003"],
            ["Frontend", ":3001"],
            ["Browserless", ":3000"],
            ["PostgreSQL", ":5432"],
            ["Redis", ":6379"],
          ].map(([name, port]) => (
            <div key={name} className="flex justify-between">
              <span className="text-muted-foreground">{name}</span>
              <code className="text-xs bg-muted px-1.5 py-0.5 rounded font-mono">{port}</code>
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-lg border bg-card p-4">
        <h2 className="font-semibold text-sm mb-3">Quick Commands</h2>
        <div className="space-y-2">
          {[
            ["Start all services", "make up"],
            ["Run Phase 0 test", "make phase0"],
            ["Run tests", "make test"],
            ["Start ARQ worker", "make worker"],
            ["Run migrations", "make migrate"],
          ].map(([label, cmd]) => (
            <div key={cmd} className="flex items-center justify-between gap-4">
              <span className="text-sm text-muted-foreground">{label}</span>
              <code className="text-xs bg-muted px-2 py-1 rounded font-mono shrink-0">{cmd}</code>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
