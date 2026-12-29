
from typing import TypedDict


class CodeCrewState(TypedDict, total=False):
    # User request and repository information
    repository_analysis: dict
    request: str
    repo_url: str
    workspace: str
    repo_tree: str
    file_contents: str

    # Planning information
    intake_result: dict
    project_spec: dict
    architecture: dict
    tasks: list[dict]
    execution_batches: list[list[str]]

    # Developer information
    implementation_summary: str
    applied_files: list[str]

    # Working copy after the developer's edits
    working_repo_tree: str
    working_file_contents: str
    diff: str

    # Testing information
    execution_result: dict
    test_report: dict

    review_report: dict
    review_status: str
    revision_count: int
    max_revisions: int

    # Workflow control
    retry_count: int
    max_attempts: int
    status: str
    last_error: str

    # Human approval
    approval_status: str
    approval_feedback: str
    approval_request: dict
    revision_feedback: str