"""The monthly refresh of the location file: a bad download never replaces a good file. No network."""
import gzip

import httpx
import pytest

from skrip import lokasi_mmdb

RULE = {"url": "https://x/{month}.gz", "bytes_min": 100, "probe": "8.8.8.8", "timeout_s": 1}


@pytest.fixture
def served(monkeypatch):
    """Serve one reply for every request; returns the list of addresses asked."""
    asked = []

    def serve(status, body=b""):
        def stream(method, url, **more):
            asked.append(url)
            return httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(status, content=body))).stream(method, url)
        monkeypatch.setattr(lokasi_mmdb.httpx, "stream", stream)
        return asked
    return serve


@pytest.mark.parametrize(("status", "body", "code"), [
    (404, b"", 0), (500, b"", 1), (200, b"not packed", 1), (200, gzip.compress(b"short"), 1), (200, gzip.compress(b"x" * 500), 1), (200, gzip.compress(b"x" * 500)[:-9], 1),
], ids=["not-published", "server-error", "not-packed", "too-short", "not-a-database", "cut-off"])
def test_the_old_file_stays(tmp_path, served, status, body, code):
    target = tmp_path / "geo.mmdb"
    target.write_bytes(b"the old file")
    served(status, body)
    assert lokasi_mmdb.refresh(target, RULE, "2027-01")[1] == code
    assert target.read_bytes() == b"the old file" and list(tmp_path.iterdir()) == [target]


def test_a_good_file_replaces_the_old_one(tmp_path, served, monkeypatch):
    target = tmp_path / "geo.mmdb"
    target.write_bytes(b"the old file")
    asked = served(200, gzip.compress(b"x" * 500))
    monkeypatch.setattr(lokasi_mmdb, "checked", lambda path, rule: None)
    assert lokasi_mmdb.refresh(target, RULE, "2027-01")[1] == 0
    assert target.read_bytes() == b"x" * 500 and asked == ["https://x/2027-01.gz"]


def test_a_file_of_this_month_is_not_fetched_again(tmp_path, served, monkeypatch):
    asked = served(200)
    monkeypatch.setattr(lokasi_mmdb, "month_of", lambda path: "2027-01")
    assert lokasi_mmdb.refresh(tmp_path / "geo.mmdb", RULE, "2027-01")[1] == 0 and asked == []
