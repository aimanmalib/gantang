"""Line breaks that were lost on the way. A question that passes through the network arrives with every line break turned into a space, so a text of several lines
no longer has the hash or the signature that was made over it. The breaks are put back where a line can start, and the arithmetic says which version is the right one."""
import itertools
import re

START = re.compile(r" (?=[A-Z0-9#*•<\[(-])")           # a line starts with a capital, a figure or a mark
TABLE_RULE = re.compile(r"\|\s*:?-{2,}:?\s*\|")


def by_labels(text):
    """For each "...:" in the text the places, nearest first, where its label can start: "New account ending:" may be one, two or three words long."""
    out, last = [], 0
    for m in re.finditer(r":(?= |$)", text):
        words = list(re.finditer(r"\S+", text[last:m.start()]))[-4:]
        starts = [last + w.start() for w in reversed(words) if w.group()[0].isupper()]
        if starts:
            out.append([at - 1 if at else None for at in starts])   # None: the label opens the text
        last = m.end()
    return out


def versions(text, most):
    """The text as given, then with breaks put back, at most `most` versions; fewer breaks first. Only the text itself when it still has its breaks."""
    yield text
    if "\n" in text:
        return
    places = [m.start() for m in START.finditer(text)]
    if 2 ** len(places) <= most:
        chosen = itertools.chain.from_iterable(itertools.combinations(places, size) for size in range(1, len(places) + 1))
    else:   # too many for every combination: a break before each label, first with labels of one length, then of any
        groups = by_labels(text)
        alike = ([group[min(at, len(group) - 1)] for group in groups] for at in range(max(map(len, groups), default=0)))
        chosen = itertools.chain(alike, itertools.product(*groups))
    for breaks in itertools.islice(chosen, most - 1):
        marks = list(text)
        for at in breaks:
            if at is not None:
                marks[at] = "\n"
        yield "".join(marks)


def restored(text, fits, most):
    """The first version of the text for which `fits(bytes)` is true, with and without a break at its end; None when there is none."""
    for version in versions(text, most):
        for end in ("", "\n"):
            if fits((version + end).encode()):
                return version + end
    return None


def tables(text):
    """A table written with | whose rows were run together, with each row on its own line again."""
    if "\n" in text or not TABLE_RULE.search(text):
        return text
    return re.sub(r"\|[ \t]+(?=\|)", "|\n", re.sub(r"^([^|]*\S)\s*(?=\|)", r"\1\n", text))


def rows(text):
    """The rows of a table written with |, each a list of cells: line by line, or, when the rows were run together, cut at the empty cell between two rows."""
    if "|" not in text:
        return []
    inner = text[text.index("|"):text.rindex("|") + 1]
    lines = inner.split("\n") if "\n" in inner else re.split(r"(?<=\|)[ \t]+(?=\|)", inner)
    cells = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines if line.strip().strip("|").strip()]
    cells = [row for row in cells if not all(re.fullmatch(r":?-{2,}:?", cell) for cell in row)]
    return cells if cells and len(cells[0]) > 1 and all(len(row) == len(cells[0]) for row in cells) else []
