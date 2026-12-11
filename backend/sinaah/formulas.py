"""Spreadsheet formulas MIZAN writes: an allow-list grammar MIZAN parses and computes.

Allowed: SUM, AVERAGE, MIN, MAX, COUNT, ROUND and IF; numbers, TRUE/FALSE, short
quoted strings; cells and ranges of the formula's own sheet; ``+ - * / ^``, a sign,
the comparisons ``= <> < > <= >=`` and parentheses. Nothing else: no other function,
no other sheet or workbook (``!``, ``[``, ``'``), no DDE (``|``), no array, no name.

The model's text is read by a character loop and a recursive-descent parser with a
depth bound, never by a regular expression, so nothing can backtrack on it. What is
written into the file is MIZAN's own rendering of the parsed tree (``render``), and
every formula is computed here too (``compute``) so the answer states the numbers
MIZAN computed, to 15 significant digits as a spreadsheet shows them.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .spec import Sheet

FUNCTIONS = {
    # name: (fewest, most) arguments
    "SUM": (1, 30),
    "AVERAGE": (1, 30),
    "MIN": (1, 30),
    "MAX": (1, 30),
    "COUNT": (1, 30),
    "ROUND": (2, 2),
    "IF": (2, 3),
}
_RANGED = frozenset({"SUM", "AVERAGE", "MIN", "MAX", "COUNT"})
MAX_LENGTH = 300
MAX_DEPTH = 20
MAX_STRING = 100
MAX_COLUMN = 16384  # XFD
# Cell reads one workbook's formulas may make in all (a sheet holds at most
# 50 x 2,001 cells; this is ten full-sheet ranges).
BUDGET = 1_000_000
MAX_ROW = 1048576
_OPERATORS = "+-*/^(),:=<>"
_COMPARISONS = ("=", "<>", "<", ">", "<=", ">=")


class FormulaError(ValueError):
    """A formula outside the allow-list, with the reason in plain words."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class Failure(str):
    """A spreadsheet error value (``#DIV/0!``, ``#VALUE!``, ``#NUM!``)."""


DIV0, VALUE, NUM = Failure("#DIV/0!"), Failure("#VALUE!"), Failure("#NUM!")

# The parsed tree: tuples, so a tree is plain data.
#   ("num", float) ("str", text) ("bool", flag) ("cell", column, row)
#   ("range", column, row, column, row) ("neg", node) ("pos", node)
#   ("bin", operator, left, right) ("call", name, (arguments...))
Node = tuple


def column_number(letters: str) -> int:
    number = 0
    for letter in letters:
        number = number * 26 + (ord(letter) - 64)
    return number


def column_letters(number: int) -> str:
    letters = ""
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def cell_name(column: int, row: int) -> str:
    return f"{column_letters(column)}{row}"


# ── reading ───────────────────────────────────────────────────────────────


def _outside_quotes(text: str) -> str | None:
    """The first character no formula may hold outside a quoted string."""
    quoted = False
    for char in text:
        if char == '"':
            quoted = not quoted
        elif not quoted and not (
            char.isascii() and (char.isalnum() or char in _OPERATORS or char in " .$")
        ):
            return char
    return None


def _cell(word: str) -> tuple[int, int] | None:
    """``$B$12`` → (2, 12), or None when the word is not a cell."""
    at = 0
    if at < len(word) and word[at] == "$":
        at += 1
    start = at
    while at < len(word) and "A" <= word[at] <= "Z":
        at += 1
    letters = word[start:at]
    if at < len(word) and word[at] == "$":
        at += 1
    digits = word[at:]
    if not (1 <= len(letters) <= 3 and digits.isdigit() and digits[0] != "0" and len(digits) <= 7):
        return None
    return column_number(letters), int(digits)


