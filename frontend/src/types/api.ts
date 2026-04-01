export interface Monitor {
  id: string;
  project_id: string;
  name: string;
  url: string;
  schedule: string;
  extraction_config: Record<string, unknown>;
  change_detection_mode: "exact" | "content_hash" | "numeric_threshold";
  is_active: boolean;
  last_run_at: string | null;
  last_changed_at: string | null;
  created_at: string;
}

export interface MonitorRun {
  id: string;
  monitor_id: string;
  status: "pending" | "queued" | "running" | "completed" | "failed" | "cancelled";
  changed: boolean;
  content_hash: string | null;
  extracted_value: string | null;
  previous_value: string | null;
  error: string | null;
  duration_ms: number | null;
  ran_at: string;
}

export interface Job {
  id: string;
  project_id: string;
  job_type: string;
  status: string;
  url: string | null;
  result: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface Project {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  created_at: string;
}

export interface AlertSummary {
  monitor_id: string;
  monitor_name: string;
  url: string;
  last_changed_at: string | null;
  changes_last_24h: number;
  changes_last_7d: number;
  last_run_status: string | null;
}
