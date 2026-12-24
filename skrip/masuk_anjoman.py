"""Sign in to the hackathon site once with the project's test wallet, so that signed submissions can name its account.

    python3 -m skrip.masuk_anjoman --wallet-file W --key-file K [--shot FILE]

A headless browser opens the site's own sign-in page with a small wallet inside it. That wallet knows one address and one chain, and it
signs one thing: the sign-in text in `config/anjoman.json`, with our address and a fresh time. Transactions, typed data and any other text
are refused. The key never enters the browser; `cast wallet sign` signs on this side.

After the site reports our address as signed in, `state/anjoman.json` gets {address, at, method}. No cookie or token is kept.
A challenge for humans (captcha) is not answered: the run ends with exit code 3 and says so.
Needs Playwright with Chromium; it is not a dependency of the service.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

from teras.daftar import tools
from teras.rantai import Refused
from teras.tetapan import ROOT

WALLET = """(() => {
  const request = async ({method, params}) => {
    if (method === 'eth_requestAccounts' || method === 'eth_accounts') return [ADDRESS];
    if (method === 'eth_chainId') return CHAIN;
    if (method === 'wallet_requestPermissions') return [{parentCapability: 'eth_accounts'}];
    if (method === 'personal_sign') return await window.signText(params[0]);
    throw Object.assign(new Error('this wallet only signs in'), {code: 4200});
  };
  const provider = {request, on() {}, removeListener() {}};
  const info = {uuid: '6d0b2f2e-5a0f-4c39-9f0e-6a1f6b1f0a11', name: 'Gantang test wallet', rdns: 'test.gantang.wallet',
                icon: 'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg"/>'};
  const tell = () => window.dispatchEvent(new CustomEvent('eip6963:announceProvider', {detail: Object.freeze({info, provider})}));
  window.addEventListener('eip6963:requestProvider', tell);
  tell();
})()"""


def config():
    return json.loads((ROOT / "config" / "anjoman.json").read_text(encoding="utf-8"))


def sign_in_text(raw, address, cfg, now=None):
    """The text to sign, or Refused when it is anything but the known sign-in message for our address, issued just now."""
    try:
        text = bytes.fromhex(raw.removeprefix("0x")).decode("utf-8")
    except (AttributeError, ValueError):
        raise Refused("the page asked to sign something that is not text") from None
    form = re.escape("\n".join(cfg["message"]))
    for part, pattern in (("address", re.escape(address)), ("nonce", "[A-Za-z0-9]{8,64}"), ("issued", r"(?P<issued>\d{4}-\d\d-\d\dT[\d:.]{8,15}Z)")):
        form = form.replace(re.escape("{" + part + "}"), pattern)
    found = re.fullmatch(form, text)
    if not found:
        raise Refused("the page asked to sign a text that is not the known sign-in message")
    try:
        issued = dt.datetime.fromisoformat(found["issued"])
    except ValueError:
        raise Refused("the sign-in message has no readable time") from None
    if abs(((now or dt.datetime.now(dt.UTC)) - issued).total_seconds()) > cfg["issued_within_s"]:
        raise Refused(f"the sign-in message was issued at {found['issued']}, not now")
    return text


def account_address(body):
    """The wallet address in the site's answer about the signed-in account, or None."""
    value = body.get("walletAddress") if isinstance(body, dict) else None
    return value if isinstance(value, str) else None


def sign_in(address, sign, cfg, shot=None):
    """Drive the page until the site names our address. Returns the refusals of the wallet, for the message when it fails."""
    from playwright.sync_api import Error, sync_playwright

    refused, seen, asked = [], [], []

    def sign_text(raw):
        try:
            return sign(sign_in_text(raw, address, cfg))
        except Refused as error:
            refused.append(str(error))
            raise

    def answer(response):
        if cfg["nonce_path"] in response.url:
            asked.append(response.status)
        if response.url.split("?")[0].endswith(cfg["me"]) and response.status == 200:
            try:
                seen.append(account_address(response.json()))
            except (Error, ValueError):
                pass

    with sync_playwright() as play:
        browser = play.chromium.launch()
        try:
            page = browser.new_context().new_page()
            page.expose_function("signText", sign_text)
            page.add_init_script(WALLET.replace("ADDRESS", json.dumps(address)).replace("CHAIN", json.dumps(hex(11155111))))
            page.on("response", answer)
            page.goto(cfg["page"], wait_until="domcontentloaded", timeout=cfg["wait_s"] * 1000)
            for second in range(cfg["wait_s"]):
                if refused or any(value and value.lower() == address.lower() for value in seen):
                    break
                button = page.get_by_role("button").filter(has_text=cfg["button"]).first
                if second % 3 == 0 and not asked and button.is_visible():  # a click before the page has started does nothing
                    button.click(timeout=3000)
                page.wait_for_timeout(1000)
            challenge = page.locator("iframe[src*='captcha'], iframe[src*='challenges.cloudflare.com']").count() > 0
            if shot:
                page.screenshot(path=shot)
        except Error as error:
            raise Refused(f"the sign-in page did not behave as expected: {str(error).splitlines()[0]}") from None
        finally:
            browser.close()
    if refused:
        raise Refused(refused[0])
    if any(value and value.lower() == address.lower() for value in seen):
        return "signed-in"
    return "challenge" if challenge else "unconfirmed"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Sign in to the hackathon site once with the test wallet.")
    parser.add_argument("--wallet-file", default=os.environ.get("GANTANG_WALLET_FILE"), required="GANTANG_WALLET_FILE" not in os.environ)
    parser.add_argument("--key-file", default=os.environ.get("GANTANG_KEY_FILE"), required="GANTANG_KEY_FILE" not in os.environ)
    parser.add_argument("--shot")
    args = parser.parse_args(argv)
    cfg = config()
    try:
        cast, address = tools(args.wallet_file, args.key_file)
        outcome = sign_in(address, cast.sign_message, cfg, args.shot)
    except Refused as error:
        print(f"masuk_anjoman: refused: {error}", file=sys.stderr)
        return 2
    if outcome != "signed-in":
        print(f"masuk_anjoman: {outcome}: the site did not report {address} as signed in", file=sys.stderr)
        return 3
    marker = {"address": address, "at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "method": "wallet signature in a headless browser"}
    path = Path(ROOT / cfg["marker"])
    path.write_text(json.dumps(marker, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(marker))
    return 0


if __name__ == "__main__":
    sys.exit(main())
