import { useEffect, useMemo, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useMatch, useNavigate } from "react-router-dom";
import {
  BarChart3,
  Check,
  FileStack,
  LogOut,
  Menu,
  MessageSquareText,
  Pencil,
  Plus,
  Search,
  Settings,
  Trash2,
  X,
} from "lucide-react";
import Logo from "./Logo";
import { ConfirmModal } from "./Overlay";
import { useAuth } from "../context/AuthContext";
import { ConversationsProvider, useConversations } from "../context/ConversationsContext";
import { useToast } from "../context/ToastContext";
import { groupByRecency } from "../lib/format";
import { errorMessage } from "../lib/api";
import "./AppShell.css";

function ConversationItem({ session, active }) {
  const { rename, remove } = useConversations();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(session.title);
  const [confirming, setConfirming] = useState(false);
  const navigate = useNavigate();
  const inputRef = useRef(null);

  useEffect(() => {
    if (editing) inputRef.current?.select();
  }, [editing]);

  async function save() {
    const t = title.trim();
    setEditing(false);
    if (!t || t === session.title) return setTitle(session.title);
    try {
      await rename(session.id, t);
    } catch (err) {
      toast.error(errorMessage(err));
      setTitle(session.title);
    }
  }

  async function doDelete() {
    try {
      await remove(session.id);
      if (active) navigate("/chat");
    } catch (err) {
      toast.error(errorMessage(err));
    }
    setConfirming(false);
  }

  if (editing) {
    return (
      <div className="conv-item active">
        <input
          ref={inputRef}
          className="conv-rename"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          onBlur={save}
          onKeyDown={(e) => {
            if (e.key === "Enter") save();
            if (e.key === "Escape") {
              setTitle(session.title);
              setEditing(false);
            }
          }}
          aria-label="Conversation title"
        />
        <button className="icon-btn" onMouseDown={(e) => e.preventDefault()} onClick={save} aria-label="Save title">
          <Check size={14} />
        </button>
      </div>
    );
  }

  return (
    <>
      <div className={`conv-item ${active ? "active" : ""}`}>
        <Link to={`/chat/${session.id}`} className="conv-link" title={session.title}>
          {session.title}
        </Link>
        <div className="conv-actions">
          <button className="icon-btn" onClick={() => setEditing(true)} aria-label="Rename conversation">
            <Pencil size={13} />
          </button>
          <button className="icon-btn" onClick={() => setConfirming(true)} aria-label="Delete conversation">
            <Trash2 size={13} />
          </button>
        </div>
      </div>
      {confirming && (
        <ConfirmModal
          title="Delete this conversation?"
          description={`"${session.title}" and its answers will be removed. This can't be undone.`}
          onConfirm={doDelete}
          onClose={() => setConfirming(false)}
        />
      )}
    </>
  );
}

function Rail({ onNavigate }) {
  const { user, isAdmin, logout } = useAuth();
  const { sessions, loaded } = useConversations();
  const sessionId = useMatch("/chat/:sessionId")?.params.sessionId;
  const [filter, setFilter] = useState("");
  const navigate = useNavigate();

  const groups = useMemo(() => {
    const f = filter.trim().toLowerCase();
    const list = f ? sessions.filter((s) => s.title.toLowerCase().includes(f)) : sessions;
    return groupByRecency(list);
  }, [sessions, filter]);

  return (
    <nav className="rail" onClick={(e) => e.target.closest("a") && onNavigate?.()}>
      <div className="rail-top">
        <Link to="/chat" className="rail-brand">
          <Logo />
        </Link>
        <button className="btn btn-block rail-new" onClick={() => { navigate("/chat"); onNavigate?.(); }}>
          <Plus size={15} /> New question
          <kbd className="rail-kbd">Ctrl K</kbd>
        </button>
      </div>

      <div className="rail-nav">
        <NavLink to="/chat" end className="rail-link">
          <MessageSquareText size={16} /> Ask
        </NavLink>
        <NavLink to="/documents" className="rail-link">
          <FileStack size={16} /> Documents
        </NavLink>
        {isAdmin && (
          <NavLink to="/admin" className="rail-link">
            <BarChart3 size={16} /> Admin
          </NavLink>
        )}
        <NavLink to="/settings" className="rail-link">
          <Settings size={16} /> Settings
        </NavLink>
      </div>

      <div className="rail-history">
        <div className="rail-search">
          <Search size={13} />
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Search conversations"
            aria-label="Search conversations"
          />
        </div>
        <div className="rail-history-list">
          {loaded && sessions.length === 0 && <p className="rail-empty">Your conversations will show up here.</p>}
          {loaded && sessions.length > 0 && groups.length === 0 && <p className="rail-empty">No matches.</p>}
          {groups.map(([label, list]) => (
            <section key={label}>
              <h3 className="rail-group">{label}</h3>
              {list.map((s) => (
                <ConversationItem key={s.id} session={s} active={s.id === sessionId} />
              ))}
            </section>
          ))}
        </div>
      </div>

      <div className="rail-user">
        <div className="avatar" aria-hidden="true">
          {user?.full_name?.[0]?.toUpperCase()}
        </div>
        <div className="rail-user-meta">
          <span className="rail-user-name">{user?.full_name}</span>
          <span className="rail-user-email">{user?.email}</span>
        </div>
        <button className="icon-btn" onClick={logout} title="Sign out" aria-label="Sign out">
          <LogOut size={15} />
        </button>
      </div>
    </nav>
  );
}

export default function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => setMobileOpen(false), [location.pathname]);

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        navigate("/chat");
        setTimeout(() => document.getElementById("composer-input")?.focus(), 0);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate]);

  return (
    <ConversationsProvider>
      <div className="shell">
        <div className={`rail-wrap ${mobileOpen ? "open" : ""}`}>
          <Rail onNavigate={() => setMobileOpen(false)} />
        </div>
        {mobileOpen && <div className="scrim rail-scrim" onClick={() => setMobileOpen(false)} />}
        <div className="shell-main">
          <header className="mobile-bar">
            <button className="icon-btn" onClick={() => setMobileOpen((o) => !o)} aria-label="Menu">
              {mobileOpen ? <X size={18} /> : <Menu size={18} />}
            </button>
            <Logo size={20} />
          </header>
          <Outlet />
        </div>
      </div>
    </ConversationsProvider>
  );
}
