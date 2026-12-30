"""Run workflows in the background so that the API can answer at once.

Jobs are kept in memory. Run state is saved in PostgreSQL, but a run that is
still working when the server stops cannot be continued.
"""
import asyncio
import traceback

_jobs: dict[str, dict] = {}


def is_running(run_id: str) -> bool:
    return _jobs.get(run_id, {}).get("running", False)

def active_count() -> int:
    return sum(job["running"] for job in _jobs.values())


def get_job(run_id: str) -> dict | None:
    return _jobs.get(run_id)


def set_stage(run_id: str, stage: str) -> None:
    _jobs[run_id]["stage"] = stage


def start_job(run_id: str, coroutine, stage: str) -> None:
    job = {"running": True, "stage": stage, "error": ""}
    _jobs[run_id] = job

    async def run():
        try:
            await coroutine
        except Exception as error:
            traceback.print_exc()
            job["error"] = f"{type(error).__name__}: {error}"
        finally:
            job["running"] = False

    # Keep a reference, or the task can be garbage collected mid-run.
    job["task"] = asyncio.create_task(run())


def describe_run(run_id: str, job: dict | None, state: dict | None):
    """What the web page needs to know about a run. None if unknown."""
    if job is None and state is None:
        return None

    values = state["values"] if state else {}
    next_nodes = state["next"] if state else []
    step = None
    error = ""

    if job and job["running"]:
        phase = "running"
        step = job["stage"]

        if next_nodes and next_nodes[0] not in ("__start__", "human_approval"):
            step = next_nodes[0]
    elif job and job["error"]:
        phase = "error"
        error = job["error"]
    elif "human_approval" in next_nodes:
        phase = "awaiting_approval"
    elif next_nodes:
        phase = "error"
        error = "This run was interrupted. Start a new run."
    else:
        phase = "finished"

    return {
        "run_id": run_id,
        "phase": phase,
        "step": step,
        "error": error,
        "status": values.get("status", ""),
        "approval_status": values.get("approval_status", ""),
        "last_error": values.get("last_error", "")[-3000:],
        "attempt": values.get("retry_count", 0),
        "revision_count": values.get("revision_count", 0),
        "max_revisions": values.get("max_revisions", 2),
        "implementation_summary": values.get("implementation_summary", ""),
        "test_report": values.get("test_report", {}),
        "review_report": values.get("review_report", {}),
        "diff": values.get("diff", "")
    }