import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ShieldCheck, AlertCircle } from "lucide-react";
import * as authService from "../services/authService";
import "./LoginPage.css";

export default function SetupPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setIsSubmitting(true);
    try {
      await authService.bootstrapAdmin({ email, fullName, password });
      navigate("/login");
    } catch (err) {
      setError(
        err.response?.data?.detail ||
          "Couldn't create the admin account. If setup already ran, sign in instead."
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="login-screen">
      <div className="login-card">
        <div className="login-mark">
          <ShieldCheck size={20} />
        </div>
        <h1 className="login-title">First-time setup</h1>
        <p className="login-subtitle">
          Create the first administrator account. This only works once — afterwards, admins create
          further accounts from the admin panel.
        </p>

        <form onSubmit={handleSubmit} className="login-form">
          <label className="login-field">
            <span>Full name</span>
            <input value={fullName} onChange={(e) => setFullName(e.target.value)} required autoFocus />
          </label>
          <label className="login-field">
            <span>Email</span>
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </label>
          <label className="login-field">
            <span>Password</span>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              minLength={8}
              required
            />
          </label>

          {error && (
            <div className="login-error">
              <AlertCircle size={16} />
              <span>{error}</span>
            </div>
          )}

          <button type="submit" className="login-submit" disabled={isSubmitting}>
            {isSubmitting ? "Creating…" : "Create admin account"}
          </button>
        </form>
      </div>
    </div>
  );
}
