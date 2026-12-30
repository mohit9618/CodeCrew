
import asyncio

from backend.app.agents.intake import IntakeAgent
from backend.app.agents.project_manager import ProjectManagerAgent
from backend.app.agents.architect import ArchitectAgent
from backend.app.agents.tester import TesterAgent
from backend.app.agents.reviewer import ReviewerAgent

from sandbox.execution import run_tests


async def intake_node(state: dict) -> dict:
    intake = IntakeAgent()

    output = await intake.analyze_request(
        request=state["request"],
        repo_url=state["repo_url"],
        repo_tree=state["repo_tree"],
        file_contents=state["file_contents"]
    )

    return {
        "intake_result": output.model_dump(),
        "status": "intake_completed"
    }




async def project_manager_node(state: dict) -> dict:
    project_manager = ProjectManagerAgent()

    output = await project_manager.create_specification(
        intake_result=state["intake_result"],
        repository_analysis=state["repository_analysis"]
    )

    return {
        "project_spec": output.model_dump(),
        "status": "specification_completed"
    }


async def architect_node(state: dict) -> dict:
    architect = ArchitectAgent()

    output = await architect.design_architecture(
        project_spec=state["project_spec"],
        repo_tree=state.get("working_repo_tree") or state["repo_tree"],
        file_contents=state.get("working_file_contents") or state["file_contents"],
        repository_analysis=state["repository_analysis"],
        revision_feedback=state.get("revision_feedback", "")
    )

    architecture = output.model_dump()

    return {
        "architecture": architecture,
        "tasks": architecture["tasks"],
        "execution_batches": architecture["execution_batches"],
        "status": "architecture_completed"
    }



async def tester_node(state: dict) -> dict:
    tester = TesterAgent()

    execution = await asyncio.to_thread(
        run_tests,
        state["workspace"]
    )

    test_output = (
        execution["stdout"] + "\n" + execution["stderr"]
    )

    analysis = await tester.analyze_results(
        task=state["request"],
        implementation_summary=state["implementation_summary"],
        test_output=test_output,
        exit_code=execution["exit_code"]
    )

    # pytest's exit code alone decides. The Tester Agent only explains
    # the result, because a model can misread or invent failures.
    passed = (
        execution["exit_code"] == 0
        and not execution["timed_out"]
    )

    print(
        f"\n[Tester] exit_code={execution['exit_code']} "
        f"timed_out={execution['timed_out']} "
        f"-> {'PASSED' if passed else 'FAILED'}"
    )

    if not passed:
        print("[Tester] last lines of test output:")
        print("\n".join(test_output.strip().splitlines()[-15:]))

    last_error = ""

    if not passed:
        last_error = f"""
        EXIT CODE: {execution['exit_code']}
        TIMED OUT: {execution['timed_out']}

        TEST OUTPUT:
        {test_output}

        TESTER ANALYSIS:
        {analysis.model_dump_json(indent=2)}
        """

    return {
        "execution_result": execution,
        "test_report": analysis.model_dump(),
        "status": "passed" if passed else "failed",
        "last_error": last_error
    }


async def reviewer_node(state: dict) -> dict:
    reviewer = ReviewerAgent()

        # The reviewer must also know what the user asked to change afterwards.
    request = state["request"]
    feedback = state.get("revision_feedback", "")

    if feedback:
        request = (
            f"LATEST CHANGE FROM THE USER (overrides the original): {feedback}"
            f"\n\nORIGINAL REQUEST: {request}"
        )

    result = await reviewer.review_implementation(
        request=request,
        project_spec=state["project_spec"],
        tasks=state["tasks"],
        implementation_summary=state["implementation_summary"],
        applied_files=state["applied_files"],
        file_contents=state.get(
            "working_file_contents",
            state["file_contents"]
        ),
        test_report=state["test_report"]
    )

    review_report = result.model_dump()

    return {
        "review_report": review_report,
        "review_status": result.overall_status
    }