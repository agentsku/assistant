"""The tool contract: what every tool, built-in or plugin, must do, checked in one call.

    await assert_tool_contract(MyTool(), ToolHarness(...), {"query": "runner"})

A tool passes when it:

- has a lowercase snake_case name, binds under that name and has a description;
- has an argument model the model provider can read (a JSON schema) and a sane timeout;
- runs on the given arguments without raising;
- returns JSON within the tool chain's size limit;
- keeps URLs out of its result (links belong in emitted cards, which carry sanitized URLs),
  unless its spec declares `cites_sources`;
- returns money only as integer minor units (`*_minor` keys);
- emits only status and card events (the tool chain's event guard rejects anything else).
"""

import re
from collections.abc import Iterator, Mapping
from typing import Any

from pydantic import TypeAdapter

from ..middleware.tool_chain import MAX_RESULT_CHARS, EventNotAllowed, to_json
from ..tools.registry import ToolPlugin
from .harness import ToolHarness

_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://", re.IGNORECASE)


class ContractViolation(AssertionError):
    """A tool broke the tool contract; `problems` lists how."""

    def __init__(self, tool: str, problems: list[str]) -> None:
        super().__init__(f"{tool} breaks the tool contract:\n- " + "\n- ".join(problems))
        self.problems = problems


def walk_json(value: Any, path: str = "result") -> Iterator[tuple[str, Any]]:
    """Every (path, value) in a JSON value, containers included, e.g. ("result.items[0].id", 7)."""
    yield path, value
    if isinstance(value, Mapping):
        for key, item in value.items():
            yield from walk_json(item, f"{path}.{key}")
    elif isinstance(value, list | tuple):
        for i, item in enumerate(value):
            yield from walk_json(item, f"{path}[{i}]")


def is_money_key(path: str) -> bool:
    """True for a `*_minor` field, which holds an integer amount in ISO 4217 minor units."""
    return path.rsplit(".", 1)[-1].endswith("_minor")


def _result_problems(result: Any, *, cites_sources: bool) -> list[str]:
    """How `result` breaks the result rules."""
    try:
        result, size = to_json(result)
    except TypeError, ValueError:
        return ["the result is not JSON-serializable"]
    problems: list[str] = []
    if size > MAX_RESULT_CHARS:
        problems.append(f"the result is {size} characters of JSON; the limit is {MAX_RESULT_CHARS}")
    for path, value in walk_json(result):
        if not cites_sources and isinstance(value, str) and _URL.search(value):
            problems.append(f"{path} contains a URL; send links in a card, not to the model")
        if is_money_key(path) and value is not None and type(value) is not int:
            problems.append(f"{path} must be an integer amount in minor units")
    return problems


async def check_tool(
    plugin: ToolPlugin,
    harness: ToolHarness,
    args: Mapping[str, Any],
) -> list[str]:
    """Every way `plugin`, called with `args` in `harness`, breaks the tool contract."""
    problems: list[str] = []
    if not _NAME.match(plugin.name):
        problems.append(f"name {plugin.name!r} must be lowercase snake_case, at most 64 chars")
    reason = harness.unavailable(plugin)
    if reason is not None:
        return [*problems, f"not offered in this harness: {reason}"]
    spec = harness.bind(plugin)
    if spec.name != plugin.name:
        problems.append(f"binds as {spec.name!r}, registered as {plugin.name!r}")
    if not spec.description.strip():
        problems.append("has no description")
    if not 0 < spec.timeout_seconds <= 60:
        problems.append(f"timeout {spec.timeout_seconds}s must be within (0, 60]")
    try:
        TypeAdapter(spec.args_model).json_schema()
    except Exception as exc:  # noqa: BLE001
        problems.append(f"argument model has no JSON schema: {exc}")
    try:
        parsed = spec.args_model.model_validate(dict(args))
    except Exception as exc:  # noqa: BLE001
        return [*problems, f"the given args don't validate: {exc}"]
    try:
        result = await spec.handler(parsed)
    except EventNotAllowed as exc:
        return [*problems, f"emitted an event the widget can't render: {exc}"]
    except Exception as exc:  # noqa: BLE001
        return [*problems, f"raised {type(exc).__name__}: {exc}"]
    problems.extend(_result_problems(result, cites_sources=spec.cites_sources))
    return problems


async def assert_tool_contract(
    plugin: ToolPlugin,
    harness: ToolHarness,
    args: Mapping[str, Any],
) -> None:
    """Raise ContractViolation when `plugin` breaks the tool contract (see `check_tool`)."""
    problems = await check_tool(plugin, harness, args)
    if problems:
        raise ContractViolation(plugin.name, problems)
