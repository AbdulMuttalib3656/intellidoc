import { useState } from "react";
import { Monitor, Moon, Sun } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { useToast } from "../context/ToastContext";
import { api, errorMessage, tokens } from "../lib/api";
import "./SettingsPage.css";

export default function SettingsPage() {
  const { user, setUser, llmEnabled } = useAuth();
  const { preference, setPreference } = useTheme();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function changePassword(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const { data } = await api.post("/auth/change-password", { current_password: current, new_password: next });
      tokens.set(data);
      setUser(data.user);
      setCurrent("");
      setNext("");
      toast.success("Password changed. Other devices have been signed out.");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page settings">
      <div className="page-head">
        <div>
          <h1>Settings</h1>
        </div>
      </div>

      <section className="settings-row">
        <div className="settings-label">
          <h3>Profile</h3>
          <p>Your name and email are managed by an admin.</p>
        </div>
        <dl className="profile">
          <div>
            <dt>Name</dt>
            <dd>{user.full_name}</dd>
          </div>
          <div>
            <dt>Email</dt>
            <dd>{user.email}</dd>
          </div>
          <div>
            <dt>Role</dt>
            <dd>{user.role === "admin" ? "Admin" : "Member"}</dd>
          </div>
        </dl>
      </section>

      <section className="settings-row">
        <div className="settings-label">
          <h3>Appearance</h3>
          <p>System follows your operating system setting.</p>
        </div>
        <div className="segmented" role="group" aria-label="Theme">
          {[
            ["light", "Light", Sun],
            ["dark", "Dark", Moon],
            ["system", "System", Monitor],
          ].map(([k, label, Icon]) => (
            <button key={k} aria-pressed={preference === k} onClick={() => setPreference(k)}>
              <Icon size={12} /> {label}
            </button>
          ))}
        </div>
      </section>

      <section className="settings-row">
        <div className="settings-label">
          <h3>Password</h3>
          <p>Changing it signs you out on every other device.</p>
        </div>
        <form onSubmit={changePassword} className="settings-form">
          <label className="field">
            <span>Current password</span>
            <input className="input" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
          </label>
          <label className="field">
            <span>New password</span>
            <input className="input" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} minLength={8} required />
            <small>At least 8 characters, with a letter and a number.</small>
          </label>
          {error && <div className="form-error">{error}</div>}
          <div>
            <button className="btn btn-primary" disabled={busy}>
              {busy ? "Saving…" : "Change password"}
            </button>
          </div>
        </form>
      </section>

      <section className="settings-row">
        <div className="settings-label">
          <h3>AI answers</h3>
          <p>Set by whoever runs the server.</p>
        </div>
        <p className="muted" style={{ maxWidth: 440 }}>
          {llmEnabled
            ? "Gemini writes answers from the matching records, citing each one. Totals and counts are computed directly from your sheets."
            : "No Gemini key is configured. You'll see the matching records directly instead of a written answer. Totals and counts still work."}
        </p>
      </section>
    </div>
  );
}
