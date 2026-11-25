import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Download, FileSpreadsheet, FileText, Upload } from "lucide-react";
import Answer from "../components/Answer";
import Composer from "../components/Composer";
import SourcesDrawer from "../components/SourcesDrawer";
import { useAuth } from "../context/AuthContext";
import { useConversations } from "../context/ConversationsContext";
import { useToast } from "../context/ToastContext";
import { api, authorizedFetch, errorMessage } from "../lib/api";
import { number } from "../lib/format";
import { streamAnswer } from "../lib/stream";
import "./ChatPage.css";

let localId = 0;

function EmptyState({ documents, onAsk, loaded }) {
  const { llmEnabled } = useAuth();
  if (!loaded) return <div className="chat-empty" />;

  if (documents.length === 0) {
    return (
      <div className="chat-empty">
        <h1>Nothing to search yet</h1>
        <p className="muted">
          Upload a spreadsheet or PDF and Intellidoc will index every row and page, so you can ask about it in plain
          English.
        </p>
        <Link to="/documents" className="btn btn-primary">
          <Upload size={15} /> Upload documents
        </Link>
      </div>
    );
  }

  const rows = documents.reduce((n, d) => n + (d.chunk_count || 0), 0);
  const sheet = documents.find((d) => ["csv", "xlsx", "xls"].includes(d.file_type));
  const pdf = documents.find((d) => d.file_type === "pdf");
  const columns = sheet ? Object.values(sheet.doc_metadata?.sheets || {})[0]?.columns || [] : [];
  const suggestions = [];
  if (sheet) suggestions.push(`How many rows are in ${sheet.filename}?`);
  const category = columns.find((c) => /department|category|city|region|country|type|status|team|state/i.test(c));
  if (category) suggestions.push(`Which ${category.toLowerCase()} has the most rows?`);
  if (pdf) suggestions.push(`What does ${pdf.filename.replace(/\.pdf$/i, "")} say about leave?`);

  return (
    <div className="chat-empty">
      <h1>What do you want to know?</h1>
      <p className="muted">
        Searching {documents.length} document{documents.length > 1 ? "s" : ""} · {number(rows)} indexed rows and
        passages. Every answer cites the row or page it came from.
      </p>

      <div className="empty-docs">
        {documents.slice(0, 6).map((d) => (
          <span key={d.id} className="empty-doc">
            {d.file_type === "pdf" ? <FileText size={13} /> : <FileSpreadsheet size={13} />}
            {d.filename}
          </span>
        ))}
        {documents.length > 6 && <span className="empty-doc faint">+{documents.length - 6} more</span>}
      </div>

      {suggestions.length > 0 && (
        <div className="suggestions">
          {suggestions.map((s) => (
            <button key={s} className="suggestion" onClick={() => onAsk(s)}>
              {s}
            </button>
          ))}
        </div>
      )}

      <dl className="empty-tips">
        <div>
          <dt>Look things up</dt>
          <dd>“Phone number of E1042” · “Show details of Priya Nair”</dd>
        </div>
        <div>
          <dt>Ask follow-ups</dt>
          <dd>“And her manager?” keeps track of who you were asking about</dd>
        </div>
        <div>
          <dt>Get totals</dt>
          <dd>“Average salary by department” is computed over every row</dd>
        </div>
      </dl>
      {llmEnabled === false && (
        <p className="faint" style={{ fontSize: "var(--text-xs)", marginTop: 18 }}>
          No Gemini key is configured, so answers show the matching records directly instead of a written summary.
        </p>
      )}
    </div>
  );
}

