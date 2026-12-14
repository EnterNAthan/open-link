from django.contrib import admin

from openprospect.core import models, services


class NoDelete(admin.ModelAdmin):
    """History that protects against double invitations and quota overruns."""

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


class ReadOnly(NoDelete):
    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False


@admin.register(models.Account)
class AccountAdmin(NoDelete):
    list_display = ["label", "status", "block_reason", "reduced_until"]
    readonly_fields = [
        "status",
        "blocked_at",
        "block_reason",
        "reduced_until",
        "search_warning_at",
        "search_paused_until",
        "limits",
    ]


@admin.register(models.Scenario)
class ScenarioAdmin(admin.ModelAdmin):
    list_display = ["name", "created_at"]


@admin.register(models.ScenarioVersion)
class ScenarioVersionAdmin(ReadOnly):
    list_display = ["scenario", "number", "threshold", "created_at"]


@admin.register(models.Campaign)
class CampaignAdmin(NoDelete):
    list_display = ["name", "scenario", "flow", "validation_mode", "invite_mode", "status"]


@admin.register(models.Source)
class SourceAdmin(admin.ModelAdmin):
    list_display = ["label", "campaign", "position", "status", "collected_count"]


@admin.register(models.Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = ["full_name", "campaign", "status", "verdict", "company_name", "collected_at"]
    list_filter = ["status", "verdict", "campaign"]
    search_fields = ["full_name", "headline", "company_name"]
    readonly_fields = ["status", "verdict"]

    def has_add_permission(self, request) -> bool:
        return False

    def delete_model(self, request, obj) -> None:
        services.delete_lead(obj)

    def delete_queryset(self, request, queryset) -> None:
        for lead in list(queryset):
            services.delete_lead(lead)


@admin.register(models.CompanyCheck)
class CompanyCheckAdmin(admin.ModelAdmin):
    list_display = ["company_url", "titles_key", "result", "checked_at"]


@admin.register(models.Qualification)
class QualificationAdmin(ReadOnly):
    list_display = ["lead", "mode", "verdict", "score", "created_at"]


@admin.register(models.Invitation)
class InvitationAdmin(ReadOnly):
    list_display = ["lead", "status", "sent_at", "accepted_at"]


@admin.register(models.Job)
class JobAdmin(ReadOnly):
    list_display = ["id", "kind", "status", "attempts", "run_after"]
    list_filter = ["kind", "status"]


@admin.register(models.ActionLog)
class ActionLogAdmin(ReadOnly):
    list_display = ["action", "at", "account"]


@admin.register(models.ActivityLog)
class ActivityLogAdmin(ReadOnly):
    list_display = ["created_at", "level", "message"]


@admin.register(models.Exclusion)
class ExclusionAdmin(ReadOnly):
    list_display = ["reason", "created_at"]
