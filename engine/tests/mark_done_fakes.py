"""Fakes for M56 (ADR-033): a fake ideas-repo writer, and a fake of GitHub's git data API
for the real `GitHubIdeasWriter` over an `httpx.MockTransport`. Nothing reaches GitHub."""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

from app_factory.mark_done import WriteConflict, WriteFailed
from ideas_fixtures import REPO


@dataclass
class FakeWriter:
    """Records each `write` call; `outcomes` answer in order (an exception is raised, a
    string is the commit), then `"c" * 40` for every later call. `candidate`, when set,
    is reported through `on_commit` before the outcome (the commit made before the ref
    update); `during` runs inside each call (a test answers again there)."""

    calls: list[dict[str, object]] = field(default_factory=list)
    outcomes: list[str | WriteFailed | None] = field(default_factory=list)
    candidate: str | None = None
    during: Callable[[], None] | None = None

    def write(
        self,
        repo: str,
        idea_id: str,
        icon: bytes | None,
        message: str,
        day: str,
        deadline: float,
        *,
        path: str | None = None,
        on_commit: Callable[[str], None] | None = None,
    ) -> str | None:
        self.calls.append(
            {
                "repo": repo,
                "idea_id": idea_id,
                "icon": icon,
                "message": message,
                "day": day,
                "path": path,
            }
        )
        if self.candidate is not None and on_commit is not None:
            on_commit(self.candidate)
        if self.during is not None:
            during, self.during = self.during, None
            during()
        if self.outcomes:
            outcome = self.outcomes.pop(0)
            if isinstance(outcome, WriteFailed):
                raise outcome
            return outcome
        return "c" * 40


def conflict() -> WriteConflict:
    return WriteConflict()


def _sha(*parts: bytes) -> str:
    return hashlib.sha1(b"\0".join(parts)).hexdigest()


@dataclass
class FakeGitData:
    """`REPO`'s `main` with commits, trees (path -> blob sha) and blobs. `on_request` runs
    before each request is answered, `before_patch` before each ref update (a test moves
    `main` there); `patch_reply`, when set, answers the ref update in place of the fake
    (after it moved `main` or not). The ref update follows GitHub's `force: false`: any
    fast-forward is taken, so a head moved back to an ancestor is NOT refused."""

    blobs: dict[str, bytes] = field(default_factory=dict)
    trees: dict[str, dict[str, str]] = field(default_factory=dict)
    commits: dict[str, dict[str, object]] = field(default_factory=dict)
    head: str = ""
    requests: list[httpx.Request] = field(default_factory=list)
    before_patch: Callable[[FakeGitData], None] | None = None
    on_request: Callable[[FakeGitData, httpx.Request], None] | None = None
    patch_reply: Callable[[FakeGitData, str], httpx.Response] | None = None

    def put_blob(self, data: bytes) -> str:
        sha = _sha(b"blob", data)
        self.blobs[sha] = data
        return sha

    def put_tree(self, files: dict[str, str]) -> str:
        sha = _sha(b"tree", json.dumps(sorted(files.items())).encode())
        self.trees[sha] = dict(files)
        return sha

    def put_commit(self, tree: str, parents: list[str], message: str) -> str:
        sha = _sha(b"commit", tree.encode(), ",".join(parents).encode(), message.encode())
        self.commits[sha] = {"tree": tree, "parents": parents, "message": message}
        return sha

    def commit_files(self, files: dict[str, bytes], message: str = "by hand") -> str:
        """A commit on top of `head` (or the first) with these files changed; moves main."""
        base = dict(self.trees[str(self.commits[self.head]["tree"])]) if self.head else {}
        base.update({path: self.put_blob(data) for path, data in files.items()})
        self.head = self.put_commit(self.put_tree(base), [self.head] if self.head else [], message)
        return self.head

    def file_at(self, commit: str, path: str) -> bytes | None:
        tree = self.trees[str(self.commits[commit]["tree"])]
        return self.blobs[tree[path]] if path in tree else None

    def is_ancestor(self, old: str, new: str) -> bool:
        """`old` is `new` or one of its ancestors."""
        todo = [new]
        while todo:
            sha = todo.pop()
            if sha == old:
                return True
            parents = self.commits[sha]["parents"]
            assert isinstance(parents, list)
            todo.extend(str(p) for p in parents)  # pyright: ignore[reportUnknownVariableType]
        return False

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.on_request is not None:
            self.on_request(self, request)
        prefix = f"/repos/{REPO}/"
        path = request.url.path
        if not path.startswith(prefix):
            return httpx.Response(404, json={"message": "Not Found"})
        rest = path[len(prefix) :]
        method = request.method
        if method == "GET" and rest == "git/ref/heads/main":
            return httpx.Response(200, json={"object": {"sha": self.head}})
        if method == "GET" and rest.startswith("git/commits/"):
            found = self.commits.get(rest.split("/")[-1])
            if found is None:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(200, json={"tree": {"sha": found["tree"]}})
        if method == "GET" and rest.startswith("contents/"):
            ref = request.url.params.get("ref") or ""
            data = self.file_at(ref, rest[len("contents/") :]) if ref in self.commits else None
            if data is None:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(200, content=data)
        body = json.loads(request.content or b"{}")
        if method == "POST" and rest == "git/blobs":
            assert body["encoding"] == "base64"
            return httpx.Response(
                201, json={"sha": self.put_blob(base64.b64decode(body["content"]))}
            )
        if method == "POST" and rest == "git/trees":
            files = dict(self.trees[body["base_tree"]])
            for entry in body["tree"]:
                assert entry["mode"] == "100644" and entry["type"] == "blob"
                files[entry["path"]] = entry["sha"]
            return httpx.Response(201, json={"sha": self.put_tree(files)})
        if method == "POST" and rest == "git/commits":
            sha = self.put_commit(body["tree"], list(body["parents"]), body["message"])
            return httpx.Response(201, json={"sha": sha})
        if method == "PATCH" and rest == "git/refs/heads/main":
            assert body["force"] is False
            if self.before_patch is not None:
                self.before_patch(self)
            if self.patch_reply is not None:
                return self.patch_reply(self, body["sha"])
            if not self.is_ancestor(self.head, body["sha"]):
                return httpx.Response(422, json={"message": "Update is not a fast forward"})
            self.head = body["sha"]
            return httpx.Response(200, json={"object": {"sha": self.head}})
        return httpx.Response(404, json={"message": "Not Found"})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
