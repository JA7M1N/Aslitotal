"""arq worker entrypoint: `arq worker.main.WorkerSettings`."""

from typing import Any, ClassVar

from arq import cron
from arq.connections import RedisSettings

from app.config import get_settings
from app.logging_filters import init_sentry, install_log_scrubbing
from worker.config import get_config
from worker.jobs_accuracy import compute_accuracy_stats, match_verification_to_quote
from worker.jobs_b2b import build_b2b_daily, build_b2b_export, build_fee_index_monthly
from worker.jobs_fees import detect_fee_drift
from worker.jobs_ingest import parse_verification, purge_images
from worker.jobs_matching import match_listing, rebuild_embeddings
from worker.jobs_privacy import build_user_export, ops_watchdog, run_retention
from worker.jobs_savings import evaluate_alerts, monthly_report, update_savings
from worker.jobs_sources import refresh_golden_prices


async def startup(ctx: dict[str, Any]) -> None:
    """Scrub PII from worker logs and error reports (same rules as the API)."""
    settings = get_settings()
    install_log_scrubbing()
    init_sentry(settings.sentry_dsn, settings.environment)


async def ping(ctx: dict[str, Any]) -> str:
    """Trivial job used to check the queue end to end."""
    return "pong"


class WorkerSettings:
    functions: ClassVar[list[Any]] = [
        ping,
        refresh_golden_prices,
        parse_verification,
        purge_images,
        match_listing,
        rebuild_embeddings,
        detect_fee_drift,
        match_verification_to_quote,
        compute_accuracy_stats,
        update_savings,
        evaluate_alerts,
        monthly_report,
        build_b2b_daily,
        build_fee_index_monthly,
        build_b2b_export,
        build_user_export,
        run_retention,
        ops_watchdog,
    ]
    # 03:30 IST daily = 22:00 UTC
    cron_jobs: ClassVar[list[Any]] = [
        # Retention sweep (screenshots 7d, raw OCR 30d, quotes 180d, clicks 13 mo, ...)
        cron(run_retention, hour=22, minute=0, run_at_startup=False),
        cron(ops_watchdog, run_at_startup=False),  # every minute
        cron(detect_fee_drift, minute=15, run_at_startup=False),  # hourly
        cron(compute_accuracy_stats, minute={0, 30}, run_at_startup=False),  # every 30 min
        cron(evaluate_alerts, minute=5, run_at_startup=False),  # hourly
        # 1st of the month, 09:00 IST = 03:30 UTC
        cron(monthly_report, day=1, hour=3, minute=30, run_at_startup=False),
        # 03:00 IST daily = 21:30 UTC (aggregates the previous IST day)
        cron(build_b2b_daily, hour=21, minute=30, run_at_startup=False),
        # 2nd of the month, 04:00 IST = 22:30 UTC on the 1st
        cron(build_fee_index_monthly, day=1, hour=22, minute=30, run_at_startup=False),
    ]
    redis_settings = RedisSettings.from_dsn(get_config().redis_url)
    max_jobs = 10
    on_startup = startup
