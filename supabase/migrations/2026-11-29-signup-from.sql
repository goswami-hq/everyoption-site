-- ai-hq job platform-launch-0016 (his yes, chat 2026-11-29): the optional ?from= tag kept through sign-up, for counting
-- only (it grants nothing). A short lowercase word, never free text; null when no tag came in. The site writes the
-- column only when a tag came in, so sign-ups keep working on a database that has not had this change yet.
-- Read by ai-hq scripts/new_signups.py (the daily list of new partial sign-ups). Same as supabase/schema.sql.
alter table accounts add column if not exists signup_from text;
alter table accounts drop constraint if exists accounts_signup_from_check;
alter table accounts add constraint accounts_signup_from_check check (signup_from ~ '^[a-z]{2,20}$');