def tokens(text: str) -> list[tuple[str, Any]]:
    found: list[tuple[str, Any]] = []
    at, end = 0, len(text)
    while at < end:
        char = text[at]
        if char == " ":
            at += 1
        elif char.isdigit() or (char == "." and at + 1 < end and text[at + 1].isdigit()):
            start = at
            while at < end and (text[at].isdigit() or text[at] == "."):
                at += 1
            if at < end and text[at] in "eE":
                at += 1
                if at < end and text[at] in "+-":
                    at += 1
                while at < end and text[at].isdigit():
                    at += 1
            try:
                value = float(text[start:at])
            except ValueError:
                raise FormulaError(f"{text[start:at]!r} is not a number") from None
            if not math.isfinite(value):
                raise FormulaError(f"{text[start:at]!r} is too large")
            found.append(("num", value))
        elif char.isalpha() or char == "$":
            start = at
            while at < end and (text[at].isalnum() or text[at] == "$"):
                at += 1
            word = text[start:at].upper()
            if at < end and text[at] == "(":
                if word not in FUNCTIONS:
                    raise FormulaError(
                        f"{word} is not an allowed function (allowed: {', '.join(FUNCTIONS)})"
                    )
                found.append(("func", word))
            elif word in ("TRUE", "FALSE"):
                found.append(("bool", word == "TRUE"))
            else:
                place = _cell(word)
                if place is None:
                    raise FormulaError(f"{word} is not a cell such as B2 or an allowed name")
                if place[0] > MAX_COLUMN or place[1] > MAX_ROW:
                    raise FormulaError(f"{word} is beyond the last cell of a sheet")
                found.append(("cell", place))
        elif char == '"':
            close = text.find('"', at + 1)
            if close < 0:
                raise FormulaError("a quote is not closed")
            if close - at - 1 > MAX_STRING:
                raise FormulaError(f"a quoted string is longer than {MAX_STRING} characters")
            found.append(("str", text[at + 1 : close]))
            at = close + 1
        elif char in "<>" and at + 1 < end and text[at : at + 2] in ("<=", ">=", "<>"):
            found.append(("op", text[at : at + 2]))
            at += 2
        elif char in _OPERATORS:
            found.append(("op", char))
            at += 1
        else:  # _outside_quotes ran first; kept so the loop always advances
            raise FormulaError(f"the character {char!r} is not allowed in a formula")
    return found


@dataclass
class _Parser:
    tokens: list[tuple[str, Any]]
    at: int = 0
    depth: int = 0

    def peek(self) -> tuple[str, Any] | None:
        return self.tokens[self.at] if self.at < len(self.tokens) else None

    def take(self) -> tuple[str, Any]:
        token = self.peek()
        if token is None:
            raise FormulaError("the formula ends before it is complete")
        self.at += 1
        return token

    def expect(self, operator: str) -> None:
        token = self.take()
        if token != ("op", operator):
            raise FormulaError(f"expected {operator!r} but found {_shown(token)}")

    def nested(self, parse: Callable[[], Node]) -> Node:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise FormulaError(f"the formula is nested too deep (more than {MAX_DEPTH} levels)")
        try:
            return parse()
        finally:
            self.depth -= 1

    def comparison(self) -> Node:
        left = self.additive()
        token = self.peek()
        if token is not None and token[0] == "op" and token[1] in _COMPARISONS:
            self.at += 1
            return ("bin", token[1], left, self.additive())
        return left

    def additive(self) -> Node:
        node = self.term()
        while (token := self.peek()) is not None and token in (("op", "+"), ("op", "-")):
            self.at += 1
            node = ("bin", token[1], node, self.term())
        return node

    def term(self) -> Node:
        node = self.power()
        while (token := self.peek()) is not None and token in (("op", "*"), ("op", "/")):
            self.at += 1
            node = ("bin", token[1], node, self.power())
        return node

    def power(self) -> Node:
        # Left to right, and a sign binds tighter than ^ (-2^2 is 4), as spreadsheets do.
        node = self.unary()
        while self.peek() == ("op", "^"):
            self.at += 1
            node = ("bin", "^", node, self.unary())
        return node

    def unary(self) -> Node:
        token = self.peek()
        if token in (("op", "-"), ("op", "+")):
            self.at += 1
            kind = "neg" if token == ("op", "-") else "pos"
            return (kind, self.nested(self.unary))
        return self.primary()

    def primary(self) -> Node:
        kind, value = self.take()
        if kind in ("num", "str", "bool"):
            return (kind, value)
        if kind == "cell":
            if self.peek() == ("op", ":"):
                self.at += 1
                other_kind, other = self.take()
                if other_kind != "cell":
                    raise FormulaError("a range joins two cells, such as B2:B9")
                first, last = sorted([value, other])
                return ("range", min(first[0], last[0]), first[1], max(first[0], last[0]), last[1])
            return ("cell", *value)
        if kind == "func":
            return self.nested(lambda: self.call(value))
        if (kind, value) == ("op", "("):
            node = self.nested(self.comparison)
            self.expect(")")
            return node
        raise FormulaError(f"found {_shown((kind, value))} where a value belongs")

    def call(self, name: str) -> Node:
        self.expect("(")
        arguments: list[Node] = []
        if self.peek() != ("op", ")"):
            while True:
                arguments.append(self.comparison())
                if self.peek() != ("op", ","):
                    break
                self.at += 1
        self.expect(")")
        fewest, most = FUNCTIONS[name]
        if not fewest <= len(arguments) <= most:
            wanted = str(fewest) if fewest == most else f"{fewest} to {most}"
            raise FormulaError(f"{name} takes {wanted} arguments, not {len(arguments)}")
        return ("call", name, tuple(arguments))


