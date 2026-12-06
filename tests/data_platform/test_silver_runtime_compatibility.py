import ast
from pathlib import Path

STREAMING_ROOT = Path(__file__).parents[2] / "src/se363_data_platform/streaming"
SILVER_MODULES = tuple(STREAMING_ROOT.glob("silver_*.py"))


def test_silver_runtime_avoids_python_311_only_datetime_utc() -> None:
    """The pinned Spark image runs Python 3.10, where datetime.UTC is unavailable."""

    offenders = []
    for module in SILVER_MODULES:
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ImportFrom)
                and node.module == "datetime"
                and any(alias.name == "UTC" for alias in node.names)
            ):
                offenders.append(module.name)

    assert offenders == []
