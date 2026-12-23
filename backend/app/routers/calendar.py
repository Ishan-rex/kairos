from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import CalendarEvent, User
from app.schemas import CalendarEventCreate, CalendarEventOut

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


def _ensure_tz(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@router.get("", response_model=list[CalendarEventOut])
def list_events(
    from_date: datetime | None = Query(default=None),
    to_date: datetime | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CalendarEventOut]:
    stmt = select(CalendarEvent).where(CalendarEvent.user_id == current_user.id)
    if from_date is not None:
        stmt = stmt.where(CalendarEvent.start_time >= _ensure_tz(from_date))
    if to_date is not None:
        stmt = stmt.where(CalendarEvent.start_time <= _ensure_tz(to_date))
    events = db.scalars(stmt.order_by(CalendarEvent.start_time.asc())).all()
    return [CalendarEventOut.model_validate(event) for event in events]


@router.post("", response_model=CalendarEventOut, status_code=status.HTTP_201_CREATED)
def create_event(
    payload: CalendarEventCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CalendarEventOut:
    event = CalendarEvent(
        user_id=current_user.id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        start_time=_ensure_tz(payload.start_time),
        end_time=_ensure_tz(payload.end_time) if payload.end_time else None,
        location=payload.location.strip(),
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return CalendarEventOut.model_validate(event)


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(
    event_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    event = db.scalar(
        select(CalendarEvent).where(CalendarEvent.id == event_id, CalendarEvent.user_id == current_user.id)
    )
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calendar event not found")
    db.delete(event)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
