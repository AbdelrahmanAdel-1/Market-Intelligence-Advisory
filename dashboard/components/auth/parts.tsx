"use client";

import { useState } from "react";
import { AlertCircle, Eye, EyeOff, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { cn } from "@/lib/utils";

/** Colours of the auth pages (the mock-up): input surface, accent, main button gradient. */
const INPUT =
  "h-11 w-full rounded-lg border border-transparent bg-[#22223A] px-3.5 text-[14px] text-white placeholder:text-[#8A8AA0] transition-colors outline-none hover:border-white/10 focus-visible:border-[#7C86FF] focus-visible:ring-3 focus-visible:ring-[#7C86FF]/35 aria-invalid:border-[#F0627A] aria-invalid:ring-[#F0627A]/25";

type InputProps = Omit<React.ComponentProps<"input">, "id" | "name"> & { id: string; label: string; error?: string; action?: React.ReactNode };

export function Field({ id, label, error, action, className, ...input }: InputProps) {
  return (
    <div className="grid gap-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="text-[13px] font-medium text-[#E6E6EE]">{label}</label>
        {action}
      </div>
      <input id={id} name={id} aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined} className={cn(INPUT, className)} {...input} />
      <FieldError id={id} error={error} />
    </div>
  );
}

export function PasswordField({ id, label, error, ...input }: Omit<InputProps, "type">) {
  const [shown, setShown] = useState(false);
  const t = useTranslations("auth");
  return (
    <div className="grid gap-1.5">
      <label htmlFor={id} className="text-[13px] font-medium text-[#E6E6EE]">{label}</label>
      <div className="relative">
        <input id={id} name={id} type={shown ? "text" : "password"} aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined} className={cn(INPUT, "pe-11")} {...input} />
        <button
          type="button"
          onClick={() => setShown(!shown)}
          aria-label={t(shown ? "field.hide" : "field.show", { field: label.toLowerCase() })}
          aria-pressed={shown}
          aria-controls={id}
          className="absolute top-1/2 end-1.5 grid size-8 -translate-y-1/2 place-items-center rounded-md text-[#A0A0B8] hover:text-white focus-visible:outline-2 focus-visible:outline-[#7C86FF]"
        >
          {shown ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
        </button>
      </div>
      <FieldError id={id} error={error} />
    </div>
  );
}

function FieldError({ id, error }: { id: string; error?: string }) {
  if (!error) return null;
  return (
    <span id={`${id}-error`} className="flex items-start gap-1.5 text-[12.5px] leading-snug text-[#FF8A9C]">
      <AlertCircle className="mt-px size-3.5 shrink-0" aria-hidden />
      {error}
    </span>
  );
}

/** Message for the whole form (wrong password, server unreachable…). Announced to screen readers. */
export function FormAlert({ children }: { children?: React.ReactNode }) {
  return (
    <div role="alert" aria-live="assertive" className={cn(children ? "flex items-start gap-2 rounded-lg border border-[#F0627A]/40 bg-[#F0627A]/10 px-3 py-2.5 text-[13px] leading-snug text-[#FFC2CC]" : "sr-only")}>
      {children && <AlertCircle className="mt-px size-4 shrink-0" aria-hidden />}
      {children}
    </div>
  );
}

export function SubmitButton({ pending, children, pendingText }: { pending: boolean; children: React.ReactNode; pendingText: string }) {
  return (
    <button
      type="submit"
      disabled={pending}
      aria-disabled={pending}
      className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-[#4A50C8] to-[#7C3AED] text-[14px] font-semibold text-white transition-[filter] hover:brightness-110 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#7C86FF] disabled:cursor-wait disabled:opacity-80"
    >
      {pending && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {pending ? pendingText : children}
    </button>
  );
}

export function Divider() {
  const t = useTranslations("auth");
  return (
    <div className="flex items-center gap-3 text-[13px] text-[#8A8AA0]" role="separator" aria-label={t("orContinue")}>
      <span className="h-px flex-1 bg-white/10" aria-hidden />
      <span aria-hidden>{t("orContinue")}</span>
      <span className="h-px flex-1 bg-white/10" aria-hidden />
    </div>
  );
}
