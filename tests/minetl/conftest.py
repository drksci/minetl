import pytest


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Every minetl test is in the fast tier unless it says otherwise (this conftest sees only its own dir's tests)."""
    for item in items:
        if not any(item.get_closest_marker(m) for m in ("slow", "live")) and "tests/minetl/" in item.nodeid:
            item.add_marker(pytest.mark.fast)
