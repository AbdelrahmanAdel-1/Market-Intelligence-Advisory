import { z } from "zod";

/** Field rules shared by the forms (client) and the auth server, so both give the same messages. */
export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 128;
export const NAME_MAX = 60;
export const TEXT_MAX = 80;

export const email = z.string().trim().min(1, "Enter your email address.").email("Enter a valid email address, such as you@example.com.");
export const password = z.string().min(PASSWORD_MIN, `Use at least ${PASSWORD_MIN} characters.`).max(PASSWORD_MAX, `Use at most ${PASSWORD_MAX} characters.`);
export const name = z.string().trim().min(2, "Enter your full name.").max(NAME_MAX, `Use at most ${NAME_MAX} characters.`);

export const signInSchema = z.object({ email, password: z.string().min(1, "Enter your password.") });

export const signUpSchema = z
  .object({ name, email, password, confirm: z.string().min(1, "Confirm your password.") })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "The passwords don't match." });

export const profileSchema = z.object({
  name,
  jobTitle: z.string().trim().max(NAME_MAX, `Use at most ${NAME_MAX} characters.`),
  organisation: z.string().trim().max(TEXT_MAX, `Use at most ${TEXT_MAX} characters.`),
});

export type FieldErrors<K extends string> = Partial<Record<K, string>>;

/** First message per field, for showing under each input. */
export function fieldErrors<K extends string>(error: z.ZodError): FieldErrors<K> {
  const out: FieldErrors<K> = {};
  for (const issue of error.issues) {
    const key = issue.path[0] as K;
    out[key] ??= issue.message;
  }
  return out;
}
