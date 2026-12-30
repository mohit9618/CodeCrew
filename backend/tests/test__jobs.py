import asyncio

from backend.app.services import jobs


def state(next_nodes, **values):
    return {"values": values, "next": next_nodes}


def test_unknown_run():
    assert jobs.describe_run("x", None, None) is None


def test_running_job_reports_the_current_step():
    job = {"running": True, "stage": "cloning", "error": ""}

    assert jobs.describe_run("x", job, None)["step"] == "cloning"
    assert jobs.describe_run("x", job, state(["tester"]))["step"] == "tester"


def test_phases_without_a_running_job():
    def phase(next_nodes):
        return jobs.describe_run("x", None, state(next_nodes))["phase"]

    assert phase(["human_approval"]) == "awaiting_approval"
    assert phase([]) == "finished"
    assert phase(["developer"]) == "error"


async def test_failed_job_keeps_the_error():
    async def fail():
        raise ValueError("boom")

    jobs.start_job("failing", fail(), stage="cloning")
    await asyncio.wait_for(jobs.get_job("failing")["task"], 5)

    summary = jobs.describe_run("failing", jobs.get_job("failing"), None)

    assert summary["phase"] == "error"
    assert summary["error"] == "ValueError: boom"