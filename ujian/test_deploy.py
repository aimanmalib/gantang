"""deploy.sh with a pretend docker, curl, dig and df: what it starts, when it refuses, and that a bad release goes back to the last good one."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCKER = r'''#!/bin/bash
echo "docker $*" >>"$FAKE/calls"
case "$1" in
  compose) echo "$IMAGE_TAG" >"$FAKE/running"; [ -d "$DATA_DIR" ] && echo "$DATA_DIR" >"$FAKE/data"
    stat -c '%a %n' "$QUESTIONS_DIR" >"$FAKE/questions" ;;
  image) grep -qxF "${3#*:}" "$FAKE/images" ;;
  inspect) if grep -qxF "$(cat "$FAKE/running")" "$FAKE/sick"; then echo unhealthy; else echo healthy; fi ;;
  exec) cat "$FAKE/route" 2>/dev/null ;;
  cp) cp "$2" "$FAKE/route" ;;
  *) : ;;
esac
'''
BUILD = '''#!/bin/bash
echo "build" >>"$FAKE/calls"
ls -A "${!#}" >"$FAKE/context"
echo "${3#*:}" >>"$FAKE/images"
'''
CURL = r'''#!/bin/bash
now=$(cat "$FAKE/running")
if grep -qxF "$now" "$FAKE/silent"; then exit 22; fi
echo "{\"ok\":true,\"commit\":\"$now\"}"
'''
CONF = 'BUILD=("$FAKE/bin/build")\nWAIT_S=0\nHEALTH_WAIT_S=0\nTRIES=2\nNOTIFY=("$FAKE/bin/notify")\nALIAS_CHECK=("$FAKE/bin/alias")\n'


class Host:
    def __init__(self, folder):
        self.repo, self.fake = folder / "repo", folder / "fake"
        (self.fake / "bin").mkdir(parents=True)
        for name in ("images", "sick", "silent", "running", "calls"):
            (self.fake / name).touch()
        for name, text in {"docker": DOCKER, "build": BUILD, "curl": CURL}.items():
            self.tool(name, text)
        self.answers("dig", "192.0.2.1")
        self.answers("df", "Avail\n40G")
        self.tool("notify", '#!/bin/bash\necho "$1" >"$FAKE/told"\n')
        self.tool("alias", "#!/bin/bash\nexit 0\n")
        shutil.copytree(ROOT / "deploy", self.repo / "deploy")
        (self.repo / ".gitignore").write_text("state/\n")
        (self.repo / "state" / "deploy").mkdir(parents=True)
        (self.repo / "state" / "deploy" / "host.conf").write_text(CONF)
        # Inside a git hook these variables would point at the real repository.
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        self.env |= {"FAKE": str(self.fake), "PATH": f"{self.fake / 'bin'}:{os.environ['PATH']}"}
        self.git("init", "-q")

    def tool(self, name, text):
        path = self.fake / "bin" / name
        path.write_text(text)
        path.chmod(0o755)

    def answers(self, name, text):
        self.tool(name, f"#!/bin/bash\nprintf '%s\\n' '{text}'\n")

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
        return subprocess.run(["git", *identity, *args], cwd=self.repo, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, text):
        (self.repo / "note").write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", text)
        return self.git("rev-parse", "--short=12", "HEAD")

    def deploy(self, *args):
        return subprocess.run(["bash", "deploy/deploy.sh", *args], cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=60)

    def read(self, name):
        path = self.fake / name
        return path.read_text().strip() if path.exists() else ""

    def recorded(self, name):
        return (self.repo / "state" / "deploy" / name).read_text().strip()


@pytest.fixture
def host(tmp_path):
    return Host(tmp_path)


def test_release_then_undo_and_undo_again(host):
    first = host.commit("one")
    done = host.deploy()
    assert done.returncode == 0, done.stderr
    assert host.read("route") == (ROOT / "deploy" / "traefik.yaml").read_text().strip()
    assert "state" not in host.read("context").split()  # built from the commit, not from the folder
    assert host.read("data") == str(host.repo / "state" / "data")  # the folder exists before the container mounts it
    assert host.read("questions") == f"1733 {host.repo / 'state' / 'soalan'}"  # the container can add a file, others cannot list the folder
    second = host.commit("two")
    assert host.deploy().returncode == 0
    assert (host.recorded("CURRENT"), host.recorded("PREVIOUS"), host.read("running")) == (second, first, second)
    assert f"create --name gantang-api-undur --network none --label entri=2027-telegraph-season-ii-hackathon-part-2 gantang-api:{first}" in host.read("calls")
    assert host.deploy("--undur").returncode == 0
    assert (host.recorded("CURRENT"), host.recorded("PREVIOUS"), host.read("running")) == (first, second, first)
    assert host.deploy("--undur").returncode == 0
    assert host.read("running") == second


@pytest.mark.parametrize("fault", ["sick", "silent"])
def test_a_bad_release_returns_to_the_last_good_one(host, fault):
    good = host.commit("one")
    assert host.deploy().returncode == 0
    bad = host.commit("two")
    (host.fake / fault).write_text(bad + "\n")
    done = host.deploy()
    assert done.returncode == 1
    assert (host.read("running"), host.recorded("CURRENT")) == (good, good)
    assert host.read("told") == f"gantang: release {bad} failed, {good} is back"


def test_the_same_commit_twice_keeps_the_earlier_release(host):
    first = host.commit("one")
    host.deploy()
    host.commit("two")
    host.deploy()
    assert host.deploy().returncode == 0
    assert host.recorded("PREVIOUS") == first


@pytest.mark.parametrize("reason", ["disk", "name", "alias", "changes"])
def test_refuses_before_anything_is_built(host, reason):
    host.commit("one")
    if reason == "disk":
        host.answers("df", "Avail\n14G")
    elif reason == "name":
        host.tool("dig", "#!/bin/bash\n")
    elif reason == "alias":
        host.tool("alias", "#!/bin/bash\nexit 1\n")
    else:
        (host.repo / "note").write_text("not committed")
    assert host.deploy().returncode == 1
    assert host.read("calls") == ""


def test_undo_without_an_earlier_release_changes_nothing(host):
    commit = host.commit("one")
    host.deploy()
    assert host.deploy("--undur").returncode == 1
    assert host.read("running") == commit


def test_only_named_paths_enter_the_image():
    rules = [line for line in (ROOT / ".dockerignore").read_text().splitlines() if line and not line.startswith("#")]
    assert rules[0] == "*"
    allowed = {rule[1:].rstrip("/") for rule in rules if rule.startswith("!")}
    assert allowed == {"app.py", "pyproject.toml", "uv.lock", ".python-version", "LICENSE", "teras", "servis", "config", "mesej", "laman", "rekod"}
