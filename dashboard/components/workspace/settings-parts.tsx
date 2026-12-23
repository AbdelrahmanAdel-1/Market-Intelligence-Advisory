"use client";

import { useSyncExternalStore } from "react";
import { useTheme } from "next-themes";
import { Check, Monitor, Moon, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";
import { WORKSPACES, useWorkspace } from "@/components/shell/top-bar-menus";
import { clearLocalData, useAlerts, useWatchlists } from "@/lib/local-store";
import { cn } from "@/lib/utils";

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
  const mounted = useMounted();
  const current = mounted ? (theme ?? "dark") : "dark";
  const options = [
    { id: "dark", label: "Dark", note: "Default", icon: Moon },
    { id: "light", label: "Light", note: "", icon: Sun },
    { id: "system", label: "System", note: "", icon: Monitor },
  ] as const;
  return (
    <fieldset>
      <legend className="sr-only">Theme</legend>
      <div className="grid gap-2 sm:grid-cols-3">
        {options.map((o) => (
          <label key={o.id} className={optionCls(current === o.id)}>
            <input type="radio" name="theme" value={o.id} checked={current === o.id} onChange={() => setTheme(o.id)} className="sr-only" />
            <o.icon className="size-4 text-subtle" aria-hidden />
            <span className="flex-1">
              {o.label}
              {o.note && <span className="ml-1.5 text-caption text-muted-foreground">{o.note}</span>}
            </span>
            {current === o.id && <Check className="size-4 text-accent-ink" aria-hidden />}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function WorkspaceChoice() {
  const [id, setId] = useWorkspace();
  return (
    <fieldset>
      <legend className="sr-only">Workspace</legend>
      <div className="grid gap-2">
        {WORKSPACES.map((w) => (
          <label key={w.id} className={optionCls(id === w.id)}>
            <input type="radio" name="workspace" value={w.id} checked={id === w.id} onChange={() => setId(w.id)} className="sr-only" />
            <span className="flex-1">
              <span className="block font-medium">{w.name}</span>
              <span className="block text-caption text-muted-foreground">{w.plan}</span>
            </span>
            {id === w.id && <Check className="size-4 text-accent-ink" aria-hidden />}
          </label>
        ))}
      </div>
      <p className="mt-2 text-caption text-muted-foreground">Switching workspace changes watchlists and alert rules only. Research data is the same everywhere.</p>
    </fieldset>
  );
}

export function LocalData() {
  const { lists } = useWatchlists();
  const [rules] = useAlerts();
  const mounted = useMounted();
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-dense text-muted-foreground">
        {mounted ? (
          <>
            This workspace has <span className="num text-text-2">{lists.length}</span> {lists.length === 1 ? "watchlist" : "watchlists"} and{" "}
            <span className="num text-text-2">{rules.length}</span> alert {rules.length === 1 ? "rule" : "rules"} in this browser.
          </>
        ) : (
          "Watchlists and alert rules live in this browser."
        )}{" "}
        Clearing restores the demo defaults in every workspace.
      </p>
      <Button
        variant="outline"
        className="text-neg hover:text-neg"
        onClick={() => {
          if (window.confirm("Clear all watchlists and alert rules stored in this browser, for every workspace? This cannot be undone.")) clearLocalData();
        }}
      >
        Clear local data
      </Button>
    </div>
  );
}
