"""Contract tests verifying PyInstaller spec includes Configurator route modules."""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ROUTES_DIR = PROJECT_ROOT / "src" / "configurator_app" / "routes"
SPEC_PATH = PROJECT_ROOT / "NjordDeployConfigurator.spec"


def test_pyinstaller_spec_includes_all_configurator_route_modules() -> None:
    """Every module in src/configurator_app/routes/ must be listed in hiddenimports."""
    spec_text = SPEC_PATH.read_text(encoding="utf-8")
    missing: list[str] = []

    for mod_path in sorted(ROUTES_DIR.glob("*.py")):
        if mod_path.name == "__init__.py":
            continue
        mod_name = mod_path.stem
        for prefix in ("configurator_app.routes.", "src.configurator_app.routes."):
            expected = f"'{prefix}{mod_name}'"
            if expected not in spec_text:
                missing.append(expected)

    assert not missing, (
        "NjordDeployConfigurator.spec is missing hiddenimports for route modules: "
        f"{missing}"
    )
