import type { Metadata } from "next";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { Suspense } from "react";
import { SkeletonBlock } from "@/components/data/states";
import { ProfileForm, ProfileHeader, ThemeChoice, type ProfileUser } from "@/components/workspace/settings-parts";
import { requireUser } from "@/lib/auth/session";
import { getTranslations } from "next-intl/server";
import { LocaleSwitch } from "@/components/shell/locale-switch";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("settings"))("title") };
}

const SHORTCUTS = [
  { keys: ["Ctrl", "K"], mac: ["⌘", "K"], action: "search" },
  { keys: ["Esc"], action: "close" },
  { keys: ["Tab"], action: "tab" },
];

export default async function SettingsPage() {
  const t = await getTranslations("settings");
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <div className="grid gap-6">
        <Suspense fallback={<SkeletonBlock className="h-[106px] rounded-lg" />}>
          <Account part="header" />
        </Suspense>
        <div className="grid items-start gap-6 main-xl:grid-cols-3">
          <Panel id="profile" className="main-xl:col-span-2" title={t("profile.title")} description={t("profile.description")}>
            <Suspense fallback={<SkeletonBlock className="h-[180px] rounded-md" />}>
              <Account part="form" />
            </Suspense>
          </Panel>
          <div className="grid gap-6">
            <Panel id="appearance" title={t("appearance.title")} description={t("appearance.description")}>
              <ThemeChoice />
            </Panel>
            <Panel id="language" title={t("language.title")} description={t("language.description")}>
              <LocaleSwitch variant="segmented" />
            </Panel>
            <Panel id="shortcuts" title={t("shortcuts.title")}>
              <table className="w-full text-dense">
                <caption className="sr-only">{t("shortcuts.title")}</caption>
                <tbody>
                  {SHORTCUTS.map((s) => (
                    <tr key={s.action} className="border-b border-border/60 last:border-0">
                      <th scope="row" className="py-2.5 pe-3 text-start align-top font-normal whitespace-nowrap">
                        <Keys keys={s.keys} />
                        {s.mac && (
                          <span className="mt-1 block text-caption text-subtle">
                            {t("shortcuts.or")} <Keys keys={s.mac} />
                          </span>
                        )}
                      </th>
                      <td className="py-2.5 text-dense text-text-2">{t(`shortcuts.${s.action}`)}</td>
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
    <span dir="ltr" className="inline-flex gap-1">
      {keys.map((k) => (
        <kbd key={k} className="rounded border border-border bg-surface-2 px-1.5 font-sans text-[12px] leading-5 text-text-2">
          {k}
        </kbd>
      ))}
    </span>
  );
}
