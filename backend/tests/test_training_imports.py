"""Focused import and setup verification tests for ml.training.train (Phase 6C).

Verifies package-based imports work without sys.path mutation and that direct
script execution (`python ml/training/train.py`) still resolves preprocess
cleanly — without retraining or modifying any saved ML artifacts.
"""

import importlib
import subprocess
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
TRAIN_SCRIPT = BACKEND_ROOT / "ml" / "training" / "train.py"


def test_train_module_imports_cleanly_as_package_without_sys_path_mutation() -> None:
    before_path = list(sys.path)
    module = importlib.import_module("ml.training.train")
    preprocess = importlib.import_module("ml.training.preprocess")

    assert sys.path == before_path
    assert module.build_combined_text is preprocess.build_combined_text
    assert module.SERVING_ALIGNED_COLUMNS == preprocess.SERVING_ALIGNED_COLUMNS
    assert module.FULL_TEXT_COLUMNS == preprocess.FULL_TEXT_COLUMNS
    assert module.text_group_hash is preprocess.text_group_hash


def test_train_script_direct_execution_import_resolves_preprocess() -> None:
    """Verify loading train.py via runpy from backend/ resolves ml.training.preprocess."""
    code = (
        "import runpy; "
        f"ns = runpy.run_path({str(TRAIN_SCRIPT)!r}, run_name='not_main'); "
        "assert callable(ns['build_combined_text']); "
        "assert ns['SERVING_ALIGNED_COLUMNS'] == ('title', 'salary_range', 'description'); "
        "print('DIRECT_IMPORT_OK')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"stderr: {result.stderr}"
    assert "DIRECT_IMPORT_OK" in result.stdout


def test_train_module_invocation_check_does_not_fail_import() -> None:
    """Ensure `python -m ml.training.train` imports cleanly without invoking main()."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import ml.training.train as t; print(t.RANDOM_STATE, t.ARTIFACTS_DIR.name)",
        ],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"stderr: {result.stderr}"
    assert result.stdout.strip() == "42 artifacts"
