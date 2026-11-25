import { useEffect, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { AlertCircle } from "lucide-react";
import Logo from "../components/Logo";
import { useAuth } from "../context/AuthContext";
import { api, errorMessage } from "../lib/api";
import "./AuthPages.css";

function SampleAnswer() {
  return (
    <div className="sample" aria-hidden="true">
      <div className="sample-q">What is Priya Nair’s phone number, and how many people are in Sales?</div>
      <p className="sample-a">
        Priya Nair (E1004, Sales) can be reached on <span className="mono">90080 77889</span>
        <span className="cite">1</span>. The Sales department has <strong>236</strong> employees
        <span className="cite">2</span>.
      </p>
      <div className="sample-sources">
        <div>
          <span className="cite">1</span> employees.csv <span className="mono faint">row 5</span>
        </div>
        <div>
          <span className="cite">2</span> employees.csv <span className="mono faint">236 of 2,000 rows</span>
        </div>
      </div>
    </div>
  );
}

function AuthLayout({ children }) {
  return (
    <div className="auth">
      <div className="auth-form-side">
        <Logo size={24} />
        <div className="auth-form-wrap">{children}</div>
        <p className="auth-foot faint">Answers come only from files your team uploads, with a citation for every fact.</p>
      </div>
      <div className="auth-art">
        <div className="auth-art-inner">
          <p className="auth-art-kicker">Ask your spreadsheets and PDFs</p>
          <h2>Look up a record, check a policy, or total a column, and see exactly where the answer came from.</h2>
          <SampleAnswer />
        </div>
      </div>
    </div>
  );
}

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [needsSetup, setNeedsSetup] = useState(false);

  useEffect(() => {
    api.get("/auth/setup-status").then(({ data }) => data.needs_setup && setNeedsSetup(true)).catch(() => {});
  }, []);

  if (needsSetup) return <Navigate to="/setup" replace />;
  if (user) return <Navigate to="/chat" replace />;

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await login(email, password);
      navigate("/chat");
    } catch (err) {
      setError(errorMessage(err, "Couldn't sign in."));
      setBusy(false);
    }
  }

  return (
    <AuthLayout>
      <h1>Sign in</h1>
      <p className="muted auth-sub">Use the account your admin created for you.</p>
      <form onSubmit={submit} className="auth-form">
        <label className="field">
          <span>Email</span>
          <input className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
        </label>
        <label className="field">
          <span>Password</span>
          <input className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </label>
        {error && (
          <div className="form-error" role="alert">
            <AlertCircle size={15} style={{ flex: "none", marginTop: 2 }} />
            {error}
          </div>
        )}
        <button className="btn btn-primary btn-block" disabled={busy} style={{ height: 38 }}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </AuthLayout>
  );
}

export function SetupPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ full_name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [state, setState] = useState("checking");
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  useEffect(() => {
    api
      .get("/auth/setup-status")
      .then(({ data }) => setState(data.needs_setup ? "open" : "done"))
      .catch(() => setState("open"));
  }, []);

  if (state === "done") return <Navigate to="/login" replace />;

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await api.post("/auth/bootstrap-admin", form);
      await login(form.email, form.password);
      navigate("/documents");
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <AuthLayout>
      <h1>Set up your workspace</h1>
      <p className="muted auth-sub">Create the first admin account. After this, admins add everyone else.</p>
      <form onSubmit={submit} className="auth-form">
        <label className="field">
          <span>Your name</span>
          <input className="input" value={form.full_name} onChange={set("full_name")} required autoFocus />
        </label>
        <label className="field">
          <span>Work email</span>
          <input className="input" type="email" autoComplete="username" value={form.email} onChange={set("email")} required />
        </label>
        <label className="field">
          <span>Password</span>
          <input className="input" type="password" autoComplete="new-password" value={form.password} onChange={set("password")} minLength={8} required />
          <small>At least 8 characters, with a letter and a number.</small>
        </label>
        {error && (
          <div className="form-error" role="alert">
            <AlertCircle size={15} style={{ flex: "none", marginTop: 2 }} />
            {error}
          </div>
        )}
        <button className="btn btn-primary btn-block" disabled={busy || state === "checking"} style={{ height: 38 }}>
          {busy ? "Creating…" : "Create admin account"}
        </button>
      </form>
    </AuthLayout>
  );
}
