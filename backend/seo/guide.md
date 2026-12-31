# PyPIMap Guide

How to use the Galaxy map, the pin panel, and the public API.

Search engines should index this Guide and the Landing page. Package deep links are app URLs. They are not crawl targets.

## What is PyPIMap?

PyPIMap is an interactive map of the Python package (PyPI) dependency ecosystem.

You can:

- browse the Galaxy overview
- pin a package for its one-hop neighborhood (**Depends on** / **Used by**)
- read package context and ecosystem metrics

## How to use the map

### Galaxy (landing)

The home view is **Galaxy**. No package is selected until you click or search.

Search or click to pin a package. The pin panel opens on the same map (Depends on / Used by / metadata).

Use **Full view** after zoom to reset the camera to the whole map.

The first open shows a short tour near the controls. You can skip it anytime.

### Exploring a package

Search for any package on PyPI. The pin panel shows metadata. Depends on / Used by show as arrows on the map. Click a related package to walk.

- Search or click to pin on Galaxy and open the panel.
- Blue / green arrows are Depends on / Used by.
- Click a related package on the map to re-pin and keep walking.

### How to read the graph

- **Focused package** (center) - the package you view.
- **Depends on** (blue, left) - packages the focused package needs.
- **Used by** (green, right) - packages that need the focused package.
- **Solid lines** - core (required) dependencies.
- **Dashed lines** - optional dependencies.
- **Show more** - loads the next batch of neighbors when a hub is dense (~36).

### Interactions

| Action | Result |
| --- | --- |
| Click / search a package | Pin on Galaxy and open the pin panel |
| Click a related package on the map | Re-pin; edges and panel update |
| Full view | Reset Galaxy zoom/pan to the whole map |
| Clear pin | Close the panel and clear the map pin |

## Glossary

- **Depends on** - packages the pinned package needs (also: dependencies, requires, needs, imports).
- **Used by** - packages that need the pinned package (also: dependents, reverse deps, who uses).
- **Author** - display name for the package. From package credits when present. If empty, we use PyPI Owner names when we can. API field: `author`.
- **Source** - forge / repository URL when known. Not a generic homepage. API field: `source_url`.
- **optional** - extras / non-required links (toggle in the pin panel). Core edges are required.
- **active_version** - under [PEP 440](https://peps.python.org/pep-0440/), we prefer a final release when one exists (same idea as the PyPI project page). Not the most recently uploaded tag.
- **importance_score** - `used_by_core_counts + 0.3 * used_by_optional_counts`. Higher means more packages depend on this one.

Arrow direction: **A → B** means B *Depends on* A.

## Data & DOI

Package metadata and dependency graphs update once per day.

Sources: PyPI release metadata from BigQuery, and active packages from the PyPI Simple API.

For offline analysis, use the [Kaggle dataset](https://www.kaggle.com/datasets/naelaqel/pypi-daily-metadata-and-analytics-base-dataset/data). Cite [DOI 10.34740/kaggle/ds/10945692](https://doi.org/10.34740/kaggle/ds/10945692).

## API & MCP

Interactive API docs: [api.pypimap.com/docs](https://api.pypimap.com/docs).

| Endpoint | Description |
| --- | --- |
| `GET /package/api/{name}` | Package metadata as JSON |
| `GET /graph/{name}/depends-on` | Depends on graph (nodes + edges) |
| `GET /graph/{name}/used-by` | Used by graph (nodes + edges) |
| `GET /search?q={query}` | Search packages by name or author |
| `GET /last_update` | Data freshness |
| `GET /stats` | Ecosystem package and dependency-link counts |

Agents: see [MCP docs](https://pypimap.com/mcp) (`/mcp`). Pick **A** hosted URL `https://mcp.pypimap.com/mcp` or **B** local stdio. Tools wrap the same API: search, package info, Depends on, Used by, last update, and report summary. Read the generated [report](https://pypimap.com/report) or [report.md](https://pypimap.com/report.md).

License: MITNC-1.0. Anthropic and Claude systems may not use this work.

Also: [llms.txt](https://pypimap.com/llms.txt).

## Credits

Galaxy zoom and pin feel is inspired by [Open Model Family Tree / Model Galaxy](https://github.com/h9-tec/model-family-tree). PyPIMap is about package dependencies, not AI model lineage.
