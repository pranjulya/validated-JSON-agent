import ast
import pathlib


def _domain_files() -> list[pathlib.Path]:
    root = pathlib.Path("src/structured_output_gateway/domain")
    return list(root.rglob("*.py"))


FORBIDDEN_IMPORTS = ("fastapi", "sqlalchemy", "opentelemetry", "openai", "httpx", "psycopg")


def test_domain_does_not_import_forbidden_modules() -> None:
    for path in _domain_files():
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
