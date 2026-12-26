"use client";

import { inferAdditionalFields } from "better-auth/client/plugins";
import { createAuthClient } from "better-auth/react";
import type { auth } from "./server";

/** Browser side of Better Auth. Same origin, so no base URL is needed. */
export const authClient = createAuthClient({ plugins: [inferAdditionalFields<typeof auth>()] });
