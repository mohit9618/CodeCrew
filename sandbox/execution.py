
import subprocess
from pathlib import Path

from .sandbox_config import (
    SANDBOX_IMAGE,
    CPU_LIMIT,
    MEMORY_LIMIT,
    TIMEOUT_SECONDS
)


def _as_text(value) -> str:
    # TimeoutExpired carries bytes even when subprocess ran in text mode.
    if value is None:
        return ""

    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")

    return value


def run_tests(workspace: str, test_path: str | None = None):
    # Use tests/ when it exists, otherwise let pytest search the whole repo.
    if test_path is None:
        test_path = "tests" if (Path(workspace) / "tests").is_dir() else "."

    command = [
        "docker", "run",
        "--rm",
        "--network=none",
        "--cpus", str(CPU_LIMIT),
        "--memory", MEMORY_LIMIT,
        "--memory-swap", MEMORY_LIMIT,
        "--pids-limit", "100",
        "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
        "--mount",
        f"type=bind,source={workspace},target=/workspace,readonly",
        "--workdir", "/workspace",
        "--user", "runner",
        SANDBOX_IMAGE,
        "python", "-m", "pytest",
        "-p", "no:cacheprovider",
        "--import-mode=prepend",
        test_path,
        "-v"
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS
        )

        return {
            "exit_code": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "timed_out": False
        }

    except subprocess.TimeoutExpired as error:
        return {
            "exit_code": -1,
            "stdout": _as_text(error.stdout),
            "stderr": _as_text(error.stderr),
            "timed_out": True
        }

    except FileNotFoundError:
        raise RuntimeError("Docker executable was not found")