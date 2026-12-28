"""Sums that a request asks for, worked out here: "what is 25 times 48", "20 percent of 340"."""

from __future__ import annotations

import ast
import operator
import re
from fractions import Fraction

_ASKED = re.compile(r"(?:(?:open|use|in|on) (?:the |my )?calculator(?: app)?[ ,]*(?:and then|and|then)? ?)?(?:please )?"
                    r"(?P<how>calculate|compute|work out|what(?:'s| is)|how much is|add up|add)? ?(?P<sum>.+?)"
                    r"(?: equals?| make)?")
_WORDS = [(re.compile(said), sign) for said, sign in (
    (r"\bmultiplied by\b|\btimes\b|×|(?<=\d) ?x ?(?=\d)", "*"), (r"\bdivided by\b|\bover\b|÷", "/"), (r"\bplus\b", "+"),
    (r"\bminus\b|–|−", "-"), (r"(?<=\d),(?=\d{3}\b)", ""), (r" ?\bsquared\b", "**2"), (r"\bto the power of\b|\^", "**"))]
_PERCENT = re.compile(r"(\d[\d.]*) ?(?:percent|per cent|%) of\b")
_SHOWN = (("**2", " squared"), ("**", " ^ "), ("*", " × "), ("/", " ÷ "), ("+", " + "), ("-", " - "))
_BARE = re.compile(r"[\d ]+(?:[-/.] ?\d+ ?)+")  # a date or a phone number
_ONLY = re.compile(r"[\d.+\-*/() ]+")
_DO = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def answer(request: str) -> str | None:
    """The sum and its result, or None when this is not a sum. `request` is normalised."""
    m = _ASKED.fullmatch(request)
    if m is None:
        return None
    text = m["sum"]
    if (m["how"] or "").startswith("add"):  # "add 5 and 7"
        text = re.sub(r"\b(?:and|to)\b", "+", text)
    for said, sign in _WORDS:
        text = said.sub(sign, text)
    said, text = _PERCENT.sub(r"\1% of", text), _PERCENT.sub(r"\1/100*", text)
    if not _ONLY.fullmatch(text) or not re.search(r"\d.*[+\-*/].*\d", text) or _BARE.fullmatch(request):
        return None
    try:
        value = _work_out(ast.parse(text.strip(), mode="eval").body)
    except ZeroDivisionError:
        return "Nothing can be divided by zero."
    except (SyntaxError, ValueError, OverflowError):
        return None
    shown = f"{value.numerator:,}" if value.denominator == 1 else f"{float(value):,.6f}".rstrip("0")
    for sign, sight in _SHOWN:
        said = said.replace(sign, sight)
    said = " ".join(said.split())
    return f"{said} = {shown}"


def _work_out(node) -> Fraction:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return Fraction(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_work_out(node.operand)
    if isinstance(node, ast.BinOp):
        a, b = _work_out(node.left), _work_out(node.right)
        if type(node.op) in _DO:
            return Fraction(_DO[type(node.op)](a, b))
        if isinstance(node.op, ast.Pow) and b.denominator == 1 and abs(b) <= 100 and abs(a) < 10**6:
            return Fraction(a) ** int(b)
    raise ValueError("not a sum")
