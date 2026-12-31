"""Two versions of one small function beside their tests: the tests are worked out for both by a small reader of Python expressions. No code is run: only the few
kinds of node named here are followed, and anything else (a loop, an import, an attribute that is not a listed method) makes the reader give up."""
import ast
import io
import operator
import re
import tokenize
from typing import NamedTuple

LABEL = re.compile(r"\b(?:(?P<old>old|before|original|baseline|previous(?:ly)?)|(?P<new>new|after|updated|patched|current|now))\b(?:\s+(?:version|code"
    r"|function))?\s*:\s*(?=def\s)", re.I)
TESTS = re.compile(r"\btests?\s*(?:cases?)?\s*:\s*|\bT1\s*:\s*", re.I)
CASE = re.compile(r"(?:\b(?P<name>T\d{1,2}|test_\w{1,60})\s*:\s*)?(?P<call>[a-z_]\w{0,40}\((?:[^()]|\([^()]*\)){0,200}\)\s*==\s*)", re.I)
BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod}
COMPARED = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
            ast.Is: operator.is_, ast.IsNot: operator.is_not, ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b}
UNARY = {ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Not: operator.not_}
CALLS = {"len": len, "sum": sum, "min": min, "max": max, "sorted": sorted, "abs": abs, "int": int, "str": str, "float": float, "bool": bool, "list": list,
         "tuple": tuple, "set": set, "round": round, "reversed": reversed, "any": any, "all": all}
METHODS = {(str, name) for name in ("upper", "lower", "strip", "lstrip", "rstrip", "split", "join", "startswith", "endswith", "title", "isdigit", "count", "find")} | {
    (list, "count"), (list, "index"), (dict, "get"), (tuple, "count")}
MOST_CODE, MOST_STEPS, MOST_SIZE, MOST_TESTS = 600, 3000, 2000, 12
PLAIN = (bool, int, float, str, list, tuple, set, dict, type(None))
RAISED = (TypeError, ValueError, IndexError, KeyError, ZeroDivisionError, AttributeError)


class NotRead(Exception):
    """Something in the code is outside what is followed here."""


class Row(NamedTuple):
    name: str
    before: bool
    after: bool
    got: str      # what the new version gives
    wanted: str


def lines(source):
    """The function with a line for each statement again; the line breaks are lost when a question travels as one line."""
    head = re.match(r"def\s+[A-Za-z_]\w*\s*\(", source)
    if not head or len(source) > MOST_CODE or "#" in source or '"""' in source:
        raise NotRead
    try:
        held = [t for t in tokenize.generate_tokens(io.StringIO(source).readline) if t.type in (tokenize.NAME, tokenize.NUMBER, tokenize.STRING, tokenize.OP)]
    except (tokenize.TokenError, IndentationError, SyntaxError):
        raise NotRead from None
    depth, starts, colon, fresh = 0, [], None, False
    for at, token in enumerate(held):
        text = token.string
        if text in "([{":
            depth += 1
        elif text in ")]}":
            depth -= 1
        elif depth == 0 and text == ":" and colon is None:
            colon, fresh = token.end[1], True
            continue
        elif depth == 0 and colon is not None and not fresh:
            following = held[at + 1].string if at + 1 < len(held) else ""
            ended = held[at - 1].type != tokenize.OP or held[at - 1].string in ")]}"
            opens = text == "return" or token.type == tokenize.NAME and ended and following in ("=", "+=", "-=", "*=")
            if text == "if" and ended:   # "a if b else c" goes on; "if b: ..." starts a new statement
                level, rest = 0, held[at + 1:]
                for later in rest:
                    level += (later.string in "([{") - (later.string in ")]}")
                    if level == 0 and later.string in ("else", ":"):
                        opens = later.string == ":"
                        break
            if opens and held[at - 1].string != ":":
                starts.append(token.start[1])
        fresh = False
    if colon is None or len(source.strip().splitlines()) != 1:
        raise NotRead
    cuts = [colon, *starts, len(source)]
    return source[:colon] + "\n" + "\n".join(f"    {source[a:b].strip()}" for a, b in zip(cuts, cuts[1:], strict=False) if source[a:b].strip())


