-- Fast cutover: rename home_page → source_url (prod tables).
-- Run on the server BEFORE (or as) new API containers come up.
-- Idempotent if source_url already exists / home_page already gone.
-- Does not change row data. Soft fill is pg_soft_update_author_source.sql.

do $$
begin
    if exists (
        select 1
        from information_schema.columns
        where table_schema = 'pypi'
          and table_name = 'metadata'
          and column_name = 'home_page'
    ) then
        alter table pypi.metadata rename column home_page to source_url;
    end if;

    if exists (
        select 1
        from information_schema.columns
        where table_schema = 'pypi'
          and table_name = 'metadata_cdc'
          and column_name = 'home_page'
    ) then
        alter table pypi.metadata_cdc rename column home_page to source_url;
    end if;
end $$;
