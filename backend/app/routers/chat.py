from collections.abc import AsyncIterable
from typing import Any

import anyio
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from fastapi.responses import PlainTextResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent import (
    AgentConfigurationError,
    AgentTurnResult,
    run_agent_turn,
    run_agent_turn_events,
)
from app.auth import get_current_user
from app.cache import get_cache
from app.config import get_settings
from app.database import get_db
from app.local_ml import classify_prompt
from app.models import (
    Artifact,
    Conversation,
    Message,
    PendingApproval,
    ToolCallLog,
    User,
    utcnow,
)
from app.schemas import (
    AgentRunOut,
    ArtifactOut,
    ChatRequest,
    ChatResponse,
    ConversationCreate,
    ConversationDetail,
    ConversationSummary,
    MessageOut,
    PendingApprovalOut,
    ToolCallLogOut,
)

router = APIRouter(prefix="/api", tags=["chat"])

_STREAM_DONE = object()


def _title_from_prompt(text: str) -> str:
    cleaned = " ".join(text.strip().split())
    return cleaned[:60] + ("..." if len(cleaned) > 60 else "")


def _serialize_message(
    msg: Message,
    tool_logs: list[ToolCallLog],
    artifacts: list[Artifact],
    approvals: list[PendingApproval],
) -> MessageOut:
    return MessageOut(
        id=msg.id,
        role=msg.role,
        content=msg.content,
        attachment_name=msg.attachment_name,
        attachment_mime=msg.attachment_mime,
        predicted_intent=msg.predicted_intent,
        intent_confidence=msg.intent_confidence,
        injection_score=msg.injection_score,
        injection_flagged=bool(msg.injection_flagged),
        created_at=msg.created_at,
        tool_calls=[ToolCallLogOut.model_validate(log) for log in tool_logs],
        artifacts=[ArtifactOut.model_validate(a) for a in artifacts],
        approvals=[PendingApprovalOut.model_validate(p) for p in approvals],
    )


def _enforce_chat_rate_limit(user_id: int) -> None:
    settings = get_settings()
    allowed, retry_after = get_cache().check_rate_limit(
        f"chat:{user_id}", settings.rate_limit_chat_per_min, window_seconds=60
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Chat rate limit reached. Retry in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )


def _get_or_create_conversation(
    db: Session, user: User, conversation_id: int | None, prompt_text: str
) -> Conversation:
    if conversation_id is None:
        conv = Conversation(user_id=user.id, title=_title_from_prompt(prompt_text))
        db.add(conv)
        db.flush()
        return conv

    conv = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    if conv.title == "New conversation":
        conv.title = _title_from_prompt(prompt_text)
    return conv


def _finalize_turn(
    db: Session,
    conv: Conversation,
    user_msg: Message,
    turn: AgentTurnResult,
) -> ChatResponse:
    assistant_msg = Message(conversation_id=conv.id, role="assistant", content=turn.reply_text)
    db.add(assistant_msg)
    db.flush()

    for log in turn.tool_logs:
        log.message_id = assistant_msg.id
    for art in turn.artifacts:
        art.message_id = assistant_msg.id
        art.conversation_id = conv.id
    for app_req in turn.approvals:
        app_req.message_id = assistant_msg.id
    if turn.agent_run is not None:
        turn.agent_run.message_id = assistant_msg.id

    conv.updated_at = utcnow()
    db.commit()

    db.refresh(user_msg)
    db.refresh(assistant_msg)
    for log in turn.tool_logs:
        db.refresh(log)
    for art in turn.artifacts:
        db.refresh(art)
    for app_req in turn.approvals:
        db.refresh(app_req)
    if turn.agent_run is not None:
        db.refresh(turn.agent_run)

    return ChatResponse(
        conversation_id=conv.id,
        conversation_title=conv.title,
        user_message=_serialize_message(user_msg, [], [], []),
        assistant_message=_serialize_message(
            assistant_msg, turn.tool_logs, turn.artifacts, turn.approvals
        ),
        tool_calls=[ToolCallLogOut.model_validate(log) for log in turn.tool_logs],
        artifacts=[ArtifactOut.model_validate(a) for a in turn.artifacts],
        approvals=[PendingApprovalOut.model_validate(p) for p in turn.approvals],
        run=AgentRunOut.model_validate(turn.agent_run) if turn.agent_run else None,
    )


