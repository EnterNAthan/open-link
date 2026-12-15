from django import forms
from django.contrib.auth.forms import UserCreationForm

from openprospect.core.contracts import Criterion, CriterionKind, Usage
from openprospect.core.models import Account, Campaign, Lead, Scenario
from openprospect.web.labels import choices, label

DEFAULT_MAX_PROFILES = 100


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


class SetupForm(UserCreationForm):
    risk_accepted = forms.BooleanField(
        label="J'ai compris : automatiser des actions est contraire aux conditions de LinkedIn, "
        "mon compte peut être averti, limité ou restreint."
    )


class NewScenarioForm(forms.Form):
    name = forms.CharField(label="Nom du scénario", max_length=200)
    description = forms.CharField(
        label="Qui cherchez-vous ?", widget=forms.Textarea(attrs={"rows": 3}), required=False
    )
    titles = forms.CharField(
        label="Postes recherchés (un par ligne)",
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Indiquez les variantes : français, anglais, abréviations.",
    )

    def clean_titles(self) -> list[str]:
        titles = _lines(self.cleaned_data["titles"])
        if not titles:
            raise forms.ValidationError("Indiquez au moins un poste.")
        return titles


class ScenarioForm(forms.Form):
    name = forms.CharField(label="Nom", max_length=200)
    description = forms.CharField(
        label="Description", widget=forms.Textarea(attrs={"rows": 3}), required=False
    )
    threshold = forms.IntegerField(label="Seuil de score (0 à 100)", min_value=0, max_value=100)


class CriterionForm(forms.Form):
    """One form per criterion kind: the value fields depend on it."""

    label = forms.CharField(label="Nom du critère", max_length=200)
    required = forms.ChoiceField(
        label="Importance",
        choices=[("1", "Obligatoire : élimine"), ("0", "Souhaité : compte dans le score")],
    )

    def __init__(self, kind: str, data=None, criterion: Criterion | None = None):
        initial = {}
        if criterion:
            initial = {
                "label": criterion.label,
                "required": "1" if criterion.required else "0",
                "values": "\n".join(criterion.values),
                "question": "\n".join(criterion.values),
                "min": criterion.min,
                "max": criterion.max,
            }
        super().__init__(data, initial=initial)
        self.kind = kind
        if kind == CriterionKind.COMPANY_SIZE:
            self.fields["min"] = forms.IntegerField(
                label="Effectif minimum", min_value=1, required=False
            )
            self.fields["max"] = forms.IntegerField(
                label="Effectif maximum", min_value=1, required=False
            )
        elif kind == CriterionKind.FREE:
            self.fields["question"] = forms.CharField(
                label="Question posée à l'IA", widget=forms.Textarea(attrs={"rows": 3})
            )
        else:
            self.fields["values"] = forms.CharField(
                label="Valeurs (une par ligne, une seule suffit à remplir le critère)",
                widget=forms.Textarea(attrs={"rows": 4}),
            )

    def clean(self) -> dict:
        data = super().clean()
        if self.kind == CriterionKind.COMPANY_SIZE:
            low, high = data.get("min"), data.get("max")
            if low is None and high is None and not self.errors:
                raise forms.ValidationError("Indiquez un effectif minimum ou maximum.")
            if low is not None and high is not None and low > high:
                raise forms.ValidationError("Le minimum dépasse le maximum.")
        elif "values" in data and not _lines(data["values"]):
            self.add_error("values", "Indiquez au moins une valeur.")
        return data

    def to_criterion(self, cid: str) -> Criterion:
        data = self.cleaned_data
        if self.kind == CriterionKind.FREE:
            values = [data["question"].strip()]
        else:
            values = _lines(data.get("values", ""))
        return Criterion(
            id=cid,
            kind=self.kind,
            label=data["label"],
            values=values,
            required=data["required"] == "1",
            min=data.get("min"),
            max=data.get("max"),
        )


