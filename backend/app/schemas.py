import base64
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

MAX_IMAGE_BYTES = 4 * 1024 * 1024  # 4 MB decoded limit
ALLOWED_IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp"}


def _parse_iso_datetime(value: str) -> datetime:
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


# ---------- Auth ----------

class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    is_demo: bool = False
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------- Notes ----------

class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=20000)
    tags: list[str] = Field(default_factory=list, max_length=15)

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, tags: list[str]) -> list[str]:
        return [t.strip().lower()[:40] for t in tags if t and t.strip()]


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1, max_length=20000)
    tags: list[str] | None = Field(default=None, max_length=15)

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, tags: list[str] | None) -> list[str] | None:
        if tags is None:
            return None
        return [t.strip().lower()[:40] for t in tags if t and t.strip()]


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    content: str
    tags: list[str]
    created_at: datetime
    updated_at: datetime


# ---------- Calendar ----------

class CalendarEventCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    start_time: datetime
    end_time: datetime | None = None
    location: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def check_time_order(self) -> "CalendarEventCreate":
        start = self.start_time if self.start_time.tzinfo else self.start_time.replace(tzinfo=UTC)
        if self.end_time is not None:
            end = self.end_time if self.end_time.tzinfo else self.end_time.replace(tzinfo=UTC)
            if end <= start:
                raise ValueError("end_time must be after start_time")
        return self


class CalendarEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    start_time: datetime
    end_time: datetime | None
    location: str
    created_at: datetime


# ---------- Artifacts (Code, Live HTML Widgets & Documents) ----------

ArtifactKind = Literal["code", "html", "document"]


class ArtifactCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    artifact_type: ArtifactKind = "code"
    language: str = Field(default="python", min_length=1, max_length=40)
    summary: str = Field(default="", max_length=500)
    content: str = Field(min_length=1, max_length=100000)


ProviderKind = Literal["auto", "gemini", "groq", "openrouter", "ollama"]


class GenerateArtifactRequest(BaseModel):
    prompt: str = Field(min_length=4, max_length=4000)
    artifact_type: ArtifactKind = "code"
    language: str = Field(default="python", max_length=40)
    title: str | None = Field(default=None, max_length=200)
    provider: ProviderKind = "auto"
    model: str | None = Field(default=None, max_length=120)


class ArtifactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    conversation_id: int | None
    message_id: int | None
    title: str
    artifact_type: str
    language: str
    summary: str
    content: str
    created_at: datetime
    updated_at: datetime


# ---------- Approvals (HITL Gate) ----------

class PendingApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    conversation_id: int
    message_id: int | None
    tool_log_id: int | None
    tool_name: str
    target_id: int
    target_label: str
    arguments: dict[str, Any]
    status: str
    resolution_note: str | None
    created_at: datetime
    resolved_at: datetime | None


class ApprovalResolveRequest(BaseModel):
    decision: Literal["approve", "reject"]


# ---------- Agent Runs, Tool Logs & Chat ----------

class ImageAttachment(BaseModel):
    filename: str = Field(default="image.png", min_length=1, max_length=200)
    mime_type: Literal["image/png", "image/jpeg", "image/webp"]
    data_base64: str = Field(min_length=1, max_length=6_000_000)

    @field_validator("data_base64")
    @classmethod
    def strip_data_url_and_validate(cls, value: str) -> str:
        raw = value.strip()
        if raw.startswith("data:") and "," in raw:
            raw = raw.split(",", 1)[1].strip()
        try:
            decoded = base64.b64decode(raw, validate=True)
        except Exception as exc:
            raise ValueError("Invalid base64 image data") from exc
        if not decoded:
            raise ValueError("Image payload is empty")
        if len(decoded) > MAX_IMAGE_BYTES:
            raise ValueError("Image must be 4 MB or smaller")
        return raw

    def to_bytes(self) -> bytes:
        return base64.b64decode(self.data_base64)


class AgentRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str = "gemini"
    model_used: str
    retry_count: int
    failover_used: bool
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    latency_ms: int
    status: str
    created_at: datetime


class ToolCallLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    conversation_id: int
    message_id: int | None
    tool_name: str
    arguments: dict[str, Any]
    result: dict[str, Any] | None
    status: str
    error_message: str | None
    cache_hit: bool = False
    model_used: str = ""
    latency_ms: int
    created_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    attachment_name: str | None = None
    attachment_mime: str | None = None
    predicted_intent: str | None = None
    intent_confidence: float | None = None
    injection_score: float | None = None
    injection_flagged: bool = False
    created_at: datetime
    tool_calls: list[ToolCallLogOut] = Field(default_factory=list)
    artifacts: list[ArtifactOut] = Field(default_factory=list)
    approvals: list[PendingApprovalOut] = Field(default_factory=list)


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=160)


