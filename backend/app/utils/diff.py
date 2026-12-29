"""Show what CodeCrew changed in the cloned repository."""
import subprocess


def build_diff(workspace: str, files: list[str]) -> str:
    if not files:
        return ""

    def git(*args):
        return subprocess.run(
            ["git", "-C", workspace, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True
        ).stdout

    # Mark new files so that they appear in the diff too.
    git("add", "--intent-to-add", "--force", "--", *files)

    return git("diff", "--no-ext-diff", "--no-textconv", "--", *files)