"""Watch / health-store connections.

Watches write into the phone's health store through their own app (Samsung Health, Mi
Fitness, Apple Health ...); this app reads from the store with the user's permission.
Nothing here talks to a watch. What this module owns is the user's consent:

  GET    /api/devices                  — which stores are connected, last sync
  PUT    /api/devices/{platform}       — connect (needs consent: true) / reconnect
  DELETE /api/devices/{platform}       — disconnect; ?delete_data=true also erases what was imported

platform is `health_connect` (Android) or `healthkit` (iOS). While a connection is not
active, POST /api/observations refuses readings from that source (403 device_not_connected).
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..auth import CurrentUser
from ..database import get_db
from ..models import DeviceConnection, HealthObservation
from ..sources import DEVICE_SOURCES

router = APIRouter(prefix="/api/devices", tags=["devices"])

# What a connection can ask for; anything else is refused so the consent screen stays honest.
ALLOWED_SCOPES = {"steps", "sleep", "heart_rate", "resting_heart_rate", "spo2"}


class ConnectBody(BaseModel):
    consent: bool
    scopes: list[str] = Field(min_length=1, max_length=len(ALLOWED_SCOPES))
    consent_version: str = Field("1", max_length=16)


class ConnectionOut(BaseModel):
    platform: str
    connected: bool
    connected_at: datetime
    last_sync_at: datetime | None
    revoked_at: datetime | None
    scopes: list[str]


class DisconnectOut(BaseModel):
    platform: str
    deleted_readings: int


def _check_platform(platform: str) -> None:
    if platform not in DEVICE_SOURCES:
        raise HTTPException(status_code=404, detail=f"unknown platform; use one of {', '.join(DEVICE_SOURCES)}")


def _out(c: DeviceConnection) -> ConnectionOut:
    return ConnectionOut(platform=c.platform, connected=c.revoked_at is None, connected_at=c.connected_at,
                         last_sync_at=c.last_sync_at, revoked_at=c.revoked_at, scopes=c.scopes or [])


@router.get("", response_model=list[ConnectionOut])
def list_connections(current_user: CurrentUser, db: Session = Depends(get_db)):
    rows = db.scalars(select(DeviceConnection).where(DeviceConnection.user_id == current_user.id)
                      .order_by(DeviceConnection.platform))
    return [_out(c) for c in rows]


@router.put("/{platform}", response_model=ConnectionOut)
def connect(platform: str, body: ConnectBody, current_user: CurrentUser, db: Session = Depends(get_db)):
    _check_platform(platform)
    if not body.consent:
        raise HTTPException(status_code=422, detail="consent must be true to connect")
    unknown = set(body.scopes) - ALLOWED_SCOPES
    if unknown:
        raise HTTPException(status_code=422, detail=f"unknown scopes: {', '.join(sorted(unknown))}")
    now = datetime.now(timezone.utc)
    conn = db.get(DeviceConnection, (current_user.id, platform))
    if conn is None:
        conn = DeviceConnection(user_id=current_user.id, platform=platform, connected_at=now)
        db.add(conn)
    elif conn.revoked_at is not None:
        conn.connected_at = now          # a fresh consent, not a continuation of the old one
        conn.revoked_at = None
    conn.scopes = sorted(set(body.scopes))
    conn.consent_version = body.consent_version
    db.commit()
    db.refresh(conn)
    return _out(conn)


@router.delete("/{platform}", response_model=DisconnectOut)
def disconnect(platform: str, current_user: CurrentUser, db: Session = Depends(get_db),
               delete_data: bool = Query(False, description="Also erase everything imported from this source")):
    _check_platform(platform)
    conn = db.get(DeviceConnection, (current_user.id, platform))
    if conn is None:
        raise HTTPException(status_code=404, detail="Not connected")
    if conn.revoked_at is None:
        conn.revoked_at = datetime.now(timezone.utc)
    deleted = 0
    if delete_data:
        deleted = db.execute(delete(HealthObservation).where(
            HealthObservation.user_id == current_user.id, HealthObservation.source == platform)).rowcount
    db.commit()
    return DisconnectOut(platform=platform, deleted_readings=deleted)
