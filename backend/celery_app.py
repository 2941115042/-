"""Celery application (optional; requires Redis)."""
import os

from celery import Celery

celery_app = Celery(
    "epc",
    broker=os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
    backend=os.getenv(
        "CELERY_RESULT_BACKEND",
        os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
    ),
    include=["tasks.crawl_tasks"],
)


class FlaskContextTask(celery_app.Task):
    abstract = True

    def __call__(self, *args, **kwargs):
        from application import create_app

        app = create_app()
        with app.app_context():
            return self.run(*args, **kwargs)


celery_app.Task = FlaskContextTask

