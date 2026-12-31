-- Each table of public against its copy in "before": counts, column names and
-- row IDs only.
create or replace function before.diff() returns setof text language plpgsql as $body$
declare
  t text; has_id boolean; has_del boolean; n0 bigint; n1 bigint;
  added bigint; removed bigint; changed bigint; cols text; ids text; dels bigint;
  compared int := 0; same int := 0;
begin
  for t in select tablename from pg_tables where schemaname = 'before' order by 1 loop
    compared := compared + 1;
    select coalesce(bool_or(column_name = 'id'), false), coalesce(bool_or(column_name = 'deleted_at'), false)
      into has_id, has_del
      from information_schema.columns where table_schema = 'before' and table_name = t;
    execute format('select (select count(*) from before.%1$I), (select count(*) from public.%1$I)', t) into n0, n1;
    cols := null; ids := null; dels := 0;
    if has_id then
      -- updated_at alone is not a change.
      execute format($q$
        with a as (select id, to_jsonb(x) - 'updated_at' j from public.%1$I x),
             b as (select id, to_jsonb(x) - 'updated_at' j from before.%1$I x)
        select (select count(*) from a where not exists (select 1 from b where b.id = a.id)),
               (select count(*) from b where not exists (select 1 from a where a.id = b.id)),
               (select count(*) from a join b using (id) where a.j is distinct from b.j),
               (select string_agg(k || '=' || n, ',' order by k) from (
                  select e.key k, count(*) n from a join b using (id)
                    cross join lateral jsonb_each(a.j) e
                   where e.value is distinct from b.j -> e.key group by 1) z)
      $q$, t) into added, removed, changed, cols;
    else
      execute format($q$
        select (select count(*) from (select to_jsonb(x) from public.%1$I x except all select to_jsonb(x) from before.%1$I x) y),
               (select count(*) from (select to_jsonb(x) from before.%1$I x except all select to_jsonb(x) from public.%1$I x) y), 0
      $q$, t) into added, removed, changed;
    end if;
    if has_id and has_del then
      execute format($q$
        select count(*), string_agg(id::text, ',' order by id) filter (where rn <= 40) from (
          select a.id, row_number() over (order by a.id) rn from public.%1$I a join before.%1$I b on a.id = b.id
           where a.deleted_at is not null and b.deleted_at is null) z
      $q$, t) into dels, ids;
    end if;
    if added + removed + changed = 0 then
      same := same + 1;
    else
      return next format('table=%s rows=%s->%s added=%s removed=%s changed=%s columns=%s soft-deleted=%s ids=%s',
        t, n0, n1, added, removed, changed, coalesce(cols, '-'), dels, coalesce(ids, '-'));
    end if;
  end loop;
  return next format('compared=%s unchanged=%s', compared, same);
end $body$;
select 'diff ' || d from before.diff() d;

-- The balance of an account, as the sum of its live transactions.
with s as (select t.account_id, sum(t.amount) v from before.transactions t
             join before.transaction_journals j on j.id = t.transaction_journal_id
            where t.deleted_at is null and j.deleted_at is null group by 1),
     n as (select t.account_id, sum(t.amount) v from public.transactions t
             join public.transaction_journals j on j.id = t.transaction_journal_id
            where t.deleted_at is null and j.deleted_at is null group by 1)
select 'diff accounts-with-transactions=' || count(*) || ' balance-changed='
       || count(*) filter (where coalesce(s.v, 0) <> coalesce(n.v, 0))
       || ' ids=' || coalesce(string_agg(account_id::text, ',' order by account_id)
                              filter (where coalesce(s.v, 0) <> coalesce(n.v, 0)), '-')
  from s full join n using (account_id);
