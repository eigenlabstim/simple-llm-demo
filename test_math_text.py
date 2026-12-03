"""The math converter, checked on its own.

Run:  python test_math_text.py
"""

import sys

from math_text import render_math

# The results are unicode superscripts, which the Windows console codepage cannot print.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def check(text: str, expected: str) -> None:
    result = render_math(text)
    ok = result == expected
    print(("ok   " if ok else "FAIL ") + f"{text!r} -> {result!r}")
    if not ok:
        print(f"     expected {expected!r}")
        raise SystemExit(1)


check("The exact result of multiplying $6.02214076 \\times 10^{23}$ by "
      "$1.602176634 \\times 10^{-19}$ is $9.64858555 \\times 10^4$.",
      "The exact result of multiplying 6.02214076 × 10²³ by 1.602176634 × 10⁻¹⁹ is 9.64858555 × 10⁴.")

# A span with no LaTeX cue is still math when it is one clean token: this is a calculator answer,
# not a price, so the dollar signs are delimiters and the number renders.
check("The exact result of multiplying $6.02214076 \\times 10^{23}$ by "
      "$1.602176634 \\times 10^{-19}$ is $96457.01460059999$.",
      "The exact result of multiplying 6.02214076 × 10²³ by 1.602176634 × 10⁻¹⁹ is 96457.01460059999.")
check("The value is $10$ exactly", "The value is 10 exactly")
check("$2 + 3$ and $x = 7$ both render", "2 + 3 and x = 7 both render")

check("It is about $2^{10}$ items", "It is about 2¹⁰ items")
check("A tenth is $\\frac{1}{2} \\times \\frac{1}{5}$", "A tenth is (1)/(2) × (1)/(5)")
check("The root is $\\sqrt{2}$", "The root is √(2)")
check("$\\pi r^2$ with $\\alpha = 0.05$", "π r² with α = 0.05")
check("Speed of light $\\(3 \\times 10^8\\)$ m/s", "Speed of light 3 × 10⁸ m/s")
check("Speed of light \\(3 \\times 10^8\\) m/s", "Speed of light 3 × 10⁸ m/s")
check("Block math:\n$$\\frac{6.022 \\times 10^{23}}{10^{20}}$$\nend", "Block math:\n(6.022 × 10²³)/(10²⁰)\nend")
check("$x_i$ and $x^{10}$", "xᵢ and x¹⁰")
check("$10^{xy}$ stays readable", "10<sup>xy</sup> stays readable")

# Money, left as written: the span runs over words, so it is the sentence pairing up, not an expression.
check("It costs $5 and $6 today", "It costs $5 and $6 today")
check("It costs $1,200 today", "It costs $1,200 today")
check("**bold** and a list\n- $10^2$ item", "**bold** and a list\n- 10² item")
check("No math at all here", "No math at all here")

print("\nall checks passed")
