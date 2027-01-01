"""Security check of a smart contract: rules on the Solidity source in the question, or the facts on chain about a deployed contract (code, proxy, owner, powers)."""

import re

from teras import evm, lemah, perisaikontrak, soliditilanjut, solidity
from teras.balasan import missing, reply
from teras.klien import SourceDown
from teras.silang import checksum

VERSION = "1.4.0"
METHOD = (
    "Source code in the question is cut into functions and tested by fixed rules: state written after an external call (reentrancy), open selfdestruct, delegatecall to a "
    "given address, tx.origin, powerful functions without an access check, ignored call results, unsafe token approvals, randomness from block "
    "values, unchecked ecrecover, payments in a loop, "
    "signatures that work twice, swaps without a minimum output, tokens taken from an address the caller names, prices of a single pool, stale feeds, open payments, "
    "unchecked arithmetic, division before multiplication, "
    "overflow before Solidity 0.8 and a floating compiler version. For an address, the code and owner() are read on chain, and Sourcify says whether the source is "
    "published, which compiler built it, whether it is a proxy and which powers its ABI holds; published source of the size limit or less is tested by the same rules. "
    "A weakness that the question describes in words is looked up in a fixed table with its severity, SWC number and repair."
)
WHY_DISTINCT = "Runs named rules with their SWC numbers and the line of each finding, and for a deployed contract lists who can change it: owner, proxy and powers in the ABI."
EXAMPLE = 'Audit this contract: contract Bank { mapping(address => uint) b; function withdraw() public { msg.sender.call{value: b[msg.sender]}(""); b[msg.sender] = 0; } }'
OWNER = "0x8da5cb5b"  # owner()
NOT_AN_AUDIT = "Rules on the text find known patterns only. No finding is not proof that a contract is safe, and this does not replace an audit by people."
ASKED = {   # a weakness asked about by name -> the rules that look for it, and what to call it
    "reentrancy": (r"re-?entran\w*", {"reentrancy"}), "tx.origin": (r"tx\.origin", {"tx_origin"}), "delegatecall": (r"delegatecall", {"delegatecall"}),
    "selfdestruct": (r"self-?destruct", {"open_selfdestruct", "selfdestruct"}), "overflow": (r"(?:over|under)flow", {"overflow"}),
    "weak randomness": (r"random\w*", {"weak_randomness"}), "missing access control": (r"access control", {"access_control", "open_initializer", "open_selfdestruct"}),
}
AGAIN = re.compile(r"\bcan\b[^.?]{0,60}\b(?:again|twice|re-?\w+ed|a second time)\b", re.I)
YES_NO = re.compile(r"\W*(?:is|does|do|has|have|can|are)\b", re.I)


def counted(number, word):
    return f"{number} {word}{'s' * (number != 1)}"


def worst(found):
    return found[0].severity if found else "None"


def told(found, most):
    return "; ".join(f"({at}) {hit.severity}, line {hit.line}: {hit.says}" for at, hit in enumerate(found[:most], 1))


def table(found):
    return [{"rule": hit.rule, "severity": hit.severity, "function": hit.where, "line": hit.line, "finding": hit.says} for hit in found]


