import math
from collections import defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.cache import get_cache
from app.database import get_db
from app.local_ml import get_local_ml_report
from app.models import AgentRun, Conversation, Message, PendingApproval, ToolCallLog, User
from app.schemas import AnalyticsSummaryOut, ModelStat, ToolStat

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


def _percentile(sorted_vals: list[int], pct: float) -> int:
    if not sorted_vals:
        return 0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil(pct * len(sorted_vals)) - 1))
    return int(sorted_vals[idx])


@router.get("/summary", response_model=AnalyticsSummaryOut)
def get_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalyticsSummaryOut:
    logs = list(
        db.scalars(select(ToolCallLog).where(ToolCallLog.user_id == current_user.id)).all()
    )
    runs = list(
        db.scalars(select(AgentRun).where(AgentRun.user_id == current_user.id)).all()
    )
    pending_count = (
        db.scalar(
            select(func.count(PendingApproval.id)).where(
                PendingApproval.user_id == current_user.id,
                PendingApproval.status == "pending",
            )
        )
        or 0
    )
    flagged_count = (
        db.scalar(
            select(func.count(Message.id))
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Conversation.user_id == current_user.id,
                Message.injection_flagged.is_(True),
            )
        )
        or 0
    )

    total_calls = len(logs)
    success_calls = sum(1 for row in logs if row.status == "success")
    validation_caught = sum(1 for row in logs if row.status == "validation_error")
    cache_hits = sum(1 for row in logs if row.cache_hit)
    search_calls = sum(1 for row in logs if row.tool_name == "web_search")

    latencies = sorted(row.latency_ms for row in logs)
    success_rate = round((success_calls / total_calls) * 100, 1) if total_calls else 0.0
    cache_hit_rate = round((cache_hits / search_calls) * 100, 1) if search_calls else 0.0

    total_runs = len(runs)
    total_tokens = sum(r.total_tokens for r in runs)
    total_cost = round(sum(r.estimated_cost_usd for r in runs), 6)
    projected_1k = round((total_cost / total_runs) * 1000, 4) if total_runs else 0.0

    tool_buckets: dict[str, list[ToolCallLog]] = defaultdict(list)
    for row in logs:
        tool_buckets[row.tool_name].append(row)
    tool_breakdown = sorted(
        [
            ToolStat(
                tool_name=name,
                count=len(items),
                success_count=sum(1 for i in items if i.status == "success"),
                avg_latency_ms=int(sum(i.latency_ms for i in items) / len(items)),
            )
            for name, items in tool_buckets.items()
        ],
        key=lambda t: t.count,
        reverse=True,
    )

    model_buckets: dict[tuple[str, str], list[AgentRun]] = defaultdict(list)
    for r in runs:
        model_buckets[(r.provider or "gemini", r.model_used)].append(r)
    model_breakdown = sorted(
        [
            ModelStat(
                provider=prov,
                model_used=name,
                runs=len(items),
                failover_runs=sum(1 for i in items if i.failover_used),
                total_retries=sum(i.retry_count for i in items),
                total_tokens=sum(i.total_tokens for i in items),
                estimated_cost_usd=round(sum(i.estimated_cost_usd for i in items), 6),
            )
            for (prov, name), items in model_buckets.items()
        ],
        key=lambda m: m.runs,
        reverse=True,
    )

    return AnalyticsSummaryOut(
        total_agent_runs=total_runs,
        total_tool_calls=total_calls,
        success_rate_pct=success_rate,
        validation_errors_caught=validation_caught,
        cache_hits=cache_hits,
        cache_hit_rate_pct=cache_hit_rate,
        p50_latency_ms=_percentile(latencies, 0.50),
        p95_latency_ms=_percentile(latencies, 0.95),
        total_tokens=total_tokens,
        estimated_cost_usd=total_cost,
        projected_cost_per_1k_runs_usd=projected_1k,
        pending_approvals=int(pending_count),
        cache_backend=get_cache().ping_status(),
        injection_flags_total=int(flagged_count),
        local_ml=get_local_ml_report(),
        tool_breakdown=tool_breakdown,
        model_breakdown=model_breakdown,
    )
