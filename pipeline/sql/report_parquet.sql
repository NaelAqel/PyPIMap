-- {period_start}: first day of current period, UTC
-- {period_end}: first day after current period, UTC
-- {previous_period_start}: first day of previous period, UTC
-- {year}: target period year
-- {month}: target period month
-- {previous_year}: previous period year
-- {previous_month}: previous period month
-- {previous_start_year}: previous period start year
-- {previous_start_month}: previous period start month
-- {cwd}: repo root for DuckDB temp files

set memory_limit = '1GB';
set threads = 1;
set preserve_insertion_order = false;
set temp_directory = '{cwd}/pipeline/staging/duckdb_tmp';
set timezone = 'UTC';

-- Active previous: latest active package snapshot at previous period end
create or replace temp table active_previous as
with candidates as (
    select
        normalized_name
        ,upload_date
        ,inserted_at
        ,version
        ,is_active_package
        ,lower(version) as v
    from '{cwd}/pipeline/staging/raw_data/**/*.parquet'
    where year < {previous_year}
        or (year = {previous_year} and month <= '{previous_month}')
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
    ,r.requires_dist
from '{cwd}/pipeline/staging/raw_data/**/*.parquet' r
join latest_keys k
    on r.normalized_name = k.normalized_name and r.upload_date = k.upload_date
    and r.inserted_at = k.inserted_at and r.version = k.version
where r.year < {previous_year}
    or (r.year = {previous_year} and r.month <= '{previous_month}');


-- Period releases: distinct releases in current and previous periods
create or replace temp table period_releases as
select distinct
    normalized_name
    ,version
    ,upload_date
    ,case
        when upload_date >= timestamptz '{period_start}'
            and upload_date < timestamptz '{period_end}'
        then 'current'
        else 'previous'
    end as period_key
from '{cwd}/pipeline/staging/raw_data/**/*.parquet'
where (
        year > {previous_start_year}
        or (
            year = {previous_start_year}
            and month >= '{previous_start_month}'
        )
    )
    and (
        year < {year}
        or (
            year = {year} and month <= '{month}'
        )
    )
    and (
        (
            upload_date >= timestamptz '{period_start}'
            and upload_date < timestamptz '{period_end}'
        )
        or (
            upload_date >= timestamptz '{previous_period_start}'
            and upload_date < timestamptz '{period_start}'
        )
    );


-- First uploads: first upload date per package
create or replace temp table first_uploads as
select
    normalized_name
    ,min(upload_date) as first_upload
from '{cwd}/pipeline/staging/raw_data/**/*.parquet'
where year < {year}
    or (year = {year} and month <= '{month}')
group by 1;


-- Summary: previous active packages and previous core links
with edges_previous as (
    select
        r.dependent
        ,r.is_core
    from (
        select distinct
            dependent
            ,lower(regexp_replace(dependency, '[-._]+', '-', 'g')) as depends_on
            ,(extra_name is null or extra_name = '') as is_core
        from (
            select
                normalized_name as dependent
                ,regexp_extract(unnest(requires_dist), '^([a-zA-Z0-9._-]+)', 1) as dependency
                ,regexp_extract(unnest(requires_dist), 'extra == ["'']([^"'' ]+)["'']', 1) as extra_name
            from active_previous
            where requires_dist is not null
        ) e
    ) r
    join active_previous p on p.normalized_name = r.depends_on
)
select
    (select count(*) from active_previous) as active_previous
    ,(select count(*) from edges_previous where is_core) as core_links_previous;


-- New packages: first uploads in current and previous period
select
    count(*) filter (
        where first_upload >= timestamptz '{period_start}'
            and first_upload < timestamptz '{period_end}'
    ) as new_current
    ,count(*) filter (
        where first_upload >= timestamptz '{previous_period_start}'
        and first_upload < timestamptz '{period_start}'
    ) as new_previous
from first_uploads;


-- Releases: release and package counts per period
with current_totals as (
    select
        count(distinct (normalized_name, version)) as releases
        ,count(distinct normalized_name) as packages
    from period_releases
    where period_key = 'current'
),
previous_totals as (
    select
        count(distinct (normalized_name, version)) as releases
        ,count(distinct normalized_name) as packages
    from period_releases
    where period_key = 'previous'
)
select
    current_totals.releases as releases_current
    ,current_totals.packages as packages_current
    ,previous_totals.releases as releases_previous
    ,previous_totals.packages as packages_previous
from current_totals, previous_totals;


-- Active updated: active current packages with a current release
with released as (
    select distinct normalized_name
    from period_releases
    where period_key = 'current'
)
select
    count(*) filter (where rel.normalized_name is not null) as active_updated_current
    ,round(
        100.0 * count(*) filter (where rel.normalized_name is not null) / count(*),
        1
    ) as active_updated_pct
from active_current a
left join released rel using (normalized_name);


-- Top releases: top 10 active packages by current releases
select
    a.normalized_name
    ,count(distinct r.version) as releases
from period_releases r
join active_current a using (normalized_name)
where r.period_key = 'current'
group by 1
order by releases desc, a.normalized_name asc
limit 10;


-- Top authors: top 10 authors by current releases
select
    trim(a.author) as author
    ,count(distinct (r.normalized_name, r.version)) as releases
    ,count(distinct r.normalized_name) as packages
from period_releases r
join active_current a using (normalized_name)
where r.period_key = 'current'
    and a.author is not null
    and trim(a.author) <> ''
    and lower(trim(a.author)) not in ('your name', 'unknown', 'example author')
group by 1
order by releases desc, author asc
limit 10;


-- Monthly chart: releases and new packages per month to period end
with monthly_releases as (
    select
        cast(year(timezone('UTC', upload_date)) as integer) as year
        ,cast(month(timezone('UTC', upload_date)) as integer) as month
        ,count(distinct (normalized_name, version)) as releases
    from '{cwd}/pipeline/staging/raw_data/**/*.parquet'
    where
        (
            year < {year} or (year = {year} and month <= '{month}')
        )
        and upload_date < timestamptz '{period_end}'
    group by 1, 2
),
monthly_new as (
    select
        cast(year(timezone('UTC', first_upload)) as integer) as year
        ,cast(month(timezone('UTC', first_upload)) as integer) as month
        ,count(*) as new_packages
    from first_uploads
    where first_upload < timestamptz '{period_end}'
    group by 1, 2
)
select
    r.year
    ,r.month
    ,r.releases
    ,n.new_packages
from monthly_releases r
join monthly_new n using (year, month)
order by r.year, r.month;


drop table if exists first_uploads;
drop table if exists period_releases;
drop table if exists active_previous;
drop table if exists active_current;
