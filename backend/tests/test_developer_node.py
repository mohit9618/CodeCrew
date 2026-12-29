import subprocess

import pytest

from backend.app.graph.developer_node import (
    DevelopmentBlocked,
    build_file_context,
    resolve_path,
)
from backend.app.utils.diff import build_diff


def test_large_file_to_modify_is_refused(tmp_path):
    (tmp_path / "big.py").write_text("x = 1\n" * 2_000)

    with pytest.raises(DevelopmentBlocked):
        build_file_context(["big.py"], [], str(tmp_path))


def test_large_read_only_file_is_cut_and_marked_unsafe_to_rewrite(tmp_path):
    (tmp_path / "big.py").write_text("x = 1\n" * 2_000)

    text, shown_in_full = build_file_context([], ["big.py"], str(tmp_path))

    assert "cut off" in text
    assert "big.py" not in shown_in_full


@pytest.mark.parametrize("path", ["../x", "/etc/passwd", ".git/config"])
def test_unsafe_paths_are_refused(tmp_path, path):
    with pytest.raises(DevelopmentBlocked):
        resolve_path(path, str(tmp_path))


def test_diff_includes_new_files(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "new.py").write_text("print('hi')\n")

    diff = build_diff(str(tmp_path), ["new.py"])

    assert "+print('hi')" in diff