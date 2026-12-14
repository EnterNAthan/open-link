"""All models (docs/DATA-MODEL.md). Only brick 0 creates migrations."""

from django.db import models
from django.utils import timezone

from openprospect.core.contracts import BlockReason
from openprospect.core.registry import REGISTRY


def _choices(*values: str) -> list[tuple[str, str]]:
    return [(value, value) for value in values]


class Created(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True


class Account(Created):
    class Status(models.TextChoices):
        DISCONNECTED = "disconnected"
        CONNECTED = "connected"
        PAUSED = "paused"
        BLOCKED = "blocked"

    label = models.CharField(max_length=100)
    status = models.CharField(max_length=20, choices=Status, default=Status.DISCONNECTED)
    browser_profile_dir = models.CharField(max_length=255, default="browser/default")
    connected_at = models.DateTimeField(null=True, blank=True)
    warmup = models.BooleanField(default=True)
    blocked_at = models.DateTimeField(null=True, blank=True)
    block_reason = models.CharField(
        max_length=30, blank=True, choices=_choices(*(r.value for r in BlockReason))
    )
    reduced_until = models.DateTimeField(null=True, blank=True)
    search_warning_at = models.DateTimeField(null=True, blank=True)
    search_paused_until = models.DateTimeField(null=True, blank=True)
    limits = models.JSONField(default=dict, blank=True)

    def __str__(self) -> str:
        return self.label


class Scenario(Created):
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    def __str__(self) -> str:
        return self.name


class ScenarioVersion(Created):
    scenario = models.ForeignKey(Scenario, models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    spec = models.JSONField()
    threshold = models.PositiveSmallIntegerField(default=70)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["scenario", "number"], name="uniq_scenario_number")
        ]

    def __str__(self) -> str:
        return f"{self.scenario} v{self.number}"

    def save(self, *args, **kwargs) -> None:
        if not self._state.adding:
            raise ValueError("A scenario version is immutable: create a new one.")
        super().save(*args, **kwargs)


class Campaign(Created):
    class Flow(models.TextChoices):
        INVITE_FIRST = "invite_first"
        QUALIFY_FIRST = "qualify_first"

    class ValidationMode(models.TextChoices):
        RULES = "rules"
        AI = "ai"

    class InviteMode(models.TextChoices):
        MANUAL = "manual"
        AUTO = "auto"

    class Status(models.TextChoices):
        ACTIVE = "active"
        PAUSED = "paused"
        ARCHIVED = "archived"

    name = models.CharField(max_length=200)
    account = models.ForeignKey(Account, models.PROTECT, related_name="campaigns")
    scenario = models.ForeignKey(Scenario, models.PROTECT, related_name="campaigns")
    flow = models.CharField(max_length=15, choices=Flow, default=Flow.INVITE_FIRST)
    validation_mode = models.CharField(
        max_length=10, choices=ValidationMode, default=ValidationMode.RULES
    )
    invite_mode = models.CharField(max_length=10, choices=InviteMode, default=InviteMode.MANUAL)
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)

    def __str__(self) -> str:
        return self.name


class Source(Created):
    class Origin(models.TextChoices):
        AI = "ai"
        DEFAULT = "default"
        USER = "user"

    class Status(models.TextChoices):
        PENDING = "pending"
        RUNNING = "running"
        PAUSED = "paused"
        DONE = "done"
        FAILED = "failed"

    campaign = models.ForeignKey(Campaign, models.CASCADE, related_name="sources")
    label = models.CharField(max_length=200)
    query = models.CharField(max_length=500, blank=True)  # empty for a pasted URL
    search_url = models.URLField(max_length=2000)
    origin = models.CharField(max_length=10, choices=Origin, default=Origin.USER)
    position = models.PositiveIntegerField(default=0)
    max_profiles = models.PositiveIntegerField(default=100)
    next_page = models.PositiveIntegerField(default=1)
    collected_count = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)

    class Meta:
        ordering = ["campaign", "position", "id"]

    def __str__(self) -> str:
        return self.label


