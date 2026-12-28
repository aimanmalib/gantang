"""Processor time of one long question. On a crowded machine the same work can cost several times more, so a slow reading is taken
again, twice at most. Work that is slow by itself is slow every time and still fails."""
import time

SIZE = 8000


def filled(part, size=SIZE):
    return (part * size)[:size]


def within(limit_s, work, text, tries=3):
    """Each new try drops one more character, so an answer kept from the try before is not simply handed back."""
    spent = []
    for cut in range(tries):
        asked = text[:len(text) - cut]
        started = time.process_time()
        work(asked)
        spent.append(time.process_time() - started)
        if spent[-1] < limit_s:
            return
    raise AssertionError(f"{text[:20]!r}: {min(spent):.2f} s of processor time at best in {tries} tries, limit {limit_s} s")