class Reader:
    """Works out one call of one function, step by step, within a limit."""

    def __init__(self, function):
        self.function, self.steps = function, 0

    def call(self, values):
        held = self.function.args
        if held.vararg or held.kwarg or held.kwonlyargs or held.posonlyargs or len(values) > len(held.args):
            raise NotRead
        names = {arg.arg: self.value(default, {}) for arg, default in zip(reversed(held.args), reversed(held.defaults), strict=False)}
        names |= {arg.arg: value for arg, value in zip(held.args, values, strict=False)}
        if len(names) != len(held.args):
            raise TypeError
        return self.follow(self.function.body, names)[1]

    def follow(self, body, names):
        """(whether it returned, what)."""
        for line in body:
            if isinstance(line, ast.Return):
                return True, self.value(line.value, names) if line.value else None
            if isinstance(line, ast.Assign) and len(line.targets) == 1 and isinstance(line.targets[0], ast.Name):
                names[line.targets[0].id] = self.value(line.value, names)
            elif isinstance(line, ast.AugAssign) and isinstance(line.target, ast.Name) and type(line.op) in BINARY:
                names[line.target.id] = self.joined(line.op, names[line.target.id], self.value(line.value, names))
            elif isinstance(line, ast.If):
                done, value = self.follow(line.body if self.value(line.test, names) else line.orelse, names)
                if done:
                    return True, value
            else:
                raise NotRead
        return False, None

    def sized(self, value):
        if isinstance(value, str | list | tuple | set | dict) and len(value) > MOST_SIZE or isinstance(value, int) and abs(value) > 10**15:
            raise NotRead
        return value

    def joined(self, sign, left, right):
        if isinstance(sign, ast.Mult) and any(isinstance(one, str | list | tuple) and isinstance(two, int) and len(one) * two > MOST_SIZE for one, two in
                                              ((left, right), (right, left))) or isinstance(sign, ast.Mod) and isinstance(left, str):
            raise NotRead
        return self.sized(BINARY[type(sign)](left, right))

    def value(self, node, names):
        self.steps += 1
        if self.steps > MOST_STEPS:
            raise NotRead
        match node:
            case ast.Constant():
                return node.value
            case ast.Name():
                if node.id not in names:
                    raise NotRead
                return names[node.id]
            case ast.List() | ast.Tuple() | ast.Set() if not any(isinstance(one, ast.Starred) for one in node.elts):
                return {ast.List: list, ast.Tuple: tuple, ast.Set: set}[type(node)](self.value(one, names) for one in node.elts)
            case ast.Dict() if all(node.keys):
                return {self.value(key, names): self.value(one, names) for key, one in zip(node.keys, node.values, strict=True)}
            case ast.BinOp() if type(node.op) in BINARY:
                return self.joined(node.op, self.value(node.left, names), self.value(node.right, names))
            case ast.UnaryOp() if type(node.op) in UNARY:
                return UNARY[type(node.op)](self.value(node.operand, names))
            case ast.BoolOp():
                stop, held = isinstance(node.op, ast.Or), None
                for one in node.values:
                    held = self.value(one, names)
                    if bool(held) == stop:
                        break
                return held
            case ast.Compare() if all(type(sign) in COMPARED for sign in node.ops):
                left = self.value(node.left, names)
                for sign, one in zip(node.ops, node.comparators, strict=True):
                    right = self.value(one, names)
                    if not COMPARED[type(sign)](left, right):
                        return False
                    left = right
                return True
            case ast.IfExp():
                return self.value(node.body if self.value(node.test, names) else node.orelse, names)
            case ast.Subscript():
                return self.value(node.value, names)[self.value(node.slice, names)]
            case ast.Slice():
                return slice(*(self.value(part, names) if part else None for part in (node.lower, node.upper, node.step)))
            case ast.GeneratorExp() | ast.ListComp() if len(node.generators) == 1 and isinstance(node.generators[0].target, ast.Name):
                loop = node.generators[0]
                rows = (names | {loop.target.id: one} for one in self.value(loop.iter, names))
                made = (self.value(node.elt, row) for row in rows if all(self.value(test, row) for test in loop.ifs))
                return made if isinstance(node, ast.GeneratorExp) else list(made)   # a generator has no length and equals no list
            case ast.Call() if not node.keywords:
                given = [self.value(one, names) for one in node.args]
                if isinstance(node.func, ast.Name) and node.func.id in CALLS and node.func.id not in names:
                    return self.sized(CALLS[node.func.id](*given))
                if isinstance(node.func, ast.Attribute):
                    owner = self.value(node.func.value, names)
                    if (type(owner), node.func.attr) in METHODS:
                        return self.sized(getattr(owner, node.func.attr)(*given))
        raise NotRead


