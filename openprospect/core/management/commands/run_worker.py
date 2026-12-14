from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Exécute les jobs, un par un."

    def handle(self, *args, **options) -> None:
        raise NotImplementedError("brick 01")
