"""Can a copied tag pass for the real one? A tag that signs a new code at every tap cannot be copied by repeating an old one; a fixed code can."""
import re

TAG = re.compile(r"\b(?:NFC|RFID|QR|tags?|chips?|labels?|holograms?|codes?)\b", re.I)
ASKS = re.compile(r"\b(?:can|could|would|will|is|does)\b[^.?!]{0,80}\b(?:clon\w+|cop(?:y|ied|ies|ying)|duplicat\w+|replicat\w+|reproduc\w+|fak\w+"
                  r"|forg\w+)\b[^.?!]{0,80}\?", re.I)
FRESH = re.compile(r"\b(?:dynamic\w*|fresh|rolling|one[- ]time|(?:new|different|changing|unique)\s+(?:\w+\s+){0,3}?(?:code|signature|value|CMAC|message|url)"
                   r"\b[^.?!]{0,40}\b(?:each|every|per)\b"
                   r"|SUN\s+message|tap[- ]counter|(?:each|every|per)\s+(?:tap|scan)|challenge[- ]response)\b", re.I)
KEYED = re.compile(r"\b(?:CMAC|HMAC|AES|cryptographic\w*|sign(?:s|ed)|signature|secret\s+key|encrypt\w*|challenge[- ]response|NTAG\s?424)\b", re.I)
FIXED = re.compile(r"\b(?:static|fixed|same|printed|unchanging|plain)\s+(?:\w+\s+){0,2}?(?:code|QR|url|link|uid|serial|id|number|tag|value|text)\b", re.I)
NOT = re.compile(r"\b(?:no|not|never|without|lacks?|isn['’]t|doesn['’]t)\s+(?:\w+\s+){0,3}$", re.I)


def said(form, text):
    return any(not NOT.search(text[:m.start()]) for m in form.finditer(text))


def read(question):
    """(verdict, sentence) or None."""
    ask = ASKS.search(question)
    if not ask or not TAG.search(question):
        return None
    told = question[:ask.start()] or question
    fresh, keyed, fixed = said(FRESH, told), said(KEYED, told), said(FIXED, told)
    if fresh and keyed and not fixed:
        return "copy_fails", ("No, a static copy cannot replicate it: every tap gives a new code signed with a secret key that stays in the chip, so a copied tag "
                              "can only repeat an old code, and the server refuses it because its counter does not go up. The tag proves that the chip is genuine; "
                              "that it still sits on the original item must be checked on the item.")
    if fixed and not fresh and not keyed:
        return "copy_works", ("Yes, it can be copied: a fixed code reads the same on every scan, so a copy looks like the original to the server. Only repeated scans in far "
                              "places give a copy away; a tag that signs a new code at each tap prevents it.")
    return None
