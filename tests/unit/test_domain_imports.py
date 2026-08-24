import ast
import pathlib


def _inner_layer_files() -> list[pathlib.Path]:
    package = pathlib.Path("src/structured_output_gateway")
    roots = (package / "domain", package / "ports", package / "application")
    return [path for root in roots for path in root.rglob("*.py")]


FORBIDDEN_IMPORTS = ("fastapi", "sqlalchemy", "opentelemetry", "openai", "httpx", "psycopg")


def test_inner_layers_do_not_import_forbidden_modules() -> None:
    for path in _inner_layer_files():
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not any(alias.name.startswith(mod) for mod in FORBIDDEN_IMPORTS), (
                        f"{path}: forbidden import {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert not any(mod.startswith(f) for f in FORBIDDEN_IMPORTS), (
                    f"{path}: forbidden import from {mod}"
                )
