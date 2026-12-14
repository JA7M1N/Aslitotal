"""Enqueue a job from the command line: python -m worker.enqueue JOB [ARGS...]"""

import asyncio
import sys

from arq import create_pool

from worker.main import WorkerSettings


async def main(job: str, *args: str) -> None:
    pool = await create_pool(WorkerSettings.redis_settings)
    queued = await pool.enqueue_job(job, *args)
    print(f"enqueued {job}{args} as {queued.job_id if queued else '(duplicate)'}")
    await pool.aclose()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: python -m worker.enqueue JOB [ARGS...]")
    asyncio.run(main(sys.argv[1], *sys.argv[2:]))