def _shown(token: tuple[str, Any]) -> str:
    kind, value = token
    if kind == "cell":
        return cell_name(*value)
    return repr(value) if kind != "num" else _number(value)


def _ranges_only_where_allowed(node: Node, inside: str = "") -> None:
    if node[0] == "range" and inside not in _RANGED:
        raise FormulaError(
            f"the range {cell_name(node[1], node[2])}:{cell_name(node[3], node[4])} "
            "can be used only inside SUM, AVERAGE, MIN, MAX or COUNT"
        )
    if node[0] == "call":
        for argument in node[2]:
            _ranges_only_where_allowed(argument, node[1])
    elif node[0] in ("neg", "pos"):
        _ranges_only_where_allowed(node[1])
    elif node[0] == "bin":
        _ranges_only_where_allowed(node[2])
        _ranges_only_where_allowed(node[3])


def parse(text: str) -> Node:
    """The parsed tree of one formula (with or without its leading ``=``), or
    ``FormulaError`` naming what is not allowed."""
    body = text.strip()
    if body.startswith("="):
        body = body[1:]
    if not body:
        raise FormulaError("the formula is empty")
    if len(body) > MAX_LENGTH:
        raise FormulaError(f"the formula is longer than {MAX_LENGTH} characters")
    stray = _outside_quotes(body)
    if stray is not None:
        raise FormulaError(
            f"the character {stray!r} is not allowed: a formula uses only cells of its "
            "own sheet, numbers, short quoted text and SUM, AVERAGE, MIN, MAX, COUNT, "
            "ROUND or IF"
        )
    parser = _Parser(tokens(body))
    tree = parser.comparison()
    if parser.peek() is not None:
        raise FormulaError(f"unexpected {_shown(parser.take())} after the formula's end")
    _ranges_only_where_allowed(tree)
    return tree


# ── writing ───────────────────────────────────────────────────────────────


def _number(value: float) -> str:
    return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)


_PRECEDENCE = {"=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1}
_PRECEDENCE.update({"+": 2, "-": 2, "*": 3, "/": 3, "^": 4})


def _level(node: Node) -> int:
    return _PRECEDENCE[node[1]] if node[0] == "bin" else 9


def _spelt(node: Node) -> str:
    kind = node[0]
    if kind == "num":
        return _number(node[1])
    if kind == "str":
        return f'"{node[1]}"'
    if kind == "bool":
        return "TRUE" if node[1] else "FALSE"
    if kind == "cell":
        return cell_name(node[1], node[2])
    if kind == "range":
        return f"{cell_name(node[1], node[2])}:{cell_name(node[3], node[4])}"
    if kind in ("neg", "pos"):
        inner = _spelt(node[1])
        if node[1][0] == "bin":
            inner = f"({inner})"
        return ("-" if kind == "neg" else "+") + inner
    if kind == "bin":
        level = _PRECEDENCE[node[1]]
        left, right = _spelt(node[2]), _spelt(node[3])
        # Left to right: a left operand of the same level needs no parentheses, a
        # right one does; a comparison of a comparison always does.
        if _level(node[2]) < level or (level == 1 and _level(node[2]) == 1):
            left = f"({left})"
        if _level(node[3]) <= level:
            right = f"({right})"
        return f"{left}{node[1]}{right}"
    return f"{node[1]}({','.join(_spelt(argument) for argument in node[2])})"


def render(node: Node) -> str:
    """The formula as MIZAN writes it into the file: the parsed tree, re-spelt with
    parentheses only where an operator's precedence needs them."""
    return "=" + _spelt(node)


# ── computing ─────────────────────────────────────────────────────────────

Value = float | str | bool | None


def shown(value: Value) -> Value:
    """A number as a spreadsheet shows it: 15 significant digits."""
    if isinstance(value, float) and not isinstance(value, bool):
        return float(f"{value:.15g}")
    return value


def _as_number(value: Value) -> float | Failure:
    if isinstance(value, Failure):
        return value
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, float):
        return value
    try:
        number = float(value.strip())
    except ValueError:
        return VALUE
    return number if math.isfinite(number) else VALUE


