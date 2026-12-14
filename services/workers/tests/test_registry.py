from worker.main import WorkerSettings


def test_jobs_registered() -> None:
    names = {f.__name__ for f in WorkerSettings.functions}
    assert {"ping", "refresh_golden_prices"} <= names
