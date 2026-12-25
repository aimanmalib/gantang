"""CI results read from the public record: a GitHub Actions run or job, a commit, a pull request, or a GitLab.com pipeline, job, commit or merge request.

The question names one of them by its address or in a listed form ("psf/requests@76dfda3", "PR #7012 of psf/requests"). Only the two configured
API hosts are read; owner, name and ref are checked by pattern and quoted, so a question cannot choose another address. No code is run.
"""
import re
from dataclasses import dataclass, field
from urllib.parse import quote

from teras import larian
from teras.klien import SourceDown
from teras.tetapan import ci_records

SLUG = r"[A-Za-z0-9][\w-]{0,38}/[\w.-]{1,100}"
HOST = r"(?:https?://)?(?:www\.)?github\.com/"
LAB = r"(?:https?://)?gitlab\.com/([\w.-]+(?:/[\w.-]+){1,6})/-/"
SHA = r"(?=[0-9a-f]*\d)[0-9a-f]{7,40}(?![\w-])"
RUN_URL = re.compile(rf"{HOST}({SLUG})/actions/runs/(\d{{1,14}})(?:/attempts/(\d{{1,4}}))?(?:/jobs?/(\d{{1,14}}))?", re.I)
CHECK_URL = re.compile(rf"{HOST}({SLUG})/runs/(\d{{1,14}})", re.I)
PULL_URL = re.compile(rf"{HOST}({SLUG})/pull/(\d{{1,8}})(?:/[\w/]*)?", re.I)
COMMIT_URL = re.compile(rf"{HOST}({SLUG})/(?:commit|tree)/([\w./-]{{1,100}})", re.I)
REPO_URL = re.compile(rf"{HOST}({SLUG})", re.I)
LAB_URL = re.compile(rf"{LAB}(pipelines|jobs|commit|merge_requests)/(\w{{1,40}})", re.I)
AT = re.compile(rf"(?<![\w./@-])({SLUG})\s?@\s?([\w./-]{{1,100}})")
HASH = re.compile(rf"(?<![\w./@-])({SLUG})\s?#(\d{{1,8}})\b")
BARE = re.compile(rf"(?<![\w./@:-])({SLUG})(?![\w/])")
PULL = re.compile(r"\b(?:PR|pull(?:\s+request)?|MR|merge\s+request)\s*[:=]?\s*(?:number\s+|no\.?\s*)?[#!]?(\d{1,8})\b", re.I)
RUN = re.compile(r"\bactions/runs/(\d{6,14})\b|\b(?:run|workflow|action)s?\s+(?:run\s+)?(?:id\s*)?[:=#]?\s*(\d{6,14})\b", re.I)
JOB = re.compile(r"\bjob\s+(?:id\s*)?[:=#]?\s*(\d{6,14})\b", re.I)
PIPELINE = re.compile(r"\bpipeline\s+(?:id\s*)?[:=#]?\s*(\d{5,14})\b", re.I)
COMMIT = re.compile(rf"(?<![\w/.#-])({SHA})", re.I)
NUMBER = re.compile(r"\b(?:run|build)\s*(?:number\s+|no\.?\s*)?#(\d{1,6})\b", re.I)   # the counter of a workflow, not an id
TAG = re.compile(r"(?<![\w./-])(v\d+(?:\.\d+){0,3}(?:[.-]?(?:rc|beta|alpha|b|a)\.?\d+)?)(?![\w/]|\.\d)")
CHECKED = re.compile(r"\b(?:CI|checks?|builds?|tests?|pass\w*|green|workflows?|pipelines?|status|fail\w*|broken)\b", re.I)
BRANCH = re.compile(r"\b(?:branch|tag|release)\s+[`'\"]?([\w./-]{1,100})|(?:\bon|\bof)\s+(?:the\s+)?[`'\"]?([\w./-]{1,100})[`'\"]?\s+branch\b"
                    r"|\bon\s+(main|master|develop|trunk)\b", re.I)


@dataclass(frozen=True)
class Ref:
    host: str    # github or gitlab
    kind: str    # run, job, check, pull, commit; pipeline, job, commit, pull on GitLab
    repo: str
    ident: str
    attempt: str = ""


@dataclass
class Record:
    what: str                                    # "GitHub Actions run 123 (CI) of psf/requests"
    conclusion: str | None                       # None = the record holds no check
    commit: str | None
    url: str
    checks: list = field(default_factory=list)   # (name, conclusion)
    evidence: list = field(default_factory=list)
    notes: list = field(default_factory=list)


def clean(ref):
    ref = ref.rstrip("./-")
    return ref if ref and ".." not in ref else None


