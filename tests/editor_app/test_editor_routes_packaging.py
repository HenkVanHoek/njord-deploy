# tests/editor_app/test_editor_routes_packaging.py
"""Contract tests ensuring Editor route modules are packaged in PyInstaller spec."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_pyinstaller_spec_includes_all_editor_route_modules():
    """Verify every module in src/editor_app/routes is listed in Editor .spec."""
    routes_dir = PROJECT_ROOT / "src" / "editor_app" / "routes"
    spec_text = (PROJECT_ROOT / "NjordDeployEditor.spec").read_text(encoding="utf-8")

    missing = []
    for py_file in sorted(routes_dir.glob("*.py")):
        if py_file.name == "__init__.py":
            expected = ["editor_app.routes", "src.editor_app.routes"]
        else:
            stem = py_file.stem
            expected = [
                f"editor_app.routes.{stem}",
                f"src.editor_app.routes.{stem}",
            ]
        for mod_name in expected:
            if f"'{mod_name}'" not in spec_text and f'"{mod_name}"' not in spec_text:
                missing.append(mod_name)

    assert not missing, f"Missing Editor route hiddenimports in spec: {missing}"
