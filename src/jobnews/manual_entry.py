"""Manual job entry: validation and result types.

Creates ``found`` applications from user-supplied data, skipping Scout.
"""

from dataclasses import dataclass, replace
from typing import Optional
from urllib.parse import urlparse

from jobnews.security import _normalize_hex_color


@dataclass(frozen=True)
class ManualJobInput:
    company: str
    role_title: str
    description: str
    url: str = ""
    brand_color: str = ""


class ManualEntryError(ValueError):
    """Invalid manual entry input. ``field`` names the offending field."""

    def __init__(self, field: str, reason: str):
        self.field = field
        self.reason = reason
        super().__init__(f"{field}: {reason}")


@dataclass(frozen=True)
class ManualEntryResult:
    app_id: Optional[int]  # new id, or the existing id when duplicate
    created: bool
    existing_status: Optional[str] = None  # set only when created is False


class DuplicateJobError(Exception):
    """Raised when a manual job matches an existing application's dedup hash."""

    def __init__(self, app_id: Optional[int] = None, status: Optional[str] = None):
        self.app_id = app_id
        self.status = status
        super().__init__(f"duplicate of application {app_id} (status {status})")


def _valid_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.hostname)
    except ValueError:
        return False


def normalise_input(raw: ManualJobInput) -> ManualJobInput:
    """Strip company, role title and URL and validate every field.

    Raises ManualEntryError naming the offending field. The brand color is
    returned as uppercase ``#RRGGBB``. Applying this function twice yields the
    same value.
    """
    company = (raw.company or "").strip()
    role_title = (raw.role_title or "").strip()
    url = (raw.url or "").strip()
    description = raw.description or ""
    brand_color = (raw.brand_color or "").strip()

    if not company:
        raise ManualEntryError("company", "company is required")
    if not role_title:
        raise ManualEntryError("role_title", "role title is required")
    if not description.strip():
        raise ManualEntryError("description", "description is required")
    if url and not _valid_url(url):
        raise ManualEntryError("url", "URL must be http or https with a host")
    if brand_color:
        normalised = _normalize_hex_color(brand_color, fallback="")
        if not normalised:
            raise ManualEntryError("brand_color", "brand color must be a hex color like #RRGGBB")
        brand_color = normalised

    return replace(
        raw,
        company=company,
        role_title=role_title,
        description=description,
        url=url,
        brand_color=brand_color,
    )


def _duplicate_result(db, job: ManualJobInput, err: Optional[DuplicateJobError] = None) -> ManualEntryResult:
    app_id = err.app_id if err is not None else None
    status = err.status if err is not None else None
    if app_id is None or status is None:
        existing = db.find_by_hash(db.compute_hash(job.company, job.role_title, job.url))
        if existing:
            app_id = existing.get("id") if app_id is None else app_id
            status = existing.get("status") if status is None else status
    return ManualEntryResult(app_id=app_id, created=False, existing_status=status)


def add_manual_job(db, raw: ManualJobInput) -> ManualEntryResult:
    """Normalise ``raw`` and create a ``found`` application.

    Raises ManualEntryError for invalid input. Duplicates never raise: they
    return ``created=False`` with the existing id and status. Scout and the
    brain are not involved.
    """
    job = normalise_input(raw)
    try:
        new_id = db.insert_manual_job(
            job.company, job.role_title, job.url, job.description, job.brand_color
        )
    except DuplicateJobError as err:
        return _duplicate_result(db, job, err)
    if new_id is None:
        return _duplicate_result(db, job)
    return ManualEntryResult(app_id=new_id, created=True, existing_status=None)