def _next_gen_event(gen: Any) -> Any:
    try:
        return next(gen)
    except StopIteration:
        return _STREAM_DONE


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationSummary]:
    rows = db.execute(
        select(Conversation, func.count(Message.id))
        .outerjoin(Message, Message.conversation_id == Conversation.id)
        .where(Conversation.user_id == current_user.id)
        .group_by(Conversation.id)
        .order_by(Conversation.updated_at.desc())
    ).all()
    return [
        ConversationSummary(
            id=conv.id,
            title=conv.title,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            message_count=count,
        )
        for conv, count in rows
    ]


@router.post("/conversations", response_model=ConversationSummary, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationSummary:
    conv = Conversation(user_id=current_user.id, title=payload.title.strip())
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return ConversationSummary(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        message_count=0,
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationDetail:
    conv = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == current_user.id)
    )
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    messages = list(
        db.scalars(
            select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.asc())
        ).all()
    )
    logs = list(
        db.scalars(
            select(ToolCallLog)
            .where(ToolCallLog.conversation_id == conv.id)
            .order_by(ToolCallLog.id.asc())
        ).all()
    )
    arts = list(
        db.scalars(
            select(Artifact)
            .where(Artifact.conversation_id == conv.id)
            .order_by(Artifact.id.asc())
        ).all()
    )
    approvals = list(
        db.scalars(
            select(PendingApproval)
            .where(PendingApproval.conversation_id == conv.id)
            .order_by(PendingApproval.id.asc())
        ).all()
    )

    logs_by_msg: dict[int, list[ToolCallLog]] = {}
    for log in logs:
        if log.message_id is not None:
            logs_by_msg.setdefault(log.message_id, []).append(log)

    arts_by_msg: dict[int, list[Artifact]] = {}
    for art in arts:
        if art.message_id is not None:
            arts_by_msg.setdefault(art.message_id, []).append(art)

    apps_by_msg: dict[int, list[PendingApproval]] = {}
    for app_req in approvals:
        if app_req.message_id is not None:
            apps_by_msg.setdefault(app_req.message_id, []).append(app_req)

    return ConversationDetail(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[
            _serialize_message(
                m,
                logs_by_msg.get(m.id, []),
                arts_by_msg.get(m.id, []),
                apps_by_msg.get(m.id, []),
            )
            for m in messages
        ],
    )


@router.get("/conversations/{conversation_id}/export", response_class=PlainTextResponse)
def export_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    detail = get_conversation(conversation_id, current_user=current_user, db=db)
    lines = [f"# {detail.title}", ""]
    for msg in detail.messages:
        heading = "User" if msg.role == "user" else "KAIROS"
        lines.append(f"## {heading}")
        lines.append(msg.content)
        if msg.tool_calls:
            lines.append("")
            lines.append("**Tool Calls:**")
            for tc in msg.tool_calls:
                cache_tag = " (CACHE HIT)" if tc.cache_hit else ""
                lines.append(f"- `{tc.tool_name}` — **{tc.status}**{cache_tag} ({tc.latency_ms} ms)")
        lines.append("")
    return PlainTextResponse(
        content="\n".join(lines),
        headers={"Content-Disposition": f'attachment; filename="kairos-chat-{conversation_id}.md"'},
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    conv = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == current_user.id)
    )
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    db.delete(conv)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/chat", response_model=ChatResponse)
def send_chat_message(
    payload: ChatRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    _enforce_chat_rate_limit(current_user.id)
    cache = get_cache()
    idem_cache_key = None
    if idempotency_key and idempotency_key.strip():
        idem_cache_key = cache.hash_key("idem", f"{current_user.id}:{idempotency_key.strip()}")
        cached = cache.get_json(idem_cache_key)
        if cached is not None:
            return ChatResponse.model_validate(cached)

    prompt_text = payload.message.strip()
    conv = _get_or_create_conversation(db, current_user, payload.conversation_id, prompt_text)
    history = list(
        db.scalars(
            select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.asc())
        ).all()
    )

    image_bytes = payload.image.to_bytes() if payload.image else None
    image_mime = payload.image.mime_type if payload.image else None
    ml_info = classify_prompt(prompt_text)
    user_msg = Message(
        conversation_id=conv.id,
        role="user",
        content=prompt_text,
        attachment_name=payload.image.filename if payload.image else None,
        attachment_mime=image_mime,
        predicted_intent=ml_info["predicted_intent"],
        intent_confidence=ml_info["intent_confidence"],
        injection_score=ml_info["injection_score"],
        injection_flagged=bool(ml_info["injection_flagged"]),
    )
    db.add(user_msg)
    db.flush()

    try:
        turn = run_agent_turn(
            db=db,
            user=current_user,
            conversation=conv,
            history=history,
            user_message_text=prompt_text,
            mode=payload.mode,
            provider=payload.provider,
            model=payload.model,
            image_bytes=image_bytes,
            image_mime=image_mime,
            image_base64=payload.image.data_base64 if payload.image else None,
        )
    except AgentConfigurationError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except Exception as exc:
        db.rollback()
        err_text = str(exc)
        status_code = (
            status.HTTP_429_TOO_MANY_REQUESTS if "429" in err_text or "RESOURCE_EXHAUSTED" in err_text else 502
        )
        raise HTTPException(
            status_code=status_code,
            detail=f"LLM provider request failed: {err_text[:300]}",
        ) from exc

    response = _finalize_turn(db, conv, user_msg, turn)
    if idem_cache_key is not None:
        cache.set_json(idem_cache_key, response.model_dump(mode="json"), ttl_seconds=120)
    return response


