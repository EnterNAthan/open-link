import logging
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from openprospect.linkedin.browser import open_browser
from openprospect.worker.lock import AlreadyRunning, worker_lock
from openprospect.worker.loop import Worker

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Exécute les jobs, un par un."

    def handle(self, *args, **options) -> None:
        # Sync Playwright runs an asyncio loop in this thread (lesson L-005).
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        try:
            with worker_lock(settings.DATA_DIR / "worker.lock"):
                logger.info("Worker démarré (DRY_RUN=%s)", settings.DRY_RUN)
                Worker(open_browser).run()
        except AlreadyRunning:
            raise CommandError("Un worker tourne déjà.") from None
        except KeyboardInterrupt:
            logger.info("Worker arrêté.")
