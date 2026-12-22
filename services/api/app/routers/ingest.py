"""Ingestion of user-contributed checkout/bill screenshots (redacted OCR text first)."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.service import search_products
from app.compare.service import product_title
from app.config import get_settings
from app.db.models import Pincode, Quote, Verification
from app.db.session import get_session
from app.errors import ApiError
from app.jobs import JobQueue, get_job_queue
from app.matching.service import candidates_for
from app.storage import SCREENSHOT_PREFIX, ObjectStore, get_store
from app.users import CurrentUser, has_consent
from asli_core.domain import ConsentPurpose, PlatformId, VerificationStatus
from asli_core.domain.ids import uuid7
from asli_core.matching import ListingIn, match
from asli_core.parsing.redact import redact_lines
from asli_core.parsing.shared_text import extract_shared

router = APIRouter(prefix="/ingest", tags=["ingest"])
Session = Annotated[AsyncSession, Depends(get_session)]
Queue = Annotated[JobQueue, Depends(get_job_queue)]
Store = Annotated[ObjectStore, Depends(get_store)]
UPLOAD_ID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[0-9a-f]{4}-[0-9a-f]{12}$"
IMAGE_CONTENT_TYPE = "image/jpeg"


class Block(BaseModel):
    text: str = Field(max_length=1000)
    bbox: tuple[float, float, float, float] = (0, 0, 0, 0)


class ScreenshotTextIn(BaseModel):
    platform_hint: PlatformId | None = None
    captured_at: datetime
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")
    blocks: list[Block] = Field(min_length=1, max_length=500)
    image_upload_id: str | None = Field(default=None, pattern=UPLOAD_ID_PATTERN)
    # Set when verifying a quote (return nudge / quote detail): checked by the accuracy loop.
    quote_id: str | None = Field(default=None, pattern=UPLOAD_ID_PATTERN)


class VerificationCreated(BaseModel):
    verification_id: str


class UploadUrlOut(BaseModel):
    upload_id: str
    url: str
    method: str = "PUT"
    headers: dict[str, str]
    expires_in: int
    retention_days: int


class VerificationOut(BaseModel):
    verification_id: str
    status: VerificationStatus
    platform_id: PlatformId | None
    parsed: dict[str, Any] | None
    parse_confidence: float | None
    needs_review: bool


async def _require_contribute_consent(session: AsyncSession, user_id: str) -> None:
    if not await has_consent(session, user_id, ConsentPurpose.CONTRIBUTE_PRICES):
        raise ApiError(403, "consent_required", "contribute_prices consent is required")


def image_key(upload_id: str) -> str:
    return f"{SCREENSHOT_PREFIX}{upload_id}.jpg"


@router.post("/image-upload-url", response_model=UploadUrlOut)
async def image_upload_url(user_id: CurrentUser, session: Session, store: Store) -> UploadUrlOut:
    """Presigned PUT for the optional screenshot. Deleted after 7 days (lifecycle + purge job)."""
    await _require_contribute_consent(session, user_id)
    settings = get_settings()
    upload_id = str(uuid7())
    url = store.presign_put(
        image_key(upload_id), IMAGE_CONTENT_TYPE, settings.upload_url_ttl_seconds
    )
    return UploadUrlOut(
        upload_id=upload_id,
        url=url,
        headers={"Content-Type": IMAGE_CONTENT_TYPE},
        expires_in=settings.upload_url_ttl_seconds,
        retention_days=settings.image_retention_days,
    )


@router.post("/screenshot-text", status_code=202, response_model=VerificationCreated)
async def screenshot_text(
    body: ScreenshotTextIn, user_id: CurrentUser, session: Session, queue: Queue
) -> VerificationCreated:
    await _require_contribute_consent(session, user_id)
    now = datetime.now(UTC)
    settings = get_settings()
    recent = await session.scalar(
        select(func.count())
        .select_from(Verification)
        .where(Verification.user_id == user_id, Verification.created_at >= now - timedelta(days=1))
    )
    if (recent or 0) >= settings.contributions_per_day:
        raise ApiError(429, "rate_limited", "contribution limit reached, try again tomorrow")
    if body.quote_id is not None:
        owner = await session.scalar(select(Quote.user_id).where(Quote.id == body.quote_id))
        if owner is None or str(owner) != user_id:
            raise ApiError(404, "quote_not_found", "quote not found")
    if await session.get(Pincode, body.pincode) is None:
        raise ApiError(404, "unknown_pincode", "pincode not found")
    captured_at = (
        body.captured_at if body.captured_at.tzinfo else body.captured_at.replace(tzinfo=UTC)
    )
    if captured_at > now + timedelta(minutes=5) or captured_at < now - timedelta(days=30):
        raise ApiError(422, "invalid_captured_at", "captured_at must be within the last 30 days")
    # Defence in depth: the app already redacted on-device; redact again before storing.
    texts = redact_lines([b.text for b in body.blocks], body.pincode)
    blocks = [{"text": t, "bbox": list(b.bbox)} for t, b in zip(texts, body.blocks, strict=True)]
    v = Verification(
        user_id=user_id,
        platform_id=body.platform_hint,
        status=VerificationStatus.PENDING,
        pincode=body.pincode,
        captured_at=captured_at,
        raw_blocks=blocks,
        image_key=image_key(body.image_upload_id) if body.image_upload_id else None,
        quote_id=body.quote_id,
    )
    session.add(v)
    await session.commit()
    await queue.enqueue("parse_verification", str(v.id))
    return VerificationCreated(verification_id=str(v.id))


@router.get("/verifications/{verification_id}", response_model=VerificationOut)
async def get_verification(
    verification_id: str, user_id: CurrentUser, session: Session
) -> VerificationOut:
    v = await session.scalar(
        select(Verification).where(
            Verification.id == verification_id, Verification.user_id == user_id
        )
    )
    if v is None:
        raise ApiError(404, "not_found", "verification not found")
    return VerificationOut(
        verification_id=str(v.id),
        status=v.status,
        platform_id=v.platform_id,
        parsed=v.parsed,
        parse_confidence=v.parse_confidence,
        needs_review=v.needs_review,
    )


class SharedTextIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    pincode: str | None = Field(default=None, pattern=r"^[1-9][0-9]{5}$")


class SharedCandidate(BaseModel):
    product_id: str
    title: str


class SharedTextOut(BaseModel):
    title: str
    price_paise: int | None
    platform_id: PlatformId | None
    product_id: str | None
    match_status: str
    candidates: list[SharedCandidate]


@router.post("/shared-text", response_model=SharedTextOut)
async def shared_text(body: SharedTextIn, user_id: CurrentUser, session: Session) -> SharedTextOut:
    """A product shared from another app: extract title/pack/price and match it to our
    catalogue. Nothing is stored and the shared link is never fetched."""
    shared = extract_shared(body.text, body.pincode)
    if len(shared.title) < 3:
        raise ApiError(422, "no_product_text", "couldn't find a product name in the shared text")
    listing = ListingIn(shared.title, shared.platform_id.value if shared.platform_id else None)
    result = match(listing, await candidates_for(session, listing))
    product_id = result.product_id if result.status in ("auto", "review") else None
    found = await search_products(session, shared.title, 5)
    return SharedTextOut(
        title=shared.title,
        price_paise=shared.price_paise,
        platform_id=shared.platform_id,
        product_id=product_id,
        match_status=result.status if product_id else "none",
        candidates=[SharedCandidate(product_id=str(p.id), title=product_title(p)) for p in found],
    )
