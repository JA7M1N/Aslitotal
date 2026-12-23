from worker.main import WorkerSettings


def test_jobs_registered() -> None:
    names = {f.__name__ for f in WorkerSettings.functions}
    assert {"ping", "refresh_golden_prices"} <= names


def test_b2b_jobs_registered() -> None:
    names = {f.__name__ for f in WorkerSettings.functions}
    assert {"build_b2b_daily", "build_fee_index_monthly", "build_b2b_export"} <= names


def test_privacy_jobs_registered() -> None:
    names = {f.__name__ for f in WorkerSettings.functions}
    assert {"build_user_export", "run_retention"} <= names
    crons = {c.coroutine.__name__ for c in WorkerSettings.cron_jobs}
    assert "run_retention" in crons
