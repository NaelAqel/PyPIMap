with base as (
    select distinct
        name                                                                                      package_name
        ,lower(regexp_replace(name, r'[-._]+', '-'))                                              normalized_name
        -- Credits Author: author, else name before '<' in author_email (to match pypi)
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
             order by upload_time rows between unbounded preceding and unbounded following)       author
        -- Source: well-known source labels, else forge project_urls, else forge home_page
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
        ,last_value(case when array_length(requires_dist) > 0 then requires_dist end ignore 
          nulls) over (partition by lower(regexp_replace(name, r'[-._]+', '-')), version 
             order by upload_time rows between unbounded preceding and unbounded following)       requires_dist
        ,version                                                                                  
        ,min(upload_time) over(partition by lower(regexp_replace(name, r'[-._]+', '-')), version) upload_date
    from bigquery-public-data.pypi.distribution_metadata
        where upload_time >= '{start_date}' and upload_time < '{end_date}'
) 
select 
    package_name
    ,normalized_name
    ,author
    ,source_url
    ,requires_dist
    ,version
    ,upload_date
from base;
