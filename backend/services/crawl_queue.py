"""Enqueue crawl work via Celery or a background thread."""
from __future__ import annotations

import logging
import threading

logger = logging.getLogger(__name__)


def enqueue_crawl_task(task_id: int, use_celery: bool) -> str | None:
    if use_celery:
        try:
            from tasks.crawl_tasks import execute_crawl_task

            async_result = execute_crawl_task.delay(task_id)
            return async_result.id
        except Exception as exc:
            logger.warning("Celery unavailable (%s), using thread", exc)

    _run_in_thread(task_id)
    return None


def _run_in_thread(task_id: int) -> None:
    def worker() -> None:
        from application import create_app

        app = create_app()
        with app.app_context():
            from services.crawl_runner import run_crawl_for_task

            run_crawl_for_task(task_id)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

