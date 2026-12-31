/** Plain messages for the `?error=` codes Better Auth adds when a Google sign-in comes back unfinished. */
export function oauthError(code: string | string[] | undefined): string {
  const c = (Array.isArray(code) ? code[0] : code)?.toLowerCase();
  if (!c) return "";
  if (c === "access_denied") return "Google sign-in was cancelled. You can try again, or use your email and password.";
  if (c === "account not linked" || c === "account_not_linked" || c === "unable_to_link_account")
    return "This email already has an account with a password. Sign in with your password instead.";
  if (c === "oauth_provider_not_found") return "Google sign-in isn't set up on this server yet. Use your email and password for now.";
  return "Google sign-in didn't finish. Please try again.";
}
