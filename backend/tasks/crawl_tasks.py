from celery_app import celery_app


@celery_app.task(bind=True, name="crawl.execute")
def execute_crawl_task(self, task_id: int):
    from services.crawl_runner import run_crawl_for_task

    run_crawl_for_task(task_id)
    return task_id

