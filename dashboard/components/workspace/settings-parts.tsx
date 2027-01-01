"use client";

import { useState, useSyncExternalStore } from "react";
import { useTheme } from "next-themes";
import { Check, LogOut, Monitor, Moon, Sun } from "lucide-react";
import { useRouter } from "next/navigation";
import { Avatar, signOutNow } from "@/components/shell/top-bar-menus";
import { authClient } from "@/lib/auth/client";
import { fieldErrors, profileSchema, type FieldErrors } from "@/lib/auth/rules";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { useTranslations } from "next-intl";
import { useFieldErrors } from "@/lib/auth/messages";

const useMounted = () =>
  useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );

const optionCls = (active: boolean) =>
  cn(
    "flex cursor-pointer items-center gap-3 rounded-md border px-3 py-2.5 text-dense transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-[var(--ring)]",
    active ? "border-primary/60 bg-surface-3 text-foreground" : "border-border text-text-2 hover:border-border-strong",
  );

export function ThemeChoice() {
  const { theme, setTheme } = useTheme();
  const t = useTranslations("settings.theme");
  const mounted = useMounted();
  const current = mounted ? (theme ?? "dark") : "dark";
  const options = [
    { id: "dark", label: t("dark"), note: t("default"), icon: Moon },
    { id: "light", label: t("light"), note: "", icon: Sun },
    { id: "system", label: t("system"), note: "", icon: Monitor },
  ] as const;
  return (
    <fieldset>
      <legend className="sr-only">{t("legend")}</legend>
      <div className="grid grid-cols-3 gap-2">
        {options.map((o) => (
          <label key={o.id} className={cn(optionCls(current === o.id), "relative flex-col justify-center gap-1.5 px-2 py-3 text-center")}>
            <input type="radio" name="theme" value={o.id} checked={current === o.id} onChange={() => setTheme(o.id)} className="sr-only" />
            <o.icon className={cn("size-5", current === o.id ? "text-accent-ink" : "text-subtle")} aria-hidden />
            <span className="leading-tight">{o.label}</span>
            {o.note && <span className="text-[11px] leading-none text-muted-foreground">{o.note}</span>}
            {current === o.id && <Check className="absolute top-1.5 end-1.5 size-3.5 text-accent-ink" aria-hidden />}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export type ProfileUser = { name: string; email: string; image: string | null; jobTitle: string; organisation: string };

type Editable = "name" | "jobTitle" | "organisation";
const FIELDS: { id: Editable; autoComplete: string; max: number; required?: boolean; placeholder?: "jobTitlePlaceholder" | "organisationPlaceholder" }[] = [
  { id: "name", autoComplete: "name", max: 60, required: true },
  { id: "jobTitle", autoComplete: "organization-title", max: 60, placeholder: "jobTitlePlaceholder" },
  { id: "organisation", autoComplete: "organization", max: 80, placeholder: "organisationPlaceholder" },
];

/** Editable profile, saved to the account in the database (Better Auth updateUser, checked again on the server). */
export function ProfileForm({ user }: { user: ProfileUser }) {
  const router = useRouter();
  const t = useTranslations("settings.form");
  const trErrors = useFieldErrors();
  const saved0 = { name: user.name, jobTitle: user.jobTitle, organisation: user.organisation };
  const [draft, setDraft] = useState(saved0);
  const [base, setBase] = useState(saved0);
  const [errors, setErrors] = useState<FieldErrors<Editable>>({});
  const [status, setStatus] = useState<"" | "saving" | "saved" | "failed">("");
  const dirty = FIELDS.some((f) => draft[f.id].trim() !== base[f.id]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (status === "saving") return;
    const parsed = profileSchema.safeParse(draft);
    if (!parsed.success) {
      setErrors(trErrors(fieldErrors(parsed.error)));
      return;
    }
    setErrors({});
    setStatus("saving");
    const { error } = await authClient.updateUser(parsed.data);
    if (error) {
      setStatus("failed");
      return;
    }
    setBase(parsed.data);
    setDraft(parsed.data);
    setStatus("saved");
    router.refresh();
  };

  return (
    <form onSubmit={submit} noValidate className="grid gap-5">
      <div className="grid gap-4 main-sm:grid-cols-2">
        {FIELDS.map((f) => (
          <div key={f.id} className="grid gap-1.5">
            <label htmlFor={`profile-${f.id}`} className="text-caption font-medium text-muted-foreground">
              {t(f.id)}{!f.required && <span className="font-normal text-subtle"> {t("optional")}</span>}
            </label>
            <Input
              id={`profile-${f.id}`}
              name={f.id}
              autoComplete={f.autoComplete}
              maxLength={f.max}
              placeholder={f.placeholder && t(f.placeholder)}
              value={draft[f.id]}
              onChange={(e) => { setDraft({ ...draft, [f.id]: e.target.value }); if (status !== "saving") setStatus(""); }}
              aria-invalid={errors[f.id] ? true : undefined}
              aria-describedby={errors[f.id] ? `profile-${f.id}-error` : undefined}
              className="h-9"
            />
            {errors[f.id] && <span id={`profile-${f.id}-error`} className="text-caption text-neg">{errors[f.id]}</span>}
          </div>
        ))}
        <div className="grid gap-1.5">
          <label htmlFor="profile-email" className="text-caption font-medium text-muted-foreground">{t("email")}</label>
          <Input id="profile-email" dir="ltr" value={user.email} readOnly aria-describedby="profile-email-note" className="h-9 text-muted-foreground" />
          <span id="profile-email-note" className="text-caption text-subtle">{t("emailNote")}</span>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" disabled={!dirty || status === "saving"}>{status === "saving" ? t("saving") : t("save")}</Button>
        <Button type="button" variant="ghost" disabled={!dirty || status === "saving"} onClick={() => { setDraft(base); setErrors({}); }}>{t("cancel")}</Button>
        <span role="status" aria-live="polite" className={cn("inline-flex items-center gap-1.5 text-caption", status === "failed" ? "text-neg" : "text-pos")}>
          {status === "saved" && !dirty && <><Check className="size-3.5" aria-hidden /> {t("saved")}</>}
          {status === "failed" && t("failed")}
        </span>
      </div>
    </form>
  );
}

/** Who is signed in, with sign out. */
export function ProfileHeader({ user }: { user: ProfileUser }) {
  const [leaving, setLeaving] = useState(false);
  const t = useTranslations("settings.account");
  const detail = [user.jobTitle, user.organisation].filter(Boolean).join(" · ");
  return (
    <section aria-label={t("label")} className="brand-glow relative isolate flex flex-wrap items-center gap-x-5 gap-y-4 overflow-hidden rounded-lg border border-border bg-surface-1 p-5">
      <Avatar user={user} className="size-16 text-[22px]" />
      <div className="min-w-[min(100%,14rem)] flex-1">
        <div className="truncate text-[20px] leading-7 font-semibold text-foreground">{user.name}</div>
        <div className="truncate text-dense text-text-2">{detail || t("addDetail")}</div>
        <div className="mt-0.5 truncate text-caption text-muted-foreground">{user.email}</div>
      </div>
      <div className="flex flex-col items-start gap-2 main-sm:items-end">
        <span className="text-caption text-muted-foreground">{t("session")}</span>
        <Button variant="outline" disabled={leaving} onClick={() => { setLeaving(true); void signOutNow(); }}>
          <LogOut className="size-4" aria-hidden /> {leaving ? t("signingOut") : t("signOut")}
        </Button>
      </div>
    </section>
  );
}
