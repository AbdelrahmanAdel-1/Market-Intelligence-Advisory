"use client";

import { useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { authClient } from "@/lib/auth/client";
import { oauthError } from "@/lib/auth/oauth-errors";
import { fieldErrors, signInSchema, signUpSchema, type FieldErrors } from "@/lib/auth/rules";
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

function serverMessage(status: number | undefined, fallback: string) {
  if (status === 429) return "Too many attempts. Wait a minute, then try again.";
  if (!status || status >= 500) return "We couldn't reach the server. Check your connection and try again.";
  return fallback;
}

export function SignInForm({ googleEnabled }: Props) {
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
      setErrors(fieldErrors(parsed.error));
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
    setAlert(error.status === 401 || error.code === "INVALID_EMAIL_OR_PASSWORD" || error.code === "INVALID_EMAIL" ? "Wrong email or password." : serverMessage(error.status, error.message ?? "Sign-in failed. Try again."));
  };

  return (
    <div className="grid gap-6">
      <h1 className="text-[30px] leading-tight font-semibold tracking-[-0.02em] text-white">Sign in</h1>
      <form onSubmit={submit} noValidate className="grid gap-4" aria-describedby="signin-alert">
        <div id="signin-alert"><FormAlert>{alert || (touched ? "" : urlError) || undefined}</FormAlert></div>
        <Field id="email" label="Email" type="email" autoComplete="email" inputMode="email" spellCheck={false} placeholder="you@example.com" error={errors.email} autoFocus />
        <PasswordField id="password" label="Password" autoComplete="current-password" placeholder="Your password" error={errors.password} />
        <SubmitButton pending={pending} pendingText="Signing in…">Sign in</SubmitButton>
      </form>
      <Divider />
      <GoogleButton errorPath="/sign-in" enabled={googleEnabled} onError={setAlert} />
      <p className="text-center text-[13.5px] text-[#A0A0B8]">
        New here? <Link href="/sign-up" className={linkCls}>Create an account</Link>
      </p>
    </div>
  );
}

type SignUpField = "name" | "email" | "password" | "confirm";

export function SignUpForm({ googleEnabled }: Props) {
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
      setErrors(fieldErrors(parsed.error));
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
    if (code.startsWith("USER_ALREADY_EXISTS") || error.status === 422) setErrors({ email: "An account with this email already exists. Sign in instead." });
    else if (code === "INVALID_EMAIL") setErrors({ email: "Enter a valid email address, such as you@example.com." });
    else if (code === "PASSWORD_TOO_SHORT" || code === "PASSWORD_TOO_LONG") setErrors({ password: "Use 8 to 128 characters." });
    else if (error.status === 400 && error.message) setAlert(error.message);
    else setAlert(serverMessage(error.status, "We couldn't create your account. Try again."));
  };

  return (
    <div className="grid gap-6">
      <h1 className="text-[30px] leading-tight font-semibold tracking-[-0.02em] text-white">Create your account</h1>
      <form onSubmit={submit} noValidate className="grid gap-4" aria-describedby="signup-alert">
        <div id="signup-alert"><FormAlert>{alert || (touched ? "" : urlError) || undefined}</FormAlert></div>
        <Field id="name" label="Full name" autoComplete="name" placeholder="Your name" error={errors.name} autoFocus />
        <Field id="email" label="Email" type="email" autoComplete="email" inputMode="email" spellCheck={false} placeholder="you@example.com" error={errors.email} />
        <PasswordField id="password" label="Password" autoComplete="new-password" placeholder="At least 8 characters" error={errors.password} />
        <PasswordField id="confirm" label="Confirm password" autoComplete="new-password" placeholder="Type it again" error={errors.confirm} />
        <SubmitButton pending={pending} pendingText="Creating account…">Create account</SubmitButton>
      </form>
      <Divider />
      <GoogleButton errorPath="/sign-up" enabled={googleEnabled} onError={setAlert} />
      <p className="text-center text-[13.5px] text-[#A0A0B8]">
        Already have an account? <Link href="/sign-in" className={linkCls}>Sign in</Link>
      </p>
    </div>
  );
}