def outcome(function, call):
    """(what the call gives, as it is written, the value or None). An error of the code itself is an outcome too."""
    reader = Reader(function)
    if not isinstance(call, ast.Call) or call.keywords or not isinstance(call.func, ast.Name) or call.func.id != function.name:
        raise NotRead
    given = [reader.value(one, {}) for one in call.args]
    try:
        value = reader.call(given)
    except RAISED as error:
        return f"raises {type(error).__name__}", None, False
    if not isinstance(value, PLAIN):
        raise NotRead   # a generator, or a function that is not called
    return repr(value), value, True


def tested(text):
    """[(name, call, expected)] of "T1: f(1) == 2 T2: ..."; the expected value ends where the next test begins."""
    found = list(CASE.finditer(text))
    if not 0 < len(found) <= MOST_TESTS:
        return []
    rows = []
    for at, m in enumerate(found):
        rest = text[m.end():found[at + 1].start() if at + 1 < len(found) else len(text)]
        for end in sorted({len(rest), *(k.end() for k in re.finditer(r"[\])}\w'\"]", rest))}, reverse=True):
            try:   # the longest beginning that is a plain value
                wanted = ast.literal_eval(rest[:end].strip())
            except (ValueError, SyntaxError, MemoryError, RecursionError):
                continue
            rows.append((m["name"] or (f"test {at + 1}" if len(found) > 1 else "the test"), ast.parse(m["call"].rsplit("==", 1)[0].strip(), mode="eval").body, wanted))
            break
        else:
            return []
    return rows


def read(question):
    """[Row] for a question with an old and a new version of one function and its tests, or None."""
    text = " ".join(question.replace("`", " ").split())
    marks = list(LABEL.finditer(text))
    if len(marks) != 2 or marks[0].lastgroup == marks[1].lastgroup or not (start := TESTS.search(text, marks[1].end())):
        return None
    parts = {marks[0].lastgroup: text[marks[0].end():marks[1].start()], marks[1].lastgroup: text[marks[1].end():start.start()]}
    try:
        trees = {side: ast.parse(lines(part.strip())).body for side, part in parts.items()}
        if any(len(tree) != 1 or not isinstance(tree[0], ast.FunctionDef) or tree[0].decorator_list for tree in trees.values()):
            return None
        rows = []
        cases = text[start.start() if start[0].upper().startswith("T1") else start.end():]
        for name, call, wanted in tested(cases):
            old, new = (outcome(trees[side][0], call) for side in ("old", "new"))
            good = [ran and bool(value == wanted) for _, value, ran in (old, new)]
            rows.append(Row(name, *good, new[0], repr(wanted)))
        return rows or None
    except (NotRead, SyntaxError, RecursionError, MemoryError, OverflowError, *RAISED):
        return None


def told(rows):
    """(summary, {kind: [names]})."""
    kinds = {"regressed": [r for r in rows if r.before and not r.after], "fixed": [r for r in rows if r.after and not r.before],
             "still": [r for r in rows if not r.before and not r.after], "kept": [r for r in rows if r.before and r.after]}
    names = {kind: ", ".join(r.name for r in held) for kind, held in kinds.items()}
    broke = kinds["regressed"]
    if broke:
        text = (f"Yes, {len(broke)} regression{'s' * (len(broke) > 1)}: {names['regressed'].replace(', ', ' and ') if len(broke) == 2 else names['regressed']} passed with "
            f"the old code and fail{'s' * (len(broke) == 1)} with the new one. ")
        shown = "; ".join(f"{r.name} now {r.got if r.got.startswith('raises') else f'gives {r.got}'} instead of {r.wanted}" for r in broke[:4])
        text += f"{re.sub(r"^the test\b", "The test", shown)}."
    else:
        text = (f"No regression: {'every test' if not kinds['fixed'] and not kinds['still'] and len(rows) > 1 else names['kept'] or 'no test'} passes with the old code "
            f"and still passes with the new one.")
        text = text if kinds["kept"] else "No regression: no test passed with the old code."
    text += f" Unchanged: {names['kept']}." if broke and kinds["kept"] else ""
    text += f" Fixed: {names['fixed']}." if kinds["fixed"] else ""
    text += f" Failing before and after: {names['still']}." if kinds["still"] else ""
    return text, {kind: [r.name for r in held] for kind, held in kinds.items()}
