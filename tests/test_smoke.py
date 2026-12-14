import tomllib
from pathlib import Path

import mvw


def test_version_matches_pyproject():
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text())
    assert mvw.__version__ == data["project"]["version"]
