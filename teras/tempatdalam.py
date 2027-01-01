"""A place inside a country ("Miami, US", "the Phoenix metro area"): a figure of the whole country is not the one of that place. What is not known to be no place is one."""
import re

NAME = r"[A-Z][\w'’.-]*(?:\s+[A-Z][\w'’.-]*){0,3}"
ARTICLE = r"(?:the\s+)?(?:(?:greater|city|town|county|state|province|region|metro|metropolitan|area|whole)\s+(?:area\s+)?(?:of\s+)?)?"
AFTER = re.compile(rf"(?<![\w-])(?:[Ii]n|[Ff]or|of|[Aa]cross|[Aa]round|near|at|within|[Ii]nside|throughout)\s+{ARTICLE}({NAME})")
AHEAD = re.compile(rf"(?<![\w-])({NAME}?)(?:['’]s?)?\s+(?=(?:annual\s+|average\s+|consumer\s+|headline\s+)*"
                   r"(?:inflation|unemployment|jobless|CPI|GDP|[Cc]onsumer\s+[Pp]rices?|labou?r\s+force))")
SORT = re.compile(r"(?<![\w-])((?:[\w'’.-]+\s+){1,3}?)(metro(?:politan)?(?:\s+(?:area|region|division))?|city|county|borough|MSA"
                  r"|prefecture|province|canton|suburbs?|bay\s+area)(?!\s+average)(?![\w-])", re.I)
SMALL = re.compile(r"(?<![\w-])(?:in|for|across|around|near)\s+(?:the\s+)?([a-z][\w'’-]+(?:\s+[a-z][\w'’-]+)?)"
                   r"(?=\s*(?:,|\?|\.(?:\s|$)|$|(?:in|for|during|as\s+of)\s+(?:the\s+)?\w*\s?\d{4}|\d{4}|us\b|usa\b|united\s+states\b))", re.I)
ALONE = re.compile(rf"(?:\d{{4}}|[,(:;])\s*({NAME})\s*(?=[,).?;:]|$)")   # "US inflation 2023, Seattle"
PEOPLE = re.compile(r"(?:an|ese|ish|ch|i|ic)$")
CODE = re.compile(r"[A-Z]{2}(?:\.[A-Z0-9]+){2,}")


def place_in(text, rule, known=()):
    """The place inside a country that the question names, as it is written, or "". `known` = the words of country names, in small letters."""
    plain = {str(word) for word in rule["plain_words"]} | {str(word) for word in rule["plain_names"]}
    text = CODE.sub(" ", text)

    def strange(name):
        """Whether one of the words is none of those known to name no place."""
        return any(not fine(re.sub(r"['’]s?$", "", word.strip(".'’")).lower()) for word in name.split())

    def fine(word):
        return not word or word in plain or word in known or bool(re.fullmatch(r"[\d.,%+-]+|(?:fy|q|h|m)?\d+\w?", word)) or all(
            part in plain or part in known or part.isdigit() for part in re.split(r"[-.'’]", word) if part) or bool(
            PEOPLE.search(word) and len(word) > 5 and any(one.startswith(word[:4]) for one in known))

    for rule_of in (AFTER, AHEAD, ALONE):
        for found in rule_of.finditer(text):
            if strange(found[1]):
                return re.sub(r"['’]s?$", "", " ".join(found[1].rstrip(".").split()))
    for found in SORT.finditer(text):
        words = [word for word in found[1].split() if strange(word)]
        if words:
            return f"{' '.join(words)} {found[2]}"
    for found in SMALL.finditer(text):
        if strange(found[1]):
            return " ".join(found[1].split())
    return ""
