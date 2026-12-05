"""Failure diagnostics: spotdl output is kept and surfaced when a job fails."""
import pytest

import app.main as main
from conftest import make_job


class TestWithSpotdlDetail:
    def test_uses_last_traceback(self):
        tail = ["noise", "Traceback (most recent call last):", '  File "a.py", line 1', "TypeError: x"]
        out = main._with_spotdl_detail("spotdl exited with an error: TypeError: x", tail)
        assert out.startswith("spotdl exited with an error: TypeError: x [spotdl output: Traceback")
        assert "noise" not in out

    def test_without_traceback_uses_last_lines(self):
        out = main._with_spotdl_detail("boom", [f"line{i}" for i in range(10)])
        assert "line9" in out and "line4" not in out

    def test_unchanged_when_no_output(self):
        assert main._with_spotdl_detail("boom", []) == "boom"


@pytest.mark.asyncio
async def test_failed_job_error_includes_spotdl_output(monkeypatch):
    async def fake_spotdl(*_a, **_k):
        yield "LOG:Traceback (most recent call last):"
        yield "LOG:TypeError: 'NoneType' object is not subscriptable"
        raise RuntimeError("spotdl exited with an error: TypeError: 'NoneType' object is not subscriptable")

    monkeypatch.setattr(main, "_run_spotdl", fake_spotdl)
    job = make_job()
    with pytest.raises(RuntimeError):
        async for _ in main._execute_job(job):
            pass
    assert job.status == "failed"
    assert "[spotdl output: Traceback" in job.error


@pytest.mark.asyncio
async def test_no_tracks_error_lists_job_dir_files(monkeypatch):
    async def fake_spotdl(urls, output_dir, *_a, **_k):
        (output_dir / "Song.m4a").write_bytes(b"x")  # saved under a different extension
        yield "LOG:done"

    monkeypatch.setattr(main, "_run_spotdl", fake_spotdl)
    job = make_job()
    with pytest.raises(RuntimeError, match=r"Files in job dir: \['Song.m4a'\]"):
        async for _ in main._execute_job(job):
            pass


@pytest.mark.asyncio
async def test_expected_failure_logs_one_line_without_traceback(monkeypatch, caplog):
    async def fake_spotdl(*_a, **_k):
        yield "LOG:LookupError: No results found for song: X"
        raise main.DownloadFailed("spotdl exited with an error: LookupError")

    monkeypatch.setattr(main, "_run_spotdl", fake_spotdl)
    job = make_job()
    with caplog.at_level("DEBUG"):
        with pytest.raises(main.DownloadFailed):
            async for _ in main._execute_job(job):
                pass
    failed = [r for r in caplog.records if "failed" in r.getMessage()]
    assert len(failed) == 1
    assert failed[0].levelname == "WARNING" and failed[0].exc_info is None
    assert "No results found" in failed[0].getMessage()


@pytest.mark.asyncio
async def test_unexpected_crash_keeps_its_traceback(monkeypatch, caplog):
    async def fake_spotdl(*_a, **_k):
        yield "LOG:started"
        raise ZeroDivisionError("bug")

    monkeypatch.setattr(main, "_run_spotdl", fake_spotdl)
    job = make_job()
    with caplog.at_level("DEBUG"):
        with pytest.raises(ZeroDivisionError):
            async for _ in main._execute_job(job):
                pass
    crashed = [r for r in caplog.records if "crashed" in r.getMessage()]
    assert len(crashed) == 1 and crashed[0].exc_info is not None
