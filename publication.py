"""Offline publication contract. Not installed or imported by the Pipe.

The test host supplies immutable public snapshot bytes, a trusted worker
receipt lookup, a private SQLite journal and a loopback-only fake GitHub.
No production transport, credentials, subprocess or working tree access.
"""

import difflib
import hashlib
import json
import re


def check(ok):
    if not ok:
        raise ValueError("publication refused")


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def sha(value):
    check(re.fullmatch("[0-9a-f]{40}", value))
    return value


class Broker:
    def __init__(self, repository, policy, revision, snapshot, receipt, journal, request):
        # Host policy, never supplied by a chat or derived from GitHubRead.
        check(0 < len(policy) <= 2 and repository in policy
              and re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_-]+", repository))
        self.repository = repository
        self.files = frozenset(policy[repository])
        self.revision = sha(revision)
        self.snapshot = snapshot
        self.receipt = receipt
        self.db = journal
        self.request = request
        self.db.execute("CREATE TABLE IF NOT EXISTS consumed (task TEXT PRIMARY KEY)")
        self.db.execute("""CREATE TABLE IF NOT EXISTS publications (
            branch TEXT PRIMARY KEY, head TEXT NOT NULL, attempted INTEGER DEFAULT 0)""")

    def validate(self, review, approved):
        check(digest(review) == approved)
        edit, result = review["edit"], review["result"]
        path, old, new = edit["path"], edit["old"], edit["new"]
        check(path in self.files and re.fullmatch(r"(?:[\w-]+/)*[\w-]+\.py", path)
              and all(0 < len(v) <= 1200 and v.isprintable() for v in (old, new)) and old != new)
        check(re.fullmatch("[0-9a-f]{32}", result["task"]) and result["status"] == "passed"
              and result["revision"] == self.revision and self.receipt(result["task"]) == (edit, result))
        # Reconstruct the one permitted literal edit. Never apply a supplied
        # patch, copy an uploaded tree or trust a file list from the request.
        original = self.snapshot[path]
        check(original.endswith("\n") and original.count(old) == 1 and len(original.encode()) <= 524288)
        content = original.replace(old, new, 1)
        diff = result["diff"]
        header, index, body = diff.split("\n", 2)
        check(len(diff.encode()) <= 16384 and header == f"diff --git a/{path} b/{path}"
              and re.fullmatch(r"index [0-9a-f]{7,40}\.\.[0-9a-f]{7,40} 100644", index))
        expected = difflib.unified_diff(original.splitlines(True), content.splitlines(True),
                                        "a/" + path, "b/" + path)
        check(body == "".join(expected))
        checksum = hashlib.sha256(diff.encode()).hexdigest()
        branch = "personnel/" + digest([self.repository, self.revision, path, checksum])[:32]
        check(review == dict(repository=self.repository, base="main", revision=self.revision,
                             branch=branch, edit=dict(path=path, old=old, new=new), result=result,
                             title=f"Update {path}", body=f"Isolated tests passed on {self.revision}. "
                             "Review the diff and CI before merge."))
        return content

    async def submit(self, review, approved):
        # Freeze the request before the first await. Rechecking the receipt
        # catches changes to the host evidence between the two confirmations.
        review = json.loads(json.dumps(review))
        content = self.validate(review, approved)
        with self.db:
            self.db.execute("INSERT INTO consumed VALUES (?)", (review["result"]["task"],))
        repo, base, branch = self.repository, self.revision, review["branch"]
        path, title, body = review["edit"]["path"], review["title"], review["body"]

        async def api(method, route, **fields):
            return await self.request(method, f"/repos/{repo}/{route}", fields)

        async def current():
            check((await api("GET", "git/ref/heads/main"))["object"]["sha"] == base)

        async def tip():
            ref = await api("GET", "git/ref/heads/" + branch)
            return sha(ref["object"]["sha"]) if ref is not None else None

        async def pulls():
            return await api("GET", "pulls", state="all", head=repo.split("/")[0] + ":" + branch)

        def verified(pr):
            check(pr["head"]["repo"]["full_name"] == repo and pr["head"]["ref"] == branch
                  and pr["head"]["sha"] == head and pr["base"]["repo"]["full_name"] == repo
                  and pr["base"]["ref"] == "main" and pr["base"]["sha"] == base
                  and pr["title"] == title and pr["body"] == body and pr["state"] == "open")
            return pr["number"], head

        await current()
        row = self.db.execute("SELECT head FROM publications WHERE branch=?", (branch,)).fetchone()
        remote, existing = await tip(), await pulls()
        if row:
            head = row[0]
            check(remote == head)
            if existing:
                check(len(existing) == 1)
                return verified(existing[0])
        else:
            check(remote is None and not existing)
            parent = await api("GET", "git/commits/" + base)
            check(parent["sha"] == base)
            tree = await api("POST", "git/trees", base_tree=sha(parent["tree"]["sha"]),
                             tree=[dict(path=path, mode="100644", type="blob", content=content)])
            commit = await api("POST", "git/commits", message=title, tree=sha(tree["sha"]), parents=[base])
            check(commit["tree"]["sha"] == tree["sha"] and [p["sha"] for p in commit["parents"]] == [base])
            head = sha(commit["sha"])
            await current()
            with self.db:
                self.db.execute("INSERT INTO publications(branch,head) VALUES (?,?)", (branch, head))
            await api("POST", "git/refs", ref="refs/heads/" + branch, sha=head)
        # A lost POST response is ambiguous. On fresh approval reconcile
        # read-only first. Never recreate a missing ref or retry an uncertain PR.
        await current()
        check(await tip() == head)
        with self.db:
            changed = self.db.execute(
                "UPDATE publications SET attempted=1 WHERE branch=? AND head=? AND attempted=0", (branch, head))
            check(changed.rowcount == 1)
        pr = await api("POST", "pulls", base="main", head=branch, title=title, body=body, draft=True)
        return verified(pr)
