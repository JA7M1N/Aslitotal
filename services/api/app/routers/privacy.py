"""User rights: consents overview, data export, account deletion; public privacy contacts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import DataExport
from app.db.session import get_session
from app.errors import ApiError
from app.jobs import JobQueue, get_job_queue
from app.privacy.deletion import FINALIZE_AFTER_DAYS, delete_account
from app.routers.consents import ConsentOut, latest_consents
from app.storage import ObjectStore, get_store
from app.users import CurrentUser

router = APIRouter(tags=["privacy"])
Session = Annotated[AsyncSession, Depends(get_session)]
EXPORTS_PER_DAY = 3


@router.get("/me/consents", response_model=list[ConsentOut])
async def my_consents(user_id: CurrentUser, session: Session) -> list[ConsentOut]:
    return await latest_consents(session, user_id)


class ExportOut(BaseModel):
    export_id: str | None
    status: str  # none | queued | running | done | failed
    created_at: datetime | None = None
    download_url: str | None = None
    expires_at: datetime | None = None


def _export_out(e: DataExport | None, store: ObjectStore | None = None) -> ExportOut:
    if e is None:
        return ExportOut(export_id=None, status="none")
    s = get_settings()
    out = ExportOut(
        export_id=str(e.id),
        status=e.status,
        created_at=e.created_at,
        expires_at=e.created_at + timedelta(days=s.user_export_retention_days),
    )
    if store is not None and e.status == "done" and e.object_key:
        out.download_url = store.presign_get(e.object_key, s.upload_url_ttl_seconds)
    return out


@router.post("/me/export", status_code=202, response_model=ExportOut)
async def request_export(
    user_id: CurrentUser,
    session: Session,
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> ExportOut:
    """Start a JSON export of your data. Poll GET /v1/me/export for the download link."""
    since = datetime.now(UTC) - timedelta(days=1)
    n = await session.scalar(
        select(func.count())
        .select_from(DataExport)
        .where(DataExport.user_id == user_id, DataExport.created_at >= since)
    )
    if (n or 0) >= EXPORTS_PER_DAY:
        raise ApiError(429, "export_limit", f"up to {EXPORTS_PER_DAY} exports a day")
    e = DataExport(user_id=user_id, status="queued")
    session.add(e)
    await session.commit()
    await queue.enqueue("build_user_export", str(e.id))
    return _export_out(e)


@router.get("/me/export", response_model=ExportOut)
async def latest_export(
    user_id: CurrentUser,
    session: Session,
    store: Annotated[ObjectStore, Depends(get_store)],
) -> ExportOut:
    e = await session.scalar(
        select(DataExport)
        .where(DataExport.user_id == user_id)
        .order_by(DataExport.created_at.desc(), DataExport.id.desc())
        .limit(1)
    )
    return _export_out(e, store)


class DeleteOut(BaseModel):
    deleted: bool
    images_deleted: int
    contributions_detached: int
    final_removal_by: datetime
    message: str


@router.delete("/me", response_model=DeleteOut)
async def delete_me(
    user_id: CurrentUser,
    session: Session,
    store: Annotated[ObjectStore, Depends(get_store)],
) -> DeleteOut:
    now = datetime.now(UTC)
    rep = await delete_account(session, user_id, store, now=now)
    await session.commit()
    return DeleteOut(
        deleted=True,
        images_deleted=rep.images_deleted,
        contributions_detached=rep.contributions_detached,
        final_removal_by=now + timedelta(days=FINALIZE_AFTER_DAYS),
        message=(
            "Your account is closed and you are signed out everywhere. Screenshots are deleted and "
            "prices you shared are no longer linked to you. Remaining records are removed within "
            f"{FINALIZE_AFTER_DAYS} days."
        ),
    )


@router.get("/privacy")
async def privacy_info() -> dict[str, Any]:
    """Grievance contact and retention periods (shown in the app's Profile and on the web)."""
    s = get_settings()
    return {
        "grievance_officer": {"email": s.grievance_email, "response_days": 30},
        "retention_days": {
            "screenshots": s.image_retention_days,
            "raw_ocr_text": s.raw_ocr_retention_days,
            "quotes": s.quote_retention_days,
            "affiliate_clicks": s.affiliate_click_retention_days,
            "server_event_logs": s.analytics_retention_days,
            "data_exports": s.user_export_retention_days,
            "deleted_accounts": FINALIZE_AFTER_DAYS,
        },
        "not_affiliated": "Not affiliated with any platform.",
    }
