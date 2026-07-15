import os
import redis
import logging
from typing import Optional

logger = logging.getLogger("QueueService")

class QueueService:
    def __init__(self):
        self.redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self.use_mock = self.redis_url.lower() == "mock" or os.getenv("MOCK_REDIS", "false").lower() == "true"
        self.queue_name = os.getenv("QUEUE_NAME", "edit_jobs_queue")
        
        if not self.use_mock:
            try:
                self.client = redis.Redis.from_url(self.redis_url, decode_responses=True)
                # Test connection quickly
                self.client.ping()
                logger.info(f"Connected to Redis at {self.redis_url}")
            except Exception as e:
                logger.warning(f"Failed to connect to Redis at {self.redis_url}. Falling back to database polling queue. Error: {e}")
                self.use_mock = True

        if self.use_mock:
            logger.info("Using database polling fallback for job queue.")

    def enqueue_job(self, job_id: str):
        """
        Enqueues a job ID for processing.
        """
        if self.use_mock:
            # Under mock/fallback, the job is already written to the database with PENDING status,
            # so the worker will pick it up automatically via database polling.
            logger.info(f"DbQueue: Enqueued job {job_id} (will be polled from database)")
        else:
            logger.info(f"RedisQueue: Enqueuing job {job_id} into list '{self.queue_name}'")
            try:
                self.client.rpush(self.queue_name, job_id)
            except Exception as e:
                logger.error(f"Failed to push to Redis, falling back to database polling: {e}")
                # Temporarily enable DB fallback mode
                self.use_mock = True

    def dequeue_job(self, timeout: int = 2) -> Optional[str]:
        """
        Blocking pop a job ID from the queue.
        Returns job_id or None if timeout.
        """
        if self.use_mock:
            # Poll DB for PENDING jobs
            from backend.database_repo import get_db
            try:
                db = get_db()
                db_conn = db._get_conn()
                cursor = db_conn.cursor()
                if hasattr(db, "dsn"): # Postgres
                    cursor.execute("SELECT id FROM edit_jobs WHERE status = 'PENDING' ORDER BY created_at ASC LIMIT 1")
                else: # SQLite
                    cursor.execute("SELECT id FROM edit_jobs WHERE status = 'PENDING' ORDER BY created_at ASC LIMIT 1")
                row = cursor.fetchone()
                db_conn.close()
                if row:
                    return dict(row)["id"]
            except Exception as e:
                logger.error(f"Error querying database queue: {e}")
            return None
        else:
            try:
                res = self.client.blpop(self.queue_name, timeout=timeout)
                if res:
                    return res[1]
                return None
            except redis.exceptions.ConnectionError as e:
                logger.warning(f"Redis connection lost. Falling back to database polling: {e}")
                self.use_mock = True
                return None

_global_queue = None

def get_queue() -> QueueService:
    global _global_queue
    if _global_queue is None:
        _global_queue = QueueService()
    return _global_queue