def usable(repo):
    name = repo.split("/")[1]
    return name.strip(".") and name.rsplit(".", 1)[-1].lower() not in ci_records()["file_endings"]


def _meant(m, text):
    """A bare owner/name with no commit, run or pull request beside it: "CI of psf/requests" means its newest commit, "pass/fail" and "and/or" mean nothing."""
    lead = re.search(r"(?:\b(?:of|in|on|for|at|from|repo(?:sitory)?|project)[:\s`'\"]+(?:the\s+)?|^\W*(?:is|does|has|did|are)\s+)$", text[:m.start()], re.I)
    return bool(lead) and not re.search(r"#\d", text) and not {part.lower() for part in m[1].split("/")} & {w.lower() for w in ci_records()["not_projects"]}


def find(text):
    """(Ref or None, the text without the words that name it)."""
    def out(ref, *spans):
        rest = text
        for start, end in spans:
            rest = rest[:start] + " " * (end - start) + rest[end:]
        return ref, rest

    if m := LAB_URL.search(text):
        kind = {"pipelines": "pipeline", "jobs": "job", "commit": "commit", "merge_requests": "pull"}[m[2].lower()]
        return out(Ref("gitlab", kind, m[1], m[3]), m.span())
    if m := RUN_URL.search(text):
        return out(Ref("github", "job", m[1], m[4]) if m[4] else Ref("github", "run", m[1], m[2], m[3] or ""), m.span())
    for pattern, kind in ((CHECK_URL, "check"), (PULL_URL, "pull"), (COMMIT_URL, "commit")):
        if (m := pattern.search(text)) and clean(m[2]):
            return out(Ref("github", kind, m[1], clean(m[2])), m.span())
    lab = re.search(r"\bgitlab\b", text, re.I)
    if lab:
        return _gitlab_words(text, out)
    for pattern, kind in ((AT, "commit"), (HASH, "pull")):
        for m in pattern.finditer(text):
            if usable(m[1]) and clean(m[2]):
                return out(Ref("github", kind, m[1], clean(m[2])), m.span())
    repo = REPO_URL.search(text) or next((m for m in BARE.finditer(text) if usable(m[1])), None)
    if not repo:
        return None, text
    name = repo[1].rstrip(".")
    for pattern, kind in ((JOB, "job"), (RUN, "run"), (PULL, "pull"), (COMMIT, "commit")):
        for m in pattern.finditer(text):
            if not (repo.start() <= m.start() < repo.end()):
                return out(Ref("github", kind, name, next(filter(None, m.groups()))), repo.span(), m.span())
    if m := NUMBER.search(text):
        return out(Ref("github", "number", name, m[1]), repo.span(), m.span())
    for pattern in (BRANCH, TAG):
        if (m := pattern.search(text)) and clean(next(filter(None, m.groups()))):
            return out(Ref("github", "commit", name, clean(next(filter(None, m.groups())))), repo.span(), m.span())
    return out(Ref("github", "commit", name, "HEAD"), repo.span()) if repo.re is REPO_URL or CHECKED.search(text) and _meant(repo, text) else (None, text)


def _gitlab_words(text, out):
    repo = re.search(r"gitlab\.com/([\w.-]+(?:/[\w.-]+){1,6})", text, re.I) or next((m for m in BARE.finditer(text) if usable(m[1])), None)
    if repo:
        for pattern, kind in ((PIPELINE, "pipeline"), (JOB, "job"), (PULL, "pull"), (COMMIT, "commit")):
            if m := pattern.search(text):
                return out(Ref("gitlab", kind, repo[1].rstrip("."), m[1]), repo.span(), m.span())
    return None, text


def conclusion_of(word):
    return ci_records()["conclusions"].get((word or "pending").lower(), "neutral")


async def look_up(client, ref):
    """The Record, or None when the address holds nothing. SourceDown when the host does not answer."""
    cfg = ci_records()
    source, evidence = cfg["sources"][ref.host], []

    async def read(path, **params):
        reading = await client.fetch(source, path=path, params=params or None, empty=(404, 422))
        body = reading.json()
        if isinstance(body, dict) and "message" in body and not {"id", "sha", "state"} & set(body):
            return None
        evidence.append(reading.evidence())
        return body

    async def pages(path, member):
        items, total = [], None
        for page in range(1, cfg["max_pages"] + 1):
            body = await read(path, per_page=cfg["page_size"], page=page)
            if body is None:
                return None, 0
            items += body[member]
            total = body["total_count"]
            if len(items) >= total or not body[member]:
                break
        return items, total

    record = await (_gitlab if ref.host == "gitlab" else _github)(ref, read, pages)
    if record:
        record.evidence = evidence
    return record


