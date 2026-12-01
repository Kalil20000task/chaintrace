"""DTOs (Pydantic): request validation and response shapes. Invalid input never reaches the pipeline."""
from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field, field_validator

from app.domain.address import InvalidAddress, detect_chain
from app.domain.models import Chain


class ScreeningRequest(BaseModel):
    address: str = Field(..., min_length=1, max_length=100, examples=["0x910cbd523d972eb0a6f4cae4618ad62622b39dbf"])
    chain: Chain | None = Field(None, description="Optional: detected from the address format")
    max_hops: int | None = Field(None, ge=1, le=4)

    @field_validator("address")
    @classmethod
    def valid_address(cls, v: str) -> str:
        try:
            detect_chain(v)
        except InvalidAddress as e:
            raise ValueError(str(e)) from e
        return v.strip()


def as_utc(v):
    """SQLite returns naive datetimes; everything is stored in UTC, so mark it explicitly."""
    if isinstance(v, datetime) and v.tzinfo is None:
        return v.replace(tzinfo=timezone.utc)
    return v


class JobOut(BaseModel):
    id: str
    address: str
    chain: str
    max_hops: int
    status: str
    stage: str | None
    error: str | None
    report_id: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}

    _utc = field_validator("created_at", "updated_at", mode="before")(as_utc)


class AnchorOut(BaseModel):
    status: str
    tx_hash: str | None
    anchored_at: datetime | None
    error: str | None

    _utc = field_validator("anchored_at", mode="before")(as_utc)


class ReportSummary(BaseModel):
    id: str
    address: str
    chain: str
    score: float
    level: str
    created_at: datetime
    anchor_status: str

    _utc = field_validator("created_at", mode="before")(as_utc)


class ReportOut(ReportSummary):
    hash: str
    anchor: AnchorOut
    report: dict


class VerificationOut(BaseModel):
    report_id: str
    status: str
    computed_hash: str
    stored_hash: str
    onchain_hash: str | None
    anchored_at: str | None
    anchor_tx: str | None
    message: str
