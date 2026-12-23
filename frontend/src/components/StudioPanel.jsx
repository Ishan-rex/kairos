import { useEffect, useRef, useState } from "react";
import { motion } from "motion/react";
import {
  BookmarkPlus,
  Code2,
  Copy,
  Download,
  Eye,
  FileText,
  Globe,
  Pencil,
  Play,
  Sparkles,
  Square,
  Trash2,
} from "lucide-react";
import { downloadTextFile } from "../api";
import MarkdownView from "./MarkdownView";

const EXT_MAP = {
  python: "py",
  javascript: "js",
  typescript: "ts",
  cpp: "cpp",
  "c++": "cpp",
  c: "c",
  java: "java",
  sql: "sql",
  html: "html",
  css: "css",
  json: "json",
  markdown: "md",
};

export default function StudioPanel({
  artifacts,
  selectedId,
  modelOptions = [],
  onSelect,
  onGenerate,
  onDelete,
  onSaveToNotes,
}) {
  const active = artifacts.find((a) => a.id === selectedId) || artifacts[0] || null;
  const [viewMode, setViewMode] = useState("preview");
  const [copied, setCopied] = useState(false);

  const [editing, setEditing] = useState(false);
  const [codeDraft, setCodeDraft] = useState("");

  const workerRef = useRef(null);
  const runCounterRef = useRef(0);
  const [pyRunning, setPyRunning] = useState(false);
  const [pyStatus, setPyStatus] = useState("");
  const [pyLogs, setPyLogs] = useState([]);
  const [pyResult, setPyResult] = useState(null);
  const [pyStdin, setPyStdin] = useState("");

  const [genType, setGenType] = useState("html");
  const [genLang, setGenLang] = useState("python");
  const [genTitle, setGenTitle] = useState("");
  const [genPrompt, setGenPrompt] = useState("");
  const [genModelKey, setGenModelKey] = useState("auto");
  const [generating, setGenerating] = useState(false);
  const [genError, setGenError] = useState("");

  useEffect(() => {
    if (active) {
      setViewMode(active.artifact_type === "code" ? "code" : "preview");
      setCodeDraft(active.content);
      setEditing(false);
      setPyLogs([]);
      setPyStatus("");
      setPyResult(null);
      setPyStdin("");
    }
  }, [active?.id]);

  useEffect(() => {
    return () => {
      workerRef.current?.terminate();
      workerRef.current = null;
    };
  }, []);

  function getOrCreateWorker() {
    if (workerRef.current) return workerRef.current;
    const worker = new Worker("/pyodide-worker.js", { type: "module" });
    worker.onmessage = (event) => {
      const msg = event.data || {};
      if (msg.id !== runCounterRef.current) return;
      if (msg.type === "status") {
        setPyStatus(msg.message);
      } else if (msg.type === "stdout") {
        setPyLogs((prev) => [...prev, { kind: "out", text: msg.text }]);
      } else if (msg.type === "stderr") {
        setPyLogs((prev) => [...prev, { kind: "err", text: msg.text }]);
      } else if (msg.type === "done") {
        setPyRunning(false);
        setPyStatus(
          msg.ok ? `Finished in ${msg.elapsedMs} ms` : `Exited with error (${msg.elapsedMs} ms)`
        );
        setPyResult(msg.ok ? "ok" : "err");
      }
    };
    worker.onerror = (err) => {
      setPyRunning(false);
      setPyStatus("Pyodide worker failed to load.");
      setPyLogs((prev) => [...prev, { kind: "err", text: err.message || "Worker error" }]);
      setPyResult("err");
    };
    workerRef.current = worker;
    return worker;
  }

  function handleRunPython() {
    if (!active) return;
    setViewMode("code");
    setPyLogs([]);
    setPyResult(null);
    setPyRunning(true);
    setPyStatus("Starting Python 3.14 WebAssembly worker...");
    runCounterRef.current += 1;
    const worker = getOrCreateWorker();
    worker.postMessage({ id: runCounterRef.current, code: editing ? codeDraft : active.content, stdin: pyStdin });
  }

  function handleStopPython() {
    workerRef.current?.terminate();
    workerRef.current = null;
    runCounterRef.current += 1;
    setPyRunning(false);
    setPyResult("err");
    setPyStatus("Stopped — runtime terminated (next run reloads Pyodide).");
    setPyLogs((prev) => [...prev, { kind: "err", text: "[Execution stopped by user]" }]);
  }

  async function handleGenerate(e) {
    e.preventDefault();
    if (!genPrompt.trim() || generating) return;
    setGenerating(true);
    setGenError("");
    try {
      const [provider, model] = genModelKey === "auto" ? ["auto", null] : genModelKey.split("::");
      const created = await onGenerate({
        prompt: genPrompt.trim(),
        artifact_type: genType,
        language: genType === "html" ? "html" : genType === "document" ? "markdown" : genLang,
        title: genTitle.trim() || null,
        provider,
        model,
      });
      setGenPrompt("");
      setGenTitle("");
      if (created?.id) onSelect(created.id);
    } catch (err) {
      setGenError(err.message);
    } finally {
      setGenerating(false);
    }
  }

  function handleCopy() {
    if (!active) return;
    navigator.clipboard?.writeText(editing ? codeDraft : active.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  function handleDownload() {
    if (!active) return;
    const ext = EXT_MAP[active.language?.toLowerCase()] || "txt";
    const slug =
      active.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "artifact";
    downloadTextFile(`${slug}.${ext}`, editing ? codeDraft : active.content);
  }

  const isPython =
    active?.artifact_type === "code" &&
    ["python", "py"].includes((active.language || "").toLowerCase());
  const KindIcon =
    active?.artifact_type === "html" ? Globe : active?.artifact_type === "code" ? Code2 : FileText;

  return (
    <div className="studio-layout">
      <div className="studio-sidebar">
        <form className="studio-gen-card" onSubmit={handleGenerate}>
          <strong style={{ fontSize: "0.88rem", display: "flex", alignItems: "center", gap: 7 }}>
            <Sparkles size={15} className="accent-violet" /> Quick Studio Generator
          </strong>
          <select className="select" value={genType} onChange={(e) => setGenType(e.target.value)}>
            <option value="html">Live HTML/CSS/JS Widget</option>
            <option value="code">Code Generator</option>
            <option value="document">Text / Markdown Document</option>
          </select>
          {genType === "code" && (
            <select className="select" value={genLang} onChange={(e) => setGenLang(e.target.value)}>
              <option value="python">Python (runnable in browser!)</option>
              <option value="cpp">C++</option>
              <option value="javascript">JavaScript</option>
              <option value="sql">SQL</option>
              <option value="bash">Bash</option>
            </select>
          )}
          <select
            className="select"
            value={genModelKey}
            onChange={(e) => setGenModelKey(e.target.value)}
          >
            <option value="auto">Auto (Best Available)</option>
            {modelOptions.map((opt) => (
              <option
                key={`${opt.provider}::${opt.model}`}
                value={`${opt.provider}::${opt.model}`}
                disabled={!opt.configured}
              >
                {opt.label}
                {!opt.configured ? " (unconfigured)" : ""}
              </option>
            ))}
          </select>
          <input
            className="input"
            placeholder="Title (optional)"
            value={genTitle}
            onChange={(e) => setGenTitle(e.target.value)}
          />
          <textarea
            className="textarea"
            rows={3}
            placeholder={
              genType === "html"
                ? "e.g. Build a live Pomodoro timer or CGPA calculator..."
                : genType === "code"
                ? "e.g. Print Fibonacci numbers and compute latency p95..."
                : "e.g. Write a cold email for an ML internship..."
            }
            value={genPrompt}
            onChange={(e) => setGenPrompt(e.target.value)}
            required
          />
          {genError && (
            <div className="banner error" style={{ margin: 0 }}>
              {genError}
            </div>
          )}
          <motion.button
            type="submit"
            className="btn-vibrant"
            style={{ width: "100%" }}
            whileHover={{ scale: 1.015 }}
            whileTap={{ scale: 0.985 }}
            disabled={generating}
          >
            {generating ? "Generating..." : "Generate Artifact"}
          </motion.button>
        </form>

        <div className="conv-header">Saved Artifacts ({artifacts.length})</div>
        {artifacts.length === 0 ? (
          <p className="meta">No artifacts yet. Generate one above or ask KAIROS in Chat.</p>
        ) : (
          artifacts.map((art) => (
            <motion.button
              key={art.id}
              type="button"
              whileHover={{ x: 2 }}
              className={`studio-item ${active?.id === art.id ? "active" : ""}`}
              onClick={() => onSelect(art.id)}
            >
              <strong style={{ fontSize: "0.86rem" }}>{art.title}</strong>
              <span className="meta">
                {art.artifact_type.toUpperCase()} · {art.language}
              </span>
            </motion.button>
          ))
        )}
      </div>

      <div className="studio-viewer">
        {!active ? (
          <div className="empty-state">
            <div className="empty-hero-orb" aria-hidden="true">
              <Code2 size={22} />
            </div>
            <h3>Select or generate an Artifact</h3>
            <p className="empty-sub">
              HTML widgets run inside a sandboxed iframe (<code>allow-scripts</code> only). Python
              artifacts run locally in your browser via <strong>Pyodide WebAssembly</strong>.
            </p>
          </div>
        ) : (
          <>
            <div className="studio-toolbar">
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <span className="feat-icon-box sm">
                  <KindIcon size={16} />
                </span>
                <div>
                  <strong style={{ fontSize: "0.96rem" }}>{active.title}</strong>
                  <div className="meta">
                    {active.artifact_type.toUpperCase()} · {active.language}
                    {active.summary ? ` · ${active.summary}` : ""}
                  </div>
                </div>
              </div>
              <div style={{ display: "flex", gap: 7, flexWrap: "wrap" }}>
                {isPython && !pyRunning && (
                  <motion.button
                    type="button"
                    className="btn-inline success"
                    whileHover={{ scale: 1.03 }}
                    whileTap={{ scale: 0.96 }}
                    onClick={handleRunPython}
                  >
                    <Play size={14} /> Run Python
                  </motion.button>
                )}
                {isPython && pyRunning && (
                  <button type="button" className="btn-inline danger" onClick={handleStopPython}>
                    <Square size={13} /> Stop
                  </button>
                )}
                {isPython && (
                  <button
                    type="button"
                    className={`btn-inline ${editing ? "primary" : ""}`}
                    onClick={() => {
                      setViewMode("code");
                      setEditing((prev) => !prev);
                    }}
                  >
                    <Pencil size={13} /> {editing ? "View Lines" : "Edit Code"}
                  </button>
                )}
                {active.artifact_type !== "code" && (
                  <button
                    type="button"
                    className={`btn-inline ${viewMode === "preview" ? "primary" : ""}`}
                    onClick={() => setViewMode("preview")}
                  >
                    <Eye size={14} /> Preview
                  </button>
                )}
                <button
                  type="button"
                  className={`btn-inline ${viewMode === "code" && !editing ? "primary" : ""}`}
                  onClick={() => {
                    setEditing(false);
                    setViewMode("code");
                  }}
                >
                  <Code2 size={14} /> Source
                </button>
                <button type="button" className="btn-inline" onClick={handleCopy}>
                  <Copy size={14} /> {copied ? "Copied!" : "Copy"}
                </button>
                <button type="button" className="btn-inline" onClick={handleDownload}>
                  <Download size={14} /> Download
                </button>
                <button
                  type="button"
                  className="btn-inline"
                  onClick={() => onSaveToNotes(active)}
                >
                  <BookmarkPlus size={14} /> Save to Notes
                </button>
                <button
                  type="button"
                  className="btn-inline danger"
                  onClick={() => onDelete(active.id)}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            </div>

            <div className="studio-body">
              {active.artifact_type === "html" && viewMode === "preview" ? (
                <iframe
                  title={active.title}
                  className="sandbox-frame"
                  sandbox="allow-scripts"
                  srcDoc={active.content}
                />
              ) : active.artifact_type === "document" && viewMode === "preview" ? (
                <div className="card">
                  <MarkdownView content={active.content} />
                </div>
              ) : (
                <>
                  {editing ? (
                    <textarea
                      className="code-editor"
                      value={codeDraft}
                      onChange={(e) => setCodeDraft(e.target.value)}
                      spellCheck={false}
                    />
                  ) : (
                    <div className="code-surface">
                      {(editing ? codeDraft : active.content).split("\n").map((line, i) => (
                        <div key={i} className="code-line">
                          <span className="code-ln">{i + 1}</span>
                          <span className="code-text">{line || " "}</span>
                        </div>
                      ))}
                    </div>
                  )}

                  {isPython && (
                    <div style={{ marginTop: 12 }}>
                      <label className="meta" style={{ display: "block", marginBottom: 5 }}>
                        Stdin Input (optional - one line per input() call)
                      </label>
                      <textarea
                        className="code-editor"
                        style={{ minHeight: 72 }}
                        rows={3}
                        placeholder={'Example:\n1 0 -1 0 -2 2\n0'}
                        value={pyStdin}
                        onChange={(e) => setPyStdin(e.target.value)}
                        spellCheck={false}
                      />
                    </div>
                  )}

                  {isPython && (pyRunning || pyStatus || pyLogs.length > 0) && (
                    <motion.div
                      className="py-console"
                      initial={{ opacity: 0, y: 8 }}
                      animate={{ opacity: 1, y: 0 }}
                    >
                      <div className="py-console-head">
                        <span style={{ display: "flex", alignItems: "center", gap: 7 }}>
                          {pyRunning && <span className="pulse-dot" />}
                          <strong>Pyodide Browser Console (Python 3.14 WASM)</strong>
                        </span>
                        <span
                          className={`badge ${
                            pyRunning
                              ? "awaiting_approval"
                              : pyResult === "err"
                              ? "error"
                              : "success"
                          }`}
                        >
                          {pyRunning ? "running" : pyResult === "err" ? "error" : "ok"}
                        </span>
                      </div>
                      {pyStatus && (
                        <div className="meta" style={{ marginBottom: 6 }}>
                          {pyStatus}
                        </div>
                      )}
                      <pre className="py-console-body">
                        {pyLogs.length === 0 ? (
                          <span className="meta">Waiting for output...</span>
                        ) : (
                          pyLogs.map((entry, idx) => (
                            <span
                              key={idx}
                              className={entry.kind === "err" ? "py-err" : "py-out"}
                            >
                              {entry.text + "\n"}
                            </span>
                          ))
                        )}
                      </pre>
                    </motion.div>
                  )}
                </>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
