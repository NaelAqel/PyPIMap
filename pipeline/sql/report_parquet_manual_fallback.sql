-- {year}: target period year
-- {month}: target period month
-- {cwd}: repo root for DuckDB temp files

set memory_limit = '1GB';
set threads = 1;
set preserve_insertion_order = false;
set temp_directory = '{cwd}/pipeline/staging/duckdb_tmp';
set timezone = 'UTC';

-- Active current: latest active package snapshot at period end
create or replace temp table active_current as
with candidates as (
    select
        normalized_name
        ,upload_date
        ,inserted_at
        ,version
        ,is_active_package
        ,lower(version) as v
    from '{cwd}/pipeline/staging/raw_data/**/*.parquet'
    -- to get all data before current target
    where year < {year} or (year = {year} and month <= '{month}')
),
winners as (
    select
        normalized_name
        ,upload_date
        ,inserted_at
        ,version
        ,is_active_package
    from candidates
    qualify row_number() over (
        partition by normalized_name
        order by
            case
                when regexp_matches(v, '(?:^|[.\-_]|[0-9])(a|b|rc|alpha|beta|c|pre|preview)[0-9]*')
                  or regexp_matches(v, '(?:^|[.\-_])dev')
                then 1 else 0
            end asc,
            coalesce(try_cast(regexp_extract(v, '^([0-9]+)!', 1) as int), 0) desc,
            coalesce(try_cast(split_part(regexp_extract(v,
                '^(?:[0-9]+!)?([0-9]+(?:\.[0-9]+)*)', 1), '.', 1) as int), 0) desc,
            coalesce(try_cast(split_part(regexp_extract(v,
                '^(?:[0-9]+!)?([0-9]+(?:\.[0-9]+)*)', 1), '.', 2) as int), 0) desc,
            coalesce(try_cast(split_part(regexp_extract(v,
                '^(?:[0-9]+!)?([0-9]+(?:\.[0-9]+)*)', 1), '.', 3) as int), 0) desc,
            coalesce(try_cast(split_part(regexp_extract(v,
                '^(?:[0-9]+!)?([0-9]+(?:\.[0-9]+)*)', 1), '.', 4) as int), 0) desc,
            coalesce(try_cast(split_part(regexp_extract(v,
                '^(?:[0-9]+!)?([0-9]+(?:\.[0-9]+)*)', 1), '.', 5) as int), 0) desc,
            coalesce(try_cast(split_part(regexp_extract(v,
                '^(?:[0-9]+!)?([0-9]+(?:\.[0-9]+)*)', 1), '.', 6) as int), 0) desc,
            coalesce(try_cast(split_part(regexp_extract(v,
                '^(?:[0-9]+!)?([0-9]+(?:\.[0-9]+)*)', 1), '.', 7) as int), 0) desc,
            coalesce(try_cast(split_part(regexp_extract(v,
                '^(?:[0-9]+!)?([0-9]+(?:\.[0-9]+)*)', 1), '.', 8) as int), 0) desc,
            case
                when regexp_matches(v, '(?:^|[.\-_]|[0-9])(rc|c|pre|preview)[0-9]*') then 3
                when regexp_matches(v, '(?:^|[.\-_]|[0-9])(b|beta)[0-9]*') then 2
                when regexp_matches(v, '(?:^|[.\-_]|[0-9])(a|alpha)[0-9]*') then 1
                else 4
            end desc,
            coalesce(try_cast(regexp_extract(v,
                '(?:^|[.\-_]|[0-9])(?:a|b|rc|alpha|beta|c|pre|preview)\.?([0-9]+)', 1) as int), 0) desc,
            case when regexp_matches(v, '(?:^|[.\-_])post') then 1 else 0 end desc,
            coalesce(try_cast(regexp_extract(v,
                '(?:^|[.\-_])post\.?([0-9]+)', 1) as int), 0) desc,
            case when regexp_matches(v, '(?:^|[.\-_])dev') then 0 else 1 end desc,
            coalesce(try_cast(regexp_extract(v,
                '(?:^|[.\-_])dev\.?([0-9]+)', 1) as int), 0) desc,
            upload_date desc,
            inserted_at desc
    ) = 1
),
latest_keys as (
    select
        normalized_name
        ,upload_date
        ,inserted_at
        ,version
    from winners
    where is_active_package
)
select distinct
    r.normalized_name
    ,r.author
    ,r.source_url
    ,r.requires_dist
from '{cwd}/pipeline/staging/raw_data/**/*.parquet' r
join latest_keys k
    on r.normalized_name = k.normalized_name and r.upload_date = k.upload_date
    and r.inserted_at = k.inserted_at and r.version = k.version
where r.year < {year} or (r.year = {year} and r.month <= '{month}');


-- Current edges: core and optional dependency edges
create or replace temp table edges_current as
with extracted as (
    select
        normalized_name as dependent
        ,regexp_extract(unnest(requires_dist), '^([a-zA-Z0-9._-]+)', 1) as dependency
        ,regexp_extract(unnest(requires_dist), 'extra == ["'']([^"'' ]+)["'']', 1) as extra_name
    from active_current
    where requires_dist is not null
),
raw_edges as (
    select distinct
        dependent
        ,lower(regexp_replace(dependency, '[-._]+', '-', 'g')) as depends_on
        ,(extra_name is null or extra_name = '') as is_core
    from extracted
)
select
    r.dependent
    ,r.depends_on
    ,r.is_core
from raw_edges r
join active_current p on p.normalized_name = r.depends_on;


-- Summary: active packages, core links, source URL percent
select
    (select count(*) from active_current) as active_current
    ,(select count(*) from edges_current where is_core) as core_links_current
    ,(
        select round(
            100.0 * count(*) filter (
                where source_url is not null and trim(source_url) <> ''
            ) / count(*),
            1
        )
        from active_current
    ) as source_pct;


-- Top 10: most depended on packages
select
    depends_on as normalized_name
    ,count(distinct case when is_core then dependent end) as core_count
    ,count(distinct case when not is_core then dependent end) as optional_count
from edges_current
group by 1
order by core_count desc, normalized_name asc
limit 10;


-- Active packages: current names and authors
select
    normalized_name
    ,trim(author) as author
from active_current;


drop table if exists edges_current;
drop table if exists active_current;
