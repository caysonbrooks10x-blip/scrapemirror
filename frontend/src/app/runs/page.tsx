"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";

export default function RunsPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Activity</h1>
        <p className="text-muted-foreground">Recent monitor runs across all monitors</p>
      </div>
      <div className="rounded-lg border border-dashed p-8 text-center space-y-3">
        <p className="text-muted-foreground text-sm">
          Select a monitor to view its full run history and change diffs.
        </p>
        <Link
          href="/monitors"
          className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
        >
          Go to Monitors <ArrowRight className="h-4 w-4" />
        </Link>
      </div>
    </div>
  );
}
