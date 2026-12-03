-- Historical patch: one row per (normalized_name, version).
-- Same Credits Author + Source rules as pipeline/sql/bigquery.sql (no date filter).
-- Output columns: normalized_name, version, author_bq, source_url

with base as (
    select distinct
        lower(regexp_replace(name, r'[-._]+', '-'))                                              normalized_name
        ,version
        ,last_value(
            coalesce(
                nullif(trim(author), ''),
                if(
                    strpos(author_email, '<') > 0,
                    nullif(trim(split(author_email, '<')[safe_offset(0)]), ''),
                    null
                )
            ) ignore nulls
        ) over
            (partition by lower(regexp_replace(name, r'[-._]+', '-')), version
             order by upload_time rows between unbounded preceding and unbounded following)       author_bq
        ,last_value(
            coalesce(
                (
                    select trim(split(u, ', ')[safe_offset(1)])
                    from unnest(project_urls) as u
                    where regexp_replace(lower(split(u, ', ')[safe_offset(0)]), r'[^a-z0-9]', '')
                          in ('source', 'repository', 'sourcecode', 'github')
                      and nullif(trim(split(u, ', ')[safe_offset(1)]), '') is not null
                    limit 1
                ),
                (
                    select trim(split(u, ', ')[safe_offset(1)])
                    from unnest(project_urls) as u
                    where regexp_contains(
                      ifnull(lower(net.host(trim(split(u, ', ')[safe_offset(1)]))), ''),
                      r'(^|\.)(github\.com|gitlab\.com|codeberg\.org|bitbucket\.org)$'
                    )
                    limit 1
                ),
                if(
                    regexp_contains(
                      ifnull(lower(net.host(home_page)), ''),
                      r'(^|\.)(github\.com|gitlab\.com|codeberg\.org|bitbucket\.org)$'
                    ),
                    home_page,
                    null
                )
            ) ignore nulls
        ) over
            (partition by lower(regexp_replace(name, r'[-._]+', '-')), version
             order by upload_time rows between unbounded preceding and unbounded following)       source_url
    from bigquery-public-data.pypi.distribution_metadata
)
select
    normalized_name
    ,version
    ,author_bq
    ,source_url
from base
where author_bq is not null
   or source_url is not null;
