from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import PendingApproval, ToolCallLog, User, utcnow
from app.schemas import ApprovalResolveRequest, PendingApprovalOut
from app.tools import execute_approved_action

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("", response_model=list[PendingApprovalOut])
def list_approvals(
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PendingApprovalOut]:
    stmt = select(PendingApproval).where(PendingApproval.user_id == current_user.id)
    if status_filter:
        stmt = stmt.where(PendingApproval.status == status_filter)
    rows = db.scalars(stmt.order_by(PendingApproval.created_at.desc())).all()
    return [PendingApprovalOut.model_validate(row) for row in rows]


@router.post("/{approval_id}/resolve", response_model=PendingApprovalOut)
def resolve_approval(
    approval_id: int,
    payload: ApprovalResolveRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PendingApprovalOut:
    approval = db.scalar(
        select(PendingApproval).where(
            PendingApproval.id == approval_id,
            PendingApproval.user_id == current_user.id,
        )
    )
    if approval is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")
    if approval.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval already resolved ({approval.status})",
        )

    if payload.decision == "approve":
        note = execute_approved_action(db, current_user, approval)
        approval.status = "approved"
        approval.resolution_note = note
        if approval.tool_log_id is not None:
            log = db.get(ToolCallLog, approval.tool_log_id)
            if log is not None:
                log.status = "success"
                log.result = {"approved": True, "outcome": note}
    else:
        approval.status = "rejected"
        approval.resolution_note = "Canceled safely by user."
        if approval.tool_log_id is not None:
            log = db.get(ToolCallLog, approval.tool_log_id)
            if log is not None:
                log.status = "rejected"
                log.error_message = "User canceled destructive action via HITL gate"

    approval.resolved_at = utcnow()
    db.commit()
    db.refresh(approval)
    return PendingApprovalOut.model_validate(approval)
