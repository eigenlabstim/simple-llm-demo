"""The calculator tool.

Deliberately a *safe* evaluator, not `eval()`: the expression comes from a model, so the
grammar is whitelisted to numbers, arithmetic operators and a fixed set of functions. No
names, no attributes, no subscripts, no comprehensions, no calls outside the whitelist.

Why this is the demo's punchline:
  - Integer literals stay Python ints, so `2**256` is exact, not rounded.
  - Floats carry ~16 significant digits, so `6.022e23 * 1.602e-19` is right where a
    language model reciting a plausible-looking number usually is not.
"""

import ast
import math
import operator
from typing import Any, Dict

# Names the expression may use. Anything else is refused, so a model cannot reach a name
# like `open` or `__import__` through the tool.
CONSTANTS: Dict[str, Any] = {
    "pi": math.pi,
    "e": math.e,
    "tau": math.tau,
}

FUNCTIONS: Dict[str, Any] = {
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
    "sqrt": math.sqrt,
    "exp": math.exp,
    "log": math.log,
    "log2": math.log2,
    "log10": math.log10,
    "ln": math.log,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "atan2": math.atan2,
    "pow": pow,
    "min": min,
    "max": max,
    "gcd": math.gcd,
}

BINARY_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

MAX_EXPRESSION_LENGTH = 500
# `2**999999999` would hang the process. A cap on the exponent keeps the tool usable
# for scientific notation without opening a denial-of-service door.
MAX_POW_EXPONENT = 1000


class CalculatorError(Exception):
    """Raised for anything the evaluator refuses, so the tool can hand the model a message."""


def format_number(value: Any) -> str:
    """Render a result the way a scientist would read it.

    Integers print in full (exact, arbitrary precision). Floats switch to scientific
    notation outside the everyday range, which is where the tool's accuracy is on display.
    """
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        if value == 0:
            return "0"
        magnitude = abs(value)
        if magnitude >= 1e6 or magnitude < 1e-4:
            return f"{value:.6e}"
        return f"{value:.12g}"
    return str(value)


def evaluate(expression: str) -> str:
    """Evaluate one expression and return the result as a string.

    Returns an `Error: ...` string rather than raising, because the caller is an agent
    loop: a tool that reports its failure in the transcript is more useful to the model
    (and more interesting to watch) than one that crashes the loop.
    """
    text = (expression or "").strip()
    if not text:
        return "Error: expression is required."
    if len(text) > MAX_EXPRESSION_LENGTH:
        return f"Error: expression is longer than {MAX_EXPRESSION_LENGTH} characters."

    # Models sometimes write `^` for exponentiation out of habit. Normalising it keeps the
    # tool forgiving without widening what the evaluator accepts.
    text = text.replace("^", "**")

    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        return f"Error: could not parse {text!r} ({exc.msg})."

    try:
        return format_number(_eval_node(tree.body))
    except CalculatorError as exc:
        return f"Error: {exc}"
    except ZeroDivisionError:
        return "Error: division by zero."
    except (OverflowError, ValueError) as exc:
        return f"Error: {exc}"


def _eval_node(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise CalculatorError(f"unsupported literal {node.value!r}")

    if isinstance(node, ast.BinOp):
        op = BINARY_OPS.get(type(node.op))
        if op is None:
            raise CalculatorError(f"operator {type(node.op).__name__} is not allowed")
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and isinstance(right, int) and abs(right) > MAX_POW_EXPONENT:
            raise CalculatorError(f"exponent {right} is larger than {MAX_POW_EXPONENT}")
        return op(left, right)

    if isinstance(node, ast.UnaryOp):
        op = UNARY_OPS.get(type(node.op))
        if op is None:
            raise CalculatorError(f"operator {type(node.op).__name__} is not allowed")
        return op(_eval_node(node.operand))

    if isinstance(node, ast.Name):
        if node.id in CONSTANTS:
            return CONSTANTS[node.id]
        raise CalculatorError(f"unknown name {node.id!r}")

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            raise CalculatorError("only direct calls to the allowed functions are supported")
        func = FUNCTIONS.get(node.func.id)
        if func is None:
            raise CalculatorError(f"function {node.func.id!r} is not available")
        if node.keywords:
            raise CalculatorError("keyword arguments are not supported")
        return func(*[_eval_node(arg) for arg in node.args])

    raise CalculatorError(f"{type(node).__name__} is not allowed in an expression")
