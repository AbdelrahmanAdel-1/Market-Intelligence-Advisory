import { DatabaseZap, Gauge, ServerOff } from "lucide-react";
import { Panel } from "@/components/data/panel";
import { EmptyState } from "@/components/data/states";

/** The API, its database or its data is missing: say what to start. */
export function RiskUnavailable({ problem }: { problem: "api" | "database" | "empty" }) {
  const states = {
    api: { icon: ServerOff, title: "The data service (API) is not running", text: "Start the whole app with scripts\\start_app.ps1, or only the API from the project folder, then reload this page:", command: "uvicorn --factory egx_mi.api.risk_ranking:create_app --port 8000" },
    database: { icon: DatabaseZap, title: "The database is not reachable", text: "Start it from the project folder, then reload this page:", command: "docker compose up -d db" },
    empty: { icon: Gauge, title: "No volatility ranking is loaded yet", text: "Build and load it from the project folder, then reload this page:", command: "python -m egx_mi.models.risk_daily" },
  }[problem];
  return (
    <Panel>
      <EmptyState icon={states.icon} title={states.title}>
        {states.text}
        <pre className="mt-3 overflow-x-auto rounded-md bg-surface-2 p-3 text-left text-[12px]">{states.command}</pre>
      </EmptyState>
    </Panel>
  );
}
