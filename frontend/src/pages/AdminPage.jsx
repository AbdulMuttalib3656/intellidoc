import { useCallback, useEffect, useState } from "react";
import { KeyRound, UserPlus } from "lucide-react";
import DailyChart from "../components/DailyChart";
import { Modal } from "../components/Overlay";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { api, errorMessage } from "../lib/api";
import { duration, number, percent, relativeTime } from "../lib/format";
import "./AdminPage.css";

function Stat({ label, value, hint }) {
  return (
    <div className="stat">
      <span className="stat-label">{label}</span>
      <span className="stat-value num">{value}</span>
      {hint && <span className="stat-hint">{hint}</span>}
    </div>
  );
}

function Usage() {
  const [days, setDays] = useState(14);
  const [stats, setStats] = useState(null);
  const toast = useToast();

  useEffect(() => {
    api
      .get("/admin/stats", { params: { days } })
      .then(({ data }) => setStats(data))
      .catch((err) => toast.error(errorMessage(err)));
  }, [days, toast]);

  if (!stats) return <p className="faint">Loading…</p>;

  const fb = stats.feedback_up + stats.feedback_down;
  const modes = stats.answer_modes;
  const answered = stats.questions_total;

  return (
    <div className="usage">
      <div className="usage-head">
        <div className="segmented" role="group" aria-label="Time range">
          {[7, 14, 30, 90].map((d) => (
            <button key={d} aria-pressed={days === d} onClick={() => setDays(d)}>
              {d} days
            </button>
          ))}
        </div>
      </div>

      <div className="stats">
        <Stat label="Questions" value={number(stats.questions_total)} hint={`${stats.users_active} active of ${stats.users_total} people`} />
        <Stat
          label="Answered from documents"
          value={answered ? percent(1 - stats.no_match_rate) : "–"}
          hint={`${percent(stats.no_match_rate)} found nothing relevant`}
        />
        <Stat label="Response time" value={duration(stats.latency_p50_ms)} hint={`median · p95 ${duration(stats.latency_p95_ms)}`} />
        <Stat
          label="Marked helpful"
          value={fb ? percent(stats.feedback_up / fb) : "–"}
          hint={fb ? `${stats.feedback_up} up · ${stats.feedback_down} down` : "no feedback yet"}
        />
      </div>

      <div className="usage-grid">
        <section className="card">
          <h3>Questions per day</h3>
          {answered ? <DailyChart data={stats.daily} /> : <p className="faint card-empty">No questions in this period.</p>}
        </section>

        <section className="card">
          <h3>How questions were answered</h3>
          <ul className="breakdown">
            {[
              ["rag", "Written from matching records"],
              ["table", "Computed over a full sheet"],
              ["no_match", "Nothing relevant found"],
            ].map(([k, label]) => (
              <li key={k}>
                <span>{label}</span>
                <span className="num mono">{number(modes[k] || 0)}</span>
                <span className="bar">
                  <span style={{ width: answered ? `${((modes[k] || 0) / answered) * 100}%` : 0 }} />
                </span>
              </li>
            ))}
          </ul>
          <p className="faint card-note">Retrieval median {duration(stats.retrieval_p50_ms)} per question.</p>
        </section>

        <section className="card">
          <h3>Most cited documents</h3>
          {stats.top_documents.length === 0 ? (
            <p className="faint card-empty">Nothing cited yet.</p>
          ) : (
            <ol className="ranked">
              {stats.top_documents.map((d) => (
                <li key={d.document_id}>
                  <span className="ranked-name">{d.filename}</span>
                  <span className="mono num faint">{d.citations}</span>
                </li>
              ))}
            </ol>
          )}
        </section>

        <section className="card">
          <h3>Library</h3>
          <ul className="breakdown compact">
            <li>
              <span>Documents</span>
              <span className="num mono">{number(stats.documents_total)}</span>
            </li>
            <li>
              <span>Indexed rows and passages</span>
              <span className="num mono">{number(stats.chunks_total)}</span>
            </li>
            {Object.entries(stats.documents_by_type).map(([t, n]) => (
              <li key={t}>
                <span className="faint">{t.toUpperCase()}</span>
                <span className="num mono">{n}</span>
              </li>
            ))}
            {stats.documents_by_status.failed > 0 && (
              <li>
                <span style={{ color: "var(--bad)" }}>Failed to process</span>
                <span className="num mono">{stats.documents_by_status.failed}</span>
              </li>
            )}
          </ul>
        </section>
      </div>
    </div>
  );
}

