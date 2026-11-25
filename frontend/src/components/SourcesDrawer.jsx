import { useEffect, useRef } from "react";
import { Calculator } from "lucide-react";
import { Drawer } from "./Overlay";

const MATCH_LABEL = {
  exact: "exact match",
  keyword: "keyword",
  semantic: "meaning",
  fuzzy: "close spelling",
  computed: "computed",
};

function matchLabel(type) {
  return (type || "")
    .split("+")
    .map((t) => MATCH_LABEL[t] || t)
    .join(" + ");
}

export default function SourcesDrawer({ sources, focus, onClose }) {
  const refs = useRef({});

  useEffect(() => {
    refs.current[focus]?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [focus]);

  return (
    <Drawer title="Sources" subtitle="The exact records this answer was built from" onClose={onClose}>
      <div className="sources">
        {sources.map((s) => (
          <article
            key={`${s.index}-${s.chunk_id}`}
            ref={(el) => (refs.current[s.index] = el)}
            className={`source-card ${s.index === focus ? "focused" : ""}`}
          >
            <header>
              <span className="source-n">{s.index}</span>
              <div className="source-title">
                <strong>{s.document_filename}</strong>
                <span className="mono faint">{s.source_location}</span>
              </div>
              {s.match_type && <span className="badge">{matchLabel(s.match_type)}</span>}
            </header>

            {s.kind === "computed" ? (
              <p className="source-computed">
                <Calculator size={14} />
                <span>
                  Calculated {s.snippet} over the full sheet. The number comes from the data itself, not from the AI.
                </span>
              </p>
            ) : s.row_data && Object.keys(s.row_data).length ? (
              <dl className="kv">
                {Object.entries(s.row_data).map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd className="mono">{String(v)}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <blockquote className="passage">{s.snippet}</blockquote>
            )}
          </article>
        ))}
      </div>
    </Drawer>
  );
}
