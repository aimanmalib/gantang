"""One check whose recorded conclusion the question gives itself: "Unit tests (3.12) completed with conclusion success"."""
import re

from teras import ci, ci_ayat, larian
from teras.balasan import reply
from teras.klien import SourceDown

ENDS = {"success": "success", "successful": "success", "failure": "failure", "failed": "failure", "neutral": "neutral", "cancelled": "cancelled", "canceled": "cancelled",
        "skipped": "skipped", "timed_out": "timed_out", "timed out": "timed_out", "action_required": "action_required"}
SAID = re.compile(r"(?P<name>[A-Za-z][\w ./()\[\],+-]{1,80}?)[`'\"]?\s+(?:has\s+|was\s+)?(?:completed|finished|concluded|ended)\s+with\s+(?:a\s+|the\s+)?"
                  r"conclusion\s*(?:of\s+|:\s*|=\s*)?[`'\"]?"
                  rf"(?P<end>{'|'.join(ENDS)})\b", re.I)
LEADS = re.compile(r"^(?:(?:the|a|its|check|job|run|and|that|says|shows|evidence|recorded|named|called)\s+)+", re.I)
WHOLE = re.compile(r"\b(?:merge\w*|pull request|whole|entire|all (?:the )?(?:checks|tests)|ready|every check)\b", re.I)


def stated(text):
    """(name of the check, its conclusion) when the question gives exactly one, else None."""
    found = list(SAID.finditer(text))   # a second conclusion stands behind the first
    if not found or re.search(r"\bconclusions?\b", text[found[0].end():]):
        return None
    name = LEADS.sub("", re.split(r"[.:;,]\s", found[0]["name"])[-1].strip(" .,"))
    beside = f"{text[:found[0].start()]} {found[0]['name'][:found[0]['name'].rfind(name)]}. {text[found[0].end():]}"
    if not larian.read(ci_ayat.without_asked(beside), checks=True).empty():   # other results beside it: all of them count
        return None
    return (name, ENDS[found[0]["end"].lower()]) if name else None


async def answer(client, text, ref, method):
    """The reply about that one check, held against the public record when it can be read; None when the question gives no such check."""
    one = stated(text)
    if not one:
        return None
    (name, said), record, unread = one, None, None
    if ref:
        try:
            record = await ci.look_up(client, ref)
        except SourceDown as reason:
            unread = str(reason)
    held = [conclusion for title, conclusion in record.checks if title.lower() == name.lower()] if record else []
    real = larian.combined(held) if held else said
    passed, where = real == "success", f" for {ref.repo} at commit {ref.ident[:7]}" if ref and ref.kind == "commit" else ""
    whole = bool(WHOLE.search(" ".join(re.findall(r"[^.?!]*\?", text))))
    first = "" if passed and whole else "Yes, " if passed else "No, "   # one check that passed is no "yes" for all of them
    lead = f"{first}{name} {'passed' if passed else 'did not pass'}{where}: its recorded conclusion is {real.replace('_', ' ')}."
    if real != said:
        lead += f" The question says {said.replace('_', ' ')}; the record does not."
    return reply(f"{lead} This is the result of that one check only{', not of the whole change' if whole else ''}.",
                 verdict="passed" if passed else real, method=method, confidence="agreed" if held else "partial",
                 fields={"conclusion": real, "passed": passed, "commit": ref.ident if ref and ref.kind == "commit" else None, "pipeline": record.url if record else None},
                 checks=[{"name": name, "conclusion": real, "detail": "as recorded" if held else "as written"}], evidence=record.evidence if record else [],
                 limitations=["Other checks of the commit are not judged.", *([f"The record itself could not be read: {unread}."] if unread else []),
                              *(["The conclusion was taken from the question."] if not held else [])])