class Lead(Created):
    class Status(models.TextChoices):
        COLLECTED = "collected"
        EXTRACTED = "extracted"
        EVALUATED = "evaluated"
        INVITE_QUEUED = "invite_queued"
        INVITED = "invited"
        ACCEPTED = "accepted"
        INVITE_FAILED = "invite_failed"
        SKIPPED = "skipped"

    class Verdict(models.TextChoices):
        NONE = "none"
        QUALIFIED = "qualified"
        UNSURE = "unsure"
        REJECTED = "rejected"

    campaign = models.ForeignKey(Campaign, models.CASCADE, related_name="leads")
    source = models.ForeignKey(
        Source, models.SET_NULL, null=True, blank=True, related_name="leads"
    )
    profile_url = models.URLField(max_length=500)
    public_id = models.CharField(max_length=200, db_index=True)
    full_name = models.CharField(max_length=200, blank=True)
    headline = models.CharField(max_length=500, blank=True)
    location = models.CharField(max_length=200, blank=True)
    company_name = models.CharField(max_length=200, blank=True)
    company_url = models.URLField(max_length=500, blank=True)
    profile = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, choices=Status, default=Status.COLLECTED)
    status_reason = models.CharField(max_length=500, blank=True)
    verdict = models.CharField(max_length=10, choices=Verdict, default=Verdict.NONE)
    keep = models.BooleanField(default=False)
    collected_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["campaign", "public_id"], name="uniq_campaign_person")
        ]

    def __str__(self) -> str:
        return self.full_name or self.public_id


class CompanyCheck(Created):
    class Result(models.TextChoices):
        FOUND = "found"
        NOT_FOUND = "not_found"
        UNKNOWN = "unknown"

    company_url = models.URLField(max_length=500)
    titles_key = models.CharField(max_length=500)
    result = models.CharField(max_length=10, choices=Result)
    match_count = models.PositiveIntegerField(null=True, blank=True)
    member_count = models.PositiveIntegerField(null=True, blank=True)
    checked_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company_url", "titles_key"], name="uniq_company_titles"
            )
        ]


class Qualification(Created):
    class Mode(models.TextChoices):
        RULES = "rules"
        AI = "ai"
        HUMAN = "human"

    class Verdict(models.TextChoices):
        QUALIFIED = "qualified"
        UNSURE = "unsure"
        REJECTED = "rejected"

    lead = models.ForeignKey(Lead, models.CASCADE, related_name="qualifications")
    scenario_version = models.ForeignKey(
        ScenarioVersion, models.PROTECT, related_name="qualifications"
    )
    mode = models.CharField(max_length=10, choices=Mode)
    score = models.PositiveSmallIntegerField(default=0)
    verdict = models.CharField(max_length=10, choices=Verdict)
    reason = models.TextField(blank=True)
    signals = models.JSONField(default=list, blank=True)
    model = models.CharField(max_length=100, blank=True)


class Invitation(Created):
    class Status(models.TextChoices):
        QUEUED = "queued"
        SENT = "sent"
        DRY_RUN = "dry_run"
        UNCONFIRMED = "unconfirmed"
        FAILED = "failed"
        ACCEPTED = "accepted"

    lead = models.OneToOneField(Lead, models.CASCADE, related_name="invitation")
    account = models.ForeignKey(Account, models.CASCADE, related_name="invitations")
    status = models.CharField(max_length=15, choices=Status, default=Status.QUEUED)
    error = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)


class Job(Created):
    class Status(models.TextChoices):
        PENDING = "pending"
        RUNNING = "running"
        DONE = "done"
        FAILED = "failed"
        CANCELLED = "cancelled"

    account = models.ForeignKey(Account, models.CASCADE, related_name="jobs")
    lead = models.ForeignKey(Lead, models.CASCADE, null=True, blank=True, related_name="jobs")
    kind = models.CharField(max_length=30, choices=_choices(*REGISTRY))
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    run_after = models.DateTimeField(default=timezone.now)
    started_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "run_after"])]

    def __str__(self) -> str:
        return f"{self.kind} #{self.pk}"


class ActionLog(Created):
    class Action(models.TextChoices):
        SEARCH_PAGE = "search_page"
        PROFILE_VIEW = "profile_view"
        COMPANY_CHECK = "company_check"
        INVITE = "invite"

    account = models.ForeignKey(Account, models.CASCADE, related_name="actions")
    action = models.CharField(max_length=20, choices=Action)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["account", "action", "at"])]


class ActivityLog(Created):
    class Level(models.TextChoices):
        INFO = "info"
        WARN = "warn"
        ALERT = "alert"

    account = models.ForeignKey(Account, models.CASCADE, related_name="activity")
    lead = models.ForeignKey(Lead, models.CASCADE, null=True, blank=True, related_name="activity")
    level = models.CharField(max_length=10, choices=Level, default=Level.INFO)
    message = models.TextField()

    class Meta:
        ordering = ["-created_at", "-id"]


class Exclusion(Created):
    public_id_hash = models.CharField(max_length=64, unique=True)
    reason = models.CharField(max_length=200, blank=True)


class Setting(Created):
    key = models.CharField(max_length=100, unique=True)
    value = models.TextField(blank=True)

    def __str__(self) -> str:
        return self.key
