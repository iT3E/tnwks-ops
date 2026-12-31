-- A copy of each table before the clean-up, in the schema "before".
create schema before;
do $body$
declare t text;
begin
  for t in select tablename from pg_tables where schemaname = 'public' loop
    execute format('create table before.%I as table public.%I', t, t);
  end loop;
end $body$;
