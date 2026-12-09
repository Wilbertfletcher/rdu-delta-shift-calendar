"""Keep the app's data in a file in a private GitHub repo, so nothing is lost on restart.

Streamlit Community Cloud wipes the app's disk whenever it restarts. With this set up,
every change is saved to the repo as a commit (a full history you can roll back), and
the app loads the latest copy when it starts.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime

import requests

from .storage import Store

API = "https://api.github.com"


class GitHubFile:
    """Read and write one text file in a GitHub repo through the contents API."""

    def __init__(self, repo: str, token: str, path: str = "data.json", branch: str = "main",
                 session: requests.Session | None = None):
        self.repo, self.path, self.branch = repo.strip(), path.strip(), branch.strip()
        self.http = session or requests.Session()
        self.http.headers.update({
            "Authorization": f"Bearer {token.strip()}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        self._sha: str | None = None

    @property
    def url(self) -> str:
        return f"{API}/repos/{self.repo}/contents/{self.path}"

    def read(self) -> str | None:
        """The file's text, or None if it doesn't exist yet."""
        r = self.http.get(self.url, params={"ref": self.branch}, timeout=20)
        if r.status_code == 404:
            self._sha = None
            return None
        _raise_for(r)
        body = r.json()
        self._sha = body["sha"]
        return base64.b64decode(body["content"]).decode("utf-8")

    def write(self, text: str, message: str) -> None:
        payload = {"message": message, "branch": self.branch,
                   "content": base64.b64encode(text.encode("utf-8")).decode("ascii")}
        for attempt in range(2):
            if self._sha:
                payload["sha"] = self._sha
            r = self.http.put(self.url, json=payload, timeout=20)
            if r.status_code in (409, 422) and attempt == 0:
                # Our copy of the file's version is stale: fetch it and try once more.
                self.read()
                continue
            _raise_for(r)
            self._sha = r.json()["content"]["sha"]
            return


def _raise_for(r: requests.Response) -> None:
    if r.ok:
        return
    hint = {
        401: "the token is wrong or has expired",
        403: "the token isn't allowed to read and write this repo's contents",
        404: "the repo wasn't found, or the token can't see it",
    }.get(r.status_code, r.text[:200])
    raise RuntimeError(f"GitHub said {r.status_code}: {hint}")


@dataclass
class SyncStatus:
    where: str = ""
    last_saved: datetime | None = None
    error: str = ""
    loaded_from_remote: bool = False
    saving: bool = False    # False if the saved copy couldn't be read: never overwrite it blind


def attach(store: Store, remote, seed_path=None) -> SyncStatus:
    """Load the saved copy into ``store`` and save it again after every change.

    ``remote`` needs ``read() -> str | None`` and ``write(text, message)``.
    If there is no saved copy yet, the starting data (seed) is loaded and saved.
    """
    status = SyncStatus(where=getattr(remote, "repo", "remote"))

    def save() -> None:
        try:
            remote.write(store.export_json(), "Update RDU Delta schedule data")
            status.last_saved, status.error = datetime.now(), ""
        except Exception as e:  # keep the app usable; the error is shown to the admin
            status.error = str(e)

    store.on_change = None
    try:
        text = remote.read()
    except Exception as e:
        # Work from the starting data but don't save: saving now could overwrite the
        # real saved copy with this one.
        status.error = f"Couldn't load saved data, so changes are NOT being saved: {e}"
        if seed_path is not None:
            store.load_seed_if_empty(seed_path)
        return status
    if text:
        store.import_json(text)
        status.loaded_from_remote = True
    else:
        if seed_path is not None:
            store.load_seed_if_empty(seed_path)
        save()
    store.on_change = save
    status.saving = True
    return status
