"""A copy in other words: the sentence keeps its order and its idea while single words are exchanged. Judged only when the question says that no source is named."""
import re

NO_SOURCE = re.compile(r"\b(?:cit\w+\s+(?:nothing|no\s+(?:source|one))|no\s+(?:\w+\s+)?(?:citation|attribution|source|credit|reference)s?"
                       r"|without\s+(?:\w+\s+)?(?:citation|attribution|credit|"
                       r"citing|a\s+source|any\s+source|naming)\w*|uncited|unattributed|not\s+cited|(?:does|did)(?:\s+not|n['’]t)\s+cite)\b", re.I)
MOST = 200   # words of a side


def in_order(ours, theirs):
    """The share of the shorter text whose words stand in the other one in the same order (longest common subsequence)."""
    ours, theirs = ours[:MOST], theirs[:MOST]
    row = [0] * (len(theirs) + 1)
    for one in ours:
        before = 0
        for at, other in enumerate(theirs, 1):
            before, row[at] = row[at], before + 1 if one == other else max(row[at], row[at - 1])
    return row[-1] / min(len(ours), len(theirs))


def found(question, ours, theirs, vocabulary, rule):
    """True for a rewording without a source: enough of the order and of the content words (`vocabulary`, percent) is kept."""
    return bool(NO_SOURCE.search(question)) and vocabulary >= rule["words_pct"] and in_order(ours, theirs) * 100 >= rule["order_pct"]
