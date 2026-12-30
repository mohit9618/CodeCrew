import os
import traceback

from uuid import uuid4

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import PlainTextResponse

from backend.app.schemas.requests import RunRequest, ApprovalRequest

from backend.app.services.run_service import (
    run_workflow,
    get_workflow_state,
    get_workflow_history,
    resume_workflow,
    is_waiting_for_approval
)

from backend.app.repository.repository_service import (
    clone_repository,
    validate_github_url,
    RepositoryError
)

from backend.app.services.jobs import (
    active_count,
    describe_run,
    get_job,
    is_running,
    set_stage,
    start_job
)

from backend.app.agents.repository_analyzer import (
    RepositoryAnalyzerAgent
)


router = APIRouter(prefix="/runs", tags=["Runs"])


async def run_pipeline(workflow, run_id: str, repo_url: str, text: str):
    """Clone, analyse and run the workflow up to the approval step."""
    print("\n========== CODECREW RUN STARTED ==========", flush=True)
    print(f"Run ID: {run_id}", flush=True)

    print("\n[1] Cloning repository...", flush=True)
    workspace = await clone_repository(repo_url, run_id)
    print(f"Workspace: {workspace}", flush=True)

    set_stage(run_id, "analyzing")
    print("\n[2] Running Repository Analyzer...", flush=True)
    analysis = await RepositoryAnalyzerAgent().analyze_repository(
        workspace=workspace,
        request=text
    )

    set_stage(run_id, "intake")
    print("\n[3] Starting LangGraph workflow...", flush=True)
    await run_workflow(
        workflow,
        run_id,
        {
            "request": text,
            "repo_url": repo_url,
            "workspace": workspace,
            "repo_tree": analysis["repo_tree"],
            "file_contents": analysis["file_contents"],
            "repository_analysis": analysis["repository_analysis"],
            "retry_count": 0,
            "max_attempts": 3,
            "revision_count": 0,
            "max_revisions": 2,
            "status": "running"
        }
    )


@router.post("", include_in_schema=False)
@router.post("/")
async def create_run(
    data: RunRequest,
    request: Request
):
    """Start a run and return its ID at once."""
    try:
        validate_github_url(str(data.repo_url))
    except RepositoryError as error:
        raise HTTPException(status_code=400, detail=str(error))

    # MAX_ACTIVE_RUNS protects a small server. 0 means no limit.
    limit = int(os.getenv("MAX_ACTIVE_RUNS", "0"))

    if limit and active_count() >= limit:
        raise HTTPException(
            status_code=409,
            detail="Another run is in progress. Try again in a few minutes."
        )

    run_id = str(uuid4())

    start_job(
        run_id,
        run_pipeline(
            request.app.state.workflow,
            run_id,
            str(data.repo_url),
            data.request
        ),
        stage="cloning"
    )

    return {"run_id": run_id, "status": "running"}


@router.get("/{run_id}/status")
async def get_run_summary(
    run_id: str,
    request: Request
):
    """Progress and results, in the shape the web page uses."""
    # Read the job first: if it finishes while the state is being read, the
    # page sees "running" once more instead of a half-finished result.
    job = get_job(run_id)
    job = dict(job) if job else None

    state = await get_workflow_state(
        request.app.state.workflow,
        run_id
    )

    summary = describe_run(run_id, job, state)

    if summary is None:
        raise HTTPException(status_code=404, detail="Run not found")

    return summary


@router.get("/{run_id}")
async def get_run_status(
    run_id: str,
    request: Request
):
    try:
        result = await get_workflow_state(
            request.app.state.workflow,
            run_id
        )

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="Run not found"
            )

        return result

    except HTTPException:
        raise

    except Exception:
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve run status. Check backend logs."
        )


@router.get("/{run_id}/diff", response_class=PlainTextResponse)
async def get_run_diff(
    run_id: str,
    request: Request
):
    """The changes as a patch that can be applied with `git apply`."""
    result = await get_workflow_state(
        request.app.state.workflow,
        run_id
    )

    if result is None:
        raise HTTPException(status_code=404, detail="Run not found")

    return result["values"].get("diff", "")


@router.get("/{run_id}/history")
async def get_run_history(
    run_id: str,
    request: Request
):
    try:
        result = await get_workflow_history(
            request.app.state.workflow,
            run_id
        )

        if result["total_checkpoints"] == 0:
            raise HTTPException(
                status_code=404,
                detail="Run history not found"
            )

        return result

    except HTTPException:
        raise

    except Exception:
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve run history. Check backend logs."
        )


@router.post("/{run_id}/resume")
async def resume_run(
    run_id: str,
    data: ApprovalRequest,
    request: Request
):
    """Record the human decision and continue in the background."""
    waiting = await is_waiting_for_approval(
        request.app.state.workflow,
        run_id
    )

    if waiting is None:
        raise HTTPException(status_code=404, detail="Run not found")

    # No await between this check and start_job, so two quick clicks cannot
    # resume the same run twice.
    if not waiting or is_running(run_id):
        raise HTTPException(
            status_code=409,
            detail="This run is not waiting for approval."
        )

    start_job(
        run_id,
        resume_workflow(
            request.app.state.workflow,
            run_id,
            data.decision,
            data.feedback
        ),
        stage="human_approval"
    )

    return {"run_id": run_id, "status": "running"}