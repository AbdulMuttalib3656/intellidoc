import { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, UserPlus, CheckCircle2, AlertCircle } from "lucide-react";
import * as authService from "../services/authService";
import * as documentService from "../services/documentService";
import "./AdminPage.css";

export default function AdminPage() {
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("user");
  const [feedback, setFeedback] = useState(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [documents, setDocuments] = useState([]);

  useEffect(() => {
    documentService.listDocuments().then((data) => setDocuments(data.documents));
  }, []);

  async function handleCreateUser(e) {
    e.preventDefault();
    setFeedback(null);
    setIsSubmitting(true);
    try {
      const newUser = await authService.createUser({ email, fullName, password, role });
      setFeedback({ type: "success", text: `Account created for ${newUser.email}.` });
      setEmail("");
      setFullName("");
      setPassword("");
      setRole("user");
    } catch (err) {
      setFeedback({ type: "error", text: err.response?.data?.detail || "Couldn't create the account." });
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="admin-page">
      <div className="admin-header">
        <Link to="/chat" className="admin-back">
          <ArrowLeft size={16} />
          Back to chat
        </Link>
        <h1>Administration</h1>
      </div>

      <div className="admin-grid">
        <section className="admin-card">
          <h2>
            <UserPlus size={16} /> Create user account
          </h2>
          <form onSubmit={handleCreateUser} className="admin-form">
            <label>
              <span>Full name</span>
              <input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
            </label>
            <label>
              <span>Email</span>
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </label>
            <label>
              <span>Temporary password</span>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                minLength={8}
                required
              />
            </label>
            <label>
              <span>Role</span>
              <select value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="user">User</option>
                <option value="admin">Admin</option>
              </select>
            </label>

            {feedback && (
              <div className={`admin-feedback ${feedback.type}`}>
                {feedback.type === "success" ? <CheckCircle2 size={14} /> : <AlertCircle size={14} />}
                {feedback.text}
              </div>
            )}

            <button type="submit" disabled={isSubmitting}>
              {isSubmitting ? "Creating…" : "Create account"}
            </button>
          </form>
        </section>

        <section className="admin-card">
          <h2>All uploaded documents</h2>
          <div className="admin-doc-list">
            {documents.length === 0 && <p className="admin-empty">No documents uploaded yet.</p>}
            {documents.map((doc) => (
              <div key={doc.id} className="admin-doc-row">
                <span className="admin-doc-name">{doc.filename}</span>
                <span className={`admin-doc-status ${doc.status}`}>{doc.status}</span>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
