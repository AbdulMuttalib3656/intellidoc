import { Plus, MessageSquare, Upload, Sun, Moon, LogOut, Trash2, Shield } from "lucide-react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import "./Sidebar.css";

export default function Sidebar({
  sessions,
  activeSessionId,
  onSelectSession,
  onNewChat,
  onDeleteSession,
  onOpenUpload,
}) {
  const { user, logout, isAdmin } = useAuth();
  const { theme, toggleTheme } = useTheme();

  return (
    <aside className="sidebar">
      <div className="sidebar-header">
        <div className="sidebar-brand">
          <span className="sidebar-brand-mark">DI</span>
          <span className="sidebar-brand-name">Doc Intelligence</span>
        </div>
      </div>

      <div className="sidebar-actions">
        <button className="sidebar-new-chat" onClick={onNewChat}>
          <Plus size={16} />
          New conversation
        </button>
        <button className="sidebar-upload-btn" onClick={onOpenUpload}>
          <Upload size={16} />
          Upload documents
        </button>
      </div>

      <div className="sidebar-section-label">Recent conversations</div>
      <nav className="sidebar-sessions">
        {sessions.length === 0 && <p className="sidebar-empty">No conversations yet.</p>}
        {sessions.map((session) => (
          <div
            key={session.id}
            className={`sidebar-session-item ${session.id === activeSessionId ? "active" : ""}`}
            onClick={() => onSelectSession(session.id)}
          >
            <MessageSquare size={15} className="sidebar-session-icon" />
            <span className="sidebar-session-title">{session.title}</span>
            <button
              className="sidebar-session-delete"
              onClick={(e) => {
                e.stopPropagation();
                onDeleteSession(session.id);
              }}
              aria-label="Delete conversation"
              title="Delete conversation"
            >
              <Trash2 size={14} />
            </button>
          </div>
        ))}
      </nav>

      <div className="sidebar-footer">
        {isAdmin && (
          <Link to="/admin" className="sidebar-theme-toggle" title="Admin panel">
            <Shield size={16} />
          </Link>
        )}
        <button className="sidebar-theme-toggle" onClick={toggleTheme} title="Toggle dark mode">
          {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
        </button>
        <div className="sidebar-user">
          <div className="sidebar-user-avatar">{user?.full_name?.[0]?.toUpperCase() || "U"}</div>
          <div className="sidebar-user-meta">
            <span className="sidebar-user-name">{user?.full_name}</span>
            <span className="sidebar-user-role">
              {isAdmin && <Shield size={11} />}
              {user?.role}
            </span>
          </div>
        </div>
        <button className="sidebar-logout" onClick={logout} title="Sign out">
          <LogOut size={16} />
        </button>
      </div>
    </aside>
  );
}
