import base64
from types import SimpleNamespace

from google.genai import types

from app.agent import generate_with_resilience, run_agent_turn, run_agent_turn_events
from app.models import Conversation, Note, User
from tests.conftest import register_and_get_headers


class FakeModels:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0
        self.recorded_contents = []

    def generate_content(self, contents=None, **_kwargs):
        self.recorded_contents.append(contents)
        resp = self._responses[self.calls]
        self.calls += 1
        if isinstance(resp, Exception):
            raise resp
        return resp


class FakeStreamingModels:
    def __init__(self, chunk_sequences):
        self._sequences = list(chunk_sequences)
        self.calls = 0
        self.recorded_contents = []

    def generate_content_stream(self, contents=None, **_kwargs):
        self.recorded_contents.append(contents)
        seq = self._sequences[self.calls]
        self.calls += 1
        for item in seq:
            if isinstance(item, Exception):
                raise item
            yield item


class FakeGenAIClient:
    def __init__(self, responses):
        self.models = FakeModels(responses)


class FakeStreamingClient:
    def __init__(self, chunk_sequences):
        self.models = FakeStreamingModels(chunk_sequences)


def _usage(p=120, c=40):
    return SimpleNamespace(prompt_token_count=p, candidates_token_count=c, total_token_count=p + c)


def _fc_response(name: str, args: dict, call_id: str):
    fc = SimpleNamespace(name=name, args=args, id=call_id)
    part = types.Part.from_function_call(name=name, args=args)
    content = types.Content(role="model", parts=[part])
    return SimpleNamespace(
        function_calls=[fc],
        candidates=[SimpleNamespace(content=content)],
        text="",
        usage_metadata=_usage(),
    )


def _text_response(text: str):
    return SimpleNamespace(
        function_calls=[],
        candidates=[SimpleNamespace(content=types.Content(role="model", parts=[types.Part.from_text(text=text)]))],
        text=text,
        usage_metadata=_usage(200, 60),
    )


def _chunk_text(delta: str, usage=None):
    return SimpleNamespace(
        candidates=[SimpleNamespace(content=types.Content(role="model", parts=[types.Part.from_text(text=delta)]))],
        usage_metadata=usage,
    )


def _chunk_fc(name: str, args: dict, usage=None):
    part = types.Part.from_function_call(name=name, args=args)
    return SimpleNamespace(
        candidates=[SimpleNamespace(content=types.Content(role="model", parts=[part]))],
        usage_metadata=usage,
    )


def test_resilience_retries_503_and_fails_over():
    seen_models = []

    class FlakyModels:
        def generate_content(self, model, **_kwargs):
            seen_models.append(model)
            if model == "gemini-3.8-flash":
                raise RuntimeError("503 UNAVAILABLE high demand")
            return _text_response("Recovered on fallback")

    client = SimpleNamespace(models=FlakyModels())
    resp, used_model, retries, failover = generate_with_resilience(
        client,
        primary_model="gemini-3.8-flash",
        fallback_models=["gemini-3.5-flash-lite"],
        contents="hi",
        config=None,
        max_attempts_per_model=2,
        sleep_fn=lambda _s: None,
    )
    assert resp.text == "Recovered on fallback"
    assert used_model == "gemini-3.5-flash-lite"
    assert failover is True
    assert retries == 2
    assert seen_models == ["gemini-3.8-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"]