def _finite(number: float) -> float | Failure:
    return number if math.isfinite(number) else NUM


def _rank(value: Value) -> tuple[int, Any]:
    """How a spreadsheet orders mixed values: numbers, then text, then logicals."""
    if value is None:
        return (0, 0.0)
    if isinstance(value, bool):
        return (2, value)
    if isinstance(value, float):
        return (0, value)
    return (1, value.casefold())


class _Book:
    """Computes one sheet's formulas, each once, in dependency order (an iterative
    walk, so a 2,000-row running total needs no deep recursion), reading only the
    sheet's own cells, within a budget of cell reads, refusing a circular reference."""

    def __init__(
        self,
        cells: dict[tuple[int, int], Any],
        trees: dict[tuple[int, int], Node],
        width: int,
        height: int,
    ):
        self.cells = cells
        self.trees = trees
        self.width = width  # the last column and row that hold anything
        self.height = height
        self.done: dict[tuple[int, int], Value] = {}
        self.spent = 0

    def spend(self, reads: int) -> None:
        self.spent += reads
        if self.spent > BUDGET:
            from .spec import SpecError

            raise SpecError(
                "formula_too_large",
                f"The formulas would read more than {BUDGET:,} cells in all; use fewer "
                "or smaller ranges.",
            )

    def places(self, node: Node) -> list[tuple[int, int]]:
        """The cells a reference names, clipped to the cells the sheet has."""
        if node[0] == "cell":
            self.spend(1)
            return [(node[1], node[2])]
        last_column, last_row = min(node[3], self.width), min(node[4], self.height)
        found = [
            (column, row)
            for row in range(node[2], last_row + 1)
            for column in range(node[1], last_column + 1)
        ]
        self.spend(len(found))
        return found

    def depends(self, node: Node) -> list[tuple[int, int]]:
        """The formula cells a tree reads, in reading order."""
        if node[0] in ("cell", "range"):
            return [place for place in self.places(node) if place in self.trees]
        if node[0] in ("neg", "pos"):
            return self.depends(node[1])
        if node[0] == "bin":
            return self.depends(node[2]) + self.depends(node[3])
        if node[0] == "call":
            return [place for argument in node[2] for place in self.depends(argument)]
        return []

    def order(self) -> list[tuple[int, int]]:
        """Every formula cell after the formula cells it reads (depth first, by hand)."""
        from .spec import SpecError

        state: dict[tuple[int, int], int] = {}  # 1 on the current path, 2 finished
        ordered: list[tuple[int, int]] = []
        for start in sorted(self.trees, key=_order):
            if start in state:
                continue
            state[start] = 1
            path = [start]
            stack = [iter(self.depends(self.trees[start]))]
            while stack:
                following = next(stack[-1], None)
                if following is None:
                    stack.pop()
                    finished = path.pop()
                    state[finished] = 2
                    ordered.append(finished)
                elif state.get(following) == 1:
                    loop = [cell_name(*one) for one in path[path.index(following) :]]
                    raise SpecError(
                        "formula_cycle",
                        f"The formulas in {' → '.join([*loop, loop[0]])} refer to each "
                        "other in a circle; a cell cannot depend on itself.",
                    )
                elif following not in state:
                    state[following] = 1
                    path.append(following)
                    stack.append(iter(self.depends(self.trees[following])))
        return ordered

    def run(self) -> dict[tuple[int, int], Value]:
        for place in self.order():
            self.done[place] = self.evaluate(self.trees[place])
        return self.done

    def value(self, place: tuple[int, int]) -> Value:
        if place in self.done:
            return self.done[place]
        return self.cells.get(place)  # every formula it reads was computed first

    def referenced(self, node: Node) -> list[Value]:
        """The values a cell or range reference holds (for SUM and the like)."""
        return [self.value(place) for place in self.places(node)]

    def numbers(self, arguments: tuple[Node, ...]) -> list[float] | Failure:
        found: list[float] = []
        for argument in arguments:
            if argument[0] in ("cell", "range"):
                for value in self.referenced(argument):
                    if isinstance(value, Failure):
                        return value
                    if isinstance(value, float) and not isinstance(value, bool):
                        found.append(value)  # text, logicals and empty cells are left out
                continue
            number = _as_number(self.evaluate(argument))
            if isinstance(number, Failure):
                return number
            found.append(number)
        return found

    def call(self, name: str, arguments: tuple[Node, ...]) -> Value:
        if name == "IF":
            condition = self.evaluate(arguments[0])
            if isinstance(condition, Failure):
                return condition
            if isinstance(condition, str):
                return VALUE
            if condition is None or condition in (0.0, False):
                return self.evaluate(arguments[2]) if len(arguments) == 3 else False
            return self.evaluate(arguments[1])
        if name == "ROUND":
            number, places = (_as_number(self.evaluate(one)) for one in arguments)
            if isinstance(number, Failure):
                return number
            if isinstance(places, Failure):
                return places
            try:
                step = Decimal(1).scaleb(-int(places))
                rounded = Decimal(repr(number)).quantize(step, rounding=ROUND_HALF_UP)
            except (InvalidOperation, OverflowError):
                return NUM
            return _finite(float(rounded))
        numbers = self.numbers(arguments)
        if isinstance(numbers, Failure):
            return numbers
        if name == "COUNT":
            return float(len(numbers))
        if name == "SUM":
            return _finite(math.fsum(numbers))
        if name == "AVERAGE":
            return _finite(math.fsum(numbers) / len(numbers)) if numbers else DIV0
        if not numbers:
            return 0.0
        return min(numbers) if name == "MIN" else max(numbers)

    def evaluate(self, node: Node) -> Value:
        kind = node[0]
        if kind in ("num", "str", "bool"):
            constant: Value = node[1]
            return constant
        if kind == "cell":
            return self.value((node[1], node[2]))
        if kind == "call":
            return self.call(node[1], node[2])
        if kind in ("neg", "pos"):
            number = _as_number(self.evaluate(node[1]))
            if isinstance(number, Failure) or kind == "pos":
                return number
            return -number
        operator, left, right = node[1], self.evaluate(node[2]), self.evaluate(node[3])
        for side in (left, right):
            if isinstance(side, Failure):
                return side
        if operator in _COMPARISONS:
            return _compare(operator, left, right)
        a, b = _as_number(left), _as_number(right)
        if isinstance(a, Failure):
            return a
        if isinstance(b, Failure):
            return b
        if operator == "+":
            return _finite(a + b)
        if operator == "-":
            return _finite(a - b)
        if operator == "*":
            return _finite(a * b)
        if operator == "/":
            return DIV0 if b == 0 else _finite(a / b)
        if a == 0 and b <= 0:
            return NUM if b == 0 else DIV0
        try:
            result = a**b
        except OverflowError:
            return NUM
        return NUM if isinstance(result, complex) else _finite(result)


