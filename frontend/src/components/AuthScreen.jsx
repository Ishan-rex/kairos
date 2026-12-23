import { useEffect, useState } from "react";
import { motion, AnimatePresence } from "motion/react";
import { ArrowLeft, ShieldCheck, Sparkles } from "lucide-react";
import { apiRequest, setToken } from "../api";

export default function AuthScreen({
  onAuthenticated,
  backendStatus,
  initialMode = "login",
  onBack,
  pendingPrompt,
}) {
  const [mode, setMode] = useState(initialMode);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    setMode(initialMode);
    setError("");
  }, [initialMode]);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const endpoint = mode === "register" ? "/api/auth/register" : "/api/auth/login";
      const payload = mode === "register" ? { name, email, password } : { email, password };
      const data = await apiRequest(endpoint, { method: "POST", body: payload, auth: false });
      setToken(data.access_token);
      onAuthenticated(data.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDemo() {
    setError("");
    setSubmitting(true);
    try {
      const data = await apiRequest("/api/auth/demo", { method: "POST", auth: false });
      setToken(data.access_token);
      onAuthenticated(data.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-page">
      {onBack && (
        <motion.button
          type="button"
          className="auth-back-btn"
          onClick={onBack}
          initial={{ opacity: 0, x: -12 }}
          animate={{ opacity: 1, x: 0 }}
          whileHover={{ x: -2 }}
        >
          <ArrowLeft size={15} /> Back to Overview
        </motion.button>
      )}

      <motion.div
        className="auth-card-shell"
        initial={{ opacity: 0, y: 26, scale: 0.97 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
      >
        <div className="border-beam subtle" aria-hidden="true" />
        <div className="auth-card">
          <div className="brand-row">
            <div className="brand-orb lg">
              <Sparkles size={20} />
            </div>
            <div>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <h1 className="auth-logo-title">KAIROS</h1>
                <span className="pro-pill">PRO</span>
              </div>
              <span className="auth-logo-sub">Hybrid ML &amp; Multi-Provider Studio</span>
            </div>
          </div>

          {pendingPrompt && (
            <div className="banner info" style={{ marginTop: 12 }}>
              Queued prompt ready after sign-in: <em>&ldquo;{pendingPrompt.slice(0, 72)}&rdquo;</em>
            </div>
          )}

          {backendStatus === "waking" && (
            <div className="banner info">
              Waking up the backend server — free-tier hosting takes ~30–60s on the first request.
            </div>
          )}
          {backendStatus === "offline" && (
            <div className="banner error">
              Cannot reach the API server yet. Check VITE_API_URL or wait a moment and retry.
            </div>
          )}

          <div className="demo-box">
            <div className="demo-box-head">
              <ShieldCheck size={15} className="accent-cyan" />
              <strong>Recruiter / Reviewer Fast Track</strong>
            </div>
            <div className="demo-chips">
              <span className="demo-chip">Gemini · Groq · OpenRouter</span>
              <span className="demo-chip">From-Scratch ML Guard</span>
              <span className="demo-chip">Pyodide Python</span>
              <span className="demo-chip">Live Widget</span>
            </div>
            <motion.button
              type="button"
              className="btn-vibrant"
              style={{ width: "100%" }}
              whileHover={{ scale: 1.015 }}
              whileTap={{ scale: 0.985 }}
              onClick={handleDemo}
              disabled={submitting}
            >
              <Sparkles size={15} />
              {submitting ? "Launching Workspace..." : "Try Demo Workspace (No Sign-Up)"}
            </motion.button>
          </div>

          <div className="divider-text">or continue with account</div>

          <div className="auth-toggle">
            {["login", "register"].map((tab) => (
              <button
                key={tab}
                type="button"
                className={mode === tab ? "active" : ""}
                onClick={() => {
                  setMode(tab);
                  setError("");
                }}
              >
                {mode === tab && (
                  <motion.span
                    layoutId="authTabIndicator"
                    className="auth-tab-pill"
                    transition={{ type: "spring", stiffness: 380, damping: 30 }}
                  />
                )}
                <span className="auth-tab-text">
                  {tab === "login" ? "Sign in" : "Create account"}
                </span>
              </button>
            ))}
          </div>

          {error && <div className="banner error">{error}</div>}

          <form onSubmit={handleSubmit}>
            <AnimatePresence mode="wait">
              <motion.div
                key={mode}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -8 }}
                transition={{ duration: 0.2 }}
              >
                {mode === "register" && (
                  <div className="field">
                    <label htmlFor="name">Full name</label>
                    <input
                      id="name"
                      className="input"
                      type="text"
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Ishan Srivastava"
                      minLength={2}
                      required
                    />
                  </div>
                )}

                <div className="field">
                  <label htmlFor="email">Email address</label>
                  <input
                    id="email"
                    className="input"
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    required
                  />
                </div>

                <div className="field">
                  <label htmlFor="password">Password</label>
                  <input
                    id="password"
                    className="input"
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={mode === "register" ? "At least 8 characters" : "Your password"}
                    minLength={mode === "register" ? 8 : 1}
                    required
                  />
                </div>
              </motion.div>
            </AnimatePresence>

            <motion.button
              className="btn-primary"
              type="submit"
              disabled={submitting}
              whileHover={{ scale: 1.01 }}
              whileTap={{ scale: 0.985 }}
            >
              {submitting ? "Working..." : mode === "register" ? "Create account" : "Sign in"}
            </motion.button>
          </form>
        </div>
      </motion.div>
    </div>
  );
}