class CampaignForm(forms.ModelForm):
    confirm_auto = forms.BooleanField(
        label="Je confirme l'envoi automatique : des invitations partiront sans que je les valide.",
        required=False,
    )

    class Meta:
        model = Campaign
        fields = ["name", "scenario", "flow", "validation_mode", "invite_mode"]
        labels = {
            "name": "Nom de la campagne",
            "scenario": "Scénario",
            "flow": "Parcours",
            "validation_mode": "Qualification",
            "invite_mode": "Invitations",
        }
        help_texts = {
            "flow": "Inviter d'abord : plus de volume, tri détaillé après acceptation. "
            "Qualifier avant : plus précis, moins de volume.",
            "validation_mode": "Par règles : sans IA. Par IA : demande une clé API.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["scenario"].queryset = Scenario.objects.order_by("name")
        self.fields["flow"].choices = choices("flow")
        self.fields["validation_mode"].choices = [("rules", "Par règles"), ("ai", "Par IA")]
        self.fields["invite_mode"].choices = [
            ("manual", "Manuel : je valide chaque invitation"),
            ("auto", "Automatique"),
        ]
        self._was_auto = self.instance.invite_mode == Campaign.InviteMode.AUTO
        if self.instance.pk and self.instance.leads.exists():
            # Lead statuses depend on the flow and verdicts on the scenario.
            for name in ("scenario", "flow"):
                self.fields[name].disabled = True

    def clean(self) -> dict:
        data = super().clean()
        turning_auto = data.get("invite_mode") == Campaign.InviteMode.AUTO and not self._was_auto
        if turning_auto and not data.get("confirm_auto"):
            self.add_error("confirm_auto", "Cochez la case pour passer en automatique.")
        return data


class SourceForm(forms.Form):
    label = forms.CharField(label="Nom", max_length=200, required=False)
    query = forms.CharField(label="Mots recherchés", max_length=500, required=False)
    url = forms.CharField(
        label="ou adresse d'une recherche « Personnes » copiée depuis LinkedIn",
        max_length=2000,
        required=False,
    )
    max_profiles = forms.IntegerField(
        label="Plafond de profils", min_value=1, max_value=1000, initial=DEFAULT_MAX_PROFILES
    )

    def clean(self) -> dict:
        data = super().clean()
        if bool(data.get("query")) == bool(data.get("url")):
            raise forms.ValidationError(
                "Saisissez des mots recherchés ou une adresse, pas les deux."
            )
        return data


class LeadFilterForm(forms.Form):
    campaign = forms.ModelChoiceField(
        Campaign.objects.order_by("name"), label="Campagne", required=False, empty_label="Toutes"
    )
    status = forms.ChoiceField(label="Statut", required=False)
    verdict = forms.ChoiceField(label="Verdict", required=False)
    min_score = forms.IntegerField(
        label="Score minimum", min_value=0, max_value=100, required=False
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status"].choices = [("", "Tous"), *choices("lead_status")]
        self.fields["verdict"].choices = [("", "Tous"), *choices("verdict")]


class VerdictForm(forms.Form):
    verdict = forms.ChoiceField(
        label="Verdict",
        choices=[
            (value, label("verdict", value))
            for value in (Lead.Verdict.QUALIFIED, Lead.Verdict.UNSURE, Lead.Verdict.REJECTED)
        ],
    )
    reason = forms.CharField(label="Raison", max_length=500, required=False)


class LimitsForm(forms.Form):
    """Bounds shown here come from limits.usage; update_limits enforces them again."""

    warmup = forms.BooleanField(
        label="Montée en charge : commencer doucement pendant 7 jours", required=False
    )

    def __init__(self, data=None, *, account: Account, usage: list[Usage]):
        super().__init__(data, initial={"warmup": account.warmup})
        self.stored = account.limits
        self.limit_names = [item.name for item in usage]
        for item in usage:
            self.fields[item.name] = forms.IntegerField(
                label=label("usage", item.name),
                min_value=1,
                max_value=item.hard_max,
                required=False,
                initial=account.limits.get(item.name),
                help_text=f"Appliqué aujourd'hui : {item.limit}. Minimum : 1. "
                f"Maximum : {item.hard_max}. Vide : valeur par défaut.",
            )

    def limit_values(self) -> dict[str, int | None]:
        """Filled fields, plus None for each emptied one so that its setting is removed."""
        return {
            name: self.cleaned_data.get(name)
            for name in self.limit_names
            if self.cleaned_data.get(name) is not None or name in self.stored
        }


class ApiKeyForm(forms.Form):
    api_key = forms.CharField(
        label="Clé API Anthropic",
        max_length=500,
        widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
    )