def of_source(ask, text):
    at = re.search(r"pragma\s+solidity|(?:abstract\s+)?\bcontract\s+\w+\s*(?:\bis\b[^{;?]*)?\{|\bfunction\s*\w*\s*\(", text)
    source = text[at.start() :]
    found, functions = soliditilanjut.findings(source), solidity.functions(solidity.blanked(source))
    grave = [hit for hit in found if hit.severity in ("Critical", "High")]
    put = text[: at.start()]
    name = next((name for name, (words, _) in ASKED.items() if re.search(words, put, re.I)), None) if YES_NO.match(put) else None
    hit = [one for one in found if name and one.rule in ASKED[name][1]]
    guarded = "; ".join(soliditilanjut.guards(source)) if not found else ""
    if name and hit:
        found = hit + [one for one in found if one not in hit]
        answer = f"Yes: {told(found, ask.options['told_max'])}."
    elif name:
        rest = f" {counted(len(found), 'other finding')}: {told(found, ask.options['told_max'])}." if found else ""
        answer = f"No {name} pattern was found in the {counted(len(functions), 'function')} of this source.{rest}"
    elif found:
        lead = ("No, it is not safe: " if re.search(r"\bsafe|secure\b", put, re.I) else "Yes: ") if YES_NO.match(ask.question) and grave else ""
        head = f"{counted(len(found), 'finding')}, the worst {worst(found)}. "
        lead = "Yes: " if not lead and found[0].rule == "state_loop" and AGAIN.search(put) else lead
        answer = f"{lead}{head if not lead else head[0].lower() + head[1:]}{told(found, ask.options['told_max'])}."
        if len(found) == 1 or len(functions) == 1:   # one function: the main weakness in full, the others by name
            what, repair = soliditilanjut.parted(found[0].says)
            kind = f"{soliditilanjut.named(found[0].rule)} ({found[0].severity.lower()} severity)"
            answer = f"{lead or 'Vulnerability: '}{kind}. {what}." + (f" Fix: {repair}." if repair else "")
            more = [soliditilanjut.parted(one.says)[0].removeprefix(f"{one.where}() ") for one in found[1 : ask.options["told_max"]]]
            answer += f" Also: {'; '.join(more)}." if more else ""
    elif guarded:
        answer = f"No vulnerability was found: {guarded}."
    else:
        answer = f"No known weak pattern was found in the {counted(len(functions), 'function')} of this source."
    return reply(
        answer,
        verdict="vulnerable" if grave else "warnings" if found else "no_findings",
        method=METHOD,
        confidence="partial" if not found else "computed",
        findings=table(found),
        rules=[hit.rule for hit in found],
        functions_read=len(functions),
        limitations=[NOT_AN_AUDIT, "Each function is read alone: a check made in a function it calls is not seen."],
    )


async def interface(client, path):
    """The function names of a contract published on Sourcify, or None when they cannot be read."""
    try:
        held = await client.fetch("sourcify", path=path, params={"fields": "abi"}, empty=404)
    except SourceDown:
        return None
    return {item["name"].lower() for item in held.json().get("abi") or [] if item.get("type") == "function"} or None


async def of_address(ask, client, address, chain, notes):
    rule = ask.options
    source = evm.settings()["chains"][chain]["source"]
    code, reading = await client.rpc(source, "eth_getCode", [address, "latest"])
    shown, evidence = checksum(address.lower()[2:]), [reading.evidence()]
    if not code or len(code) <= 2 or code.startswith("0xef0100"):
        return reply(
            f"{shown} is not a contract on {chain.capitalize()}: it has no code of its own there.",
            verdict="not_a_contract",
            method=METHOD,
            confidence="partial" if notes else "single",
            evidence=evidence,
            limitations=[*notes, "The same address can hold a contract on another chain."],
        )
    published = await client.fetch(
        "sourcify", path=f"/{rule['chain_ids'][chain]}/{shown}", params={"fields": "abi,compilation,proxyResolution,sources"}, empty=404
    )
    evidence.append(published.evidence())
    body = published.json()
    word, _ = await client.rpc(source, "eth_call", [{"to": address, "data": OWNER}, "latest"])
    words = evm.words_of(word)
    owner = checksum(f"{words[0]:040x}") if words and 0 < words[0] < 2**160 else None
    renounced = bool(words) and f"0x{words[0]:040x}" in lemah.NOBODY
    owner_code = (await client.rpc(source, "eth_getCode", [owner, "latest"]))[0] if owner else "0x"
    facts, found, name = [], [], (body.get("compilation") or {}).get("name", "")
    proxy = (body.get("proxyResolution") or {}) if body.get("match") else {}
    powers = sorted(
        {
            item["name"]
            for item in body.get("abi") or []
            if item.get("type") == "function" and item.get("stateMutability") not in ("view", "pure") and re.match(rule["powers"], item["name"])
        }
    )
    if body.get("match"):
        facts.append(f"its source is published ({name}, compiler {body['compilation']['compilerVersion'].split('+')[0]})")
        text = "\n".join(part["content"] for part in (body.get("sources") or {}).values())
        if len(text) <= rule["source_max"]:
            found = [hit for hit in solidity.findings(text) if hit.severity != "Low"]
        else:
            notes.append(f"The published source has {len(text):,} characters, more than the {rule['source_max']:,} read here, so the rules were not run on it.")
    else:
        facts.append("its source is not published on Sourcify, so nobody can check it there")
    if proxy.get("isProxy"):
        behind = (proxy.get("implementations") or [{}])[0]
        facts.append(
            f"it is a proxy, so its code can be replaced (now {behind.get('name') or 'an implementation'} at {behind.get('address', 'an unknown address')})"
        )
    if renounced:
        facts.append(f"its ownership is renounced (owner() is {owner or 'the zero address'})")
    elif owner:
        facts.append(f"its owner is {owner}, {'a contract' if owner_code and len(owner_code) > 2 else 'a single private key'}")
    if powers:
        facts.append(f"privileged functions: {', '.join(powers[:8])}" + (" (no owner can call them now; other roles are not checked)" if renounced else ""))
    if found:
        facts.append(f"{counted(len(found), 'finding')} in the source, {told(found, rule['told_max'])}")
    alone = not (owner_code and len(owner_code) > 2)
    level = (
        "HIGH" if not body.get("match") or worst(found) in ("Critical", "High") else "MEDIUM" if proxy.get("isProxy") or powers or found else "LOW"
    )
    label = f"{name} ({shown})" if name else shown
    names = {item["name"].lower() for item in body.get("abi") or [] if item.get("type") == "function"}
    whole = not proxy.get("isProxy")
    if not whole and lemah.function_asked(ask.question):   # what a proxy can do stands in the interface of the code behind it
        behind = ((proxy.get("implementations") or [{}])[0]).get("address")
        more = await interface(client, f"/{rule['chain_ids'][chain]}/{behind}") if behind else None
        names, whole = names | (more or set()), more is not None
    direct = lemah.direct(ask.question, names, bool(body.get("match")), bool(proxy.get("isProxy")), owner, renounced,
                          body["compilation"]["compilerVersion"].split("+")[0] if body.get("match") else "", whole)
    return reply(
        f"{direct}{level} risk: contract {label} on {chain.capitalize()}: {'; '.join(facts)}.",
        verdict=level,
        method=METHOD,
        confidence="partial" if notes or "cannot be told" in direct or "is not read here" in direct else "single",
        findings=table(found),
        rules=[hit.rule for hit in found],
        source_published=bool(body.get("match")),
        proxy=bool(proxy.get("isProxy")),
        owner=owner,
        ownership_renounced=renounced,
        owner_is_contract=None if not owner else not alone,
        privileged_functions=powers,
        code_bytes=len(code) // 2 - 1,
        evidence=evidence,
        limitations=[
            *notes,
            *(["A finding in published source is a pattern to look at: the check may stand in another function or library."] if found else []),
            NOT_AN_AUDIT,
        ],
    )


