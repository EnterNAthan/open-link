"""Types shared between bricks. See docs/CONTRACTS.md: no brick changes them alone."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from playwright.sync_api import Locator, Page

    from openprospect.core.models import Job


class BlockReason(StrEnum):
    CAPTCHA = "captcha"
    CHECKPOINT = "checkpoint"
    LOGGED_OUT = "logged_out"
    RESTRICTED = "restricted"
    INVITE_LIMIT = "invite_limit"
    REPEATED_ERRORS = "repeated_errors"
    PAGE_CHANGED = "page_changed"


class BlockedError(Exception):
    """LinkedIn asks for a human. reason is a BlockReason."""

    def __init__(self, reason: BlockReason, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else str(reason))
        self.reason = reason
        self.detail = detail


class SearchLimitReached(Exception):
    """Monthly commercial use limit. Not a sanction: only search jobs stop."""


class SkipLead(Exception):
    """This lead cannot be processed. Not a technical error."""


@dataclass(frozen=True)
class NewJob:
    kind: str
    lead_id: int | None = None
    payload: dict = field(default_factory=dict)


class Browser(Protocol):
    page: Page  # read and click only, never goto()

    def open(self, url: str) -> None: ...  # navigate, human pause, guard
    def read(self) -> None: ...  # scroll and reading time
    def click(self, locator: Locator) -> None: ...  # human pause, click, guard
    def check(self) -> None: ...  # guard: raises BlockedError
    def close(self) -> None: ...


Handler = Callable[["Job", "Browser | None"], list[NewJob]]


class CriterionKind(StrEnum):
    TITLE = "title"
    LOCATION = "location"
    PROFILE_CONTAINS = "profile_contains"
    PROFILE_EXCLUDES = "profile_excludes"
    COMPANY_HAS_TITLE = "company_has_title"
    COMPANY_LACKS_TITLE = "company_lacks_title"
    COMPANY_SIZE = "company_size"
    FREE = "free"


@dataclass
class Criterion:
    id: str
    kind: str
    label: str
    values: list[str] = field(default_factory=list)
    required: bool = False
    min: int | None = None  # company_size only
    max: int | None = None  # company_size only

    @classmethod
    def from_dict(cls, data: dict) -> Criterion:
        return cls(
            id=data.get("id", ""),
            kind=data.get("kind", ""),
            label=data.get("label", ""),
            values=list(data.get("values", [])),
            required=bool(data.get("required", False)),
            min=data.get("min"),
            max=data.get("max"),
        )

    def to_dict(self) -> dict:
        data = {"id": self.id, "kind": self.kind, "label": self.label, "required": self.required}
        if self.kind == CriterionKind.COMPANY_SIZE:
            data |= {"min": self.min, "max": self.max}
        else:
            data["values"] = list(self.values)
        return data


@dataclass
class ScenarioSpec:
    """ScenarioVersion.spec. Parsing only: validation belongs to qualify.api."""

    summary: str = ""
    criteria: list[Criterion] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> ScenarioSpec:
        criteria = [Criterion.from_dict(item) for item in data.get("criteria", [])]
        return cls(summary=data.get("summary", ""), criteria=criteria)

    def to_dict(self) -> dict:
        return {"summary": self.summary, "criteria": [c.to_dict() for c in self.criteria]}


@dataclass
class Position:
    title: str = ""
    company: str = ""
    company_url: str = ""
    since: str = ""


@dataclass
class Experience:
    title: str = ""
    company: str = ""
    period: str = ""


@dataclass
class ProfileData:
    """Lead.profile. No photo, no contact details."""

    full_name: str = ""
    headline: str = ""
    location: str = ""
    about: str = ""
    current_position: Position = field(default_factory=Position)
    experiences: list[Experience] = field(default_factory=list)
    connection: str = "unknown"  # none | pending | connected | unknown
    extracted_at: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> ProfileData:
        return cls(
            full_name=data.get("full_name", ""),
            headline=data.get("headline", ""),
            location=data.get("location", ""),
            about=data.get("about", ""),
            current_position=Position(**data.get("current_position", {})),
            experiences=[Experience(**item) for item in data.get("experiences", [])],
            connection=data.get("connection", "unknown"),
            extracted_at=data.get("extracted_at", ""),
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class SearchCard:
    full_name: str
    headline: str
    location: str
    profile_url: str


@dataclass(frozen=True)
class Draft:
    spec: dict
    questions: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SearchQuery:
    label: str
    query: str
    why: str = ""


@dataclass(frozen=True)
class SearchYield:
    query: str
    collected: int
    invited: int
    accepted: int
    qualified: int


@dataclass(frozen=True)
class Precheck:
    result: str  # met | not_met | unknown
    reason: str = ""


@dataclass(frozen=True)
class MonthlyUsage:
    searches: int
    company_checks: int
    warning_at: datetime | None
    paused_until: datetime | None
    resets_at: datetime


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str = ""
    retry_at: datetime | None = None


@dataclass(frozen=True)
class Usage:
    name: str
    used: int
    limit: int
    hard_max: int
