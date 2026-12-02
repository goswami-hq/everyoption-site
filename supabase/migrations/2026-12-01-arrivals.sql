-- Home-page arrivals by source (ai-hq job platform-marketing-0046, his go 2026-12-01 22:53 CT): counts who reaches
-- the site from each social bio link and the printed office pad, on the doctor-contact taps' terms (his yes
-- 2026-11-21). Keep this and schema.sql in step. Safe to run twice.
-- One row per UTC day and source code, holding a count. Nothing about the visitor is stored: no internet address, no
-- cookie, no device detail, no time finer than the day. Only the fixed codes fit the check, so no stranger's text can
-- be stored. The per-connection limits live in rate_hits (hashed key, deleted within 2 days by eo_cleanup).
create table if not exists arrivals (
  day date not null,
  src text not null constraint arrivals_src_check check (src in ('ig', 'tt', 'yt', 'fb', 'x', 'pad-im1', 'card-im1')),
  n integer not null default 0,
  primary key (day, src)
);
alter table arrivals enable row level security;
alter table arrivals force row level security;
revoke all on arrivals from anon, authenticated;

-- One arrival: add 1 in one statement, so parallel arrivals cannot lose a count. The day is the server's UTC date.
create or replace function eo_arrival(p_src text) returns void language sql
security definer set search_path = public as $$
  insert into arrivals (day, src, n) values ((now() at time zone 'utc')::date, p_src, 1)
  on conflict (day, src) do update set n = arrivals.n + 1;
$$;
revoke all on function eo_arrival(text) from public, anon, authenticated;
