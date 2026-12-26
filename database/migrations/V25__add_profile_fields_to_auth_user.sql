-- Profile details users can edit in Settings (Better Auth additional user fields).
ALTER TABLE "user" ADD COLUMN "jobTitle" text;
ALTER TABLE "user" ADD COLUMN "organisation" text;
