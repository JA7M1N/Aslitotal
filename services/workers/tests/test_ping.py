from arq import create_pool
from arq.worker import Worker

from worker.main import WorkerSettings, ping


async def test_ping_function() -> None:
    assert await ping({}) == "pong"


async def test_ping_through_redis_queue() -> None:
    pool = await create_pool(WorkerSettings.redis_settings)
    job = await pool.enqueue_job("ping")
    assert job is not None
    worker = Worker(
        functions=WorkerSettings.functions,
        redis_pool=pool,
        burst=True,
        poll_delay=0.05,
    )
    await worker.main()
    assert await job.result(timeout=5) == "pong"
    await worker.close()
