"""The review log belongs to the server, not to the project it was called from."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "setting, expected", [("", ROOT / "logs"), ("./mine", ROOT / "mine"), ("/tmp/x", Path("/tmp/x"))]
)
def test_log_folder_does_not_depend_on_the_working_folder(setting, expected, tmp_path):
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); import utils.env as env; real = env.get_env\n"
        "env.get_env = lambda name, default=None: sys.argv[2] if name == 'EVALUATION_LOG_DIR' else real(name, default)\n"
        "import config; print(config.EVALUATION_LOG_DIR)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code, str(ROOT), setting], cwd=tmp_path, capture_output=True, text=True, check=True
    )

    assert Path(result.stdout.strip()) == expected
    assert list(tmp_path.iterdir()) == []
