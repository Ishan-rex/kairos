from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.models import (
    AgentRun,
    Artifact,
    CalendarEvent,
    Conversation,
    Message,
    Note,
    PendingApproval,
    ToolCallLog,
    User,
)

DEMO_EMAIL = "demo@kairos.local"

POMODORO_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Focus Timer</title>
<style>
  body {
    margin: 0; font-family: system-ui, -apple-system, sans-serif;
    background: #0f172a; color: #f8fafc;
    display: grid; place-items: center; min-height: 100vh;
  }
  .card {
    background: #1e293b; border: 1px solid #334155; border-radius: 16px;
    padding: 28px 34px; text-align: center; width: 300px;
    box-shadow: 0 20px 40px rgba(0,0,0,0.35);
  }
  h2 { margin: 0 0 6px; font-size: 1.05rem; color: #a5b4fc; }
  .timer { font-size: 3.3rem; font-weight: 700; letter-spacing: 0.04em; margin: 16px 0; }
  .row { display: flex; gap: 10px; justify-content: center; margin-top: 12px; }
  button {
    padding: 9px 16px; border-radius: 8px; border: 1px solid #334155;
    background: #334155; color: #f8fafc; cursor: pointer; font-weight: 600;
  }
  button.primary { background: #6366f1; border-color: #6366f1; }
  button:hover { opacity: 0.92; }
  .modes button.active { border-color: #38bdf8; color: #7dd3fc; }
  .meta { margin-top: 14px; font-size: 0.8rem; color: #94a3b8; }
</style>
</head>
<body>
  <div class="card">
    <h2>KAIROS Focus Timer</h2>
    <div class="row modes">
      <button id="m25" class="active" onclick="setMode(25, 'Focus')">25m Focus</button>
      <button id="m5" onclick="setMode(5, 'Break')">5m Break</button>
    </div>
    <div class="timer" id="display">25:00</div>
    <div class="row">
      <button class="primary" id="toggleBtn" onclick="toggle()">Start</button>
      <button onclick="resetTimer()">Reset</button>
    </div>
    <div class="meta" id="status">Ready to start</div>
  </div>
  <script>
    let baseMinutes = 25, secondsLeft = 25 * 60, timerId = null, label = 'Focus';
    function render() {
      const m = String(Math.floor(secondsLeft / 60)).padStart(2, '0');
      const s = String(secondsLeft % 60).padStart(2, '0');
      document.getElementById('display').textContent = m + ':' + s;
    }
    function setMode(mins, nextLabel) {
      clearInterval(timerId); timerId = null;
      baseMinutes = mins; label = nextLabel; secondsLeft = mins * 60;
      document.getElementById('m25').classList.toggle('active', mins === 25);
      document.getElementById('m5').classList.toggle('active', mins === 5);
      document.getElementById('toggleBtn').textContent = 'Start';
      document.getElementById('status').textContent = label + ' mode selected';
      render();
    }
    function toggle() {
      if (timerId) {
        clearInterval(timerId); timerId = null;
        document.getElementById('toggleBtn').textContent = 'Resume';
        document.getElementById('status').textContent = 'Paused';
        return;
      }
      document.getElementById('toggleBtn').textContent = 'Pause';
      document.getElementById('status').textContent = label + ' session running...';
      timerId = setInterval(() => {
        if (secondsLeft <= 0) {
          clearInterval(timerId); timerId = null;
          document.getElementById('status').textContent = label + ' complete!';
          document.getElementById('toggleBtn').textContent = 'Start';
          return;
        }
        secondsLeft -= 1; render();
      }, 1000);
    }
    function resetTimer() { setMode(baseMinutes, label); }
    render();
  </script>
</body>
</html>
"""


PYODIDE_DEMO_PY = """# Runnable directly in your browser via Pyodide (WebAssembly) — zero backend cost!
import math

def percentiles(values):
    s = sorted(values)
    def pct(p):
        idx = min(len(s) - 1, max(0, math.ceil(p * len(s)) - 1))
        return s[idx]
    return pct(0.50), pct(0.95), pct(0.99)

latencies_ms = [18, 22, 19, 25, 31, 20, 420, 27, 21, 19, 240, 23]
p50, p95, p99 = percentiles(latencies_ms)

print(f"Samples analyzed: {len(latencies_ms)}")
print(f"p50 latency: {p50} ms")
print(f"p95 latency: {p95} ms")
print(f"p99 latency: {p99} ms")
print("Cache hits (< 30 ms):", sum(1 for x in latencies_ms if x < 30))
"""

RATE_LIMIT_PY = """# Sliding-window rate limiter using Redis sorted sets (Upstash-compatible)
import time
import redis

def allow_request(client: redis.Redis, key: str, limit: int = 20, window_s: int = 60) -> bool:
    now = time.time()
    pipe = client.pipeline()
    pipe.zremrangebyscore(key, 0, now - window_s)
    pipe.zcard(key)
    _, count = pipe.execute()
    if count >= limit:
        return False
    pipe.zadd(key, {f"{now:.6f}": now})
    pipe.expire(key, window_s + 5)
    pipe.execute()
    return True
"""

SYSTEM_DESIGN_DOC = """# KAIROS — Interview Architecture Notes

## Key Engineering Decisions
- **Manual tool loop vs. heavy framework:** Full control over Pydantic validation, Gemini 3 thought signatures, retries, and exact token accounting.
- **Native FastAPI SSE vs. WebSockets:** Unidirectional HTTP streaming passes cleanly through Render/Nginx proxies and keeps reconnect/keep-alive logic minimal.
- **Upstash Redis + in-memory fallback:** Delivers real TTL search caching, sliding-window rate limits, and idempotency keys while keeping local dev zero-dependency.
- **Human-in-the-loop safety:** Destructive actions (`delete_note`, `delete_calendar_event`) pause at a `pending_approvals` gate before executing.
- **Untrusted web fencing:** External search snippets are wrapped inside `<untrusted_web_content>` tags to blunt prompt-injection attacks.
"""


def get_or_seed_demo_user(db: Session) -> User:
    """Return the demo user, seeding showcase data once if it does not exist yet."""
    existing = db.scalar(select(User).where(User.email == DEMO_EMAIL))
    if existing is not None:
        return existing

    now = datetime.now(UTC)
    demo_user = User(
        name="Demo Reviewer",
        email=DEMO_EMAIL,
        password_hash=hash_password("demo-workspace-readonly-hint"),
        is_demo=True,
    )
    db.add(demo_user)
    db.flush()

    db.add_all(
        [
            Note(
                user_id=demo_user.id,
                title="FastAPI SSE Notes",
                content="FastAPI 0.135+ ships `fastapi.sse` with `EventSourceResponse` and `ServerSentEvent`. Works with POST via fetch() + ReadableStream.",
                tags=["fastapi", "sse", "backend"],
            ),
            Note(
                user_id=demo_user.id,
                title="Postgres Indexing Cheat Sheet",
                content="- Use **B-Tree** for equality/range queries (`user_id`, `start_time`).\n- Use **composite index** `(user_id, created_at)` for audit logs.",
                tags=["postgres", "sql", "interview"],
            ),
            Note(
                user_id=demo_user.id,
                title="Redis Patterns Used Here",
                content="1. TTL caching for `web_search` (15m)\n2. Sliding-window rate limiting on auth & chat\n3. Idempotency keys to stop double submits",
                tags=["redis", "caching"],
            ),
        ]
    )

    db.add_all(
        [
            CalendarEvent(
                user_id=demo_user.id,
                title="System Design Mock Interview",
                description="Review SSE streaming, Redis caching, and HITL approval flow.",
                start_time=now + timedelta(days=1, hours=3),
                end_time=now + timedelta(days=1, hours=4),
                location="Google Meet",
            ),
            CalendarEvent(
                user_id=demo_user.id,
                title="KAIROS Evaluation Run",
                description="Execute evals/run_eval.py against latest prompt and check p95 latency.",
                start_time=now + timedelta(days=2, hours=5),
                end_time=now + timedelta(days=2, hours=6),
                location="Local Lab",
            ),
        ]
    )

    conv = Conversation(
        user_id=demo_user.id,
        title="Build Focus Timer + Cache FastAPI Search",
        created_at=now - timedelta(minutes=18),
        updated_at=now - timedelta(minutes=17),
    )
    db.add(conv)
    db.flush()

    u_msg = Message(
        conversation_id=conv.id,
        role="user",
        content=(
            "Search FastAPI SSE docs, schedule a 1-hour review tomorrow, "
            "and build me a live Pomodoro timer widget in the Studio."
        ),
        predicted_intent="html",
        intent_confidence=0.84,
        injection_score=0.14,
        injection_flagged=False,
        created_at=now - timedelta(minutes=18),
    )
    a_msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=(
            "Done! I pulled FastAPI SSE documentation (served straight from the Redis cache in 2 ms), "
            "caught and self-corrected one invalid calendar timestamp before execution, scheduled your "
            "review event, and saved an interactive **Focus Timer** widget to your **Studio** tab — click "
            "**Open in Studio** below to run it live."
        ),
        created_at=now - timedelta(minutes=17),
    )
    db.add_all([u_msg, a_msg])
    db.flush()

    run1 = AgentRun(
        user_id=demo_user.id,
        conversation_id=conv.id,
        message_id=a_msg.id,
        provider="gemini",
        model_used="gemini-3.8-flash",
        retry_count=0,
        failover_used=False,
        prompt_tokens=1420,
        completion_tokens=690,
        total_tokens=2110,
        estimated_cost_usd=0.0036525,
        latency_ms=2450,
        status="success",
        created_at=now - timedelta(minutes=17),
    )
    run2 = AgentRun(
        user_id=demo_user.id,
        conversation_id=conv.id,
        message_id=None,
        provider="groq",
        model_used="openai/gpt-oss-120b",
        retry_count=1,
        failover_used=True,
        prompt_tokens=980,
        completion_tokens=310,
        total_tokens=1290,
        estimated_cost_usd=0.000333,
        latency_ms=1680,
        status="success",
        created_at=now - timedelta(hours=2),
    )
    db.add_all([run1, run2])

    logs = [
        ToolCallLog(
            user_id=demo_user.id,
            conversation_id=conv.id,
            message_id=a_msg.id,
            tool_name="web_search",
            arguments={"query": "FastAPI native SSE EventSourceResponse", "max_results": 3},
            result={"query": "FastAPI native SSE EventSourceResponse", "count": 2, "cache_hit": True},
            status="success",
            cache_hit=True,
            model_used="gemini-3.8-flash",
            latency_ms=2,
            created_at=now - timedelta(minutes=18),
        ),
        ToolCallLog(
            user_id=demo_user.id,
            conversation_id=conv.id,
            message_id=a_msg.id,
            tool_name="create_calendar_event",
            arguments={
                "title": "FastAPI SSE Review",
                "start_time": "2026-12-23T18:00:00Z",
                "end_time": "2026-12-23T17:00:00Z",
            },
            result={"status": "validation_error", "error": "end_time must be later than start_time"},
            status="validation_error",
            error_message="end_time must be later than start_time",
            cache_hit=False,
            model_used="gemini-3.8-flash",
            latency_ms=1,
            created_at=now - timedelta(minutes=17, seconds=40),
        ),
        ToolCallLog(
            user_id=demo_user.id,
            conversation_id=conv.id,
            message_id=a_msg.id,
            tool_name="create_calendar_event",
            arguments={
                "title": "FastAPI SSE Review",
                "start_time": "2026-12-23T18:00:00Z",
                "end_time": "2026-12-23T19:00:00Z",
            },
            result={"id": 1, "title": "FastAPI SSE Review"},
            status="success",
            cache_hit=False,
            model_used="gemini-3.8-flash",
            latency_ms=14,
            created_at=now - timedelta(minutes=17, seconds=25),
        ),
        ToolCallLog(
            user_id=demo_user.id,
            conversation_id=conv.id,
            message_id=a_msg.id,
            tool_name="create_artifact",
            arguments={"title": "KAIROS Focus Timer", "artifact_type": "html", "language": "html"},
            result={"id": 1, "title": "KAIROS Focus Timer", "artifact_type": "html"},
            status="success",
            cache_hit=False,
            model_used="gemini-3.8-flash",
            latency_ms=18,
            created_at=now - timedelta(minutes=17, seconds=5),
        ),
        ToolCallLog(
            user_id=demo_user.id,
            conversation_id=conv.id,
            message_id=None,
            tool_name="delete_note",
            arguments={"note_id": 99},
            result={"status": "awaiting_user_approval", "target": "Sample outdated draft"},
            status="rejected",
            error_message="User canceled destructive delete via HITL gate",
            cache_hit=False,
            model_used="gemini-3.5-flash-lite",
            latency_ms=4,
            created_at=now - timedelta(hours=2),
        ),
    ]
    db.add_all(logs)
    db.flush()

    db.add(
        PendingApproval(
            user_id=demo_user.id,
            conversation_id=conv.id,
            message_id=None,
            tool_log_id=logs[-1].id,
            tool_name="delete_note",
            target_id=99,
            target_label="Sample outdated draft",
            arguments={"note_id": 99},
            status="rejected",
            resolution_note="Canceled safely during HITL review.",
            resolved_at=now - timedelta(hours=1, minutes=58),
        )
    )

    db.add_all(
        [
            Artifact(
                user_id=demo_user.id,
                conversation_id=conv.id,
                message_id=a_msg.id,
                title="KAIROS Focus Timer",
                artifact_type="html",
                language="html",
                summary="Interactive 25m/5m Pomodoro timer running inside a sandboxed iframe.",
                content=POMODORO_HTML,
            ),
            Artifact(
                user_id=demo_user.id,
                conversation_id=None,
                message_id=None,
                title="Latency Percentiles (Run in Browser)",
                artifact_type="code",
                language="python",
                summary="Pure-Python demo you can execute right here with Pyodide WebAssembly.",
                content=PYODIDE_DEMO_PY,
            ),
            Artifact(
                user_id=demo_user.id,
                conversation_id=None,
                message_id=None,
                title="Redis Sliding-Window Rate Limiter",
                artifact_type="code",
                language="python",
                summary="Upstash-compatible sorted-set rate limiter in 14 lines.",
                content=RATE_LIMIT_PY,
            ),
            Artifact(
                user_id=demo_user.id,
                conversation_id=None,
                message_id=None,
                title="Architecture Talking Points",
                artifact_type="document",
                language="markdown",
                summary="One-page interview prep summary for KAIROS.",
                content=SYSTEM_DESIGN_DOC,
            ),
        ]
    )

    db.commit()
    db.refresh(demo_user)
    return demo_user
