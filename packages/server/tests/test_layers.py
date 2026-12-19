"""Enforce the hexagonal dependency rule: imports point inward only.

The core (domain, ports, schemas, tools, middleware, orchestrator, checkout) never imports
frameworks, drivers, SDKs or adapters; only adapters, the container, the API and the entry point
touch the outside world. Checked on the AST, so it runs without importing anything.
"""

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1] / "src" / "agentsku_assistant"

EXTERNAL = {
    "fastapi",
    "starlette",
    "uvicorn",
    "redis",
    "httpx2",
    "httpx",
    "ucp",
    "google",
    "pydantic_ai",
    "researcher",
}
"""Third-party packages only adapters may use. pydantic is allowed everywhere."""
OUTER = {"adapters", "api", "container", "settings", "__main__"}
"""Package modules the core must not import."""
CORE = [
    "domain",
    "ports.py",
    "schemas",
    "tools",
    "middleware",
    "hooks.py",
    "plugins.py",
    "testing",
    "orchestrator",
    "checkout.py",
]


def core_files() -> list[Path]:
    files: list[Path] = []
    for entry in CORE:
        path = PACKAGE / entry
        files.extend(sorted(path.rglob("*.py")) if path.is_dir() else [path])
    return files


def imports(path: Path) -> set[tuple[str, int]]:
    """(module, relative level) for every import in `path`."""
    found: set[tuple[str, int]] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update((alias.name, 0) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.add((node.module or "", node.level))
    return found


def resolve(path: Path, module: str, level: int) -> str:
    """An import as a path relative to the package, e.g. 'adapters.redis_adapter'."""
    if level == 0:
        return module
    base = path.parent
    for _ in range(level - 1):
        base = base.parent
    rel = base.relative_to(PACKAGE).parts
    return ".".join([*rel, *([module] if module else [])])


@pytest.mark.parametrize("path", core_files(), ids=lambda p: str(p.relative_to(PACKAGE)))
def test_core_imports_point_inward(path: Path) -> None:
    for module, level in imports(path):
        target = resolve(path, module, level)
        top = target.split(".")[0]
        if level == 0:
            assert top not in EXTERNAL, f"{path.name} imports {module}"
            assert not module.startswith("agentsku_assistant."), (
                f"{path.name}: use relative imports"
            )
        else:
            assert top not in OUTER, f"{path.name} imports {target}"


def test_domain_imports_only_stdlib_and_pydantic() -> None:
    for path in (PACKAGE / "domain").rglob("*.py"):
        for module, level in imports(path):
            if level == 0:
                assert module.split(".")[0] in {
                    "pydantic",
                    "re",
                    "typing",
                    "collections",
                    "urllib",
                    "datetime",
                    "hashlib",
                }, f"{path.name} imports {module}"
            else:
                assert resolve(path, module, level).startswith("domain"), (
                    f"{path.name} leaves domain"
                )
