import pytest

from app.services.infra import job_heartbeat


@pytest.fixture(autouse=True)
def clean_local():
    job_heartbeat._local.clear()
    yield
    job_heartbeat._local.clear()


@pytest.mark.asyncio
async def test_successful_run_records_processed_count():
    async def job():
        return {"purged_audio": 2, "scrubbed_transcripts": 3}

    assert await job_heartbeat.run_with_heartbeat("retention_sweep", job) == {
        "purged_audio": 2,
        "scrubbed_transcripts": 3,
    }

    runs = await job_heartbeat.read_job_runs()
    assert runs["retention_sweep"]["ok"] is True
    assert runs["retention_sweep"]["processed"] == 5
    assert runs["deletion_sweep"] is None


@pytest.mark.asyncio
async def test_failed_run_records_error_and_reraises():
    async def job():
        raise RuntimeError("db down")

    with pytest.raises(RuntimeError):
        await job_heartbeat.run_with_heartbeat("reconciliation", job)

    run = (await job_heartbeat.read_job_runs())["reconciliation"]
    assert run["ok"] is False
    assert run["error"] == "RuntimeError"
