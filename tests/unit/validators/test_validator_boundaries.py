import ast
import pathlib


def _validator_and_domain_files() -> list[pathlib.Path]:
    root = pathlib.Path("src/structured_output_gateway/domain")
    return sorted(root.rglob("*.py"))


FORBIDDEN_IMPORTS = ("fastapi", "sqlalchemy", "opentelemetry", "openai", "httpx", "psycopg")


def test_validators_do_not_import_forbidden_modules() -> None:
    for path in _validator_and_domain_files():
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


def test_forbidden_source_grounding_codes_absent_from_source() -> None:
    root = pathlib.Path("src/structured_output_gateway")
    for path in root.rglob("*.py"):
        text = path.read_text()
        assert "CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE" not in text or "validation.py" in str(path), (
            f"{path} mentions CUSTOMER_FIELD_NOT_PRESENT_IN_SOURCE outside the allowlist constant"
        )
        assert "URGENT_PRIORITY_NOT_SUPPORTED_BY_SOURCE" not in text or "validation.py" in str(
            path
        ), f"{path} mentions URGENT_PRIORITY_NOT_SUPPORTED_BY_SOURCE outside the allowlist constant"