class ConversationSummary(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class ConversationDetail(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[MessageOut]


class ChatRequest(BaseModel):
    message: str = Field(default="", max_length=4000)
    conversation_id: int | None = None
    mode: Literal["auto", "code", "html", "document"] = "auto"
    provider: ProviderKind = "auto"
    model: str | None = Field(default=None, max_length=120)
    image: ImageAttachment | None = None

    @model_validator(mode="after")
    def require_text_or_image(self) -> "ChatRequest":
        if not self.message.strip() and self.image is None:
            raise ValueError("Provide a message or attach an image.")
        if not self.message.strip() and self.image is not None:
            self.message = "Analyze this image clearly and help me act on it."
        return self


class ChatResponse(BaseModel):
    conversation_id: int
    conversation_title: str
    user_message: MessageOut
    assistant_message: MessageOut
    tool_calls: list[ToolCallLogOut]
    artifacts: list[ArtifactOut] = Field(default_factory=list)
    approvals: list[PendingApprovalOut] = Field(default_factory=list)
    run: AgentRunOut | None = None


# ---------- Analytics ----------

class ToolStat(BaseModel):
    tool_name: str
    count: int
    success_count: int
    avg_latency_ms: int


class ModelStat(BaseModel):
    provider: str = "gemini"
    model_used: str
    runs: int
    failover_runs: int
    total_retries: int
    total_tokens: int
    estimated_cost_usd: float


class AnalyticsSummaryOut(BaseModel):
    total_agent_runs: int
    total_tool_calls: int
    success_rate_pct: float
    validation_errors_caught: int
    cache_hits: int
    cache_hit_rate_pct: float
    p50_latency_ms: int
    p95_latency_ms: int
    total_tokens: int
    estimated_cost_usd: float
    projected_cost_per_1k_runs_usd: float
    pending_approvals: int
    cache_backend: str
    injection_flags_total: int = 0
    local_ml: dict[str, Any] = Field(default_factory=dict)
    tool_breakdown: list[ToolStat]
    model_breakdown: list[ModelStat]


# ---------- Strict Tool Argument Validation Schemas ----------

class WebSearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=200)
    max_results: int = Field(default=5, ge=1, le=8)


class CreateCalendarEventArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    start_time: str = Field(description="ISO-8601 datetime, e.g. 2026-12-23T18:00:00+05:30")
    end_time: str | None = None
    description: str = Field(default="", max_length=4000)
    location: str = Field(default="", max_length=200)

    @field_validator("start_time")
    @classmethod
    def validate_start(cls, value: str) -> str:
        _parse_iso_datetime(value)
        return value

    @field_validator("end_time")
    @classmethod
    def validate_end(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        _parse_iso_datetime(value)
        return value

    @model_validator(mode="after")
    def validate_order(self) -> "CreateCalendarEventArgs":
        if self.end_time and _parse_iso_datetime(self.end_time) <= _parse_iso_datetime(self.start_time):
            raise ValueError("end_time must be later than start_time")
        return self


class ListCalendarEventsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_date: str | None = None
    to_date: str | None = None
    limit: int = Field(default=20, ge=1, le=50)

    @field_validator("from_date", "to_date")
    @classmethod
    def validate_optional_date(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        _parse_iso_datetime(value)
        return value


class DeleteCalendarEventArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: int = Field(ge=1)


class CreateNoteArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=20000)
    tags: list[str] = Field(default_factory=list, max_length=15)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, tags: list[str]) -> list[str]:
        return [t.strip().lower()[:40] for t in tags if t and t.strip()]


class SearchNotesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(default="", max_length=200)
    limit: int = Field(default=10, ge=1, le=30)


class DeleteNoteArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note_id: int = Field(ge=1)


class CreateArtifactArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    artifact_type: ArtifactKind
    language: str = Field(default="markdown", min_length=1, max_length=40)
    content: str = Field(min_length=1, max_length=100000)
    summary: str = Field(default="", max_length=500)


TOOL_ARG_SCHEMAS: dict[str, type[BaseModel]] = {
    "web_search": WebSearchArgs,
    "create_calendar_event": CreateCalendarEventArgs,
    "list_calendar_events": ListCalendarEventsArgs,
    "delete_calendar_event": DeleteCalendarEventArgs,
    "create_note": CreateNoteArgs,
    "search_notes": SearchNotesArgs,
    "delete_note": DeleteNoteArgs,
    "create_artifact": CreateArtifactArgs,
}