def _named(items):
    return [(item["name"], conclusion_of(item["conclusion"] if item["status"] == "completed" else item["status"])) for item in items]


async def _github(ref, read, pages):
    base = f"/repos/{ref.repo}"
    if ref.kind in ("job", "check"):
        body = await read(f"{base}/actions/jobs/{ref.ident}" if ref.kind == "job" else f"{base}/check-runs/{ref.ident}")
        if body is None:
            return None
        checks = _named([body])
        return Record(f"job \"{body['name']}\" ({ref.ident}) of {ref.repo}", checks[0][1], body["head_sha"], body["html_url"], checks)
    if ref.kind == "number":  # "run #5120": among the newest runs, the one with that counter
        body = await read(f"{base}/actions/runs", per_page=100)
        held = [one for one in (body or {}).get("workflow_runs", []) if str(one["run_number"]) == ref.ident]
        if len(held) != 1:
            return None
        ref = Ref("github", "run", ref.repo, str(held[0]["id"]))
    if ref.kind == "run":
        path = f"{base}/actions/runs/{ref.ident}" + (f"/attempts/{ref.attempt}" if ref.attempt else "")
        body = await read(path)
        if body is None:
            return None
        try:
            jobs, total = await pages(f"{path}/jobs", "jobs")
        except SourceDown:
            jobs, total = None, 0
        notes = [] if jobs is not None else ["The run's own conclusion was read; its list of jobs was not available."]
        if jobs is not None and total > len(jobs):
            notes.append(f"{len(jobs)} of {total} jobs were read by name.")
        whole = conclusion_of(body["conclusion"] if body["status"] == "completed" else body["status"])
        name = f"GitHub Actions run {ref.ident} (\"{body['name']}\"{', attempt ' + ref.attempt if ref.attempt else ''}) of {ref.repo}"
        return Record(name, whole, body["head_sha"], body["html_url"], _named(jobs or []), notes=notes)
    what, sha, url, notes = f"commit {ref.ident} of {ref.repo}", quote(ref.ident, safe=""), f"https://github.com/{ref.repo}/commit/{ref.ident}", []
    if ref.kind == "pull":
        pull = await read(f"{base}/pulls/{ref.ident}")
        if pull is None:
            return None
        sha, url = pull["head"]["sha"], pull["html_url"]
        what = f"pull request #{ref.ident} of {ref.repo}"
        notes.append(f"Checks are those of the pull request's last commit; the pull request is {'merged' if pull.get('merged') else pull['state']}.")
    status = await read(f"{base}/commits/{sha}/status", per_page=100)
    if status is None:
        return None
    runs, total = await pages(f"{base}/commits/{sha}/check-runs", "check_runs")
    checks = _named(runs or []) + [(s["context"], conclusion_of(s["state"])) for s in status.get("statuses", [])]
    if runs and total > len(runs):
        notes.append(f"{len(runs)} of {total} check runs were read.")
    if ref.ident == "HEAD":
        what = f"the newest commit on the default branch of {ref.repo}"
    return Record(what, larian.combined(c for _, c in checks), status["sha"], url, checks, notes=notes)


async def _gitlab(ref, read, pages):
    base = f"/projects/{quote(ref.repo, safe='')}"
    part = {"pipeline": "pipelines", "job": "jobs", "commit": "repository/commits", "pull": "merge_requests"}[ref.kind]
    body = await read(f"{base}/{part}/{quote(ref.ident, safe='')}")
    if body is None:
        return None
    if ref.kind == "job":
        return Record(f"GitLab job \"{body['name']}\" ({ref.ident}) of {ref.repo}", conclusion_of(body["status"]), body["commit"]["id"], body["web_url"],
                      [(body["name"], conclusion_of(body["status"]))])
    held = body if ref.kind == "pipeline" else body.get("last_pipeline" if ref.kind == "commit" else "head_pipeline")
    what = {"pipeline": f"GitLab pipeline {ref.ident}", "commit": f"commit {ref.ident}", "pull": f"merge request !{ref.ident}"}[ref.kind] + f" of {ref.repo}"
    if not held:
        return Record(what, None, body.get("sha") or body.get("id"), body["web_url"])
    checks = []
    if ref.kind == "pipeline":
        try:
            jobs = await read(f"{base}/pipelines/{ref.ident}/jobs", per_page=100)
        except SourceDown:
            jobs = None
        # A job that is allowed to fail does not fail its pipeline.
        checks = [(j["name"], "neutral" if j["allow_failure"] and j["status"] == "failed" else conclusion_of(j["status"])) for j in jobs or []]
    return Record(what, conclusion_of(held["status"]), held["sha"], held["web_url"], checks)
