import re
import time

from fastapi import APIRouter, Depends, HTTPException, Response, status
from google import genai
from google.genai import types
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent import _classify_model_error, _extract_text, _extract_usage
from app.auth import get_current_user
from app.cache import get_cache
from app.config import get_settings
from app.database import get_db
from app.models import AgentRun, Artifact, Conversation, User
from app.pricing import estimate_cost_usd
from app.providers import build_failover_chain, call_openai_compat_stream
from app.schemas import ArtifactCreate, ArtifactOut, GenerateArtifactRequest

router = APIRouter(prefix="/api/artifacts", tags=["artifacts"])

_FENCE_RE = re.compile(r"^```[a-zA-Z0-9_+-]*\n(.*?)\n```$", re.DOTALL)


def _strip_outer_fence(text: str) -> str:
    cleaned = text.strip()
    match = _FENCE_RE.match(cleaned)
    return match.group(1).strip() if match else cleaned


@router.get("", response_model=list[ArtifactOut])
def list_artifacts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ArtifactOut]:
    rows = db.scalars(
        select(Artifact).where(Artifact.user_id == current_user.id).order_by(Artifact.updated_at.desc())
    ).all()
    return [ArtifactOut.model_validate(row) for row in rows]


@router.post("", response_model=ArtifactOut, status_code=status.HTTP_201_CREATED)
def create_artifact(
    payload: ArtifactCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ArtifactOut:
    artifact = Artifact(
        user_id=current_user.id,
        title=payload.title.strip(),
        artifact_type=payload.artifact_type,
        language=payload.language.strip().lower(),
        summary=payload.summary.strip(),
        content=payload.content,
    )
    db.add(artifact)
    db.commit()
    db.refresh(artifact)
    return ArtifactOut.model_validate(artifact)


@router.post("/generate", response_model=ArtifactOut, status_code=status.HTTP_201_CREATED)
def generate_artifact(
    payload: GenerateArtifactRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ArtifactOut:
    settings = get_settings()
    allowed, retry_after = get_cache().check_rate_limit(
        f"studio:{current_user.id}", settings.rate_limit_chat_per_min, window_seconds=60
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit hit. Retry in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )

    chain = build_failover_chain(
        requested_provider=payload.provider,
        requested_model=payload.model,
        has_image=False,
        settings=settings,
    )
    if not chain:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No configured AI provider available. Add GEMINI_API_KEY, GROQ_API_KEY, or OPENROUTER_API_KEY.",
        )

    if payload.artifact_type == "html":
        system_prompt = (
            "Return ONLY a complete, self-contained single-file HTML document with inline <style> and "
            "<script>. No markdown code fences, no external CDN dependencies, clean modern dark UI."
        )
        language = "html"
    elif payload.artifact_type == "code":
        lang = payload.language.strip().lower() or "python"
        pyodide_note = (" Avoid input() and sys.stdin (browser Pyodide cannot read interactive stdin); use hardcoded sample test inputs and print() output instead." if lang in {"python", "py"} else "")
        system_prompt = (
            f"Return clean, production-ready, well-commented {lang} code only. "
            "Do not wrap the response in markdown prose outside the code." + pyodide_note
        )
        language = lang
    else:
        system_prompt = (
            "Write clear, structured, well-formatted Markdown (headings, bullets, concise paragraphs). "
            "Return only the Markdown document."
        )
        language = "markdown"

    started = time.perf_counter()
    raw_output = ""
    used_provider = chain[0][0]
    used_model = chain[0][1]
    failover_used = False
    p_tok = c_tok = t_tok = 0
    last_exc: Exception | None = None

    for idx, (prov, mod) in enumerate(chain):
        try:
            if prov == "gemini":
                client = genai.Client(api_key=settings.gemini_api_key)
                resp = client.models.generate_content(
                    model=mod,
                    contents=payload.prompt.strip(),
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=0.35,
                    ),
                )
                raw_output = _extract_text(resp)
                p_tok, c_tok, t_tok = _extract_usage(resp)
            else:
                chunks = []
                for ev in call_openai_compat_stream(
                    provider=prov,
                    model=mod,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": payload.prompt.strip()},
                    ],
                    tools=None,
                    temperature=0.35,
                ):
                    if ev["type"] == "token":
                        chunks.append(ev["delta"])
                    elif ev["type"] == "usage":
                        p_tok = int(ev.get("prompt_tokens", 0))
                        c_tok = int(ev.get("completion_tokens", 0))
                        t_tok = int(ev.get("total_tokens", p_tok + c_tok))
                raw_output = "".join(chunks).strip()
            used_provider = prov
            used_model = mod
            failover_used = idx > 0
            break
        except Exception as exc:
            last_exc = exc
            if _classify_model_error(exc) == "fatal":
                break
            continue
    else:
        assert last_exc is not None

    if not raw_output:
        detail = f"Generation failed: {str(last_exc)[:280]}" if last_exc else "Model returned an empty artifact."
        code = 429 if last_exc and "429" in str(last_exc) else 502
        raise HTTPException(status_code=code, detail=detail)

    cleaned = _strip_outer_fence(raw_output) if payload.artifact_type in {"html", "code"} else raw_output.strip()
    title = (payload.title or "").strip() or " ".join(payload.prompt.strip().split())[:60]
    artifact = Artifact(
        user_id=current_user.id,
        conversation_id=None,
        message_id=None,
        title=title,
        artifact_type=payload.artifact_type,
        language=language,
        summary=f"Generated in Studio with {used_provider}/{used_model}.",
        content=cleaned,
    )
    db.add(artifact)

    latest_conv = db.scalar(
        select(Conversation).where(Conversation.user_id == current_user.id).order_by(Conversation.id.desc())
    )
    if latest_conv is not None:
        db.add(
            AgentRun(
                user_id=current_user.id,
                conversation_id=latest_conv.id,
                message_id=None,
                provider=used_provider,
                model_used=used_model,
                retry_count=1 if failover_used else 0,
                failover_used=failover_used,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=t_tok,
                estimated_cost_usd=estimate_cost_usd(used_model, p_tok, c_tok, provider=used_provider),
                latency_ms=int((time.perf_counter() - started) * 1000),
                status="success",
            )
        )

    db.commit()
    db.refresh(artifact)
    return ArtifactOut.model_validate(artifact)


@router.delete("/{artifact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_artifact(
    artifact_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    artifact = db.scalar(
        select(Artifact).where(Artifact.id == artifact_id, Artifact.user_id == current_user.id)
    )
    if artifact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found")
    db.delete(artifact)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
