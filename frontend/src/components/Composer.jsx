import { useEffect, useRef, useState } from "react";
import { ArrowUp, Check, ChevronDown, Files, Square } from "lucide-react";

function ScopePicker({ documents, value, onChange }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => !ref.current?.contains(e.target) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  const label =
    value.length === 0
      ? "All documents"
      : value.length === 1
        ? documents.find((d) => d.id === value[0])?.filename || "1 document"
        : `${value.length} documents`;

  function toggle(id) {
    onChange(value.includes(id) ? value.filter((v) => v !== id) : [...value, id]);
  }

  return (
    <div className="scope" ref={ref}>
      <button
        type="button"
        className={`scope-btn ${value.length ? "scoped" : ""}`}
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="listbox"
      >
        <Files size={13} />
        <span className="scope-label">{label}</span>
        <ChevronDown size={13} />
      </button>
      {open && (
        <div className="scope-menu" role="listbox" aria-multiselectable="true">
          <div className="scope-menu-head">
            <span>Search in</span>
            {value.length > 0 && (
              <button type="button" className="link-btn" onClick={() => onChange([])}>
                All documents
              </button>
            )}
          </div>
          {documents.length === 0 && <p className="scope-empty">No processed documents yet.</p>}
          {documents.map((d) => (
            <button
              type="button"
              key={d.id}
              role="option"
              aria-selected={value.includes(d.id)}
              className="scope-option"
              onClick={() => toggle(d.id)}
            >
              <span className={`checkbox ${value.includes(d.id) ? "on" : ""}`}>
                {value.includes(d.id) && <Check size={11} />}
              </span>
              <span className="scope-option-name">{d.filename}</span>
              <span className="faint mono">{d.file_type}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function Composer({ onSend, onStop, streaming, documents, scope, onScopeChange, autoFocus }) {
  const [value, setValue] = useState("");
  const ref = useRef(null);

  useEffect(() => {
    if (autoFocus) ref.current?.focus();
  }, [autoFocus]);

  function resize() {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }

  function submit(e) {
    e?.preventDefault();
    const text = value.trim();
    if (!text || streaming) return;
    onSend(text);
    setValue("");
    requestAnimationFrame(resize);
  }

  return (
    <form className="composer" onSubmit={submit}>
      <textarea
        id="composer-input"
        ref={ref}
        rows={1}
        value={value}
        maxLength={4000}
        placeholder="Ask about a person, an ID, a policy, or a total…"
        onChange={(e) => {
          setValue(e.target.value);
          resize();
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
        }}
        aria-label="Your question"
      />
      <div className="composer-bar">
        <ScopePicker documents={documents} value={scope} onChange={onScopeChange} />
        <span className="composer-hint faint">
          <kbd>Enter</kbd> to send · <kbd>Shift</kbd>+<kbd>Enter</kbd> new line
        </span>
        {streaming ? (
          <button type="button" className="send-btn" onClick={onStop} aria-label="Stop answering" title="Stop">
            <Square size={12} fill="currentColor" />
          </button>
        ) : (
          <button type="submit" className="send-btn" disabled={!value.trim()} aria-label="Send" title="Send">
            <ArrowUp size={16} />
          </button>
        )}
      </div>
    </form>
  );
}
