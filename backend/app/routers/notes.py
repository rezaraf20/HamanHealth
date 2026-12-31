"""
The user's own notes about coughing, on one event or a stretch of time.

Stored and shown as written. Nothing reads or interprets the text.

  GET    /api/notes?from=&to=   notes overlapping the range, oldest first
  POST   /api/notes
  DELETE /api/notes/{id}
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import CoughNote
from .account import CurrentUser

router = APIRouter(prefix="/api/notes", tags=["notes"])


class NoteIn(BaseModel):
    from_at: AwareDatetime
    to_at: AwareDatetime
    text: str = Field(max_length=1000)

    @field_validator("text")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("The note is empty")
        return v.strip()

    @model_validator(mode="after")
    def ordered(self):
        if self.to_at < self.from_at:
            raise ValueError("to_at is before from_at")
        return self


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    from_at: AwareDatetime
    to_at: AwareDatetime
    text: str
    created_at: AwareDatetime


@router.get("", response_model=list[NoteOut])
def list_notes(
    current_user: CurrentUser,
    start: AwareDatetime = Query(alias="from"),
    end: AwareDatetime = Query(alias="to"),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(CoughNote)
        .where(CoughNote.user_id == current_user.id, CoughNote.from_at <= end, CoughNote.to_at >= start)
        .order_by(CoughNote.from_at, CoughNote.id)
    ).all()


@router.post("", response_model=NoteOut, status_code=201)
def add_note(body: NoteIn, current_user: CurrentUser, db: Session = Depends(get_db)):
    note = CoughNote(user_id=current_user.id, **body.model_dump())
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


@router.delete("/{note_id}", status_code=204)
def delete_note(note_id: int, current_user: CurrentUser, db: Session = Depends(get_db)):
    note = db.get(CoughNote, note_id)
    if note is None or note.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Note not found")
    db.delete(note)
    db.commit()
