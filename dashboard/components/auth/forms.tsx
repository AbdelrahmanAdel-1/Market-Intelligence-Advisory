"use client";

import { useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { authClient } from "@/lib/auth/client";
import { oauthError } from "@/lib/auth/oauth-errors";
import { fieldErrors, signInSchema, signUpSchema, type FieldErrors } from "@/lib/auth/rules";
import { useTranslations } from "next-intl";
import { useAuthMessage, useFieldErrors } from "@/lib/auth/messages";
import { GoogleButton } from "./google-button";
import { Divider, Field, FormAlert, PasswordField, SubmitButton } from "./parts";

type Props = { googleEnabled: boolean };

/**
 * The ?error= code Google sign-in leaves on the address, read in the browser. The form is part of the page's
 * static shell (no request data on the server), so it is never streamed in twice.
 */
const noop = () => () => {};
function useUrlError(): string {
  return useSyncExternalStore(noop, () => oauthError(new URLSearchParams(window.location.search).get("error") ?? undefined), () => "");
}

const linkCls = "font-semibold text-[#9AA2FF] underline-offset-2 hover:text-[#B8BEFF] hover:underline focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#7C86FF]";

/** After signing in or up, everyone starts on Overview. A full page load, so every server component reads the new session cookie. */
// eslint-disable-next-line @next/next/no-location-assign-relative-destination -- a full load on purpose: router.push would keep the signed-out server render.
const goHome = () => window.location.assign("/");

function serverMessage(t: (key: "err.tooMany" | "err.server") => string, status: number | undefined, fallback: string) {
  if (status === 429) return t("err.tooMany");
  if (!status || status >= 500) return t("err.server");
  return fallback;
}

export function SignInForm({ googleEnabled }: Props) {
  const t = useTranslations("auth");
  const tr = useAuthMessage();
  const trErrors = useFieldErrors();
  const [errors, setErrors] = useState<FieldErrors<"email" | "password">>({});
  const urlError = useUrlError();
  const [touched, setTouched] = useState(false);
  const [alert, setAlert] = useState("");
  const [pending, setPending] = useState(false);
  const busy = useRef(false);

  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (busy.current) return;
    const form = new FormData(e.currentTarget);
    const parsed = signInSchema.safeParse({ email: form.get("email"), password: form.get("password") });
    setAlert("");
    setTouched(true);
    if (!parsed.success) {
      setErrors(trErrors(fieldErrors(parsed.error)));
      return;
    }
    setErrors({});
    busy.current = true;
    setPending(true);
    const { error } = await authClient.signIn.email({ email: parsed.data.email, password: parsed.data.password, rememberMe: true });
    if (!error) return goHome();
    busy.current = false;
    setPending(false);
    // One message for a wrong email or a wrong password, so the form never reveals which accounts exist.
    setAlert(error.status === 401 || error.code === "INVALID_EMAIL_OR_PASSWORD" || error.code === "INVALID_EMAIL" ? t("err.wrong") : serverMessage(t, error.status, error.message ?? t("err.signInFailed")));
  };

  return (
    <div className="grid gap-6">
      <h1 className="text-[30px] leading-tight font-semibold tracking-[-0.02em] text-white">{t("signIn.title")}</h1>
      <form onSubmit={submit} noValidate className="grid gap-4" aria-describedby="signin-alert">
        <div id="signin-alert"><FormAlert>{alert || (touched ? "" : tr(urlError)) || undefined}</FormAlert></div>
        <Field id="email" label={t("field.email")} type="email" dir="ltr" autoComplete="email" inputMode="email" spellCheck={false} placeholder="you@example.com" error={errors.email} autoFocus />
        <PasswordField id="password" label={t("field.password")} autoComplete="current-password" placeholder={t("field.passwordPlaceholder")} error={errors.password} />
        <SubmitButton pending={pending} pendingText={t("signIn.pending")}>{t("signIn.submit")}</SubmitButton>
      </form>
      <Divider />
      <GoogleButton errorPath="/sign-in" enabled={googleEnabled} onError={setAlert} />
      <p className="text-center text-[13.5px] text-[#A0A0B8]">
        {t("signIn.newHere")} <Link href="/sign-up" className={linkCls}>{t("signIn.create")}</Link>
      </p>
    </div>
  );
}

type SignUpField = "name" | "email" | "password" | "confirm";

export function SignUpForm({ googleEnabled }: Props) {
  const t = useTranslations("auth");
  const tr = useAuthMessage();
  const trErrors = useFieldErrors();
  const [errors, setErrors] = useState<FieldErrors<SignUpField>>({});
  const urlError = useUrlError();
  const [touched, setTouched] = useState(false);
  const [alert, setAlert] = useState("");
  const [pending, setPending] = useState(false);
  const busy = useRef(false);

  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (busy.current) return;
    const form = new FormData(e.currentTarget);
    const parsed = signUpSchema.safeParse({ name: form.get("name"), email: form.get("email"), password: form.get("password"), confirm: form.get("confirm") });
    setAlert("");
    setTouched(true);
    if (!parsed.success) {
      setErrors(trErrors(fieldErrors(parsed.error)));
      return;
    }
    setErrors({});
    busy.current = true;
    setPending(true);
    const { error } = await authClient.signUp.email({ name: parsed.data.name, email: parsed.data.email, password: parsed.data.password });
    if (!error) return goHome();
    busy.current = false;
    setPending(false);
    const code = error.code ?? "";
    if (code.startsWith("USER_ALREADY_EXISTS") || error.status === 422) setErrors({ email: t("err.exists") });
    else if (code === "INVALID_EMAIL") setErrors({ email: t("err.invalidEmail") });
    else if (code === "PASSWORD_TOO_SHORT" || code === "PASSWORD_TOO_LONG") setErrors({ password: t("err.passwordLength") });
    else if (error.status === 400 && error.message) setAlert(error.message);
    else setAlert(serverMessage(t, error.status, t("err.createFailed")));
  };

  return (
    <div className="grid gap-6">
      <h1 className="text-[30px] leading-tight font-semibold tracking-[-0.02em] text-white">{t("signUp.title")}</h1>
      <form onSubmit={submit} noValidate className="grid gap-4" aria-describedby="signup-alert">
        <div id="signup-alert"><FormAlert>{alert || (touched ? "" : tr(urlError)) || undefined}</FormAlert></div>
        <Field id="name" label={t("field.name")} autoComplete="name" placeholder={t("field.namePlaceholder")} error={errors.name} autoFocus />
        <Field id="email" label={t("field.email")} type="email" dir="ltr" autoComplete="email" inputMode="email" spellCheck={false} placeholder="you@example.com" error={errors.email} />
        <PasswordField id="password" label={t("field.password")} autoComplete="new-password" placeholder={t("field.newPasswordPlaceholder")} error={errors.password} />
        <PasswordField id="confirm" label={t("field.confirm")} autoComplete="new-password" placeholder={t("field.confirmPlaceholder")} error={errors.confirm} />
        <SubmitButton pending={pending} pendingText={t("signUp.pending")}>{t("signUp.submit")}</SubmitButton>
      </form>
      <Divider />
      <GoogleButton errorPath="/sign-up" enabled={googleEnabled} onError={setAlert} />
      <p className="text-center text-[13.5px] text-[#A0A0B8]">
        {t("signUp.haveAccount")} <Link href="/sign-in" className={linkCls}>{t("signUp.signIn")}</Link>
      </p>
    </div>
  );
}