def test_agent_validation_recovery_artifact_and_hitl_approval_gate(client, db_session_factory):
    headers = register_and_get_headers(client, "agent@example.com", "Agent User")

    with db_session_factory() as db:
        user = db.query(User).filter(User.email == "agent@example.com").one()
        note = Note(user_id=user.id, title="Temp Draft", content="Old content", tags=["draft"])
        conv = Conversation(user_id=user.id, title="KAIROS Flow")
        db.add_all([note, conv])
        db.commit()
        db.refresh(note)
        db.refresh(conv)
        note_id = note.id

        fake_client = FakeGenAIClient(
            [
                _fc_response(
                    "create_calendar_event",
                    {
                        "title": "System design study",
                        "start_time": "2026-12-28T18:00:00Z",
                        "end_time": "2026-12-28T17:00:00Z",
                    },
                    "call-1",
                ),
                _fc_response(
                    "create_calendar_event",
                    {
                        "title": "System design study",
                        "start_time": "2026-12-28T18:00:00Z",
                        "end_time": "2026-12-28T19:00:00Z",
                    },
                    "call-2",
                ),
                _fc_response(
                    "create_artifact",
                    {
                        "title": "Binary Search Template",
                        "artifact_type": "code",
                        "language": "python",
                        "summary": "Iterative binary search.",
                        "content": "def bs(a, t):\n    pass",
                    },
                    "call-3",
                ),
                _fc_response("delete_note", {"note_id": note_id}, "call-4"),
                _text_response("Scheduled your session, saved the artifact, and queued deletion for approval."),
            ]
        )

        turn = run_agent_turn(
            db=db,
            user=user,
            conversation=conv,
            history=[],
            user_message_text="Schedule, write code, and delete draft.",
            client=fake_client,
        )
        db.commit()

        # Regression guard: Gemini API rejects role="tool" — every Content must be 'user' or 'model'.
        for contents_snapshot in fake_client.models.recorded_contents:
            for item in contents_snapshot:
                assert item.role in {"user", "model"}, f"Invalid Gemini role detected: {item.role}"

        assert "queued deletion" in turn.reply_text
        assert [log.status for log in turn.tool_logs] == [
            "validation_error",
            "success",
            "success",
            "awaiting_approval",
        ]
        assert len(turn.artifacts) == 1
        assert len(turn.approvals) == 1
        approval_id = turn.approvals[0].id
        assert turn.agent_run is not None and turn.agent_run.total_tokens > 0

    assert len(client.get("/api/notes", headers=headers).json()) == 1
    assert len(client.get("/api/artifacts", headers=headers).json()) == 1

    res = client.post(
        f"/api/approvals/{approval_id}/resolve",
        headers=headers,
        json={"decision": "approve"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "approved"
    assert client.get("/api/notes", headers=headers).json() == []

    summary = client.get("/api/analytics/summary", headers=headers).json()
    assert summary["total_agent_runs"] == 1
    assert summary["total_tool_calls"] == 4
    assert summary["validation_errors_caught"] == 1
    assert summary["pending_approvals"] == 0


def test_word_by_word_streaming_and_image_attachment_and_role_guard(db_session_factory, client):
    register_and_get_headers(client, "vision@example.com", "Vision User")
    tiny_png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
    )

    with db_session_factory() as db:
        user = db.query(User).filter(User.email == "vision@example.com").one()
        conv = Conversation(user_id=user.id, title="Vision stream test")
        db.add(conv)
        db.commit()
        db.refresh(conv)

        stream_client = FakeStreamingClient(
            [
                [_chunk_fc("create_note", {"title": "From Image", "content": "Saw 1x1 pixel"}, usage=_usage(80, 20))],
                [_chunk_text("Saved "), _chunk_text("your note "), _chunk_text("from the screenshot!", usage=_usage(150, 30))],
            ]
        )

        events = list(
            run_agent_turn_events(
                db=db,
                user=user,
                conversation=conv,
                history=[],
                user_message_text="Read this screenshot and save a note.",
                image_bytes=tiny_png,
                image_mime="image/png",
                client=stream_client,
            )
        )
        db.commit()

        # Verify image bytes were included on the initial user Content
        first_user_parts = stream_client.models.recorded_contents[0][0].parts
        assert any(getattr(p, "inline_data", None) is not None for p in first_user_parts)

        # Verify every turn role sent back to Gemini is strictly 'user' or 'model'
        for snapshot in stream_client.models.recorded_contents:
            for item in snapshot:
                assert item.role in {"user", "model"}

        # Verify token-by-token streaming deltas fired in order
        deltas = [e["data"]["delta"] for e in events if e["event"] == "token"]
        assert deltas == ["Saved ", "your note ", "from the screenshot!"]

        result = next(e["data"] for e in events if e["event"] == "result")
        assert result.reply_text == "Saved your note from the screenshot!"
        assert result.agent_run is not None
        assert result.agent_run.total_tokens == 280


def test_sse_stream_and_idempotency_and_export(client, monkeypatch):
    headers = register_and_get_headers(client, "sse@example.com", "SSE User")
    tiny_png_b64 = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
    )

    def fake_turn_events(**_kwargs):
        yield {"event": "status", "data": {"message": "Step 1: streaming..."}}
        yield {"event": "token", "data": {"delta": "Streamed "}}
        yield {"event": "token", "data": {"delta": "reply works!"}}
        yield {
            "event": "result",
            "data": __import__("app.agent", fromlist=["AgentTurnResult"]).AgentTurnResult(
                reply_text="Streamed reply works!",
                tool_logs=[],
                artifacts=[],
                approvals=[],
                agent_run=None,
            ),
        }

    monkeypatch.setattr("app.routers.chat.run_agent_turn_events", fake_turn_events)

    stream_headers = {**headers, "Idempotency-Key": "unique-stream-1"}
    with client.stream(
        "POST",
        "/api/chat/stream",
        headers=stream_headers,
        json={
            "message": "",
            "mode": "auto",
            "image": {"filename": "bug.png", "mime_type": "image/png", "data_base64": tiny_png_b64},
        },
    ) as resp:
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")
        body = "".join(resp.iter_text())
        assert "event: status" in body
        assert "event: token" in body
        assert "event: reply" in body
        assert "bug.png" in body
        assert "Streamed reply works!" in body
        assert "event: done" in body

    convs = client.get("/api/conversations", headers=headers).json()
    assert len(convs) == 1
    conv_id = convs[0]["id"]

    with client.stream(
        "POST",
        "/api/chat/stream",
        headers=stream_headers,
        json={"message": "Hello stream", "mode": "auto"},
    ) as resp2:
        body2 = "".join(resp2.iter_text())
        assert "deduplicated" in body2

    assert len(client.get("/api/conversations", headers=headers).json()) == 1

    export_resp = client.get(f"/api/conversations/{conv_id}/export", headers=headers)
    assert export_resp.status_code == 200
    assert "Streamed reply works!" in export_resp.text
