"""The single developer agent: runs the architect's tasks one by one."""
from pathlib import Path, PurePosixPath

from backend.app.agents.developer import (
    MAX_FILE_CONTENT_CHARS,
    DeveloperAgent,
)
from backend.app.mcp.clients.filesystem import FilesystemClient
from backend.app.utils.diff import build_diff
from backend.app.utils.repo_tree import build_repo_tree
from backend.app.utils.text import clamp_text

# How much of the previous test failure the developer gets to see.
# The pytest summary is printed last, so the tail is what matters.
MAX_LAST_ERROR_CHARS = 1_500


class DevelopmentBlocked(Exception):
    """The developer cannot continue safely. The message is for the user."""


def resolve_path(path: str, workspace: str) -> tuple[str, Path]:
    """Return (relative path, absolute path) for a file inside the workspace."""
    root = Path(workspace).resolve()
    rel_path = PurePosixPath(path.replace("\\", "/"))

    if (
        rel_path.is_absolute()
        or not rel_path.parts
        or ".." in rel_path.parts
        or ".git" in [part.lower() for part in rel_path.parts]
        or ":" in path
    ):
        raise DevelopmentBlocked(f"Unsafe repository path: {path}")

    full_path = (root / Path(*rel_path.parts)).resolve()

    if not full_path.is_relative_to(root):
        raise DevelopmentBlocked(f"Path escapes the repository: {path}")

    return str(rel_path), full_path


def read_text(path: Path, name: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise DevelopmentBlocked(f"{name} is not a UTF-8 text file.")


def build_file_context(
    files_to_modify: list[str],
    files_to_read: list[str],
    workspace: str
) -> tuple[str, set[str]]:
    """Build the file contents for one developer call.

    The developer returns complete files, so a file it may rewrite must
    never be cut off: the missing part would be deleted. Files to modify
    are included whole or the run stops. Files that are only read may be
    cut to fit.

    Returns the text and the set of files that were shown in full.
    """
    blocks = []
    shown_in_full = set()
    used = 0
    modify = set()

    for path in files_to_modify:
        name, full_path = resolve_path(path, workspace)

        if not full_path.is_file() or name in modify:
            continue

        modify.add(name)
        block = f"=== {name} ===\n{read_text(full_path, name)}"
        used += len(block) + 2
        blocks.append(block)
        shown_in_full.add(name)

    if used > MAX_FILE_CONTENT_CHARS:
        raise DevelopmentBlocked(
            f"Files to modify ({', '.join(sorted(modify))}) are {used:,} "
            f"characters; the limit is {MAX_FILE_CONTENT_CHARS:,}. "
            "CodeCrew only edits small files. Nothing in them was changed."
        )

    for path in files_to_read:
        name, full_path = resolve_path(path, workspace)
        room = MAX_FILE_CONTENT_CHARS - used

        if not full_path.is_file() or name in modify or room < 200:
            continue

        block = f"=== {name} ===\n{read_text(full_path, name)}"

        if len(block) + 2 <= room:
            shown_in_full.add(name)
        else:
            block = block[:room - 60] + "\n... (cut off, do not rewrite)"

        used += len(block) + 2
        blocks.append(block)

    return "\n\n".join(blocks), shown_in_full


def build_task_text(task: dict, state: dict) -> str:
    """Task description sent to the developer.

    Review feedback and the previous test failure come first, so that a
    long task description cannot push them out of the prompt.
    """
    parts = []

    feedback = (state.get("approval_feedback") or "").strip()

    if feedback:
        parts.append(
            "HUMAN REVIEW FEEDBACK:\n"
            f"{feedback}\n\n"
            "Address this feedback while preserving existing functionality."
        )

    last_error = (state.get("last_error") or "").strip()

    if last_error:
        parts.append(
            "PREVIOUS TEST FAILURE (your last attempt did not pass):\n"
            + clamp_text(
                last_error,
                MAX_LAST_ERROR_CHARS,
                "previous test failure",
                keep="tail"
            )
            + "\n\nFix the implementation based on this failure. "
            "Preserve existing functionality and tests."
        )

    parts.append(f"TASK:\n{task}")

    return "\n\n".join(parts)


def ordered_tasks(state: dict) -> list[dict]:
    """Tasks in the dependency order worked out by the architect."""
    tasks = {task["task_id"]: task for task in state.get("tasks", [])}
    order = [
        task_id
        for batch in state.get("execution_batches", [])
        for task_id in batch
    ]

    return [tasks[task_id] for task_id in order] if order else list(tasks.values())


async def run_task(developer, task: dict, state: dict, workspace: str):
    """Ask the developer for the changes of one task, without applying them."""
    files_to_modify = list(task.get("files_to_modify", []))
    files_to_read = list(task.get("files_to_read", []))

    # On a retry or revision the developer must see what it already wrote.
    files_to_read += state.get("applied_files", [])

    # Second attempt: only if the developer wants to overwrite a file
    # that it has not seen in full.
    for attempt in range(2):
        file_contents, shown = build_file_context(
            files_to_modify, files_to_read, workspace
        )

        output = await developer.generate_changes(
            task=build_task_text(task, state),
            repo_tree=build_repo_tree(workspace),
            file_contents=file_contents
        )

        if output.questions:
            raise DevelopmentBlocked(
                f"Task {task['task_id']} has blockers: {output.questions}"
            )

        unseen = []

        for change in output.changes:
            name, full_path = resolve_path(change.path, workspace)
            change.path = name

            if full_path.exists() and name not in shown:
                unseen.append(name)

        if not unseen:
            return output

        files_to_modify += unseen

    raise DevelopmentBlocked(
        f"The developer tried to overwrite files it had not read: {unseen}"
    )


async def developer_node(state: dict) -> dict:
    workspace = state["workspace"]
    applied_files = list(state.get("applied_files", []))
    summaries = []
    changed = False

    # Counts this development pass; route_after_testing compares it with
    # max_attempts to end the retry loop.
    attempt = state.get("retry_count", 0) + 1

    tasks = ordered_tasks(state)
    filesystem = FilesystemClient(workspace=workspace)

    try:
        if tasks:
            await filesystem.connect()
            developer = DeveloperAgent()

        for task in tasks:
            output = await run_task(
                developer,
                task,
                {**state, "applied_files": applied_files},
                workspace
            )

            if not output.changes:
                continue

            files = await developer.apply_changes(output, filesystem)
            applied_files = list(dict.fromkeys(applied_files + files))
            summaries.append(output.summary)
            changed = True

        if tasks and not changed:
            raise DevelopmentBlocked("The developer generated no changes.")

    except DevelopmentBlocked as error:
        print(f"\n[Developer] BLOCKED: {error}")

        return {
            "retry_count": attempt,
            "status": "blocked",
            "last_error": str(error),
            "applied_files": applied_files,
            "diff": build_diff(workspace, applied_files)
        }

    finally:
        if filesystem.session is not None:
            await filesystem.disconnect()

    # What the reviewer and a later architect revision get to see.
    working_contents = "\n\n".join(
        f"=== {name} ===\n"
        + read_text(resolve_path(name, workspace)[1], name)
        for name in applied_files
    )

    return {
        "retry_count": attempt,
        "status": "testing",
        "implementation_summary": "\n".join(summaries)
        or state.get("implementation_summary", ""),
        "applied_files": applied_files,
        "working_repo_tree": build_repo_tree(workspace),
        "working_file_contents": working_contents,
        "diff": build_diff(workspace, applied_files),
        "approval_feedback": ""
    }