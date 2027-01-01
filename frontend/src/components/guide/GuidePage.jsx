import { useEffect } from "react";
import { useAppStore } from "../../store/appStore";

const DOI_URL = "https://doi.org/10.34740/kaggle/ds/10945692";
const KAGGLE_URL =
  "https://www.kaggle.com/datasets/naelaqel/pypi-daily-metadata-and-analytics-base-dataset/data";
const HOSTED_MCP = "https://mcp.pypimap.com/mcp";
const API_DOCS = "https://api.pypimap.com/docs";

/**
 * @param {{ embedded?: boolean }} props
 * embedded=true when rendered inside AppShell (no standalone document shell).
 */
function GuidePage({ embedded = false }) {
  const setActiveView = useAppStore((s) => s.setActiveView);
  const pinOnGalaxy = useAppStore((s) => s.pinOnGalaxy);

  useEffect(() => {
    if (embedded) return undefined;
    const guideTitle = "Guide | PyPIMap - Depends on, Used by, and API";
    const guideDesc =
      "Learn how to use PyPIMap: Galaxy overview, pin panel Depends on / Used by, glossary (Author, Source, core vs optional, active_version), dataset DOI, and MCP/API pointers.";
    document.title = guideTitle;
    const metaDesc = document.querySelector('meta[name="description"]');
    const canonical = document.querySelector('link[rel="canonical"]');
    const originalDesc = metaDesc ? metaDesc.getAttribute("content") : null;
    const originalCanonical = canonical
      ? canonical.getAttribute("href")
      : null;
    if (metaDesc) metaDesc.setAttribute("content", guideDesc);
    if (canonical) canonical.setAttribute("href", "https://pypimap.com/guide");
    return () => {
      document.title =
        "PyPIMap | PyPI dependency graph - Depends on & Used by";
      if (metaDesc && originalDesc)
        metaDesc.setAttribute("content", originalDesc);
      if (canonical && originalCanonical)
        canonical.setAttribute("href", originalCanonical);
    };
  }, [embedded]);

  return (
    <div
      className={
        embedded
          ? "text-text px-6 py-10"
          : "min-h-screen bg-bg text-text px-6 py-12"
      }
    >
      <article className="max-w-3xl mx-auto space-y-10">
        <div>
          <h1 className="text-3xl font-bold text-text font-display">PyPIMap Guide</h1>
          <p className="text-text leading-relaxed mt-3">
            How to read the Galaxy map, use the pin panel, and call the public
            API. Search engines should index this Guide and the Landing page;
            package deep links are app URLs (not crawl targets).
          </p>
        </div>

        <section>
          <h2 className="text-xl font-semibold text-text mb-2 font-display">
            What is PyPIMap?
          </h2>
          <p className="text-text leading-relaxed">
            PyPIMap is an interactive map of the Python package (PyPI)
            dependency ecosystem. Browse the Galaxy overview, pin a package for
            its one-hop neighborhood (
            <strong className="text-text">Depends on</strong> /{" "}
            <strong className="text-text">Used by</strong>), and read package
            context with honest ecosystem metrics.
          </p>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-text mb-2 font-display">
            Galaxy (landing)
          </h2>
          <p className="text-text leading-relaxed">
            The home view is <strong className="text-text">Galaxy</strong>: an
            overview of many packages with <em>no package selected</em> until
            you click or search. Search or click pins a package and opens its
            pin panel (Depends on / Used by / metadata) on the same map. Use{" "}
            <em>Full view</em> after zooming to reset the camera to the whole
            map. First open shows a short tour near the controls (you can skip
            it anytime).
          </p>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-text mb-2 font-display">
            Exploring a package
          </h2>
          <p className="text-text leading-relaxed mb-3">
            Start by searching for any package on PyPI. The pin panel shows
            metadata; Depends on / Used by appear as arrows on the map. Click a
            related package on the map to walk.
          </p>
          <ul className="list-disc list-inside text-text space-y-1">
            <li>Search or click to pin on Galaxy and open the panel.</li>
            <li>Blue / green arrows on the map are Depends on / Used by.</li>
            <li>Click a related package on the map to re-pin and keep walking.</li>
          </ul>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-text mb-2 font-display">Glossary</h2>
          <ul className="list-disc list-inside text-text space-y-1">
            <li>
              <strong className="text-text">Depends on</strong> - packages the
              pinned package needs (also: dependencies, requires, needs,
              imports).
            </li>
            <li>
              <strong className="text-text">Used by</strong> - packages that
              need the pinned package (also: dependents, reverse deps, who
              uses).
            </li>
            <li>
              <strong className="text-text">Author</strong> - display name for
              the package. From package credits when present. If empty, we use
              PyPI Owner names when we can. API field:{" "}
              <code className="text-text text-sm">author</code>.
            </li>
            <li>
              <strong className="text-text">Source</strong> - forge / repository
              URL when known. Not a generic homepage. API field:{" "}
              <code className="text-text text-sm">source_url</code>.
            </li>
            <li>
              <strong className="text-text">optional</strong> - extras / non-
              required relationships (toggle in the pin panel); core edges are
              required.
            </li>
            <li>
              <strong className="text-text">active_version</strong> - under{" "}
              <a
                href="https://peps.python.org/pep-0440/"
                target="_blank"
                rel="noopener noreferrer"
                className="text-accent underline"
              >
                PEP 440
              </a>
              , preferring a final release when one exists (same idea as the
              PyPI project page), not the most recently uploaded tag.
            </li>
            <li>
              <strong className="text-text">importance_score</strong> -{" "}
              <code className="text-text text-sm">
                used_by_core_counts + 0.3 * used_by_optional_counts
              </code>
              . Higher means more packages depend on this one.
            </li>
          </ul>
          <p className="text-text leading-relaxed mt-3">
            Arrow direction: <strong className="text-text">A → B</strong> means
            B <em>Depends on</em> A.
          </p>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-text mb-2 font-display">
            How to read the graph
          </h2>
          <ul className="list-disc list-inside text-text space-y-1">
            <li>
              <strong className="text-text">Focused package</strong> (center) -
              the package you are viewing.
            </li>
            <li>
              <strong className="text-text">Depends on</strong> (blue, left) -
              packages the focused package needs.
            </li>
            <li>
              <strong className="text-text">Used by</strong> (green, right) -
              packages that need the focused package.
            </li>
            <li>
              <strong className="text-text">Solid lines</strong> - core
              (required) dependencies.
            </li>
            <li>
              <strong className="text-text">Dashed lines</strong> - optional
              dependencies.
            </li>
            <li>
              <strong className="text-text">Show more</strong> - loads the next
              batch of neighbors when a hub is dense (~36).
            </li>
          </ul>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-text mb-2 font-display">
            Interactions
          </h2>
          <table className="w-full text-base text-left text-text border border-line rounded-lg overflow-hidden">
            <tbody>
              {[
                [
                  "Click / search a package",
                  "Pin on Galaxy and open the pin panel",
                ],
                [
                  "Click a related package on the map",
                  "Re-pin; edges and panel update",
                ],
                ["Full view", "Reset Galaxy zoom/pan to the whole map"],
                ["Clear pin", "Close the panel and clear the map pin"],
              ].map(([action, result]) => (
                <tr key={action} className="border-t border-line">
                  <td className="p-3 font-medium text-text">{action}</td>
                  <td className="p-3">{result}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-text mb-2 font-display">
            Data &amp; DOI
          </h2>
          <p className="text-text leading-relaxed">
            Package metadata and dependency graphs update once daily via an
            automated ETL pipeline (PyPI release metadata from BigQuery and
            active packages from the PyPI Simple API).
          </p>
          <p className="text-muted mt-3">
            For offline analysis, the same daily dataset is on{" "}
            <a
              href={KAGGLE_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="text-accent underline"
            >
              Kaggle
            </a>
            . Cite{" "}
            <a
              href={DOI_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="text-accent underline"
            >
              DOI 10.34740/kaggle/ds/10945692
            </a>
            .
          </p>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-text mb-2 font-display">
            Developer / API &amp; MCP
          </h2>
          <p className="text-muted mb-3">
            Interactive API docs:{" "}
            <a
              href={API_DOCS}
              target="_blank"
              rel="noopener noreferrer"
              className="text-accent underline"
            >
              api.pypimap.com/docs
            </a>
            .
          </p>
          <table className="w-full text-base text-left text-text border border-line rounded-lg overflow-hidden">
            <tbody>
              {[
                ["GET /package/api/{name}", "Package metadata as JSON"],
                [
                  "GET /graph/{name}/depends-on",
                  "Depends on graph (nodes + edges)",
                ],
                [
                  "GET /graph/{name}/used-by",
                  "Used by graph (nodes + edges)",
                ],
                ["GET /search?q={query}", "Search packages by name or author"],
                ["GET /last_update", "Data freshness"],
                [
                  "GET /stats",
                  "Ecosystem package and dependency-link counts",
                ],
              ].map(([endpoint, desc]) => (
                <tr key={endpoint} className="border-t border-line">
                  <td className="p-3 font-mono text-sm text-accent">
                    {endpoint}
                  </td>
                  <td className="p-3">{desc}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-muted mt-3 leading-relaxed">
            Agents: see{" "}
            <button
              type="button"
              onClick={() => setActiveView("mcp")}
              className="text-accent underline hover:text-text"
            >
              MCP docs
            </button>{" "}
            (<code className="text-text text-sm">/mcp</code>) - pick{" "}
            <strong className="text-text">A</strong> hosted URL{" "}
            <code className="text-accent text-sm break-all">{HOSTED_MCP}</code>{" "}
            or <strong className="text-text">B</strong> local stdio. Tools
            wrap the same API - search, package info, Depends on, Used by, and
            last update.
          </p>
          <p className="text-muted mt-3 leading-relaxed">
            License: MITNC-1.0. Anthropic and Claude systems may not use this
            work.
          </p>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-text mb-2 font-display">Credits</h2>
          <p className="text-text leading-relaxed">
            Galaxy overview interaction is <em>inspired by</em>{" "}
            <a
              href="https://github.com/h9-tec/model-family-tree"
              target="_blank"
              rel="noopener noreferrer"
              className="text-accent underline"
            >
              Open Model Family Tree
            </a>{" "}
            (Model Galaxy). Different graph and layout - inspiration only.
          </p>
        </section>

        <p className="text-muted text-base pt-6 border-t border-line flex flex-wrap gap-4">
          <button
            type="button"
            onClick={() => setActiveView("galaxy")}
            className="text-accent underline hover:text-text"
          >
            ← Back to Galaxy
          </button>
          <button
            type="button"
            onClick={() => pinOnGalaxy("requests", "requests")}
            className="text-accent underline hover:text-text"
          >
            Try pinning requests →
          </button>
          <button
            type="button"
            onClick={() => setActiveView("mcp")}
            className="text-accent underline hover:text-text"
          >
            MCP docs →
          </button>
          <a
            href="https://github.com/naelaqel/pypimap/issues"
            target="_blank"
            rel="noopener noreferrer"
            className="text-accent underline"
          >
            Open an issue on GitHub
          </a>
        </p>
      </article>
    </div>
  );
}

export default GuidePage;