@router.post("/chat/stream", response_class=EventSourceResponse)
async def stream_chat_message(
    payload: ChatRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AsyncIterable[ServerSentEvent]:
    _enforce_chat_rate_limit(current_user.id)
    cache = get_cache()
    idem_cache_key = None
    if idempotency_key and idempotency_key.strip():
        idem_cache_key = cache.hash_key("idem", f"{current_user.id}:{idempotency_key.strip()}")
        cached = cache.get_json(idem_cache_key)
        if cached is not None:
            yield ServerSentEvent(event="reply", data=cached)
            yield ServerSentEvent(event="done", data={"deduplicated": True})
            return

    prompt_text = payload.message.strip()
    conv = _get_or_create_conversation(db, current_user, payload.conversation_id, prompt_text)
    history = list(
        db.scalars(
            select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.asc())
        ).all()
    )

    image_bytes = payload.image.to_bytes() if payload.image else None
    image_mime = payload.image.mime_type if payload.image else None
    ml_info = classify_prompt(prompt_text)
    user_msg = Message(
        conversation_id=conv.id,
        role="user",
        content=prompt_text,
        attachment_name=payload.image.filename if payload.image else None,
        attachment_mime=image_mime,
        predicted_intent=ml_info["predicted_intent"],
        intent_confidence=ml_info["intent_confidence"],
        injection_score=ml_info["injection_score"],
        injection_flagged=bool(ml_info["injection_flagged"]),
    )
    db.add(user_msg)
    db.flush()

    yield ServerSentEvent(
        event="status",
        data={"message": "Running local ML classifier & starting agent loop...", "conversation_id": conv.id},
    )

    gen = run_agent_turn_events(
        db=db,
        user=current_user,
        conversation=conv,
        history=history,
        user_message_text=prompt_text,
        mode=payload.mode,
        provider=payload.provider,
        model=payload.model,
        image_bytes=image_bytes,
        image_mime=image_mime,
        image_base64=payload.image.data_base64 if payload.image else None,
    )

    turn_result: AgentTurnResult | None = None
    try:
        while True:
            item = await anyio.to_thread.run_sync(_next_gen_event, gen)
            if item is _STREAM_DONE:
                break
            ev_name = item["event"]
            if ev_name == "result":
                turn_result = item["data"]
            else:
                yield ServerSentEvent(event=ev_name, data=item["data"])

        if turn_result is None:
            raise RuntimeError("Agent turn ended without producing a result.")

        response = await anyio.to_thread.run_sync(_finalize_turn, db, conv, user_msg, turn_result)
        dumped = response.model_dump(mode="json")
        if idem_cache_key is not None:
            cache.set_json(idem_cache_key, dumped, ttl_seconds=120)
        yield ServerSentEvent(event="reply", data=dumped)
        yield ServerSentEvent(event="done", data={"conversation_id": conv.id})
    except AgentConfigurationError as exc:
        db.rollback()
        yield ServerSentEvent(event="error", data={"detail": str(exc), "status": 503})
    except Exception as exc:
        db.rollback()
        yield ServerSentEvent(
            event="error",
            data={"detail": f"LLM provider request failed: {str(exc)[:300]}", "status": 502},
        )


@router.get("/tool-logs", response_model=list[ToolCallLogOut])
def list_tool_logs(
    status_filter: str | None = Query(default=None, alias="status"),
    tool_name: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ToolCallLogOut]:
    stmt = select(ToolCallLog).where(ToolCallLog.user_id == current_user.id)
    if status_filter:
        stmt = stmt.where(ToolCallLog.status == status_filter)
    if tool_name:
        stmt = stmt.where(ToolCallLog.tool_name == tool_name)
    logs = db.scalars(stmt.order_by(ToolCallLog.created_at.desc()).limit(limit)).all()
    return [ToolCallLogOut.model_validate(log) for log in logs]