def _compare(operator: str, left: Value, right: Value) -> bool:
    a, b = _rank(left), _rank(right)
    if left is None and isinstance(right, str):
        a = (1, "")
    if right is None and isinstance(left, str):
        b = (1, "")
    return {
        "=": a == b,
        "<>": a != b,
        "<": a < b,
        ">": a > b,
        "<=": a <= b,
        ">=": a >= b,
    }[operator]


def compute(sheet: Sheet) -> dict[str, Value]:
    """Every formula cell of ``sheet`` → its value as a spreadsheet shows it
    (a number to 15 significant digits, text, a logical or an error such as
    ``#DIV/0!``). A circular reference raises ``SpecError("formula_cycle")``, more
    than ``BUDGET`` cell reads ``SpecError("formula_too_large")``."""
    from .spec import Formula

    cells: dict[tuple[int, int], Any] = {}
    trees: dict[tuple[int, int], Node] = {}
    for column, name in enumerate(sheet.columns, start=1):
        cells[(column, 1)] = name
    for row, values in enumerate(sheet.rows, start=2):
        for column, value in enumerate(values, start=1):
            if isinstance(value, Formula):
                trees[(column, row)] = value.tree
            elif isinstance(value, int | float) and not isinstance(value, bool):
                cells[(column, row)] = float(value)
            else:
                cells[(column, row)] = value
    width, height = len(sheet.columns), len(sheet.rows) + 1
    done = _Book(cells, trees, width, height).run()
    return {cell_name(*place): shown(done[place]) for place in sorted(trees, key=_order)}


def _order(place: tuple[int, int]) -> tuple[int, int]:
    return (place[1], place[0])
