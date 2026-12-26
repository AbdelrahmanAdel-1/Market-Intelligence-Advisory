import "server-only";
import { betterAuth } from "better-auth";
import { APIError } from "better-auth/api";
import { nextCookies } from "better-auth/next-js";
import { Pool } from "pg";
import { NAME_MAX, PASSWORD_MAX, PASSWORD_MIN, TEXT_MAX } from "./rules";

/**
 * Real authentication (Better Auth): email + password and Google, users and sessions in the project
 * PostgreSQL. The tables come from Flyway (database/migrations/V24); Better Auth never changes the schema.
 */
const pool = new Pool({ connectionString: process.env.DATABASE_URL, max: 5 });

export const googleConfigured = Boolean(process.env.GOOGLE_CLIENT_ID && process.env.GOOGLE_CLIENT_SECRET);

/** Server-side check of the fields the forms also check, so a request that skips the form gets the same rules. */
function checkProfile(data: { name?: unknown; jobTitle?: unknown; organisation?: unknown }) {
  const tooLong = (v: unknown, max: number) => typeof v === "string" && v.trim().length > max;
  if (data.name !== undefined && (typeof data.name !== "string" || data.name.trim().length < 2 || data.name.trim().length > NAME_MAX)) {
    throw new APIError("BAD_REQUEST", { message: "Enter your full name (2 to 60 characters)." });
  }
  if (tooLong(data.jobTitle, NAME_MAX) || tooLong(data.organisation, TEXT_MAX)) {
    throw new APIError("BAD_REQUEST", { message: "Job title or organisation is too long." });
  }
}

const trim = (v: unknown) => (typeof v === "string" ? v.trim() : v);

export const auth = betterAuth({
  appName: "Market Intelligence & Advisory",
  baseURL: process.env.BETTER_AUTH_URL,
  secret: process.env.BETTER_AUTH_SECRET,
  database: pool,
  emailAndPassword: {
    enabled: true,
    minPasswordLength: PASSWORD_MIN,
    maxPasswordLength: PASSWORD_MAX,
    autoSignIn: true,
  },
  socialProviders: googleConfigured
    ? {
        google: {
          clientId: process.env.GOOGLE_CLIENT_ID as string,
          clientSecret: process.env.GOOGLE_CLIENT_SECRET as string,
          prompt: "select_account",
        },
      }
    : {},
  account: {
    accountLinking: {
      // Google links into an existing account only when Google says the email is verified (Google is
      // deliberately not "trusted") AND the local user's email is verified too: the library default
      // (requireLocalEmailVerified). Password sign-ups here are not verified, so they are never merged.
      enabled: true,
      trustedProviders: [],
    },
  },
  user: {
    additionalFields: {
      // Columns from V25. Editable by the user in Settings.
      jobTitle: { type: "string", required: false, input: true },
      organisation: { type: "string", required: false, input: true },
    },
  },
  databaseHooks: {
    user: {
      create: {
        before: async (user) => {
          checkProfile(user);
          return { data: { ...user, name: trim(user.name) as string } };
        },
      },
      update: {
        before: async (user) => {
          checkProfile(user);
          return { data: { ...user, ...(user.name !== undefined && { name: trim(user.name) as string }), ...(user.jobTitle !== undefined && { jobTitle: trim(user.jobTitle) }), ...(user.organisation !== undefined && { organisation: trim(user.organisation) }) } };
        },
      },
    },
  },
  session: {
    expiresIn: 60 * 60 * 24 * 7,
    updateAge: 60 * 60 * 24,
  },
  advanced: {
    useSecureCookies: process.env.NODE_ENV === "production",
  },
  plugins: [nextCookies()],
});

export type Session = typeof auth.$Infer.Session;
