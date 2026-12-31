"""A contract that goes through named states (an enum): a guard that only shuts out one state lets a finished job start again."""
import re

from teras.solidity import Finding, blanked, functions

ENUM = re.compile(r"\benum\s+(\w+)\s*\{([^{}]*)\}")
MOST = 12   # states or functions; a larger machine is not followed


def machine(source):
    """(states, [(function, line, states it accepts, state it sets)]) of the one enum variable of a source, or None when it is not plain."""
    code = blanked(source)
    enums = ENUM.findall(code)
    if len(enums) != 1:
        return None
    kind, states = enums[0][0], [name.strip() for name in enums[0][1].split(",") if name.strip()]
    held = set(re.findall(rf"\b{kind}\s+(?:(?:public|private|internal)\s+)?(\w+)\s*[;=]", code))
    if len(held) != 1 or not 2 <= len(states) <= MOST:
        return None
    name, moves = re.escape(held.pop()), []
    for f in functions(code):
        sets = set(re.findall(rf"(?<![\w.]){name}\s*=\s*{kind}\.(\w+)\s*;", f.body))
        if f.name == "constructor" or not sets:
            continue
        guards = re.findall(rf"\brequire\s*\(\s*{name}\s*([!=]=)\s*{kind}\.(\w+)\s*(?:\)|,)", f.body)
        if len(sets) != 1 or len(re.findall(rf"(?<![\w.]){name}\b", f.body)) != len(guards) + 1:
            return None   # the variable is used in a way that is not read here
        accepts = {state for state in states if all((state == other) == (sign == "==") for sign, other in guards)}
        moves.append((f, bool(guards), accepts, sets.pop()))
    return (states, moves) if 1 < len(moves) <= MOST else None


def reach(start, moves):
    """The states that can follow `start`."""
    seen, left = set(), [start]
    while left:
        now = left.pop()
        for _, _, accepts, to in moves:
            if now in accepts and to not in seen:
                seen.add(to)
                left.append(to)
    return seen


def one_way(source):
    """True when every step names the one state it starts from and none of them leads back."""
    held = machine(source)
    return bool(held) and all(guarded and len(accepts) == 1 and not accepts & reach(to, held[1]) for _, guarded, accepts, to in held[1])


def reopened(source):
    """[Finding]: a guard with != accepts a later state, so the job goes round again."""
    held = machine(source)
    if not held:
        return []
    states, moves = held
    for f, guarded, accepts, to in moves:
        late = [state for state in states if state in accepts and state != to and states.index(state) > states.index(to) and state in reach(to, moves)]
        if guarded and late:
            shut = " and ".join(state for state in states if state not in accepts)
            first = next((state for state in states if state in accepts), late[0])
            return [Finding("state_loop", "High", f.name, f.line,
                            f"{f.name}() only refuses the state {shut}, so it can be called again in the state {late[0]} and sets it back to {to}; "
                            f"accept the one right state instead: require(state == {first})")]
    return []
