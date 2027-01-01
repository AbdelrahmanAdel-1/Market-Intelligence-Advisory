import type { Metadata } from "next";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { Suspense } from "react";
import { SkeletonBlock } from "@/components/data/states";
import { ProfileForm, ProfileHeader, ThemeChoice, type ProfileUser } from "@/components/workspace/settings-parts";
import { requireUser } from "@/lib/auth/session";

export const metadata: Metadata = { title: "Settings" };

const SHORTCUTS = [
  { keys: ["Ctrl", "K"], mac: ["⌘", "K"], action: "Search companies and pages; add a company to a watchlist" },
  { keys: ["Esc"], action: "Close a dialog, menu or search" },
  { keys: ["Tab"], action: "Move between controls; the first stop is “Skip to content”" },
];

export default function SettingsPage() {
  return (
    <>
      <PageHeader title="Settings" description="Your profile, how the app looks, keyboard shortcuts and your session." />
      <div className="grid gap-6">
        <Suspense fallback={<SkeletonBlock className="h-[106px] rounded-lg" />}>
          <Account part="header" />
        </Suspense>
        <div className="grid items-start gap-6 main-xl:grid-cols-3">
          <Panel id="profile" className="main-xl:col-span-2" title="Profile details" description="How you appear in the app. Saved to your account.">
            <Suspense fallback={<SkeletonBlock className="h-[180px] rounded-md" />}>
              <Account part="form" />
            </Suspense>
          </Panel>
          <div className="grid gap-6">
            <Panel id="appearance" title="Appearance" description="Theme for this browser. System follows your device.">
              <ThemeChoice />
            </Panel>
            <Panel id="shortcuts" title="Keyboard shortcuts">
              <table className="w-full text-dense">
                <caption className="sr-only">Keyboard shortcuts</caption>
                <tbody>
                  {SHORTCUTS.map((s) => (
                    <tr key={s.action} className="border-b border-border/60 last:border-0">
                      <th scope="row" className="py-2.5 pr-3 text-left align-top font-normal whitespace-nowrap">
                        <Keys keys={s.keys} />
                        {s.mac && (
                          <span className="mt-1 block text-caption text-subtle">
                            or <Keys keys={s.mac} />
                          </span>
                        )}
                      </th>
                      <td className="py-2.5 text-dense text-text-2">{s.action}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          </div>
        </div>
      </div>
    </>
  );
}

async function Account({ part }: { part: "header" | "form" }) {
  const u = await requireUser();
  const user: ProfileUser = { name: u.name, email: u.email, image: u.image ?? null, jobTitle: u.jobTitle ?? "", organisation: u.organisation ?? "" };
  return part === "header" ? <ProfileHeader user={user} /> : <ProfileForm user={user} />;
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
