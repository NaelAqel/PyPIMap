-- Soft historical fill for author + source_url.
-- Run manually on the server AFTER:
--   1) rewritten raw_data is on disk
--   2) pg_rename_home_page.sql
--   3) pypi.author_source_soft_fill is loaded (see README.md)
--
-- Rules:
--   - author: fill only when current value is null/blank
--   - source_url: set from fill (forge Source; may null out old homepage junk)
--   - do NOT touch updated_at or inserted_at
--   - no CDC "spam" beyond these column updates

begin;

update pypi.metadata as m
set
    author = case
        when nullif(trim(m.author), '') is null then nullif(trim(f.author), '')
        else m.author
    end
    ,source_url = f.source_url
from pypi.author_source_soft_fill as f
where m.normalized_name = f.normalized_name
  and m.active_version = f.version
  and (
        (nullif(trim(m.author), '') is null and nullif(trim(f.author), '') is not null)
     or m.source_url is distinct from f.source_url
  );

update pypi.metadata_cdc as c
set
    author = case
        when nullif(trim(c.author), '') is null then nullif(trim(f.author), '')
        else c.author
    end
    ,source_url = f.source_url
from pypi.author_source_soft_fill as f
where c.normalized_name = f.normalized_name
  and c.version = f.version
  and (
        (nullif(trim(c.author), '') is null and nullif(trim(f.author), '') is not null)
     or c.source_url is distinct from f.source_url
  );

drop table if exists pypi.author_source_soft_fill;

commit;
