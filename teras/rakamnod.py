"""Private record of the questions that come through the Telegraph node, for finding out which forms of question score low (D82).

It is off unless GANTANG_QUESTIONS names a folder. A direct call is never kept. The record can never cost an answer: it is written after
the reply has gone out, and every failure ends here with one line in the log that holds no words of the question.
"""
import datetime as dt
import json
import logging
import os
import stat

from teras.tetapan import recording

ENV = "GANTANG_QUESTIONS"
log = logging.getLogger("gantang")


def from_node(headers):
    """True for a request that the node sent. No header or an unknown address = a direct call."""
    cfg = recording()
    return headers.get(cfg["address_header"], "") in cfg["addresses"]


def wanted(headers):
    return bool(os.environ.get(ENV)) and dt.datetime.now(dt.UTC).date() < recording()["until"] and from_node(headers)


def keep(service, params, body, ms):
    """One line of JSON in a file that only its owner can read."""
    cfg = recording()
    try:
        line = json.dumps({"at": dt.datetime.now(dt.UTC).isoformat(timespec="milliseconds"), "service": service, "ms": ms, "params": params, "reply": body},
                          ensure_ascii=False, default=str).encode("utf-8", "replace") + b"\n"
        handle = os.open(os.path.join(os.environ[ENV], cfg["file"]), os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, stat.S_IRUSR | stat.S_IWUSR)
        try:
            if os.fstat(handle).st_size + len(line) > cfg["max_bytes"]:
                log.warning("record service=%s skipped: the file is full", service)
                return False
            os.write(handle, line)
        finally:
            os.close(handle)
    except Exception as error:  # a full disk or a missing folder is no reason to fail
        log.warning("record service=%s failed: %s", service, type(error).__name__)
        return False
    return True
