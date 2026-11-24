import { useState, useCallback, useEffect } from "react";
import { X, UploadCloud, FileText, CheckCircle2, AlertCircle, Loader2, Trash2 } from "lucide-react";
import * as documentService from "../services/documentService";
import "./UploadPanel.css";

const STATUS_LABEL = {
  pending: "Queued",
  processing: "Processing…",
  completed: "Ready",
  failed: "Failed",
};

export default function UploadPanel({ onClose }) {
  const [documents, setDocuments] = useState([]);
  const [isDragging, setIsDragging] = useState(false);
  const [rejected, setRejected] = useState([]);
  const [isUploading, setIsUploading] = useState(false);

  const refreshDocuments = useCallback(async () => {
    const data = await documentService.listDocuments();
    setDocuments(data.documents);
  }, []);

  useEffect(() => {
    refreshDocuments();
    // Poll while any document is still pending/processing so status updates live
    const interval = setInterval(() => {
      setDocuments((current) => {
        const hasActive = current.some((d) => d.status === "pending" || d.status === "processing");
        if (hasActive) refreshDocuments();
        return current;
      });
    }, 3000);
    return () => clearInterval(interval);
  }, [refreshDocuments]);

  async function handleFiles(fileList) {
    setIsUploading(true);
    setRejected([]);
    try {
      const result = await documentService.uploadDocuments(fileList);
      if (result.rejected?.length) setRejected(result.rejected);
      await refreshDocuments();
    } catch (err) {
      setRejected([{ filename: "Upload failed", reason: err.response?.data?.detail || "Please try again." }]);
    } finally {
      setIsUploading(false);
    }
  }

  function handleDrop(e) {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files?.length) handleFiles(e.dataTransfer.files);
  }

  async function handleDelete(documentId) {
    await documentService.deleteDocument(documentId);
    await refreshDocuments();
  }

  return (
    <div className="upload-overlay" onClick={onClose}>
      <div className="upload-panel" onClick={(e) => e.stopPropagation()}>
        <div className="upload-panel-header">
          <h2>Documents</h2>
          <button className="upload-panel-close" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div
          className={`upload-dropzone ${isDragging ? "dragging" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
        >
          <UploadCloud size={28} />
          <p>Drag files here, or</p>
          <label className="upload-browse-btn">
            Browse files
            <input
              type="file"
              multiple
              accept=".pdf,.xlsx,.xls,.csv"
              hidden
              onChange={(e) => e.target.files?.length && handleFiles(e.target.files)}
            />
          </label>
          <p className="upload-dropzone-hint">PDF, XLSX, XLS, CSV — up to 25MB each</p>
        </div>

        {isUploading && (
          <div className="upload-status-line">
            <Loader2 size={14} className="spin" /> Uploading…
          </div>
        )}

        {rejected.length > 0 && (
          <div className="upload-rejected">
            {rejected.map((r, i) => (
              <div key={i} className="upload-rejected-item">
                <AlertCircle size={13} />
                <span>
                  <strong>{r.filename}</strong> — {r.reason}
                </span>
              </div>
            ))}
          </div>
        )}

        <div className="upload-list">
          {documents.length === 0 && <p className="upload-empty">No documents uploaded yet.</p>}
          {documents.map((doc) => (
            <div key={doc.id} className="upload-list-item">
              <FileText size={16} className="upload-list-icon" />
              <div className="upload-list-meta">
                <span className="upload-list-name">{doc.filename}</span>
                <span className="upload-list-sub">
                  {(doc.file_size_bytes / 1024).toFixed(0)} KB
                  {doc.status === "completed" && doc.chunk_count > 0 && ` · ${doc.chunk_count} records indexed`}
                  {doc.error_message && ` · ${doc.error_message}`}
                </span>
              </div>
              <span className={`upload-status-badge ${doc.status}`}>
                {doc.status === "completed" && <CheckCircle2 size={12} />}
                {doc.status === "failed" && <AlertCircle size={12} />}
                {(doc.status === "pending" || doc.status === "processing") && <Loader2 size={12} className="spin" />}
                {STATUS_LABEL[doc.status] || doc.status}
              </span>
              <button className="upload-list-delete" onClick={() => handleDelete(doc.id)} aria-label="Delete document">
                <Trash2 size={14} />
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
