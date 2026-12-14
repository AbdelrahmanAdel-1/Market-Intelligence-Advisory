import type { Metadata } from "next";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { LocalData, ThemeChoice, WorkspaceChoice } from "@/components/workspace/settings-parts";

export const metadata: Metadata = { title: "Settings" };

const SHORTCUTS = [
  { keys: ["Ctrl", "K"], mac: ["⌘", "K"], action: "Search companies and pages; add a company to a watchlist" },
  { keys: ["Esc"], action: "Close a dialog, menu or search" },
  { keys: ["Tab"], action: "Move between controls; the first stop is “Skip to content”" },
];

export default function SettingsPage() {
  const http = process.env.DATA_SOURCE === "http";
  return (
    <>
      <PageHeader title="Settings" description="Your profile, appearance and workspace, and where the research data comes from." />
      <div className="grid grid-cols-12 gap-6">
        <Panel id="profile" className="col-span-12 lg:col-span-6" title="Profile" description="A demo account. Sign-in accepts any email and password.">
          <dl className="grid gap-3 text-dense sm:grid-cols-2">
            <Field term="Name">Demo analyst</Field>
            <Field term="Email">analyst@demo.example</Field>
            <Field term="Role">Research analyst</Field>
            <Field term="Session">Demo cookie, 7 days</Field>
          </dl>
        </Panel>

        <Panel id="appearance" className="col-span-12 lg:col-span-6" title="Appearance" description="Applies to this browser.">
          <ThemeChoice />
        </Panel>

        <Panel id="workspace" className="col-span-12 lg:col-span-6" title="Workspace">
          <WorkspaceChoice />
        </Panel>

        <Panel
          id="data-source"
          className="col-span-12 lg:col-span-6"
          title="Data source"
          description="Every page reads through one typed data layer; the adapter is chosen when the app starts."
        >
          <dl className="grid gap-3 text-dense">
            <Field term="Active adapter">
              <span className="font-medium text-foreground">{http ? "HTTP (FastAPI)" : "Mock"}</span>
            </Field>
            {http ? (
              <Field term="API base URL">
                <span className="num break-all">{process.env.API_BASE_URL ?? "http://localhost:8000"}</span>
              </Field>
            ) : (
              <Field term="What it serves">
                Real news, sources, dates and company tags from the prepared corpus. Prices, NLP outputs, features, rankings and backtests come from a seeded generator and are labelled illustrative wherever they appear.
              </Field>
            )}
            <Field term="Switch">
              Set <code className="rounded-sm bg-surface-2 px-1 text-[12px]">DATA_SOURCE=http</code> and <code className="rounded-sm bg-surface-2 px-1 text-[12px]">API_BASE_URL</code>, then restart. Responses are validated against the same schemas.
            </Field>
          </dl>
        </Panel>

        <Panel id="shortcuts" className="col-span-12 lg:col-span-6" title="Keyboard shortcuts">
          <table className="w-full text-dense">
            <caption className="sr-only">Keyboard shortcuts</caption>
            <tbody>
              {SHORTCUTS.map((s) => (
                <tr key={s.action} className="border-b border-border/60 last:border-0">
                  <th scope="row" className="w-36 py-2 pr-4 text-left font-normal whitespace-nowrap">
                    <Keys keys={s.keys} />
                    {s.mac && (
                      <span className="ml-1.5 text-caption text-subtle">
                        or <Keys keys={s.mac} />
                      </span>
                    )}
                  </th>
                  <td className="py-2 text-text-2">{s.action}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>

        <Panel id="local-data" className="col-span-12 lg:col-span-6" title="Data stored in this browser">
          <LocalData />
        </Panel>
      </div>
    </>
  );
}

function Field({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-caption font-medium text-muted-foreground">{term}</dt>
      <dd className="mt-0.5 text-text-2">{children}</dd>
    </div>
  );
}

function Keys({ keys }: { keys: string[] }) {
  return (
    <span className="inline-flex gap-1">
      {keys.map((k) => (
        <kbd key={k} className="rounded border border-border bg-surface-2 px-1.5 font-sans text-[12px] leading-5 text-text-2">
          {k}
        </kbd>
      ))}
    </span>
  );
}
