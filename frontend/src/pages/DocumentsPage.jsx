import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, Eye, FileSpreadsheet, FileText, Lock, RotateCw, Search, Trash2, Upload, Users } from "lucide-react";
import { ConfirmModal, Drawer } from "../components/Overlay";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { api, errorMessage } from "../lib/api";
import { duration, fileSize, number, relativeTime } from "../lib/format";
import "./DocumentsPage.css";

const ACCEPT = ".pdf,.xlsx,.xls,.csv";
const STATUS = {
  pending: { label: "Queued", dot: "warn pulse" },
  processing: { label: "Indexing", dot: "warn pulse" },
  completed: { label: "Ready", dot: "good" },
  failed: { label: "Failed", dot: "bad" },
};

function TypeIcon({ type }) {
  return type === "pdf" ? <FileText size={16} /> : <FileSpreadsheet size={16} />;
}

function Preview({ doc, onClose }) {
  const [data, setData] = useState(null);
  const [offset, setOffset] = useState(0);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const limit = 50;

  useEffect(() => {
    const t = setTimeout(() => setQuery(q), 250);
    return () => clearTimeout(t);
  }, [q]);

  useEffect(() => setOffset(0), [query]);

  useEffect(() => {
    let cancelled = false;
    api
      .get(`/documents/${doc.id}/preview`, { params: { offset, limit, q: query || undefined } })
      .then(({ data }) => !cancelled && setData(data));
    return () => {
      cancelled = true;
    };
  }, [doc.id, offset, query]);

  const isSheet = doc.file_type !== "pdf";
  const columns = useMemo(() => {
    if (!isSheet || !data) return [];
    const fromMeta = Object.values(doc.doc_metadata?.sheets || {})[0]?.columns;
    return fromMeta?.length ? fromMeta : [...new Set(data.chunks.flatMap((c) => Object.keys(c.row_data)))];
  }, [isSheet, data, doc.doc_metadata]);
  const multiSheet = Object.keys(doc.doc_metadata?.sheets || {}).length > 1;

  const meta = isSheet
    ? `${number(doc.doc_metadata?.total_rows ?? doc.chunk_count)} rows · ${Object.keys(doc.doc_metadata?.sheets || {}).length || 1} sheet(s)`
    : `${doc.doc_metadata?.page_count ?? "?"} pages · ${number(doc.chunk_count)} passages`;

  return (
    <Drawer title={doc.filename} subtitle={`${meta} · indexed in ${duration(doc.processing_ms)}`} onClose={onClose} wide>
      <div className="preview-tools">
        <div className="search-input">
          <Search size={14} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find in this document" />
        </div>
        {data && (
          <span className="faint num" style={{ fontSize: "var(--text-xs)" }}>
            {data.total ? `${offset + 1}–${Math.min(offset + limit, data.total)} of ${number(data.total)}` : "No matches"}
          </span>
        )}
        <div style={{ display: "flex", gap: 6 }}>
          <button className="btn btn-sm" disabled={offset === 0} onClick={() => setOffset(offset - limit)}>
            Previous
          </button>
          <button
            className="btn btn-sm"
            disabled={!data || offset + limit >= data.total}
            onClick={() => setOffset(offset + limit)}
          >
            Next
          </button>
        </div>
      </div>

      {!data ? (
        <p className="faint">Loading…</p>
      ) : isSheet ? (
        <div className="table-wrap preview-table">
          <table className="table">
            <thead>
              <tr>
                <th>{multiSheet ? "Location" : "Row"}</th>
                {columns.map((c) => (
                  <th key={c}>{c}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.chunks.map((c) => (
                <tr key={c.id}>
                  <td className="mono faint" style={{ whiteSpace: "nowrap" }}>
                    {multiSheet ? c.source_location : c.source_location.replace(/^.*row /, "")}
                  </td>
                  {columns.map((col) => (
                    <td key={col} className="mono">
                      {c.row_data[col] ?? ""}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="passages">
          {data.chunks.map((c) => (
            <div key={c.id} className="passage-row">
              <span className="mono faint">{c.source_location}</span>
              <p>{c.content}</p>
            </div>
          ))}
        </div>
      )}
    </Drawer>
  );
}

export default function DocumentsPage() {
  const { isAdmin } = useAuth();
  const toast = useToast();
  const [docs, setDocs] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [scope, setScope] = useState("all");
  const [filter, setFilter] = useState("");
  const [shareNew, setShareNew] = useState(false);
  const [uploading, setUploading] = useState(null); // percent
  const [rejected, setRejected] = useState([]);
  const [dragging, setDragging] = useState(false);
  const [preview, setPreview] = useState(null);
  const [deleting, setDeleting] = useState(null);
  const inputRef = useRef(null);
  const dragDepth = useRef(0);

  const load = useCallback(async () => {
    const { data } = await api.get("/documents", { params: { scope } });
    setDocs(data.documents);
    setLoaded(true);
  }, [scope]);

  useEffect(() => {
    load().catch((err) => toast.error(errorMessage(err)));
  }, [load, toast]);

  // poll only while something is still being indexed
  const busy = docs.some((d) => d.status === "pending" || d.status === "processing");
  useEffect(() => {
    if (!busy) return undefined;
    const t = setInterval(() => load().catch(() => {}), 2500);
    return () => clearInterval(t);
  }, [busy, load]);

  async function upload(files) {
    if (!files?.length) return;
    setRejected([]);
    setUploading(0);
    const form = new FormData();
    Array.from(files).forEach((f) => form.append("files", f));
    try {
      const { data } = await api.post("/documents/upload", form, {
        params: { visibility: shareNew ? "shared" : "private" },
        onUploadProgress: (e) => e.total && setUploading(Math.round((e.loaded / e.total) * 100)),
      });
      setRejected(data.rejected);
      if (data.uploaded.length) {
        toast.success(`${data.uploaded.length} file${data.uploaded.length > 1 ? "s" : ""} uploaded. Indexing now.`);
      }
      await load();
    } catch (err) {
      toast.error(errorMessage(err, "Upload failed."));
    } finally {
      setUploading(null);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  async function setVisibility(doc, visibility) {
    setDocs((list) => list.map((d) => (d.id === doc.id ? { ...d, visibility } : d)));
    try {
      await api.patch(`/documents/${doc.id}`, { visibility });
    } catch (err) {
      toast.error(errorMessage(err));
      load();
    }
  }

  async function reprocess(doc) {
    try {
      await api.post(`/documents/${doc.id}/reprocess`);
      await load();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  async function confirmDelete() {
    const doc = deleting;
    setDeleting(null);
    try {
      await api.delete(`/documents/${doc.id}`);
      setDocs((list) => list.filter((d) => d.id !== doc.id));
      toast.success(`Deleted ${doc.filename}`);
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  const visible = docs.filter((d) => d.filename.toLowerCase().includes(filter.trim().toLowerCase()));
  const totals = docs.reduce(
    (acc, d) => ({ rows: acc.rows + (d.status === "completed" ? d.chunk_count : 0), ready: acc.ready + (d.status === "completed") }),
    { rows: 0, ready: 0 }
  );

  return (
    <div
      className="page"
      onDragEnter={(e) => {
        if (!e.dataTransfer.types.includes("Files")) return;
        dragDepth.current += 1;
        setDragging(true);
      }}
      onDragLeave={() => {
        dragDepth.current -= 1;
        if (dragDepth.current <= 0) setDragging(false);
      }}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        dragDepth.current = 0;
        setDragging(false);
        upload(e.dataTransfer.files);
      }}
    >
      <div className="page-head">
        <div>
          <h1>Documents</h1>
          <p>
            {totals.ready} ready · {number(totals.rows)} rows and passages indexed. Drop files anywhere on this page.
          </p>
        </div>
        <div className="upload-actions">
          <label className="share-toggle">
            <input type="checkbox" checked={shareNew} onChange={(e) => setShareNew(e.target.checked)} />
            Share new uploads with everyone
          </label>
          <button className="btn btn-primary" onClick={() => inputRef.current?.click()} disabled={uploading !== null}>
            <Upload size={15} /> {uploading !== null ? `Uploading ${uploading}%` : "Upload files"}
          </button>
          <input ref={inputRef} type="file" accept={ACCEPT} multiple hidden onChange={(e) => upload(e.target.files)} />
        </div>
      </div>

      {rejected.length > 0 && (
        <div className="form-error" style={{ marginBottom: 16, flexDirection: "column", gap: 4 }}>
          {rejected.map((r) => (
            <span key={r.filename}>
              <AlertCircle size={13} style={{ verticalAlign: -2 }} /> <strong>{r.filename}</strong>: {r.reason}
            </span>
          ))}
        </div>
      )}

      <div className="docs-toolbar">
        <div className="segmented" role="group" aria-label="Filter documents">
          {[
            ["all", isAdmin ? "Everything" : "All I can see"],
            ["mine", "Uploaded by me"],
            ["shared", "Shared"],
          ].map(([k, label]) => (
            <button key={k} aria-pressed={scope === k} onClick={() => setScope(k)}>
              {label}
            </button>
          ))}
        </div>
        <div className="search-input">
          <Search size={14} />
          <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter by name" />
        </div>
      </div>

      {loaded && docs.length === 0 ? (
        <button className="dropzone" onClick={() => inputRef.current?.click()}>
          <Upload size={22} />
          <strong>Drop spreadsheets or PDFs here</strong>
          <span className="faint">CSV, XLSX, XLS or PDF · up to 25 MB each · every row and page becomes searchable</span>
        </button>
      ) : (
        <div className="table-wrap">
          <table className="table docs-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Status</th>
                <th className="right">Records</th>
                <th>Access</th>
                <th>Added</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {visible.map((d) => {
                const st = STATUS[d.status] || STATUS.pending;
                const canEdit = d.is_owner || isAdmin;
                return (
                  <tr key={d.id}>
                    <td>
                      <button className="doc-name" onClick={() => d.status === "completed" && setPreview(d)} disabled={d.status !== "completed"}>
                        <span className={`doc-icon ${d.file_type}`}>
                          <TypeIcon type={d.file_type} />
                        </span>
                        <span className="doc-name-text">
                          <span>{d.filename}</span>
                          <span className="faint mono">
                            {d.file_type.toUpperCase()} · {fileSize(d.file_size_bytes)}
                          </span>
                        </span>
                      </button>
                    </td>
                    <td>
                      <span className="doc-status" title={d.error_message || ""}>
                        <span className={`dot ${st.dot}`} />
                        {st.label}
                      </span>
                      {d.status === "failed" && d.error_message && <div className="doc-error">{d.error_message}</div>}
                    </td>
                    <td className="right mono num">{d.status === "completed" ? number(d.chunk_count) : "–"}</td>
                    <td>
                      {canEdit ? (
                        <div className="segmented" role="group" aria-label={`Access for ${d.filename}`}>
                          <button aria-pressed={d.visibility === "private"} onClick={() => setVisibility(d, "private")} title="Only you and admins">
                            <Lock size={11} /> Private
                          </button>
                          <button aria-pressed={d.visibility === "shared"} onClick={() => setVisibility(d, "shared")} title="Everyone can ask about it">
                            <Users size={11} /> Shared
                          </button>
                        </div>
                      ) : (
                        <span className="badge">
                          <Users size={11} /> Shared by {d.uploaded_by_name}
                        </span>
                      )}
                    </td>
                    <td className="faint" style={{ whiteSpace: "nowrap" }}>
                      {relativeTime(d.created_at)}
                      {!d.is_owner && d.uploaded_by_name && <div style={{ fontSize: "var(--text-xs)" }}>by {d.uploaded_by_name}</div>}
                    </td>
                    <td className="right" style={{ whiteSpace: "nowrap" }}>
                      <button className="icon-btn" onClick={() => setPreview(d)} disabled={d.status !== "completed"} aria-label="Preview" title="Preview extracted data">
                        <Eye size={15} />
                      </button>
                      {canEdit && (
                        <>
                          <button
                            className="icon-btn"
                            onClick={() => reprocess(d)}
                            disabled={d.status === "pending" || d.status === "processing"}
                            aria-label="Re-process"
                            title="Re-process"
                          >
                            <RotateCw size={15} />
                          </button>
                          <button className="icon-btn" onClick={() => setDeleting(d)} aria-label="Delete" title="Delete">
                            <Trash2 size={15} />
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                );
              })}
              {loaded && visible.length === 0 && (
                <tr>
                  <td colSpan={6} className="empty">
                    No documents match.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {dragging && (
        <div className="drop-overlay">
          <Upload size={28} />
          <strong>Drop to upload</strong>
          <span>{shareNew ? "Files will be shared with everyone" : "Files will be private to you"}</span>
        </div>
      )}
      {preview && <Preview doc={preview} onClose={() => setPreview(null)} />}
      {deleting && (
        <ConfirmModal
          title={`Delete ${deleting.filename}?`}
          description="The file, its extracted rows and its search index entries are removed. Past answers keep their citations."
          onConfirm={confirmDelete}
          onClose={() => setDeleting(null)}
        />
      )}
    </div>
  );
}
