"""The words for an invoice that teras/invoisbaris.py worked out line by line, and for a question that asks to name the difference."""
import re
from decimal import Decimal

from teras.invoisbaris import CENT, SWAPPED, cause, cents, worked

NAME_IT = re.compile(r"\b(?:identify|find|state|name|quantify|calculate|what\s+is|what's)\s+(?:the\s+)?(?:\w+\s+){0,2}?(?:discrepanc(?:y|ies)|difference|variance"
                     r"|mismatch)\b", re.I)


def shown(value, code=""):
    text = f"{cents(value):,.2f}"
    return f"{code} {text}".strip()


def sums(held):
    """"36 x 110.47 + 10 x 42.70 = 4,403.92, plus 25% VAT 1,100.98"."""
    net, tax, _ = worked(held)
    goods = sum((row.worth for row in held.rows), Decimal(0))
    unit = {"lines": lambda row: f"{row.count:,f} x {row.price:,.2f}", "agreement": lambda row: f"{row.count:,f} {row.item} x {row.price:,.2f}"}[held.billed_by]
    text = " + ".join(unit(row) for row in held.rows) + (f" = {shown(goods)}" if len(held.rows) > 1 or held.tax or held.less else "")
    if held.less:
        text += f", less {held.less.normalize():f}% discount = {shown(net)}"
    return text + (f", plus {held.tax.normalize():f}% {held.tax_name} {shown(tax)}" if held.tax else "")


def told(held):
    """(reconciled, difference, answer)."""
    total, code = worked(held)[2], held.code
    paid = sum(held.paid, Decimal(0)) if held.paid else None
    if len(held.paid) > 1 and held.ledger in held.paid and len(set(held.paid)) == 1:
        paid = held.paid[0]   # the same payment told twice
    faults, fine, gaps, paid_right = [], [], [], ""
    for value, what, verb in ((held.total, "the invoice", "asks for"), (held.ledger, "the ledger", "shows")):
        if value is None:
            continue
        gap = total - value
        if abs(gap) <= CENT:
            fine.append(f"{what} {verb} {shown(value)}" + (", one cent of rounding apart" if gap else ""))
            continue
        gaps.append(abs(gap))
        why = cause(held, gap) if what == "the ledger" or held.billed_by == "lines" else ""
        faults.append(f"{what} {verb} {shown(value, code)}, {shown(abs(gap), code)} "
                      f"too {'little' if gap > 0 else 'much'}" + (f"; {'it looks as if' if why == SWAPPED else 'that equals'} {why}" if why else ""))
    if paid is not None:
        against = held.ledger if held.ledger is not None else total
        open_ = against - paid
        if abs(open_) <= CENT:
            fine.append(f"the {'payment' if len(held.paid) == 1 else 'payments'} of {shown(paid)} {'settles' if len(held.paid) == 1 else 'settle'} it")
        elif abs(total - paid) <= CENT:
            paid_right = f" The payment of {shown(paid, code)} equals the invoice, so the ledger entry is the one to correct."
        else:
            gaps.append(abs(open_))
            faults.append(f"the payment of {shown(paid, code)} {'leaves ' + shown(open_, code) + ' open' if open_ > 0 else 'is ' + shown(-open_, code) + ' too much'}")
    whose = "the order and the receipt give" if held.billed_by == "agreement" else "the invoice comes to"
    work = f"{whose} {shown(total, code)} ({sums(held)})"
    note = f" Not charged: {re.sub(r'^(?:plus|and|but)\s+', '', held.free, flags=re.I)}." if held.free else ""
    if faults:
        return False, gaps[0], f"No, it does not reconcile: {work}, but {'; and '.join(faults)}.{paid_right}{note}"
    if held.billed_by == "agreement" and fine == [f"the invoice asks for {shown(total)}"] and not (held.tax or held.less):
        units = [f"{row.count:,f} {row.item} x {row.price:,.2f} = {shown(row.worth)}" for row in held.rows]
        made = f"{' plus '.join(units)} make {shown(total, code)}" if len(units) > 1 else units[0]
        return True, Decimal(0), f"Yes, the invoice reconciles, with a discrepancy of {shown(Decimal(0), code)}: {made}, the amount invoiced.{note}"
    return True, Decimal(0), f"Yes, it reconciles, with a discrepancy of {shown(Decimal(0), code)}: {work}; {' and '.join(fine)}.{note}"
