-- Summary: active packages, core links, source URL percent
select
    count(*) active_current
    ,sum(c.depends_on_core_counts) core_links_current
    ,round(
        100.0 * count(*) filter (
            where m.source_url is not null and trim(m.source_url) <> ''
        ) / nullif(count(*), 0),
        1
    ) as source_pct
from pypi.metadata m
left join pypi.package_connections c using (id)
where m.is_active_package;


-- Top 10: most depended on packages
select
    m.normalized_name
    ,c.used_by_core_counts as core_count
    ,c.used_by_optional_counts as optional_count
from pypi.metadata m
join pypi.package_connections c using (id)
where m.is_active_package
order by core_count desc, m.normalized_name asc
limit 10;


-- Active packages: current names and authors
select
    m.normalized_name
    ,trim(m.author) as author
from pypi.metadata m
where m.is_active_package;
