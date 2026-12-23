import { useState } from "react";
import { motion } from "motion/react";
import { Cpu, Download, RefreshCw } from "lucide-react";
import { downloadTextFile } from "../api";
import SpotlightCard from "./SpotlightCard";

export default function InsightsPanel({ analytics, logs, onRefresh }) {
  const [statusFilter, setStatusFilter] = useState("");
  const [toolFilter, setToolFilter] = useState("");

  function applyFilter(nextStatus, nextTool) {
    setStatusFilter(nextStatus);
    setToolFilter(nextTool);
    onRefresh({ status: nextStatus, tool_name: nextTool });
  }

  function exportCsv() {
    const header = [
      "id",
      "created_at",
      "tool_name",
      "status",
      "cache_hit",
      "model_used",
      "latency_ms",
      "error_message",
    ];
    const rows = logs.map((l) =>
      header.map((k) => `"${String(l[k] ?? "").replace(/"/g, '""')}"`).join(",")
    );
    downloadTextFile(
      "kairos-tool-logs.csv",
      [header.join(","), ...rows].join("\n"),
      "text/csv;charset=utf-8"
    );
  }

  const maxToolCount = Math.max(1, ...(analytics?.tool_breakdown?.map((t) => t.count) || [1]));
  const ml = analytics?.local_ml;
  const intentMetrics = ml?.intent_router?.metrics;
  const injMetrics = ml?.injection_guard?.metrics;

  const kpis = analytics
    ? [
        {
          label: "Tool Success Rate",
          value: `${analytics.success_rate_pct}%`,
          sub: `${analytics.total_tool_calls} total tool calls`,
          tone: "emerald",
        },
        {
          label: "Validation Caught",
          value: analytics.validation_errors_caught,
          sub: "Blocked bad payloads pre-exec",
          tone: "amber",
        },
        {
          label: "Injection Alerts",
          value: analytics.injection_flags_total ?? 0,
          sub: "Flagged by local ML guard",
          tone: "violet",
        },
        {
          label: "Cache Hit Rate",
          value: `${analytics.cache_hit_rate_pct}%`,
          sub: `${analytics.cache_hits} hits · ${analytics.cache_backend}`,
          tone: "cyan",
        },
        {
          label: "Latency p50 / p95",
          value: `${analytics.p50_latency_ms} / ${analytics.p95_latency_ms}`,
          sub: "milliseconds",
          tone: "indigo",
        },
        {
          label: "Est. Cost / 1K Runs",
          value: `$${analytics.projected_cost_per_1k_runs_usd.toFixed(2)}`,
          sub: `${analytics.total_tokens.toLocaleString()} tok · $${analytics.estimated_cost_usd.toFixed(4)}`,
          tone: "violet",
        },
      ]
    : [];

  return (
    <div className="panel-scroll">
      {analytics && (
        <>
          <div className="kpi-grid">
            {kpis.map((k, idx) => (
              <motion.div
                key={k.label}
                initial={{ opacity: 0, y: 14 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: idx * 0.045, duration: 0.35 }}
              >
                <SpotlightCard className={`kpi-card kpi-${k.tone}`}>
                  <div className="kpi-label">{k.label}</div>
                  <div className="kpi-value">{k.value}</div>
                  <div className="kpi-sub">{k.sub}</div>
                </SpotlightCard>
              </motion.div>
            ))}
          </div>

          {ml && (
            <SpotlightCard className="card ml-showcase-card" style={{ marginBottom: 18 }}>
              <div className="card-top">
                <h4 style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <Cpu size={16} className="accent-cyan" />
                  From-Scratch Local ML Models (TF-IDF + Logistic Regression · 0 Pretrained LLM Weights)
                </h4>
                <span className="badge success">pure-python serving</span>
              </div>
              <div className="analytics-split" style={{ marginBottom: 0 }}>
                <div className="ml-stat-box">
                  <strong>Intent Router (7-class)</strong>
                  <div className="meta">
                    {intentMetrics?.samples ?? 0} samples · {intentMetrics?.features ?? 0} n-gram
                    features · {ml.intent_router?.model_kb ?? 0} KB JSON
                  </div>
                  <div className="ml-metric-line">
                    <span>
                      5-fold CV Accuracy:{" "}
                      <strong>{((intentMetrics?.accuracy ?? 0) * 100).toFixed(1)}%</strong>
                    </span>
                    <span>
                      Macro F1: <strong>{(intentMetrics?.macro_f1 ?? 0).toFixed(3)}</strong>
                    </span>
                  </div>
                  <div className="bar-track" style={{ marginTop: 4 }}>
                    <motion.div
                      className="bar-fill"
                      initial={{ width: 0 }}
                      animate={{ width: `${Math.round((intentMetrics?.accuracy ?? 0) * 100)}%` }}
                      transition={{ duration: 0.75, ease: [0.22, 1, 0.36, 1] }}
                    />
                  </div>
                </div>
                <div className="ml-stat-box">
                  <strong>Prompt-Injection Guard (binary)</strong>
                  <div className="meta">
                    {injMetrics?.samples ?? 0} samples · {injMetrics?.features ?? 0} n-gram features
                    · {ml.injection_guard?.model_kb ?? 0} KB JSON
                  </div>
                  <div className="ml-metric-line">
                    <span>
                      5-fold CV Accuracy:{" "}
                      <strong>{((injMetrics?.accuracy ?? 0) * 100).toFixed(1)}%</strong>
                    </span>
                    <span>
                      Precision: <strong>{(injMetrics?.precision ?? 0).toFixed(3)}</strong>
                    </span>
                    <span>
                      ROC-AUC: <strong>{(injMetrics?.roc_auc ?? 0).toFixed(3)}</strong>
                    </span>
                  </div>
                  <div className="bar-track" style={{ marginTop: 4 }}>
                    <motion.div
                      className="bar-fill bar-cyan"
                      initial={{ width: 0 }}
                      animate={{ width: `${Math.round((injMetrics?.roc_auc ?? 0) * 100)}%` }}
                      transition={{ duration: 0.85, ease: [0.22, 1, 0.36, 1] }}
                    />
                  </div>
                </div>
              </div>
            </SpotlightCard>
          )}

          <div className="analytics-split">
            <SpotlightCard className="card">
              <h4>Tool Usage Breakdown</h4>
              {analytics.tool_breakdown.length === 0 ? (
                <p className="meta">No tool activity yet.</p>
              ) : (
                analytics.tool_breakdown.map((tool, idx) => (
                  <div key={tool.tool_name} className="bar-row">
                    <div className="bar-meta">
                      <span>{tool.tool_name}</span>
                      <span className="meta">
                        {tool.count} calls · avg {tool.avg_latency_ms} ms
                      </span>
                    </div>
                    <div className="bar-track">
                      <motion.div
                        className="bar-fill"
                        initial={{ width: 0 }}
                        animate={{ width: `${Math.round((tool.count / maxToolCount) * 100)}%` }}
                        transition={{ delay: idx * 0.05, duration: 0.65, ease: [0.22, 1, 0.36, 1] }}
                      />
                    </div>
                  </div>
                ))
              )}
            </SpotlightCard>

            <SpotlightCard className="card">
              <h4>Multi-Provider Resilience &amp; Cost</h4>
              {analytics.model_breakdown.length === 0 ? (
                <p className="meta">Run a prompt to record provider usage, retries, and failovers.</p>
              ) : (
                <div className="logs-table-wrap">
                  <table className="logs-table">
                    <thead>
                      <tr>
                        <th>Provider</th>
                        <th>Model</th>
                        <th>Runs</th>
                        <th>Failovers</th>
                        <th>Retries</th>
                        <th>Est. USD</th>
                      </tr>
                    </thead>
                    <tbody>
                      {analytics.model_breakdown.map((m) => (
                        <tr key={`${m.provider}-${m.model_used}`}>
                          <td>
                            <span className="badge awaiting_approval">{m.provider || "gemini"}</span>
                          </td>
                          <td>
                            <strong>{m.model_used}</strong>
                          </td>
                          <td>{m.runs}</td>
                          <td>{m.failover_runs}</td>
                          <td>{m.total_retries}</td>
                          <td>${m.estimated_cost_usd.toFixed(4)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </SpotlightCard>
          </div>
        </>
      )}

      <div className="toolbar">
        <select
          className="select"
          style={{ maxWidth: 190 }}
          value={statusFilter}
          onChange={(e) => applyFilter(e.target.value, toolFilter)}
        >
          <option value="">All statuses</option>
          <option value="success">success</option>
          <option value="validation_error">validation_error</option>
          <option value="awaiting_approval">awaiting_approval</option>
          <option value="rejected">rejected</option>
          <option value="error">error</option>
        </select>

        <select
          className="select"
          style={{ maxWidth: 220 }}
          value={toolFilter}
          onChange={(e) => applyFilter(statusFilter, e.target.value)}
        >
          <option value="">All tools</option>
          <option value="web_search">web_search</option>
          <option value="create_calendar_event">create_calendar_event</option>
          <option value="list_calendar_events">list_calendar_events</option>
          <option value="delete_calendar_event">delete_calendar_event</option>
          <option value="create_note">create_note</option>
          <option value="search_notes">search_notes</option>
          <option value="delete_note">delete_note</option>
          <option value="create_artifact">create_artifact</option>
        </select>

        <button
          type="button"
          className="btn-inline"
          onClick={() => onRefresh({ status: statusFilter, tool_name: toolFilter })}
        >
          <RefreshCw size={14} /> Refresh
        </button>

        <button
          type="button"
          className="btn-inline"
          onClick={exportCsv}
          disabled={logs.length === 0}
        >
          <Download size={14} /> Export CSV
        </button>
      </div>

      {logs.length === 0 ? (
        <p className="meta">No tool calls logged yet. Send a task in Chat to see entries here.</p>
      ) : (
        <div className="logs-table-wrap">
          <table className="logs-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Tool</th>
                <th>Status</th>
                <th>Model</th>
                <th>Latency</th>
                <th>Arguments</th>
                <th>Result / Error</th>
              </tr>
            </thead>
            <tbody>
              {logs.map((log) => (
                <tr key={log.id}>
                  <td className="meta">{new Date(log.created_at).toLocaleString()}</td>
                  <td>
                    <strong>{log.tool_name}</strong>
                    {log.cache_hit && (
                      <div style={{ marginTop: 4 }}>
                        <span className="badge cache">CACHE HIT</span>
                      </div>
                    )}
                  </td>
                  <td>
                    <span className={`badge ${log.status}`}>{log.status}</span>
                  </td>
                  <td className="meta">{log.model_used || "—"}</td>
                  <td className="meta">{log.latency_ms} ms</td>
                  <td>
                    <pre>{JSON.stringify(log.arguments, null, 2)}</pre>
                  </td>
                  <td>
                    <pre>{log.error_message || JSON.stringify(log.result, null, 2)}</pre>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
