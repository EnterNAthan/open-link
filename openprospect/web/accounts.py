from openprospect.core.models import Account


def current_account() -> Account:
    """v1 has a single LinkedIn account, created on first use."""
    return Account.objects.order_by("pk").first() or Account.objects.create(
        label="Mon compte LinkedIn"
    )
