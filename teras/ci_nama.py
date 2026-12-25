"""Find the repository when the question names a project without its owner ("kubernetes PR 145056", "commit 9b4ed78 of Redis") or only a full commit id.

GitHub's public search answers both. A project name is taken only when a repository has exactly that name and enough stars (config/ci.yaml); the answer says which
repository was read.
"""
import re
from dataclasses import dataclass

from teras import ci
from teras.tetapan import ci_records

NAME = r"[`'\"]?([A-Za-z][\w.-]{1,40}?)[`'\"]?"
END = r"(?![\w/-]|\.\w)"
KIND = r"(?:repo(?:sitory)?|project)"
FULL_SHA = re.compile(r"(?<![\w/.-])([0-9a-f]{40})(?![\w-])", re.I)
PLACES = [re.compile(pattern, re.I) for pattern in (
    rf"\b{KIND}\s*[:=]\s*{NAME}{END}",
    rf"\bthe\s+{NAME}\s+{KIND}\b",
    rf"\b{NAME}(?:'s)?\s+(?:PR|pull\s+request|MR|commit|build|CI|main|master)\b",
    rf"\b(?:PR|pull\s+request|commit|run|build)\s+(?:number\s+|id\s+)?[#!]?[0-9a-f]+\s+(?:of|in|on|to|for|from|at)\s+(?:the\s+)?{NAME}{END}",
    rf"\b(?:of|in|on|to|for|from)\s+(?:the\s+)?{NAME}{END}",
)]


@dataclass(frozen=True)
class Loose:
    names: tuple        # possible project names, best first
    kind: str           # commit, pull or run
    ident: str


def find(text):
    """What a question without an owner/name points at, or None."""
    found = next(((kind, m[1]) for pattern, kind in ((ci.RUN, "run"), (ci.PULL, "pull"), (ci.COMMIT, "commit")) if (m := pattern.search(text))), None)
    words = {w.lower() for w in ci_records()["not_projects"]}
    names = []
    for i, pattern in enumerate(PLACES):
        for m in pattern.finditer(text):
            name = m[1].rstrip(".")
            strong = i < 2 or found
            if strong and name.lower() not in words and not re.fullmatch(r"(?=.*\d)[0-9a-f]{7,40}", name) and name not in names:
                names.append(name)
    if not found:
        branch = re.search(r"\b(main|master|develop|trunk)\b", text)
        return Loose(tuple(names[:2]), "commit", branch[1] if branch else "HEAD") if names else None
    return Loose(tuple(names[:2]), *found) if names or FULL_SHA.search(text) else None


async def _search(client, what, query):
    source = ci_records()["sources"]["github"]
    reading = await client.fetch(source, path=f"/search/{what}", params={"q": query, "per_page": 10} | ({"sort": "stars"} if what == "repositories" else {}), empty=422)
    return reading.json().get("items", []), reading


async def resolve(client, loose):
    """(Ref or None, a sentence that says how the repository was found)."""
    for name in loose.names:
        items, _ = await _search(client, "repositories", f"{name} in:name")
        best = next((one for one in items if one["name"].lower() == name.lower() and one["stargazers_count"] >= ci_records()["min_stars"]), None)
        if best:
            return ci.Ref("github", loose.kind, best["full_name"], loose.ident), (
                f"The question names the project only as \"{name}\"; {best['full_name']}, the most starred repository of that name, was read.")
    if loose.kind == "commit" and FULL_SHA.fullmatch(loose.ident):
        items, _ = await _search(client, "commits", f"hash:{loose.ident}")
        held = list(dict.fromkeys(one["repository"]["full_name"] for one in items if not one["repository"].get("fork")))[:5]
        ranked = (await _search(client, "repositories", " ".join(f"repo:{one}" for one in held)))[0] if held else []
        held = [one["full_name"] for one in ranked if one["stargazers_count"] >= ci_records()["min_stars"]]  # copies of a project hold the same commits
        if held:
            return ci.Ref("github", "commit", held[0], loose.ident), f"The question names no repository; the commit was found in {held[0]}."
    return None, None
