"""Whether a delivery needs a signature, as the question says it. What is not one of the forms below, or is said in two ways, is left open."""
import re

ON = r"(?:\s+(?:on|at|upon|for|of)\s+(?:delivery|receipt|the\s+recipient))?"
NEED = r"(?:required|needed|necessary|mandatory|obligatory|requested)"
NOT = re.compile(rf"\b(?:no|without(?:\s+an?|\s+any)?|(?:not|n['’]t|never)\s+(?:need|requir\w*|ask\s+for)\s+an?|zero)\s+(?:\w+\s+)?signatures?\b"
                 rf"|\bsignatures?\b{ON}(?:\s+(?:rule|required|requirement))?\s*(?::|=|,|\b(?:is|are|was)(?=n['’]t|\b))?\s*(?:no\b(?!\s+later)|none\b|(?:not|n['’]t)\s+(?:be\s+)?{NEED}\b"
                 r"|waived\b|unnecessary\b|optional\b)|\bsignature[- ](?:free|waived)\b", re.I)
YES = re.compile(rf"\bsignatures?\b{ON}(?:\s+(?:rule|required|requirement))?\s*(?::|=|\b(?:is|are|was)\b)?\s*(?:yes\b|{NEED}\b)"
                 r"|\b(?:requir(?:es?|ed|ing)|needs?|must\s+have)\s+(?:an?\s+|the\s+)?(?:\w+\s+)?signature\b|\bmust\s+be\s+signed\s+for\b", re.I)


def read(text):
    """True when a signature is needed, False when none is, None when the text does not say or says both. A question ("is a signature required?") says nothing."""
    said = " ".join(part for part in re.findall(r"[^.?!;]*[.?!;]?", text)
                    if not (part.endswith("?") and re.search(r"\b(?:is|are|do|does|will|would)\s+(?:(?:a|an|the|any|we|i|it|they)\s+)*(?:\w+\s+)?(?:signature|need"
                                                             r"|require)", part, re.I)))
    none = bool(NOT.search(said))
    needed = bool(YES.search(NOT.sub(" ", said)))
    return None if none == needed else needed
