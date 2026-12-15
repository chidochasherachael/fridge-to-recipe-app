"""requirements.txt (the pip fallback) must match uv.lock.

Fix a failure with:  uv export --no-hashes -o requirements.txt
"""
import shutil
import subprocess

import pytest

from fridge_to_recipe.config import REPO_ROOT


def _packages(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not installed")
def test_requirements_txt_matches_uv_lock():
    exported = subprocess.run(
        ["uv", "export", "--no-hashes", "--frozen"],
        cwd=REPO_ROOT, capture_output=True, text=True, check=True,
    ).stdout
    committed = (REPO_ROOT / "requirements.txt").read_text()
    assert _packages(committed) == _packages(exported), (
        "requirements.txt is out of date: run `uv export --no-hashes -o requirements.txt`"
    )
