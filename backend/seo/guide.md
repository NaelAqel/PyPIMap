# PyPIMap Guide

How to read the Galaxy map, use the pin panel, and call the public API. Search engines should index this Guide and the Landing page; package deep links are app URLs (not crawl targets).

## What is PyPIMap?

PyPIMap is an interactive map of the Python package (PyPI) dependency ecosystem. Browse the Galaxy overview, pin a package for its one-hop neighborhood (**Depends on** / **Used by**), and read package context with honest ecosystem metrics.

## How to use the map

### Galaxy (landing)

The home view is **Galaxy**: an overview of many packages with *no package selected* until you click or search. Search or click pins a package and opens its info panel (Depends on / Used by / metadata) on the same map. Use *Full view* after zooming to reset the camera to the whole map. First open shows a short tour near the controls (you can skip it anytime).

### Exploring a package

Start by searching for any package on PyPI. The pin panel shows metadata; Depends on / Used by appear as arrows on the map. Click a related package on the map to walk.

- Search or click to pin on Galaxy and open the panel.
- Blue / green arrows on the map are Depends on / Used by.
- Click a related package on the map to re-pin and keep walking.

### How to read the graph

- **Focused package** (center) - the package you are viewing.
- **Depends on** (blue, left) - packages the focused package needs.
- **Used by** (green, right) - packages that need the focused package.
- **Solid lines** - core (required) dependencies.
- **Dashed lines** - optional dependencies.
- **Show more** - loads the next batch of neighbors when a hub is dense (~36).

### Interactions

| Action | Result |
| --- | --- |
| Click / search a package | Pin on Galaxy and open the info panel |
| Click a related package on the map | Re-pin; edges and panel update |
| Full view | Reset Galaxy zoom/pan to the whole map |
| Clear pin | Close the panel and clear the map pin |

## Glossary

- **Depends on** - packages the pinned package needs (also: dependencies, requires, needs, imports).
- **Used by** - packages that need the pinned package (also: dependents, reverse deps, who uses).
- **Author** - display name for the package (Credits Author, with Owner fallback when Credits are empty). API field: `author`.
- **Source** - forge / repository URL when known (not a generic homepage). API field: `source_url`.
- **optional** - extras / non-required relationships (toggle in the pin panel); core edges are required.
- **active_version** - under [PEP 440](https://peps.python.org/pep-0440/), preferring a final release when one exists (same idea as the PyPI project page), not the most recently uploaded tag.

Arrow direction: **A → B** means B *Depends on* A.

## Data & DOI

Package metadata and dependency graphs update once daily via an automated ETL pipeline (PyPI release metadata from BigQuery and active packages from the PyPI Simple API).

For offline analysis, the same daily dataset is on [Kaggle](https://www.kaggle.com/datasets/naelaqel/pypi-daily-metadata-and-analytics-base-dataset/data). Cite [DOI 10.34740/kaggle/dsv/23192616](https://doi.org/10.34740/kaggle/dsv/23192616).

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

Agents: see [MCP docs](https://pypimap.com/mcp) (`/mcp`) - pick **A** hosted URL `https://mcp.pypimap.com/mcp` or **B** local stdio. Tools wrap the same API - search, package info, Depends on, Used by, and last update.

Also: [llms.txt](https://pypimap.com/llms.txt).
