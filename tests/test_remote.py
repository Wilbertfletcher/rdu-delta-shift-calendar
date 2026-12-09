import base64
import json
from pathlib import Path

import pytest

from rdu_delta.remote import GitHubFile, attach
from rdu_delta.storage import Store, Worker

SEED = Path(__file__).resolve().parent.parent / "seed" / "seed.json"


class FakeResponse:
    def __init__(self, status, body=None):
        self.status_code, self._body, self.text = status, body or {}, json.dumps(body or {})

    @property
    def ok(self):
        return 200 <= self.status_code < 300

    def json(self):
        return self._body


class FakeGitHub:
    """Behaves like the GitHub contents API for one file, including sha checks."""

    def __init__(self, fail_reads=False):
        self.headers, self.content, self.sha, self.commits, self.fail_reads = {}, None, None, 0, fail_reads

    def get(self, url, params=None, timeout=None):
        if self.fail_reads:
            return FakeResponse(401)
        if self.content is None:
            return FakeResponse(404)
        return FakeResponse(200, {"sha": self.sha, "content": base64.b64encode(self.content.encode()).decode()})

    def put(self, url, json=None, timeout=None):
        if self.content is not None and json.get("sha") != self.sha:
            return FakeResponse(409)
        self.content = base64.b64decode(json["content"]).decode()
        self.commits += 1
        self.sha = f"sha{self.commits}"
        return FakeResponse(201, {"content": {"sha": self.sha}})


def remote(gh):
    return GitHubFile("me/rdu-delta-data", "tok", session=gh)


def test_first_start_saves_starting_data_then_every_change(tmp_path):
    gh = FakeGitHub()
    s = Store(tmp_path / "a.db")
    status = attach(s, remote(gh), SEED)
    assert status.saving and not status.error and gh.commits == 1
    assert len(json.loads(gh.content)["workers"]) == 14
    s.save_worker(Worker(None, "New Person", None, None))
    assert gh.commits == 2 and "New Person" in gh.content
    s.list_workers()  # reads don't save
    assert gh.commits == 2


def test_restart_loads_saved_data_not_seed(tmp_path):
    gh = FakeGitHub()
    s1 = Store(tmp_path / "a.db")
    attach(s1, remote(gh), SEED)
    s1.delete_worker(s1.list_workers()[0].id)
    s2 = Store(tmp_path / "fresh.db")   # simulates Streamlit wiping the disk
    status = attach(s2, remote(gh), SEED)
    assert status.loaded_from_remote and len(s2.list_workers()) == 13


def test_stale_version_is_retried(tmp_path):
    gh = FakeGitHub()
    f = remote(gh)
    f.write("one", "m")
    remote(gh).write("two", "m")   # someone else saved meanwhile
    f.write("three", "m")          # f's version is stale: re-read and retry
    assert gh.content == "three"


def test_unreadable_storage_never_overwrites(tmp_path):
    gh = FakeGitHub()
    gh.content, gh.sha = '{"departments": []}', "x"
    gh.fail_reads = True
    s = Store(tmp_path / "a.db")
    status = attach(s, remote(gh), SEED)
    assert not status.saving and "NOT being saved" in status.error
    s.save_worker(Worker(None, "Someone", None, None))
    assert gh.content == '{"departments": []}' and gh.commits == 0
    assert len(s.list_workers()) == 15   # app still works from the starting data
