"""Simple LaTeX math -> readable text, with no math engine.

The model writes math the way LaTeX expects (`$6.02214076 \\times 10^{23}$`), which markdown shows
as literal text. This converts the parts a model actually produces for arithmetic into something the
browser can display: known symbols, unicode superscripts and subscripts, and <sup>/<sub> when unicode
has no character for it. Plain markdown and dollar amounts are left alone.

Run:  python test_math_text.py
"""

import html
import re

SUPERSCRIPT = {
    "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷",
    "8": "⁸", "9": "⁹", "+": "⁺", "-": "⁻", "n": "ⁿ", "a": "ᵃ", "b": "ᵇ", "c": "ᶜ",
    "d": "ᵈ", "e": "ᵉ", "k": "ᵏ", "m": "ᵐ", "o": "ᵒ", "p": "ᵖ", "t": "ᵗ", "x": "ˣ",
}

SUBSCRIPT = {
    "0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄", "5": "₅", "6": "₆", "7": "₇",
    "8": "₈", "9": "₉", "+": "₊", "-": "₋", "a": "ₐ", "e": "ₑ", "h": "ₕ", "i": "ᵢ",
    "j": "ⱼ", "k": "ₖ", "l": "ₗ", "m": "ₘ", "n": "ₙ", "o": "ₒ", "p": "ₚ", "r": "ᵣ",
    "s": "ₛ", "t": "ₜ", "u": "ᵤ", "v": "ᵥ", "x": "ₓ",
}

SYMBOLS = {
    ",": " ", ";": " ", ":": " ", "!": "", "quad": "  ", "qquad": "    ",
    "times": "×", "cdot": "·", "div": "÷", "pm": "±", "mp": "∓",
    "approx": "≈", "ne": "≠", "neq": "≠", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥",
    "sim": "∼", "propto": "∝", "equiv": "≡", "asymp": "≈", "parallel": "∥",
    "infty": "∞", "partial": "∂", "nabla": "∇", "sum": "∑", "prod": "∏", "int": "∫",
    "to": "→", "rightarrow": "→", "leftarrow": "←", "Rightarrow": "⇒", "iff": "⇔",
    "degree": "°", "celsius": "°C", "angstrom": "Å", "ldots": "…", "cdots": "⋯",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "iota": "ι", "kappa": "κ", "lambda": "λ",
    "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ",
    "upsilon": "υ", "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Pi": "Π", "Sigma": "Σ",
    "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}

# Things that only make sense in a math engine: drop them, keep what they wrapped.
DROP = re.compile(r"\\(?:left|right|big|Big|bigg|Bigg|bigl|bigr|displaystyle|textstyle|limits|nonumber|mathcal)\b")

GROUP = r"(?:[^{}]|\{[^{}]*\})*"          # one level of nesting
TEXTUAL = re.compile(r"\\(?:text|mathrm|mathit|mathsf|operatorname|boldsymbol)\{" + GROUP + r"\}")
FRACTION = re.compile(r"\\[dt]?frac\{(" + GROUP + r")\}\{(" + GROUP + r")\}")
ROOT = re.compile(r"\\sqrt(?:\[([^\]]*)\])?\{(" + GROUP + r")\}")
COMMAND = re.compile(r"\\([A-Za-z]+|[,;:!])")
SCRIPT = re.compile(r"([\^_])(?:\{([^{}]*)\}|(\S))")
MATH = re.compile(r"\$\$(.+?)\$\$|\$(.+?)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)
DELIMITER = re.compile(r"\\([()\[\]])")
# Characters that turn a span into an expression even with spaces around them. A price never has one.
OPERATOR = re.compile(r"[+\-*/=<>%×÷·]")


def looks_like_math(body: str) -> bool:
    """Is this span math or a dollar amount?

    A span that opens or closes with a space (`$5 and $6 today`) is prose: nobody closes a price with
    a dollar sign, so that span is what the sentence happened to pair up. Everything else is read as
    math - a LaTeX cue, or a single clean token like `$96457.01460059999$`, which is the answer the
    calculator returned rather than a price.
    """
    if not body or body != body.strip():
        return False
    if re.search(r"[\\^_]", body):
        return True
    if not re.search(r"\s", body):
        return True
    return bool(OPERATOR.search(body))


def script(part: str, marker: str) -> str:
    """`^{23}` -> unicode superscripts, falling back to a real <sup> when unicode has no glyph.

    The part is already escaped by convert_math, so it is put in as it stands.
    """
    table = SUPERSCRIPT if marker == "^" else SUBSCRIPT
    tag = "sup" if marker == "^" else "sub"
    mapped = "".join(table.get(char, "") for char in part)
    if len(mapped) == len(part):
        return mapped
    return f"<{tag}>{part}</{tag}>"


def convert_math(body: str) -> str:
    # Escape first, so anything the converter itself adds (<sup>, <sub>) survives as markup.
    body = html.escape(DELIMITER.sub("", body))
    body = DROP.sub("", body)
    body = TEXTUAL.sub(lambda m: m.group(1), body)
    body = FRACTION.sub(lambda m: f"({m.group(1)})/({m.group(2)})", body)
    body = ROOT.sub(lambda m: f"√({m.group(2)})" if not m.group(1) else f"root({m.group(1)})(of)({m.group(2)})", body)
    body = COMMAND.sub(lambda m: SYMBOLS.get(m.group(1), m.group(1)), body)
    body = SCRIPT.sub(lambda m: script(m.group(2) or m.group(3), m.group(1)), body)
    return body


def render_math(text: str) -> str:
    parts, position = [], 0
    for match in MATH.finditer(text):
        body = next(g for g in match.groups() if g is not None)
        parts.append(html.escape(text[position:match.start()]))
        parts.append(convert_math(body) if looks_like_math(body) else html.escape(match.group(0)))
        position = match.end()
    parts.append(html.escape(text[position:]))
    return "".join(parts)
