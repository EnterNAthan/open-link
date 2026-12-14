from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Évalue la qualification sur des profils fictifs."

    def handle(self, *args, **options) -> None:
        raise NotImplementedError("brick 04")