def of_words(text, known):
    """The answer about a weakness that the question describes."""
    first, others = known[0], known[1:]
    number = f", SWC-{first['swc']}" if first["swc"] else ""
    lead = "No, it is not safe. " if re.match(r"\W*(?:is|are|would|can|should)\b", text, re.I) and lemah.SAFE.search(text) else "Yes. " if YES_NO.match(text) else ""
    more = f" Also described: {', '.join(row['name'] for row in others)}." if others else ""
    return reply(
        f"{lead}{first['severity']} severity: {first['name']}{number}: {first['says']}. Repair: {first['fix']}.{more}",
        verdict="vulnerable" if first["severity"] in ("Critical", "High") else "warnings",
        method=METHOD,
        confidence="partial",
        findings=[{"rule": row["id"], "severity": row["severity"], "function": None, "line": None, "finding": row["says"]} for row in known],
        rules=[row["id"] for row in known],
        limitations=["Answered from the description; no code was read. The severity is the usual one and depends on what the contract holds.", NOT_AN_AUDIT],
    )


async def answer(ask, client):
    text = ask.question
    if solidity.is_source(text):
        return of_source(ask, text)
    target = evm.target(text)
    if not evm.ADDRESS.search(text) and (held := perisaikontrak.read(text)):
        rule, verdict, told = held
        return reply(told, verdict=verdict, method=METHOD, confidence="partial", findings=[], rules=[rule],
                     limitations=["Answered from the description; no code was read.", NOT_AN_AUDIT])
    if not evm.ADDRESS.search(text) and (known := lemah.described(text)):
        return of_words(text, known)
    if not target.address or target.other_chain:
        named = f"{target.symbol} is not in the token list; " if target.symbol and not target.other_chain else ""
        return missing([f"the Solidity source, or the contract address on a chain this service reads ({named}{evm.chains()})"], EXAMPLE, METHOD)
    notes = [] if target.chain_named else [f"No chain was named, so {target.chain.capitalize()} is used."]
    return await of_address(ask, client, target.address, target.chain, notes)
