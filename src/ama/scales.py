"""Scales of interest (SPEC-INTEREST section 0, D74): tier rules as expressions in `catalog/models/scales.yaml`.

The expressions use a small subset of CEL (&&, ||, !, comparisons, + and -, numbers, true, false and dotted input
names). They are translated to a Python expression tree and walked by a whitelist evaluator: nothing outside that
subset is accepted, so a rule can never reach a raw field or call code. Unknown inputs (None) make a comparison
false and `!` of an unknown false, so an unknown never promotes a site. A2 chooses the production evaluator; until
then this one is the single definition used by the build and the tests.
"""

from __future__ import annotations

import ast
import functools
import re

import yaml

from . import config

SCALES = config.CATALOG / "models" / "scales.yaml"

_CMP = {
    ast.Gt: lambda a, b: a > b,
    ast.GtE: lambda a, b: a >= b,
    ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b,
    ast.Eq: lambda a, b: a == b,
    ast.NotEq: lambda a, b: a != b,
}


@functools.cache
def load() -> dict:
    return yaml.safe_load(SCALES.read_text())["scales"]


def compile_expr(expr: str) -> ast.Expression:
    """Translate the CEL subset to a Python expression tree and refuse anything outside it."""
    if re.search(r"\b(and|or|not|in|is|lambda|if|else)\b|[\[\]{}:;'\"`]", expr):
        raise ValueError(f"unsupported syntax in scale expression: {expr!r}")
    py = expr.replace("&&", " and ").replace("||", " or ")
    py = re.sub(r"!(?!=)", " not ", py)
    py = re.sub(r"\btrue\b", "True", re.sub(r"\bfalse\b", "False", py))
    tree = ast.parse(" ".join(py.split()), mode="eval")
    for node in ast.walk(tree):
        ok = isinstance(
            node,
            (
                ast.Expression,
                ast.BoolOp,
                ast.And,
                ast.Or,
                ast.UnaryOp,
                ast.Not,
                ast.USub,
                ast.BinOp,
                ast.Add,
                ast.Sub,
                ast.Compare,
                ast.Name,
                ast.Attribute,
                ast.Load,
                *_CMP,
            ),
        )
        ok = ok or (isinstance(node, ast.Constant) and isinstance(node.value, (int, float, bool)))
        if not ok:
            raise ValueError(f"unsupported syntax in scale expression {expr!r}: {type(node).__name__}")
    return tree


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_name(node.value)}.{node.attr}"
    raise ValueError(type(node).__name__)


def _eval(node: ast.AST, env: dict):
    if isinstance(node, ast.Expression):
        return _eval(node.body, env)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Name, ast.Attribute)):
        name = _name(node)
        if name not in env:
            raise KeyError(f"unknown input {name}")
        return env[name]
    if isinstance(node, ast.BoolOp):
        vals = [_eval(v, env) for v in node.values]
        return all(v is True for v in vals) if isinstance(node.op, ast.And) else any(v is True for v in vals)
    if isinstance(node, ast.UnaryOp):
        v = _eval(node.operand, env)
        if v is None:
            return None if isinstance(node.op, ast.USub) else False
        return (not v) if isinstance(node.op, ast.Not) else -v
    if isinstance(node, ast.BinOp):
        a, b = _eval(node.left, env), _eval(node.right, env)
        if a is None or b is None:
            return None
        return a + b if isinstance(node.op, ast.Add) else a - b
    if isinstance(node, ast.Compare):
        left = _eval(node.left, env)
        for op, right_node in zip(node.ops, node.comparators):
            right = _eval(right_node, env)
            if left is None or right is None or not _CMP[type(op)](left, right):
                return False
            left = right
        return True
    raise ValueError(type(node).__name__)


def evaluate(expr: str, env: dict) -> bool:
    return _eval(compile_expr(expr), env) is True


def tier(scale_id: str, env: dict) -> int | None:
    """The first tier whose rule holds, or None (unranked) when a required input is unknown or none holds."""
    scale = load()[scale_id]
    if any(env.get(k) in (None, False) for k in scale.get("requires", [])):
        return None
    for t in scale["tiers"]:
        if evaluate(t["when"], env):
            return t["tier"]
    return None


def tier_name(scale_id: str, t: int | None) -> str:
    scale = load()[scale_id]
    if t is None:
        return scale["unranked"]["name"]
    return next(x["name"] for x in scale["tiers"] if x["tier"] == t)


def workings_inputs(summary_rows: list[dict], site_depth_m: float | None = None) -> dict:
    """The `workings` scale's inputs for one site, from its workings_summary rows (gold view) and site depth."""
    kinds = load()["workings"]["opening_types"]
    by_type = {r["working_type"]: r for r in summary_rows}
    env = {"workings.recorded": bool(summary_rows)}
    counts, positioned, remediated, depths = {}, 0, 0, []
    for kind, types in kinds.items():
        n = 0
        for wt in types:
            r = by_type.get(wt)
            if not r:
                continue
            stated = (
                r["stated_count"] if r["stated_count"] is not None else (1 if r["stated_presence"] == "PRESENT" else 0)
            )
            n += max(stated, r["positioned_count"] or 0)
            positioned += r["positioned_count"] or 0
            remediated += r["remediated_count"] or 0
            if r["max_depth_m"] is not None:
                depths.append(r["max_depth_m"])
        counts[kind] = n
        env[f"workings.{kind}"] = n
    openings = sum(counts.values())
    env["workings.underground_openings"] = openings
    env["workings.underground_recorded"] = any(
        r.get("realm") == "UNDERGROUND" and (r["stated_presence"] == "PRESENT" or (r["positioned_count"] or 0) > 0)
        for r in summary_rows
    )
    env["workings.surface_workings"] = sum(
        1
        for r in summary_rows
        if r.get("realm") == "SURFACE" and (r["stated_presence"] == "PRESENT" or (r["positioned_count"] or 0) > 0)
    )
    if openings and site_depth_m is not None:
        depths.append(site_depth_m)
    env["workings.max_depth_m"] = max(depths) if depths else None
    env["workings.all_remediated"] = bool(openings) and positioned >= openings and remediated >= openings
    return env