export default function ChatPage() {
  const { sessionId } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const { sessions, touch, refresh } = useConversations();

  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [documents, setDocuments] = useState([]);
  const [docsLoaded, setDocsLoaded] = useState(false);
  const [scope, setScope] = useState([]);
  const [sourcesView, setSourcesView] = useState(null); // {messageId, index}

  const abortRef = useRef(null);
  const createdRef = useRef(null); // session id we just created while streaming
  const scrollRef = useRef(null);
  const stickToBottom = useRef(true);

  useEffect(() => {
    api
      .get("/documents")
      .then(({ data }) => setDocuments(data.documents.filter((d) => d.status === "completed")))
      .catch(() => {})
      .finally(() => setDocsLoaded(true));
  }, []);

  // load a conversation when the URL changes (but not the one we're streaming into)
  useEffect(() => {
    if (sessionId && sessionId === createdRef.current) return;
    abortRef.current?.abort();
    setSourcesView(null);
    if (!sessionId) {
      setMessages([]);
      return;
    }
    let cancelled = false;
    setLoading(true);
    api
      .get(`/chat/sessions/${sessionId}`)
      .then(({ data }) => !cancelled && setMessages(data.messages))
      .catch((err) => {
        if (cancelled) return;
        toast.error(errorMessage(err, "Couldn't open that conversation."));
        navigate("/chat", { replace: true });
      })
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [sessionId, navigate, toast]);

  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [messages]);

  const updateMessage = useCallback((id, patch) => {
    setMessages((list) => list.map((m) => (m.id === id ? { ...m, ...(typeof patch === "function" ? patch(m) : patch) } : m)));
  }, []);

  async function send(text) {
    if (streaming) return;
    const n = ++localId;
    const assistantId = `local-a-${n}`;
    stickToBottom.current = true;
    setMessages((list) => [
      ...list,
      { id: `local-u-${n}`, role: "user", content: text },
      { id: assistantId, role: "assistant", content: "", sources: [], streaming: true },
    ]);
    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamAnswer(
        { session_id: sessionId || null, message: text, document_ids: scope.length ? scope : null },
        {
          onMeta(meta) {
            updateMessage(assistantId, { sources: meta.sources, answer_mode: meta.mode });
            const now = new Date().toISOString();
            touch({ id: meta.session_id, title: meta.title, created_at: now, updated_at: now });
            if (!sessionId) {
              createdRef.current = meta.session_id;
              navigate(`/chat/${meta.session_id}`, { replace: true });
            }
          },
          onToken(t) {
            updateMessage(assistantId, (m) => ({ content: m.content + t }));
          },
          onDone(message) {
            updateMessage(assistantId, { ...message, streaming: false });
          },
          onError(detail) {
            updateMessage(assistantId, { content: detail, streaming: false, error: true, sources: [] });
          },
        },
        controller.signal
      );
    } catch (err) {
      if (err.name === "AbortError") {
        updateMessage(assistantId, (m) => ({
          streaming: false,
          content: (m.content || "") + "\n\n_Stopped._",
        }));
      } else {
        updateMessage(assistantId, {
          streaming: false,
          error: true,
          content: "Couldn't reach the server. Check your connection and try again.",
        });
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
      refresh().catch(() => {});
    }
  }

  async function feedback(message, value) {
    updateMessage(message.id, { feedback: value || null });
    try {
      await api.post(`/chat/messages/${message.id}/feedback`, { value });
    } catch (err) {
      updateMessage(message.id, { feedback: message.feedback });
      toast.error(errorMessage(err));
    }
  }

  async function exportMarkdown() {
    const res = await authorizedFetch(`/chat/sessions/${sessionId}/export`);
    if (!res.ok) return toast.error("Export failed.");
    const blob = await res.blob();
    const name = /filename="(.+)"/.exec(res.headers.get("Content-Disposition") || "")?.[1] || "conversation.md";
    const url = URL.createObjectURL(blob);
    const a = Object.assign(document.createElement("a"), { href: url, download: name });
    a.click();
    URL.revokeObjectURL(url);
  }

  const title = sessions.find((s) => s.id === sessionId)?.title;
  const openSources = messages.find((m) => m.id === sourcesView?.messageId)?.sources || [];

  return (
    <div className="chat">
      {sessionId && (
        <header className="chat-head">
          <h2 title={title}>{title || " "}</h2>
          <button className="btn btn-sm btn-quiet" onClick={exportMarkdown} disabled={streaming}>
            <Download size={14} /> Export
          </button>
        </header>
      )}

      <div
        className="chat-scroll"
        ref={scrollRef}
        onScroll={(e) => {
          const el = e.currentTarget;
          stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        }}
      >
        <div className="chat-column">
          {loading ? (
            <div className="chat-loading faint">Loading conversation…</div>
          ) : messages.length === 0 ? (
            <EmptyState documents={documents} onAsk={send} loaded={docsLoaded} />
          ) : (
            messages.map((m) =>
              m.role === "user" ? (
                <div key={m.id} className="question">
                  {m.content}
                </div>
              ) : (
                <Answer
                  key={m.id}
                  message={m}
                  onCite={(index) => setSourcesView({ messageId: m.id, index })}
                  onFeedback={feedback}
                />
              )
            )
          )}
        </div>
      </div>

      <div className="chat-composer">
        <Composer
          onSend={send}
          onStop={() => abortRef.current?.abort()}
          streaming={streaming}
          documents={documents}
          scope={scope}
          onScopeChange={setScope}
          autoFocus={!sessionId}
        />
      </div>

      {sourcesView && openSources.length > 0 && (
        <SourcesDrawer sources={openSources} focus={sourcesView.index} onClose={() => setSourcesView(null)} />
      )}
    </div>
  );
}
