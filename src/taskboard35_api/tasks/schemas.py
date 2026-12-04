"""Request and response models for tasks."""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field, StrictStr, field_validator

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


class TaskCreate(BaseModel):
    """Request body for creating a task."""

    title: StrictStr = Field(min_length=1, max_length=200)
    due_date: StrictStr | None = None

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("title must contain a non-whitespace character")
        if "\x00" in value:
            raise ValueError("title must not contain a NUL character")
        return value

    @field_validator("due_date")
    @classmethod
    def _due_date_is_iso_date(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if not _DATE_RE.fullmatch(value):
            raise ValueError("due_date must have the format YYYY-MM-DD")
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("due_date must be a real calendar date") from exc
        return value


class Task(BaseModel):
    """A stored task."""

    id: int
    title: str
    due_date: str | None