function NewUserModal({ onClose, onCreated }) {
  const [form, setForm] = useState({ full_name: "", email: "", password: "", role: "user" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post("/admin/users", form);
      onCreated(data);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <Modal title="Add a person" description="They can sign in right away with this temporary password." onClose={onClose}>
      <form onSubmit={submit} className="modal-form">
        <label className="field">
          <span>Full name</span>
          <input className="input" value={form.full_name} onChange={set("full_name")} required autoFocus />
        </label>
        <label className="field">
          <span>Work email</span>
          <input className="input" type="email" value={form.email} onChange={set("email")} required />
        </label>
        <label className="field">
          <span>Temporary password</span>
          <input className="input" type="text" value={form.password} onChange={set("password")} minLength={8} required />
          <small>At least 8 characters, with a letter and a number.</small>
        </label>
        <label className="field">
          <span>Role</span>
          <select className="select" value={form.role} onChange={set("role")}>
            <option value="user">Member: asks questions, manages own files</option>
            <option value="admin">Admin: also manages people and all files</option>
          </select>
        </label>
        {error && <div className="form-error">{error}</div>}
        <div className="modal-actions">
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" disabled={busy}>
            {busy ? "Adding…" : "Add person"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function ResetPasswordModal({ person, onClose }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const toast = useToast();

  async function submit(e) {
    e.preventDefault();
    try {
      await api.post(`/admin/users/${person.id}/reset-password`, { new_password: password });
      toast.success(`Password reset for ${person.full_name}. They've been signed out everywhere.`);
      onClose();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Modal title={`Reset password for ${person.full_name}`} description="Their existing sessions will end." onClose={onClose}>
      <form onSubmit={submit} className="modal-form">
        <label className="field">
          <span>New password</span>
          <input className="input" value={password} onChange={(e) => setPassword(e.target.value)} minLength={8} required autoFocus />
        </label>
        {error && <div className="form-error">{error}</div>}
        <div className="modal-actions">
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary">Reset password</button>
        </div>
      </form>
    </Modal>
  );
}

function People() {
  const { user: me } = useAuth();
  const toast = useToast();
  const [people, setPeople] = useState([]);
  const [adding, setAdding] = useState(false);
  const [resetting, setResetting] = useState(null);

  const load = useCallback(() => api.get("/admin/users").then(({ data }) => setPeople(data)), []);
  useEffect(() => {
    load().catch((err) => toast.error(errorMessage(err)));
  }, [load, toast]);

  async function update(person, patch) {
    try {
      const { data } = await api.patch(`/admin/users/${person.id}`, patch);
      setPeople((list) => list.map((p) => (p.id === data.id ? data : p)));
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  return (
    <div>
      <div className="people-head">
        <p className="muted">{people.length} people · accounts are created by admins, there is no public sign-up.</p>
        <button className="btn btn-primary" onClick={() => setAdding(true)}>
          <UserPlus size={15} /> Add person
        </button>
      </div>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>Person</th>
              <th>Role</th>
              <th>Status</th>
              <th>Last sign-in</th>
              <th aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {people.map((p) => (
              <tr key={p.id} className={p.is_active ? "" : "inactive"}>
                <td>
                  <div className="person">
                    <span className="avatar small">{p.full_name[0]?.toUpperCase()}</span>
                    <span>
                      <span className="person-name">
                        {p.full_name}
                        {p.id === me.id && <span className="faint"> (you)</span>}
                      </span>
                      <span className="faint person-email">{p.email}</span>
                    </span>
                  </div>
                </td>
                <td>
                  <select
                    className="select select-sm"
                    value={p.role}
                    onChange={(e) => update(p, { role: e.target.value })}
                    disabled={p.id === me.id}
                    aria-label={`Role for ${p.full_name}`}
                  >
                    <option value="user">Member</option>
                    <option value="admin">Admin</option>
                  </select>
                </td>
                <td>
                  <span className="doc-status">
                    <span className={`dot ${p.is_active ? "good" : ""}`} />
                    {p.is_active ? "Active" : "Deactivated"}
                  </span>
                </td>
                <td className="faint">{relativeTime(p.last_login_at)}</td>
                <td className="right" style={{ whiteSpace: "nowrap" }}>
                  <button className="icon-btn" onClick={() => setResetting(p)} title="Reset password" aria-label="Reset password">
                    <KeyRound size={15} />
                  </button>
                  {p.id !== me.id && (
                    <button className="btn btn-sm btn-quiet" onClick={() => update(p, { is_active: !p.is_active })}>
                      {p.is_active ? "Deactivate" : "Reactivate"}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {adding && (
        <NewUserModal
          onClose={() => setAdding(false)}
          onCreated={(u) => {
            setPeople((list) => [...list, u]);
            setAdding(false);
            toast.success(`${u.full_name} can now sign in.`);
          }}
        />
      )}
      {resetting && <ResetPasswordModal person={resetting} onClose={() => setResetting(null)} />}
    </div>
  );
}

export default function AdminPage() {
  const [tab, setTab] = useState("usage");
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Admin</h1>
          <p>How the workspace is being used, and who has access.</p>
        </div>
      </div>
      <div className="tabs" role="tablist" style={{ marginBottom: 20 }}>
        <button role="tab" aria-selected={tab === "usage"} onClick={() => setTab("usage")}>
          Usage
        </button>
        <button role="tab" aria-selected={tab === "people"} onClick={() => setTab("people")}>
          People
        </button>
      </div>
      {tab === "usage" ? <Usage /> : <People />}
    </div>
  );
}
