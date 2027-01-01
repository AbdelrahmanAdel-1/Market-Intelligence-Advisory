import { DatabaseZap, Gauge, ServerOff } from "lucide-react";
import { Panel } from "@/components/data/panel";
import { EmptyState } from "@/components/data/states";
import { bi } from "@/lib/bi";

/** The API, its database or its data is missing: say what to start. */
export function RiskUnavailable({ problem }: { problem: "api" | "database" | "empty" }) {
  const states = {
    api: { icon: ServerOff, title: bi("The data service (API) is not running", "خدمة البيانات (API) لا تعمل"), text: bi("Start the whole app with scripts\\start_app.ps1, or only the API from the project folder, then reload this page:", "شغّل التطبيق كله بالأمر scripts\\start_app.ps1، أو خدمة البيانات وحدها من مجلد المشروع، ثم أعد تحميل الصفحة:"), command: "uvicorn --factory egx_mi.api.risk_ranking:create_app --port 8000" },
    database: { icon: DatabaseZap, title: bi("The database is not reachable", "تعذّر الوصول إلى قاعدة البيانات"), text: bi("Start it from the project folder, then reload this page:", "شغّلها من مجلد المشروع، ثم أعد تحميل الصفحة:"), command: "docker compose up -d db" },
    empty: { icon: Gauge, title: bi("No volatility ranking is loaded yet", "لم يُحمَّل ترتيب التذبذب بعد"), text: bi("Build and load it from the project folder, then reload this page:", "ابنِه وحمّله من مجلد المشروع، ثم أعد تحميل الصفحة:"), command: "python -m egx_mi.models.risk_daily" },
  }[problem];
  return (
    <Panel>
      <EmptyState icon={states.icon} title={states.title}>
        {states.text}
        <pre dir="ltr" className="mt-3 overflow-x-auto rounded-md bg-surface-2 p-3 text-left text-[12px]">{states.command}</pre>
      </EmptyState>
    </Panel>
  );
}
