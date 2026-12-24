"""Enforce the layering rules described in docs/SYSTEM_ARCHITECTURE.md.

The simulation engine must not depend on the web framework, the API schemas,
or any other application layer. These checks parse the source with ``ast`` so
they also catch imports inside functions.
"""

import ast
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parent.parent / "app"
SIMULATION_ROOT = APP_ROOT / "simulation"

FORBIDDEN_IN_SIMULATION = (
    "fastapi",
    "starlette",
    "pydantic",
    "pydantic_settings",
    "uvicorn",
    "app.api",
    "app.core",
    "app.models",
    "app.services",
    "app.utils",
    "app.main",
)


def _imported_modules(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.append(node.module)
    return modules


def _is_forbidden(module: str) -> bool:
    return any(module == name or module.startswith(name + ".") for name in FORBIDDEN_IN_SIMULATION)


def test_simulation_package_exists() -> None:
    assert (SIMULATION_ROOT / "__init__.py").is_file()


@pytest.mark.parametrize(
    "source_file",
    sorted(SIMULATION_ROOT.rglob("*.py")),
    ids=lambda p: str(p.relative_to(APP_ROOT)),
)
def test_simulation_does_not_import_other_layers(source_file: Path) -> None:
    violations = [m for m in _imported_modules(source_file) if _is_forbidden(m)]

    assert violations == [], f"{source_file} imports forbidden modules: {violations}"


def test_forbidden_import_detection_works(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        "import os\nfrom fastapi import APIRouter\ndef f():\n    import app.api.router\n",
        encoding="utf-8",
    )

    found = [m for m in _imported_modules(sample) if _is_forbidden(m)]

    assert found == ["fastapi", "app.api.router"]
