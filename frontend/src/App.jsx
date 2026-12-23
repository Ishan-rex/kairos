import { useCallback, useEffect, useState } from "react";
import { AnimatePresence, MotionConfig, motion } from "motion/react";
import {
  Activity,
  Calendar,
  LogOut,
  MessageSquare,
  Plus,
  Search,
  Sparkles,
  StickyNote,
  Trash2,
} from "lucide-react";
import {
  apiRequest,
  downloadTextFile,
  getToken,
  makeIdempotencyKey,
  setToken,
  streamChat,
} from "./api";
import AmbientBackground from "./components/AmbientBackground";
import AuthScreen from "./components/AuthScreen";
import CalendarPanel from "./components/CalendarPanel";
import ChatPanel from "./components/ChatPanel";
import CommandPalette from "./components/CommandPalette";
import InsightsPanel from "./components/InsightsPanel";
import LandingPage from "./components/LandingPage";
import NotesPanel from "./components/NotesPanel";
import StudioPanel from "./components/StudioPanel";

function getInitials(name = "") {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "KR";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

export default function App() {
  const [user, setUser] = useState(null);
  const [booting, setBooting] = useState(true);
  const [view, setView] = useState("landing"); // "landing" | "auth"
  const [authMode, setAuthMode] = useState("register");
  const [demoLoading, setDemoLoading] = useState(false);
  const [pendingPrompt, setPendingPrompt] = useState(null);

  const [backendStatus, setBackendStatus] = useState("checking");
  const [healthInfo, setHealthInfo] = useState(null);
  const [activeTab, setActiveTab] = useState("chat");
  const [paletteOpen, setPaletteOpen] = useState(false);

  const [conversations, setConversations] = useState([]);
  const [activeConvId, setActiveConvId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [mode, setMode] = useState("auto");
  const [sending, setSending] = useState(false);
  const [liveStatus, setLiveStatus] = useState("");
  const [liveTools, setLiveTools] = useState([]);
  const [liveDraft, setLiveDraft] = useState("");
  const [liveMl, setLiveMl] = useState(null);
  const [modelOptions, setModelOptions] = useState([]);
  const [selectedModelKey, setSelectedModelKey] = useState("auto");
  const [chatError, setChatError] = useState("");

  const [notes, setNotes] = useState([]);
  const [events, setEvents] = useState([]);
  const [artifacts, setArtifacts] = useState([]);
  const [selectedArtifactId, setSelectedArtifactId] = useState(null);
  const [logs, setLogs] = useState([]);
  const [analytics, setAnalytics] = useState(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setBackendStatus((prev) => (prev === "checking" ? "waking" : prev));
    }, 2500);

    apiRequest("/health", { auth: false })
      .then((health) => {
        setBackendStatus("ready");
        setHealthInfo(health);
      })
      .catch(() => setBackendStatus("offline"))
      .finally(() => clearTimeout(timer));

    return () => clearTimeout(timer);
  }, []);

  useEffect(() => {
    function onKeyDown(e) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const loadWorkspaceData = useCallback(async () => {
    const [convs, noteRows, eventRows, artRows, logRows, summary, modelsResp] = await Promise.all([
      apiRequest("/api/conversations"),
      apiRequest("/api/notes"),
      apiRequest("/api/calendar"),
      apiRequest("/api/artifacts"),
      apiRequest("/api/tool-logs"),
      apiRequest("/api/analytics/summary"),
      apiRequest("/api/models").catch(() => ({ models: [] })),
    ]);
    setConversations(convs);
    setNotes(noteRows);
    setEvents(eventRows);
    setArtifacts(artRows);
    setLogs(logRows);
    setAnalytics(summary);
    setModelOptions(modelsResp?.models || []);
    return convs;
  }, []);

  useEffect(() => {
    if (!getToken()) {
      setBooting(false);
      return;
    }
    apiRequest("/api/auth/me")
      .then(async (me) => {
        setUser(me);
        const convs = await loadWorkspaceData();
        if (convs.length > 0 && me.is_demo) {
          const detail = await apiRequest(`/api/conversations/${convs[0].id}`);
          setActiveConvId(convs[0].id);
          setMessages(detail.messages || []);
        }
      })
      .catch(() => {
        setToken(null);
        setUser(null);
      })
      .finally(() => setBooting(false));
  }, [loadWorkspaceData]);

  async function handleAuthenticated(authUser) {
    setUser(authUser);
    const convs = await loadWorkspaceData();
    if (pendingPrompt) {
      const queued = pendingPrompt;
      setPendingPrompt(null);
      setActiveConvId(null);
      setMessages([]);
      setActiveTab("chat");
      setTimeout(() => {
        handleSendMessage(queued, "auto", null);
      }, 150);
    } else if (convs.length > 0) {
      const detail = await apiRequest(`/api/conversations/${convs[0].id}`);
      setActiveConvId(convs[0].id);
      setMessages(detail.messages || []);
    }
  }

  async function handleLaunchDemoFromLanding(quickPromptText = null) {
    setDemoLoading(true);
    try {
      if (quickPromptText) setPendingPrompt(quickPromptText);
      const data = await apiRequest("/api/auth/demo", { method: "POST", auth: false });
      setToken(data.access_token);
      setUser(data.user);
      const convs = await loadWorkspaceData();
      if (quickPromptText) {
        setPendingPrompt(null);
        setActiveConvId(null);
        setMessages([]);
        setActiveTab("chat");
        setTimeout(() => {
          handleSendMessage(quickPromptText, "auto", null);
        }, 120);
      } else if (convs.length > 0) {
        const detail = await apiRequest(`/api/conversations/${convs[0].id}`);
        setActiveConvId(convs[0].id);
        setMessages(detail.messages || []);
      }
    } catch {
      // Fallback: open AuthScreen so the user sees the clear offline/error banner
      setAuthMode("login");
      setView("auth");
    } finally {
      setDemoLoading(false);
    }
  }

  function handleLogout() {
    setToken(null);
    setUser(null);
    setView("landing");
    setConversations([]);
    setActiveConvId(null);
    setMessages([]);
    setNotes([]);
    setEvents([]);
    setArtifacts([]);
    setSelectedArtifactId(null);
    setLogs([]);
    setAnalytics(null);
  }

  async function selectConversation(id) {
    setActiveConvId(id);
    setActiveTab("chat");
    setChatError("");
    const detail = await apiRequest(`/api/conversations/${id}`);
    setMessages(detail.messages || []);
  }

  function startNewChat() {
    setActiveConvId(null);
    setMessages([]);
    setChatError("");
    setActiveTab("chat");
  }

  async function deleteConversation(id, e) {
    e.stopPropagation();
    await apiRequest(`/api/conversations/${id}`, { method: "DELETE" });
    setConversations((prev) => prev.filter((c) => c.id !== id));
    if (activeConvId === id) {
      setActiveConvId(null);
      setMessages([]);
    }
  }

  async function handleSendMessage(text, selectedMode = mode, imageAttachment = null) {
    setSending(true);
    setChatError("");
    setLiveStatus("Connecting to SSE stream...");
    setLiveTools([]);
    setLiveDraft("");
    setLiveMl(null);
    const [provider, model] =
      selectedModelKey === "auto" ? ["auto", null] : selectedModelKey.split("::");
    const tempId = `temp-${Date.now()}`;
    const displayText = text || "Analyze this image clearly and help me act on it.";
    const previewUrl = imageAttachment?.preview_url || null;
    const apiImage = imageAttachment
      ? {
          filename: imageAttachment.filename,
          mime_type: imageAttachment.mime_type,
          data_base64: imageAttachment.data_base64,
        }
      : null;

    setMessages((prev) => [
      ...prev,
      {
        id: tempId,
        role: "user",
        content: displayText,
        attachment_name: imageAttachment?.filename || null,
        preview_url: previewUrl,
        tool_calls: [],
      },
    ]);

    try {
      let receivedReply = null;
      await streamChat({
        message: text,
        conversationId: activeConvId,
        mode: selectedMode,
        provider,
        model,
        image: apiImage,
        idempotencyKey: makeIdempotencyKey(),
        onEvent: (eventName, payload) => {
          if (eventName === "ml_analysis") {
            setLiveMl(payload);
          } else if (eventName === "status") {
            setLiveStatus(payload?.message || "Working...");
          } else if (eventName === "token") {
            setLiveDraft((prev) => prev + (payload?.delta || ""));
          } else if (eventName === "reset_draft") {
            setLiveDraft("");
          } else if (eventName === "tool_start") {
            setLiveTools((prev) => [...prev, { tool_name: payload.tool_name, status: "running" }]);
          } else if (eventName === "tool_result") {
            setLiveTools((prev) => {
              const copy = [...prev];
              const idx = copy.findIndex(
                (t) => t.tool_name === payload.tool_name && t.status === "running"
              );
              if (idx >= 0) copy[idx] = payload;
              else copy.push(payload);
              return copy;
            });
          } else if (eventName === "reply") {
            receivedReply = payload;
          } else if (eventName === "error") {
            throw new Error(payload?.detail || "Streaming error");
          }
        },
      });

      if (receivedReply) {
        setActiveConvId(receivedReply.conversation_id);
        const userMsgWithThumb = previewUrl
          ? { ...receivedReply.user_message, preview_url: previewUrl }
          : receivedReply.user_message;
        setMessages((prev) => [
          ...prev.filter((m) => m.id !== tempId),
          userMsgWithThumb,
          receivedReply.assistant_message,
        ]);
      }
      await loadWorkspaceData();
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== tempId));
      setChatError(err.message);
    } finally {
      setSending(false);
      setLiveStatus("");
      setLiveTools([]);
      setLiveDraft("");
      setLiveMl(null);
    }
  }

  async function handleResolveApproval(approvalId, decision) {
    await apiRequest(`/api/approvals/${approvalId}/resolve`, {
      method: "POST",
      body: { decision },
    });
    if (activeConvId) {
      const detail = await apiRequest(`/api/conversations/${activeConvId}`);
      setMessages(detail.messages || []);
    }
    await loadWorkspaceData();
  }

  async function handleExportChat() {
    if (!activeConvId) return;
    const md = await apiRequest(`/api/conversations/${activeConvId}/export`);
    downloadTextFile(`kairos-chat-${activeConvId}.md`, md, "text/markdown;charset=utf-8");
  }

  async function handleSearchNotes(query) {
    const suffix = query.trim() ? `?q=${encodeURIComponent(query.trim())}` : "";
    setNotes(await apiRequest(`/api/notes${suffix}`));
  }

  async function handleCreateNote(payload) {
    await apiRequest("/api/notes", { method: "POST", body: payload });
    setNotes(await apiRequest("/api/notes"));
  }

  async function handleDeleteNote(id) {
    await apiRequest(`/api/notes/${id}`, { method: "DELETE" });
    setNotes((prev) => prev.filter((n) => n.id !== id));
  }

  async function handleCreateEvent(payload) {
    await apiRequest("/api/calendar", { method: "POST", body: payload });
    setEvents(await apiRequest("/api/calendar"));
  }

  async function handleDeleteEvent(id) {
    await apiRequest(`/api/calendar/${id}`, { method: "DELETE" });
    setEvents((prev) => prev.filter((ev) => ev.id !== id));
  }

  async function handleGenerateArtifact(payload) {
    const art = await apiRequest("/api/artifacts/generate", { method: "POST", body: payload });
    await loadWorkspaceData();
    return art;
  }

  async function handleDeleteArtifact(id) {
    await apiRequest(`/api/artifacts/${id}`, { method: "DELETE" });
    setArtifacts((prev) => prev.filter((a) => a.id !== id));
    if (selectedArtifactId === id) setSelectedArtifactId(null);
  }

  async function handleSaveArtifactToNotes(art) {
    const body =
      art.artifact_type === "document"
        ? art.content
        : `\`\`\`${art.language}\n${art.content}\n\`\`\``;
    await apiRequest("/api/notes", {
      method: "POST",
      body: { title: art.title, content: body, tags: ["studio", art.artifact_type] },
    });
    await loadWorkspaceData();
    setActiveTab("notes");
  }

  async function handleRefreshLogs({ status = "", tool_name = "" } = {}) {
    const params = new URLSearchParams();
    if (status) params.set("status", status);
    if (tool_name) params.set("tool_name", tool_name);
    const qs = params.toString() ? `?${params.toString()}` : "";
    const [logRows, summary] = await Promise.all([
      apiRequest(`/api/tool-logs${qs}`),
      apiRequest("/api/analytics/summary"),
    ]);
    setLogs(logRows);
    setAnalytics(summary);
  }

  if (booting) {
    return (
      <MotionConfig reducedMotion="user">
        <AmbientBackground intensity="high" />
        <div className="boot-screen">
          <div className="brand-orb lg">
            <Sparkles size={22} />
          </div>
          <p className="meta">Loading KAIROS...</p>
        </div>
      </MotionConfig>
    );
  }

  if (!user) {
    return (
      <MotionConfig reducedMotion="user">
        <AmbientBackground intensity="high" />
        <div className="app-layer">
          <AnimatePresence mode="wait">
            {view === "landing" ? (
              <motion.div
                key="landing"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.25 }}
              >
                <LandingPage
                  backendStatus={backendStatus}
                  healthInfo={healthInfo}
                  demoLoading={demoLoading}
                  onOpenAuth={(nextMode) => {
                    setAuthMode(nextMode);
                    setView("auth");
                  }}
                  onLaunchDemo={handleLaunchDemoFromLanding}
                />
              </motion.div>
            ) : (
              <motion.div
                key="auth"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.25 }}
              >
                <AuthScreen
                  onAuthenticated={handleAuthenticated}
                  backendStatus={backendStatus}
                  initialMode={authMode}
                  pendingPrompt={pendingPrompt}
                  onBack={() => setView("landing")}
                />
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </MotionConfig>
    );
  }

  const headerTitles = {
    chat: conversations.find((c) => c.id === activeConvId)?.title || "New conversation",
    studio: "Code & Text Studio (Artifacts)",
    calendar: "Calendar",
    notes: "Notes",
    insights: "Observability & Tool Audit Logs",
  };

  const pendingApprovals = analytics?.pending_approvals || 0;
  const navItems = [
    { id: "chat", label: "Chat", icon: MessageSquare, pill: pendingApprovals > 0 ? `${pendingApprovals} gate` : null, warn: pendingApprovals > 0 },
    { id: "studio", label: "Studio", icon: Sparkles, pill: artifacts.length },
    { id: "calendar", label: "Calendar", icon: Calendar, pill: events.length },
    { id: "notes", label: "Notes", icon: StickyNote, pill: notes.length },
    { id: "insights", label: "Insights & Logs", icon: Activity, pill: logs.length },
  ];

  const paletteActions = [
    { id: "new-chat", label: "New Chat Conversation", hint: "Chat", run: startNewChat },
    { id: "go-studio", label: "Open Code & Text Studio", hint: "Artifacts", run: () => setActiveTab("studio") },
    { id: "go-notes", label: "Open Notes", hint: `${notes.length} saved`, run: () => setActiveTab("notes") },
    { id: "go-calendar", label: "Open Calendar", hint: `${events.length} events`, run: () => setActiveTab("calendar") },
    { id: "go-insights", label: "Open Insights & Tool Logs", hint: "Metrics", run: () => setActiveTab("insights") },
    { id: "sign-out-landing", label: "Sign Out to Landing Page", hint: "Home", run: handleLogout },
    ...(activeConvId
      ? [{ id: "export", label: "Export Active Chat as Markdown", hint: ".md", run: handleExportChat }]
      : []),
  ];

  const configuredCount = (healthInfo?.configured_providers || []).length;
  const anyProviderReady = configuredCount > 0 || Boolean(healthInfo?.gemini_configured);
  const cacheLabel = healthInfo?.cache_backend === "redis" ? "Redis Live" : "Memory Cache";

  return (
    <MotionConfig reducedMotion="user">
      <AmbientBackground intensity="subtle" />
      <div className="shell app-layer">
        <aside className="sidebar">
          <div className="sidebar-brand">
            <div className="brand-orb">
              <Sparkles size={16} />
            </div>
            <strong className="sidebar-brand-name">KAIROS</strong>
            <span className="pro-pill">PRO</span>
          </div>

          <button type="button" className="cmd-btn" onClick={() => setPaletteOpen(true)}>
            <span style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <Search size={13} /> Quick actions...
            </span>
            <kbd>Ctrl+K</kbd>
          </button>

          <nav className="nav-tabs">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`nav-tab ${isActive ? "active" : ""}`}
                  onClick={() => setActiveTab(item.id)}
                >
                  {isActive && (
                    <motion.span
                      layoutId="navActivePill"
                      className="nav-active-bg"
                      transition={{ type: "spring", stiffness: 380, damping: 32 }}
                    />
                  )}
                  <span className="nav-tab-left">
                    <Icon size={16} /> {item.label}
                  </span>
                  {item.pill !== null && (
                    <span className={`count-pill ${item.warn ? "warn" : ""}`}>{item.pill}</span>
                  )}
                </button>
              );
            })}
          </nav>

          <div className="conv-section">
            <div className="conv-header">
              <span>Conversations</span>
              <button type="button" className="btn-icon" title="New chat" onClick={startNewChat}>
                <Plus size={15} />
              </button>
            </div>
            <div className="conv-list">
              {conversations.map((conv) => (
                <button
                  key={conv.id}
                  type="button"
                  className={`conv-item ${
                    activeConvId === conv.id && activeTab === "chat" ? "active" : ""
                  }`}
                  onClick={() => selectConversation(conv.id)}
                >
                  <span className="conv-title">{conv.title}</span>
                  <span
                    className="btn-icon"
                    role="button"
                    tabIndex={0}
                    onClick={(e) => deleteConversation(conv.id, e)}
                    onKeyDown={(e) => e.key === "Enter" && deleteConversation(conv.id, e)}
                  >
                    <Trash2 size={13} />
                  </span>
                </button>
              ))}
            </div>
          </div>

          <div className="user-footer">
            <div className="user-avatar">{getInitials(user.name)}</div>
            <div className="user-meta">
              <div className="user-name">{user.name}</div>
              <div className="user-email">{user.email}</div>
            </div>
            <button type="button" className="btn-icon" title="Sign out" onClick={handleLogout}>
              <LogOut size={15} />
            </button>
          </div>
        </aside>

        <main className="main-pane">
          <header className="pane-header">
            <h2>{headerTitles[activeTab]}</h2>
            <div className="header-pills">
              {healthInfo?.local_ml_ready && (
                <span className="status-pill info">
                  <span className="pill-dot cyan" /> Local ML Guard
                </span>
              )}
              <span className="status-pill info">
                <span className="pill-dot violet" /> {cacheLabel}
              </span>
              <span className={`status-pill ${anyProviderReady ? "" : "warn"}`}>
                <span className={`pill-dot ${anyProviderReady ? "emerald" : "amber"}`} />
                {anyProviderReady
                  ? `${configuredCount || 1} Provider${configuredCount === 1 ? "" : "s"} Ready`
                  : "No API Key Configured"}
              </span>
            </div>
          </header>

          <AnimatePresence mode="wait">
            <motion.div
              key={activeTab}
              className="pane-body-transition"
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.2 }}
            >
              {activeTab === "chat" && (
                <ChatPanel
                  messages={messages}
                  sending={sending}
                  liveStatus={liveStatus}
                  liveTools={liveTools}
                  liveDraft={liveDraft}
                  liveMl={liveMl}
                  error={chatError}
                  mode={mode}
                  setMode={setMode}
                  modelOptions={modelOptions}
                  selectedModelKey={selectedModelKey}
                  setSelectedModelKey={setSelectedModelKey}
                  activeConvId={activeConvId}
                  onSend={handleSendMessage}
                  onResolveApproval={handleResolveApproval}
                  onOpenArtifact={(id) => {
                    setSelectedArtifactId(id);
                    setActiveTab("studio");
                  }}
                  onExportChat={handleExportChat}
                />
              )}
              {activeTab === "studio" && (
                <StudioPanel
                  artifacts={artifacts}
                  selectedId={selectedArtifactId}
                  modelOptions={modelOptions}
                  onSelect={setSelectedArtifactId}
                  onGenerate={handleGenerateArtifact}
                  onDelete={handleDeleteArtifact}
                  onSaveToNotes={handleSaveArtifactToNotes}
                />
              )}
              {activeTab === "calendar" && (
                <CalendarPanel
                  events={events}
                  onCreate={handleCreateEvent}
                  onDelete={handleDeleteEvent}
                />
              )}
              {activeTab === "notes" && (
                <NotesPanel
                  notes={notes}
                  onSearch={handleSearchNotes}
                  onCreate={handleCreateNote}
                  onDelete={handleDeleteNote}
                />
              )}
              {activeTab === "insights" && (
                <InsightsPanel analytics={analytics} logs={logs} onRefresh={handleRefreshLogs} />
              )}
            </motion.div>
          </AnimatePresence>
        </main>

        <CommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          actions={paletteActions}
        />
      </div>
    </MotionConfig>
  );
}
