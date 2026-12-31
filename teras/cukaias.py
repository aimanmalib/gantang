"""A US tax ID (EIN) set beside the one that the company itself gives to the SEC."""
import re

EIN = re.compile(r"\b(?:EIN|(?:US\s+|federal\s+)?tax\s+(?:ID|identification)(?:\s+(?:number|no\.?))?|TIN|taxpayer\s+(?:ID"
    r"|identification\s+number))\b[^\d.?!]{0,20}(\d{2}-?\d{7})(?![\d-])", re.I)
CIK = re.compile(r"\bCIK\s*(?:no\.?|number|#|:|=)?\s*0*(\d{4,10})\b", re.I)


def read(question):
    """(EIN as nine digits, CIK as ten digits), or None."""
    ein, cik = {m.replace("-", "") for m in EIN.findall(question)}, set(CIK.findall(question))
    return (ein.pop(), cik.pop().zfill(10)) if len(ein) == 1 and len(cik) == 1 else None


def written(ein):
    return f"{ein[:2]}-{ein[2:]}"


def told(ein, held, vendor, cik):
    """(good, sentence); `held`: the SEC's record of the company."""
    name, own = held.get("name") or vendor, re.sub(r"\D", "", str(held.get("ein") or ""))
    if len(own) != 9 or not int(own):
        return (None, f"Cannot tell: the SEC's record of {name} (CIK {int(cik)}) holds no employer number to set beside {written(ein)}. Ask the vendor for a signed form "
            f"W-9 before paying.")
    if own == ein:
        return True, (f"The tax ID is right: {written(ein)} is the employer number of {name} in the SEC's record (CIK {int(cik)}). It is public, so it does not prove who "
            f"sent the invoice: "
                      "confirm the order and the bank details by a number you already have before paying.")
    return False, (f"No, do not pay this invoice: the tax ID {written(ein)} is not that of {name.rstrip('.')}. The SEC's record (CIK {int(cik)}) gives {written(own)}. "
        f"Hold it, and "
                   "confirm the payee and the bank details by a contact you already have.")
