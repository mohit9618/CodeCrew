import os
import subprocess
import sys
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

    pytest_args = [
        "-m", "pytest",
        "-p", "no:cacheprovider",
        "--import-mode=prepend",
        test_path,
        "-v"
    ]

    # SANDBOX_MODE=local is for hosts where Docker cannot be started (Render).
    # Tests then run inside the backend's own container, with no isolation
    # from the network. Docker stays the default.
    local = os.getenv("SANDBOX_MODE", "docker") == "local"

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
        "python", *pytest_args
    ]
    options = {}

    if local:
        command = [sys.executable, *pytest_args]
        # Do not hand the app's secrets to the tests.
        options = {
            "cwd": workspace,
            "env": {
                "PATH": os.environ.get("PATH", ""),
                "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
                "HOME": "/tmp",
                "PYTHONDONTWRITEBYTECODE": "1"
            }
        }

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            **options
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