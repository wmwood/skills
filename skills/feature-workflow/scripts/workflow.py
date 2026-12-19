#!/usr/bin/env python3
"""Cooperative feature workflow safety helpers. Standard library; no network calls."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

VERSION = "1.2.0"
SCHEMA = 3
ISOLATED_SCHEMA = 2
RECOVERABLE_KINDS = ("worktree", "feature_branch")
PURGE_ID = "workspace:purge"
PURGE_MUTABLE = frozenset(("state.json", ".workflow.lock"))
PURGE_ROOTS = frozenset(("ticket.md", "pr.md", "specs", "reports", "decisions", "checkpoints",
                         "planning", "tasks", "reviews", "integrations"))

if os.name == "nt":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class FindStreamData(ctypes.Structure):
        _fields_ = [("size", ctypes.c_longlong), ("name", wintypes.WCHAR * (wintypes.MAX_PATH + 36))]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    find_first_stream = kernel32.FindFirstStreamW
    find_first_stream.argtypes = (wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(FindStreamData), wintypes.DWORD)
    find_first_stream.restype = wintypes.HANDLE
    find_next_stream = kernel32.FindNextStreamW
    find_next_stream.argtypes = (wintypes.HANDLE, ctypes.POINTER(FindStreamData))
    find_next_stream.restype = wintypes.BOOL
    close_stream_search = kernel32.FindClose
    close_stream_search.argtypes = (wintypes.HANDLE,)
    close_stream_search.restype = wintypes.BOOL
    INVALID_STREAM_HANDLE = ctypes.c_void_p(-1).value
    ERROR_HANDLE_EOF = 38
    open_windows_entry = kernel32.CreateFileW
    open_windows_entry.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                   wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    open_windows_entry.restype = wintypes.HANDLE
    close_windows_entry = kernel32.CloseHandle
    close_windows_entry.argtypes = (wintypes.HANDLE,)
    close_windows_entry.restype = wintypes.BOOL
    set_windows_file_info = kernel32.SetFileInformationByHandle
    set_windows_file_info.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    set_windows_file_info.restype = wintypes.BOOL
    FILE_DELETE = 0x10000
    GENERIC_READ = 0x80000000
    FILE_SHARE_READ = 1
    OPEN_EXISTING = 3
    FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
    FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
    FILE_DISPOSITION_INFO_CLASS = 4


def require(condition, message):
    if not condition:
        raise ValueError(message)


def windows_extended_path(path):
    filename = str(path)
    if filename.startswith("\\\\?\\"):
        return filename
    if filename.startswith("\\\\"):
        return "\\\\?\\UNC\\" + filename[2:]
    return "\\\\?\\" + filename


def verify_no_named_streams(path, is_directory):
    """Require Windows to prove that this file or directory has no named data streams."""
    if os.name != "nt":
        return
    data = FindStreamData()
    handle = find_first_stream(windows_extended_path(path), 0, ctypes.byref(data), 0)
    if handle == INVALID_STREAM_HANDLE:
        error = ctypes.get_last_error()
        require(is_directory and error == ERROR_HANDLE_EOF,
                f"Cannot verify Windows data streams for {path} (error {error})")
        return
    try:
        require(not is_directory and data.name == "::$DATA", f"Named Windows data stream retained: {path}")
        require(not find_next_stream(handle, ctypes.byref(data)), f"Named Windows data stream retained: {path}")
        error = ctypes.get_last_error()
        require(error == ERROR_HANDLE_EOF, f"Cannot verify Windows data streams for {path} (error {error})")
    finally:
        close_stream_search(handle)


def git(repo, *args, raw=False):
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                            encoding=None if raw else "utf-8")
    stdout, stderr = (os.fsdecode(result.stdout), os.fsdecode(result.stderr)) if raw else (result.stdout, result.stderr)
    require(result.returncode == 0, stderr.strip() or stdout.strip())
    return stdout if raw else stdout.strip()


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def commit_description(message, task_id):
    require(isinstance(message, str) and message.strip(), "Descriptive integration message required")
    message = message.replace("\r\n", "\n").replace("\r", "\n").strip()
    require("\0" not in message, "Integration message contains a NUL character")
    lines = message.splitlines()
    require(len(lines) == 1 or not lines[1].strip(), "Separate commit subject and body with a blank line")
    reference = r"(?:" + re.escape(task_id) + r"|#?\d+|<[^>]+>|task\s+\S+)"
    require(not re.fullmatch(r"(?:implement|integrate|fix|complete|finish|update|address)\s+" + reference,
                             lines[0].strip(), re.IGNORECASE),
            "Commit subject must describe the change, not only a task reference")
    require(not re.search(r"^\s*(?:Feature|Task|Source-Head|Spec-Revision)\s*[:=]", message,
                          re.IGNORECASE | re.MULTILINE),
            "Integration evidence trailers are generated by the helper")
    return message


def atomic_json(path, value):
    path = Path(path)
    fd, temporary = tempfile.mkstemp(prefix=".state-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def inside(path, parent):
    return Path(path).resolve().is_relative_to(Path(parent).resolve())


def identifier(value):
    require(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", value) is not None,
            "Use a lowercase alphanumeric/hyphen identifier, at most 48 characters")
    return value


def approval(value):
    require(isinstance(value, dict) and all(value.get(k) for k in
            ("human", "evidence", "date")), "Explicit human approval evidence required")
    return value


def workspace_destination(repo, feature_id, workspace, *, closeout=False):
    records = git(repo, "worktree", "list", "--porcelain", "-z").split("\0\0")
    primary = records[0].split("\0")
    require(primary[0].startswith("worktree ") and "bare" not in primary,
            "A primary Git checkout is required")
    git_dir, common_dir = git(repo, "rev-parse", "--path-format=absolute",
                              "--git-dir", "--git-common-dir").splitlines()
    # Git can report the metadata directory as the primary worktree when .git is stored separately.
    checkout = repo
    if Path(git_dir).resolve() != Path(common_dir).resolve():
        checkout = Path(primary[0][9:]).resolve()
        message = "Cannot verify the primary Git checkout. Pass the primary checkout as repo."
        try:
            top, primary_git_dir = git(checkout, "rev-parse", "--path-format=absolute",
                                       "--show-toplevel", "--git-dir").splitlines()
        except (OSError, ValueError) as error:
            raise ValueError(message) from error
        require(Path(top).resolve() == checkout and Path(primary_git_dir).resolve() == Path(common_dir).resolve(),
                message)
    require(checkout.name, "Primary checkout must have a directory name")
    destination = checkout.with_name(checkout.name + "-features") / identifier(feature_id)
    require(workspace is None or Path(workspace) == destination,
            f"Feature workspace must be {destination}")
    require(destination.resolve() == destination, f"Linked feature workspace path: {destination}")
    if not closeout:
        require(not os.path.lexists(destination), f"Feature workspace already exists: {destination}")
    for record in records:
        if record.startswith("worktree "):
            worktree = Path(record.split("\0", 1)[0][9:]).resolve()
            require(not destination.is_relative_to(worktree) and
                    (closeout or not worktree.is_relative_to(destination)),
                    "Workspace must be outside all repository worktrees")
    # Detect other checkouts even when Git discovery would refuse them due to ownership.
    for ancestor in destination.parents:
        require(not ancestor.exists() or ancestor.is_dir(),
                f"Feature workspace ancestor must be a directory: {ancestor}")
        marker = ancestor / ".git"
        require(not marker.exists() and not marker.is_symlink(), "Workspace must be outside any Git checkout")
    return destination


def check_new_worktree(repo, destination, branch):
    require(not destination.exists() and not destination.is_symlink(),
            "Worktree destination already exists")
    check_new_branch(repo, branch)


def check_new_branch(repo, branch):
    git(repo, "check-ref-format", "--branch", branch)
    requested_ref = "refs/heads/" + branch
    existing_refs = git(repo, "for-each-ref", "--format=%(refname)", "refs/heads").splitlines()
    # Windows filesystems normally resolve loose refs without regard to case.
    requested_key = requested_ref.casefold() if os.name == "nt" else requested_ref
    for existing_ref in existing_refs:
        existing_key = existing_ref.casefold() if os.name == "nt" else existing_ref
        require(existing_key != requested_key and
                not existing_key.startswith(requested_key + "/") and
                not requested_key.startswith(existing_key + "/"),
                f"Branch ref conflicts with {existing_ref}: {requested_ref}")


def new_worktree(repo, destination, branch, base):
    check_new_worktree(repo, destination, branch)
    git(repo, "worktree", "add", "-b", branch, str(destination), base)


def checkout_identity(path):
    top, directory, common = git(path, "rev-parse", "--path-format=absolute",
                                 "--show-toplevel", "--git-dir", "--git-common-dir").splitlines()
    require(Path(top).resolve() == Path(path), "Checkout path changed")
    metadata = Path(directory).resolve()
    info = metadata.stat()
    return {"path": str(Path(top).resolve()), "git_dir": str(metadata),
            "common_dir": str(Path(common).resolve()), "git_dir_id": f"{info.st_dev}:{info.st_ino}"}


def clean_checkout(identity):
    path = identity["path"]
    require(checkout_identity(path) == identity, "Checkout identity changed")
    directory = Path(identity["git_dir"])
    require(not any(os.path.lexists(directory / marker) for marker in
                    ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge",
                     "rebase-apply", "sequencer", "BISECT_START", "index.lock")),
            "Git operation in progress in the current checkout")
    branch = git(path, "symbolic-ref", "HEAD").removeprefix("refs/heads/")
    require(not git(path, "--no-optional-locks", "-c", "core.fsmonitor=false", "status", "--porcelain=v1",
                    "--untracked-files=all", "--ignore-submodules=none"), "Current checkout must be clean")
    index = git(path, "ls-files", "-v", "-z", raw=True).split("\0")[:-1]
    require(all(entry[0] != "S" and not entry[0].islower() for entry in index),
            "Index flags can conceal tracked worktree changes")
    return branch, git(path, "rev-parse", "HEAD")


def verify_checkout_transition(path, before, after):
    diff = git(path, "diff", "--raw", "-z", "--no-renames", "--ignore-submodules=none",
               before, after, "--", raw=True).split("\0")
    for metadata, relative in zip(diff[::2], diff[1::2]):
        old_mode, new_mode, *_ = metadata[1:].split()
        if "160000" in (old_mode, new_mode):
            submodule = Path(path) / relative
            if os.path.lexists(submodule):
                info = submodule.lstat()
                require(stat.S_ISDIR(info.st_mode) and
                        not getattr(info, "st_file_attributes", 0) & 0x400 and not any(submodule.iterdir()),
                        f"Checkout transition would change a populated submodule: {relative}")


@contextmanager
def workspace_lock(path, actor, role):
    lock = path / ".workflow.lock"
    with lock.open("x", encoding="utf-8") as stream:
        json.dump({"actor": actor, "role": role, "pid": os.getpid()}, stream)
    lease = {"moved": False}
    try:
        yield lease
    finally:
        if not lease["moved"]:
            lock.unlink()


def finish_current_setup(workspace, state):
    identity = state["checkout"]
    actual = clean_checkout(identity)
    target = (state["feature_branch"], state["base_commit"])
    if actual != target:
        original = state["original"]
        require(actual == (original["branch"], original["head"]),
                "Checkout does not match initialization intent")
        check_new_branch(identity["path"], target[0])
        verify_checkout_transition(identity["path"], actual[1], target[1])
        require(clean_checkout(identity) == actual, "Checkout changed before initialization switch")
        git(identity["path"], "-c", "submodule.recurse=false",
            "switch", "--no-overwrite-ignore", "--no-track", "-c", *target)
    require(clean_checkout(identity) == target, "Cannot verify the intended feature checkout")
    state["resources"]["feature"]["status"] = "present"
    atomic_json(workspace / "state.json", state)
    return state


def recover_initialization(workspace, actor):
    with workspace_lock(workspace, actor, "planner"):
        require(not os.path.lexists(workspace / "state.json"), "Workspace is already initialized")
        state = json.loads((workspace / "checkpoints/initialization.json").read_text(encoding="utf-8"))
        require(state["schema_version"] == SCHEMA and state["checkout_mode"] == "current-folder" and
                state["resources"]["feature"]["status"] == "creating" and
                Path(state["workspace"]) == workspace, "Current-folder initialization intent required")
        require(digest(workspace / "ticket.md") == state["ticket_sha256"] and
                digest(workspace / "specs/0001.md") == state["spec_sha256"],
                "Initialization artifacts changed")
        return finish_current_setup(workspace, state)


def initialize(repo, feature_id, ticket, spec, approved, base="HEAD", workspace=None,
               checkout_mode="separate-worktree"):
    repo = Path(git(repo, "rev-parse", "--show-toplevel")).resolve()
    workspace = workspace_destination(repo, feature_id, workspace)
    approval(approved)
    branch = "feature/" + feature_id
    require(checkout_mode in ("separate-worktree", "current-folder"), "Unknown checkout mode")
    current = checkout_mode == "current-folder"
    if current:
        check_new_branch(repo, branch)
        identity = checkout_identity(repo)
        starting_branch, starting_head = clean_checkout(identity)
    else:
        check_new_worktree(repo, workspace / "feature", branch)
    commit = git(repo, "rev-parse", "--verify", base + "^{commit}")
    if current:
        verify_checkout_transition(repo, starting_head, commit)
    for filename in ("AGENTS.md", "GLOSSARY.md"):
        git(repo, "cat-file", "-e", commit + ":" + filename)
    # Read inputs before reserving the destination; no partial copy from missing inputs.
    ticket_bytes, spec_bytes = Path(ticket).read_bytes(), Path(spec).read_bytes()
    original = {"branch": starting_branch if current else git(repo, "rev-parse", "--abbrev-ref", "HEAD"),
                "head": git(repo, "rev-parse", "HEAD"),
                "status": git(repo, "--no-optional-locks", "status", "--porcelain=v1", "--untracked-files=all")}
    if current:
        require((original["branch"], original["head"]) == (starting_branch, starting_head) and
                not original["status"], "Current checkout changed during initialization")
    try:
        workspace.mkdir(parents=True, exist_ok=False)
    except PermissionError as error:
        raise ValueError(f"Write access to required feature workspace denied: {workspace}. {error}") from error
    for name in ("specs", "reports", "decisions", "checkpoints", "tasks", "reviews"):
        (workspace / name).mkdir()
    if current:
        (workspace / "integrations").mkdir()
    (workspace / "ticket.md").write_bytes(ticket_bytes)
    (workspace / "specs/0001.md").write_bytes(spec_bytes)
    state = dict(schema_version=ISOLATED_SCHEMA, library_version=VERSION, feature_id=feature_id,
                 repo=str(repo), original=original, checkout_mode=checkout_mode, feature_branch=branch,
                 feature_worktree=str(workspace / "feature"), base_commit=commit,
                 integrated_head=commit,
                 ticket_sha256=digest(workspace / "ticket.md"), spec_revision=1,
                 spec_sha256=digest(workspace / "specs/0001.md"),
                 spec_approval=dict(approved, revision=1, sha256=digest(workspace / "specs/0001.md")),
                 tasks={}, gates={}, integration=None, pr=None,
                 cleanup_authorization=None, lifecycle="active", merge=None,
                 resources={}, cleanup=None, generation=0)
    state["resources"]["feature"] = dict(kind="worktree", path=state["feature_worktree"],
        branch=branch, owner=feature_id, purpose="feature", task_id=None, status="creating")
    if current:
        state.update(schema_version=SCHEMA, checkout=identity,
                     workspace=str(workspace), feature_worktree=str(repo))
        state["resources"]["feature"].update(kind="feature_branch", path=str(repo))
        with workspace_lock(workspace, "initialization", "planner"):
            atomic_json(workspace / "checkpoints/initialization.json", state)
            return finish_current_setup(workspace, state)
    atomic_json(workspace / "checkpoints/initialization.json", state)
    new_worktree(repo, workspace / "feature", branch, commit)
    state["resources"]["feature"]["status"] = "present"
    atomic_json(workspace / "state.json", state)
    return state


class Workspace:
    def __init__(self, path, actor, role):
        self.path = Path(path).resolve()
        self.actor, self.role = actor, role
        self.purge_request = None
        require(bool(actor), "Actor identity required")

    @contextmanager
    def transaction(self):
        require(self.path == self.path.resolve(), "Linked or noncanonical feature workspace path")
        self.purge_request = None
        require(not self.purge_in_progress(), "Workspace purge pending; resume cleanup-apply")
        with workspace_lock(self.path, self.actor, self.role) as lease:
            require(not self.purge_in_progress(), "Workspace purge pending; resume cleanup-apply")
            self.state = json.loads((self.path / "state.json").read_text(encoding="utf-8"))
            require(((self.state["schema_version"] == ISOLATED_SCHEMA and not self.current_folder()) or
                     (self.state["schema_version"] == SCHEMA and self.current_folder())) and
                    self.state["library_version"].split(".")[0] == VERSION.split(".")[0],
                    "Incompatible workspace; invoke manual Library Update")
            if self.current_folder():
                require(self.state["repo"] == self.state["checkout"]["path"] and
                        checkout_identity(self.state["repo"]) == self.state["checkout"],
                        "Permanent checkout identity changed")
            require(digest(self.path / "ticket.md") == self.state["ticket_sha256"],
                    "Original ticket changed")
            require(digest(self.spec_path()) == self.state["spec_sha256"], "Specification changed")
            require(self.state["spec_approval"].get("revision") == self.state["spec_revision"] and
                    self.state["spec_approval"].get("sha256") == self.state["spec_sha256"],
                    "Approval does not match specification")
            yield self
            self.state["generation"] += 1
            atomic_json(self.path / "state.json", self.state)
            if self.purge_request:
                authorized, result = self.purge_request
                self.start_workspace_purge(authorized, result, lease)

    def current_folder(self):
        return self.state.get("checkout_mode") == "current-folder"

    def spec_path(self):
        return self.path / "specs" / ("%04d.md" % self.state["spec_revision"])

    def only(self, *roles):
        require(self.role in roles, "Operation requires role: " + ", ".join(roles))

    def feature_head(self, expected=True):
        tree = self.state["feature_worktree"]
        if self.current_folder():
            require(tree == self.state["checkout"]["path"], "Current checkout path mismatch")
            branch, head = clean_checkout(self.state["checkout"])
            require(branch == self.state["feature_branch"], "Feature checkout branch mismatch")
        else:
            require(git(tree, "symbolic-ref", "--short", "HEAD") == self.state["feature_branch"],
                    "Feature worktree branch mismatch")
            require(not git(tree, "status", "--porcelain"), "Feature worktree must be clean")
            head = git(tree, "rev-parse", "HEAD")
        if expected:
            require(head == self.state["integrated_head"], "Unexpected/stale feature HEAD; reconcile Git evidence")
        return head

    def invalidate(self):
        self.state["gates"] = {}

    def add_task(self, task_id, depends_on, scope, acceptance_ids, tests):
        self.only("planner", "orchestrator")
        require(self.state["lifecycle"] in ("active", "published"), "Feature already merged")
        identifier(task_id)
        require(task_id not in self.state["tasks"], "Task already exists")
        require(scope and acceptance_ids and tests, "Scope, acceptance IDs and tests required")
        require(isinstance(tests, list) and all(isinstance(c, list) and c and
                all(isinstance(a, str) for a in c) for c in tests), "Tests must be argument arrays")
        require(len(depends_on) == len(set(depends_on)), "Duplicate dependencies")
        require(all(d in self.state["tasks"] for d in depends_on),
                "Add dependencies first; missing dependencies/cycles rejected")
        self.state["tasks"][task_id] = dict(status="pending", depends_on=depends_on,
            scope=scope, acceptance_ids=acceptance_ids, tests=tests, owner=None, branch=None,
            worktree=None, base_commit=None, head=None, review=None, integration_commit=None)

    def start_task(self, task_id, owner):
        self.only("orchestrator")
        task = self.state["tasks"][task_id]
        require(task["status"] == "pending", "Task must be pending")
        require(owner, "Implementer identity required")
        require(all(self.state["tasks"][d]["status"] == "complete" for d in task["depends_on"]),
                "Dependencies incomplete")
        head = self.feature_head()
        branch = f"task/{self.state['feature_id']}/{task_id}"
        destination = self.path / "tasks" / task_id
        require(destination.resolve() == destination, f"Linked task worktree path: {destination}")
        check_new_worktree(self.state["repo"], destination, branch)
        self.state["resources"]["task-" + task_id] = dict(kind="worktree", path=str(destination),
            branch=branch, owner=owner, purpose="task", task_id=task_id, status="creating")
        atomic_json(self.path / "state.json", self.state)
        new_worktree(self.state["repo"], destination, branch, head)
        self.state["resources"]["task-" + task_id]["status"] = "present"
        task.update(status="implementing", owner=owner, branch=branch,
                    worktree=str(destination), base_commit=head)

    def submit(self, task_id):
        self.only("orchestrator")
        task = self.state["tasks"][task_id]
        require(task["status"] == "implementing", "Task must be implementing")
        require(not git(task["worktree"], "status", "--porcelain"), "Task tree must be clean")
        require(git(task["worktree"], "symbolic-ref", "--short", "HEAD") == task["branch"],
                "Task branch mismatch")
        head = git(task["worktree"], "rev-parse", "HEAD")
        require(head != task["base_commit"], "Task has no commit")
        task.update(status="review", head=head, review=None)

    def review(self, task_id, report):
        self.only("orchestrator")
        task = self.state["tasks"][task_id]
        require(task["status"] == "review", "Task must await review")
        require(report.get("agent") and report["agent"] != task["owner"], "Independent reviewer required")
        require(report.get("head") == task["head"] and
                report.get("spec_revision") == self.state["spec_revision"], "Stale review")
        require(report.get("tests") and "findings" in report, "Review evidence required")
        require(report.get("verdict") in ("pass", "fail"), "Review verdict required")
        task["review_evidence"] = self.record_report("review-" + task_id, report)
        task["review"] = report
        task["status"] = "reviewed" if report["verdict"] == "pass" else "implementing"

    def return_task(self, task_id, reason):
        self.only("orchestrator")
        require(not self.state["integration"], "Reconcile integration before returning task")
        task = self.state["tasks"][task_id]
        require(task["status"] in ("implementing", "review", "reviewed"),
                "Only unfinished dispatched tasks can return for repair")
        require(reason, "Repair reason/evidence required")
        self.save_report("return-" + task_id, dict(agent=self.actor, reason=reason,
                         previous_head=task["head"], spec_revision=self.state["spec_revision"]))
        task.update(status="implementing", head=None, review=None)

    def save_report(self, prefix, report):
        target = self.path / "reports" / (prefix + "-" + str(self.state["generation"]) + ".json")
        require(not target.exists(), "Report exists; reconcile interrupted operation")
        atomic_json(target, report)
        return str(target)

    def record_report(self, prefix, report):
        path = Path(self.save_report(prefix, report))
        return dict(file=path.name, sha256=digest(path), generation=self.state["generation"])

    def preserved_report(self, evidence):
        name = evidence["file"]
        require(Path(name).name == name, "Unsafe worktree report path")
        path = self.cleanup_path(self.path / "reports" / name)
        require(path.is_file(), "Missing preserved worktree report")
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == evidence["sha256"], "Worktree report changed")
        return json.loads(data)

    def integrate(self, task_id, message):
        self.only("orchestrator")
        message = commit_description(message, task_id)
        require(not self.state["integration"], "Unresolved integration checkpoint; reconcile Git first")
        task = self.state["tasks"][task_id]
        require(task["status"] == "reviewed", "Independent passing review required")
        review = task["review"]
        require(review["head"] == task["head"] and review["spec_revision"] == self.state["spec_revision"],
                "Stale review")
        require(git(task["worktree"], "rev-parse", "HEAD") == task["head"] and
                not git(task["worktree"], "status", "--porcelain"), "Task changed after review")
        require(git(task["worktree"], "symbolic-ref", "--short", "HEAD") == task["branch"],
                "Task branch mismatch")
        require(all(self.state["tasks"][d]["status"] == "complete" for d in task["depends_on"]),
                "Dependencies incomplete")
        before = self.feature_head()
        tree = self.state["feature_worktree"]
        git(tree, "merge-base", "--is-ancestor", task["base_commit"], task["head"])
        git(tree, "merge-base", "--is-ancestor", task["base_commit"], before)
        intent = dict(task=task_id, source_head=task["head"], parent=before,
                      spec_revision=self.state["spec_revision"], phase="prepared")
        if self.current_folder():
            resource_id = "integration-" + str(self.state["generation"])
            require(resource_id not in self.state["resources"], "Integration resource already recorded")
            path = self.cleanup_path(self.path / "integrations" / resource_id)
            branch = "feature-integration/" + self.state["feature_id"] + "/" + resource_id
            check_new_worktree(self.state["repo"], path, branch)
            self.state["resources"][resource_id] = dict(kind="worktree", purpose="integration",
                path=str(path), branch=branch, owner=self.actor, task_id=task_id, status="creating")
            intent["resource_id"] = resource_id
            tree = str(path)
        self.state["integration"] = intent
        # Persist intent BEFORE mutation; failures intentionally leave a blocking checkpoint.
        atomic_json(self.path / "state.json", self.state)
        atomic_json(self.path / "checkpoints" / ("integration-" + str(self.state["generation"]) + ".json"), intent)
        if self.current_folder():
            new_worktree(self.state["repo"], Path(tree), branch, before)
            self.state["resources"][resource_id]["status"] = "present"
            atomic_json(self.path / "state.json", self.state)
        git(tree, "merge", "--squash", "--", task["head"])
        require(git(tree, "diff", "--cached", "--stat"), "Empty squash; investigate duplicate integration")
        expected_tree = git(tree, "write-tree")
        test_results = self.run_tests(task, tree)
        require(git(tree, "write-tree") == expected_tree and not git(tree, "diff", "--name-only") and
                not git(tree, "ls-files", "--others", "--exclude-standard"),
                "Integrated checks changed files; inspect checkpoint before repair")
        message = (message + "\n\nFeature: " + self.state["feature_id"] +
                   "\nTask: " + task_id + "\nSource-Head: " + task["head"] +
                   "\nSpec-Revision: " + str(self.state["spec_revision"]))
        intent.update(tree=expected_tree, tests=test_results)
        atomic_json(self.path / "state.json", self.state)
        git(tree, "commit", "-m", message)
        commit = git(tree, "rev-parse", "HEAD")
        require(git(tree, "rev-parse", "HEAD^") == before and
                git(tree, "rev-parse", "HEAD^{tree}") == expected_tree, "Unexpected integration commit")
        require(not git(tree, "status", "--porcelain"), "Commit left dirty feature worktree")
        if self.current_folder():
            self.record_candidate(intent, commit)
            self.apply_candidate(intent)
        return self.complete_integration(intent, commit)

    def record_candidate(self, intent, commit):
        self.verify_candidate(intent, commit)
        intent["candidate"] = commit
        resource = self.state["resources"][intent["resource_id"]]
        resource.update(status="present", integration_head=commit)
        atomic_json(self.path / "state.json", self.state)

    def apply_candidate(self, intent):
        commit = intent["candidate"]
        self.verify_candidate(intent, commit)
        head = self.feature_head(expected=False)
        if head != commit:
            require(head == intent["parent"] == self.state["integrated_head"],
                    "Unexpected/stale feature HEAD; reconcile Git evidence")
            path = self.state["feature_worktree"]
            verify_checkout_transition(path, head, commit)
            require(self.feature_head() == head, "Checkout changed before integration")
            git(path, "-c", "submodule.recurse=false",
                "merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore", "--", commit)
        require(self.feature_head(expected=False) == commit, "Cannot verify the applied integration candidate")

    def complete_integration(self, intent, commit):
        task = self.state["tasks"][intent["task"]]
        task.update(status="complete", integration_commit=commit)
        self.state["integrated_head"] = commit
        intent.update(phase="committed", commit=commit)
        task["integration_evidence"] = dict(intent)
        atomic_json(self.path / "checkpoints" / ("result-" + str(self.state["generation"]) + ".json"), intent)
        self.state["integration"] = None
        self.invalidate()
        return commit

    def run_tests(self, task, tree):
        results = []
        for command in task["tests"]:
            try:
                result = subprocess.run(command, cwd=tree, text=True, encoding="utf-8",
                                        capture_output=True, timeout=600)
            except (OSError, subprocess.TimeoutExpired) as error:
                results.append(dict(command=command, exit_code=None, error=str(error)))
                atomic_json(self.path / "checkpoints" / ("checks-" + str(self.state["generation"]) + ".json"), results)
                raise ValueError("Integrated task checks could not finish; preserve checkpoint") from error
            results.append(dict(command=command, exit_code=result.returncode,
                                stdout=result.stdout, stderr=result.stderr))
            atomic_json(self.path / "checkpoints" / ("checks-" + str(self.state["generation"]) + ".json"), results)
            require(result.returncode == 0, "Integrated task checks failed; preserve checkpoint and repair")
        return results

    def verify_candidate(self, intent, commit):
        repo = self.state["repo"]
        require(intent.get("tree") and intent.get("tests") and
                all(test["exit_code"] == 0 for test in intent["tests"]),
                "Missing prepared tree/test evidence")
        require(git(repo, "rev-parse", commit + "^") == intent["parent"] and
                git(repo, "rev-parse", commit + "^{tree}") == intent["tree"], "Ambiguous integration commit")
        message = git(repo, "log", "-1", "--format=%B", commit)
        for trailer in ("Feature: " + self.state["feature_id"], "Task: " + intent["task"],
                        "Source-Head: " + intent["source_head"], "Spec-Revision: " + str(intent["spec_revision"])):
            require(trailer in message.splitlines(), "Commit trailers mismatch")
        require(intent["spec_revision"] == self.state["spec_revision"], "Recovery spec mismatch")

    def recover_current_integration(self, intent, head):
        if not intent.get("candidate"):
            require(head == intent["parent"] == self.state["integrated_head"],
                    "Unexpected/stale feature HEAD; reconcile Git evidence")
            resource_id = intent["resource_id"]
            resource = self.state["resources"][resource_id]
            path = self.cleanup_path(resource["path"])
            ref = "refs/heads/" + resource["branch"]
            if not os.path.lexists(path) and self.cleanup_ref_head(ref) is None:
                require(resource["status"] == "creating" and not self.cleanup_branch_in_use(ref),
                        "Integration worktree disappeared")
                del self.state["resources"][resource_id]
            else:
                candidate = self.cleanup_worktree_head(path, resource["branch"])
                if candidate != intent["parent"]:
                    self.record_candidate(intent, candidate)
                else:
                    resource.update(status="present", integration_head=candidate)
            if not intent.get("candidate"):
                self.state["integration"] = None
                return {"recovered": "no-mutation", "head": head}
        self.apply_candidate(intent)
        head = self.complete_integration(intent, intent["candidate"])
        return {"recovered": "committed", "head": head}

    def recover(self):
        self.only("orchestrator")
        intent = self.state["integration"]
        require(intent, "No integration checkpoint to reconcile")
        head = self.feature_head(expected=False)
        if self.current_folder():
            return self.recover_current_integration(intent, head)
        if head == intent["parent"]:
            # Clean unchanged Git proves no pending squash or commit remains.
            self.state["integration"] = None
            return {"recovered": "no-mutation", "head": head}
        self.verify_candidate(intent, head)
        self.run_tests(self.state["tasks"][intent["task"]], self.state["feature_worktree"])
        require(self.feature_head(expected=False) == head, "Recovery checks changed feature worktree")
        self.complete_integration(intent, head)
        return {"recovered": "committed", "head": head}

    def revise(self, spec, approved, affected_tasks):
        self.only("orchestrator")
        approval(approved)
        require(not self.state["integration"], "Resolve integration before requirements change")
        require(all(t in self.state["tasks"] for t in affected_tasks), "Unknown affected task")
        # Integrated work remains historical; corrections are new dependent tasks.
        require(all(self.state["tasks"][t]["status"] != "complete" for t in affected_tasks),
                "Completed tasks require new corrective tasks, not history rewriting")
        data = Path(spec).read_bytes()
        next_revision = self.state["spec_revision"] + 1
        path = self.path / "specs" / ("%04d.md" % next_revision)
        with path.open("xb") as stream:
            stream.write(data)
        self.state.update(spec_revision=next_revision, spec_sha256=digest(path),
                          spec_approval=dict(approved, revision=next_revision, sha256=digest(path)))
        for task_id, task in self.state["tasks"].items():
            if task["status"] == "complete":
                continue
            task["review"] = None
            if task["status"] in ("review", "reviewed"):
                # Unchanged code still needs a current-revision independent review.
                task["status"] = "implementing" if task_id in affected_tasks else "review"
        self.invalidate()

    def gate(self, kind, report):
        self.only("orchestrator")
        require(kind in ("validation", "quality"), "Unknown gate")
        require(self.state["tasks"] and all(t["status"] == "complete" for t in self.state["tasks"].values()),
                "All tasks must be complete")
        require(report.get("head") == self.feature_head() and
                report.get("spec_revision") == self.state["spec_revision"], "Stale gate")
        require(report.get("agent") and report["agent"] not in
                {t["owner"] for t in self.state["tasks"].values()}, "Independent gate agent required")
        require(type(report.get("passed")) is bool and report.get("evidence"), "Gate evidence required")
        path = self.save_report(kind, report)
        self.state["gates"][kind] = dict(report, report=path)

    def pr_ready(self):
        self.only("orchestrator")
        require(not self.state["integration"], "Unresolved integration")
        require(self.state["tasks"] and all(t["status"] == "complete" for t in self.state["tasks"].values()),
                "Incomplete tasks")
        head = self.feature_head()
        for kind in ("validation", "quality"):
            gate = self.state["gates"].get(kind, {})
            require(gate.get("passed") is True and gate.get("head") == head and
                    gate.get("spec_revision") == self.state["spec_revision"], "Missing/stale " + kind + " gate")
        return {"ready": True, "head": head, "draft_only": True}

    def record_pr(self, url, head, base, evidence, merge_commit=None):
        """Record inspected service evidence; this helper never merges or polls a PR."""
        self.only("orchestrator")
        require(url and base and evidence, "PR URL, base and inspected service evidence required")
        require(head == self.state["integrated_head"], "PR head mismatch")
        require(self.state["lifecycle"] not in ("merged", "cleanup_pending", "closed"), "Already merged")
        if merge_commit:
            require(self.state["pr"] and self.state["pr"]["url"] == url and
                    self.state["pr"]["head"] == head and self.state["pr"]["base"] == base,
                    "Record matching publication first")
            repo = self.state["repo"]
            commit = git(repo, "rev-parse", "--verify", merge_commit + "^{commit}")
            git(repo, "merge-base", "--is-ancestor", commit, base)
            # Squash/rebase evidence: the merged tree must match the published tree.
            # A normal merge can instead prove source ancestry.
            ancestor = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", head, commit],
                                      capture_output=True).returncode == 0
            require(ancestor or git(repo, "rev-parse", commit + "^{tree}") ==
                    git(repo, "rev-parse", head + "^{tree}"), "Merge does not prove published contents")
            self.state["merge"] = dict(commit=commit, base=base, evidence=evidence, head=head)
            self.state["lifecycle"] = "merged"
        else:
            self.pr_ready()
            self.state["pr"] = dict(url=url, head=head, base=base, evidence=evidence)
            self.state["lifecycle"] = "published"

    def register_resource(self, resource_id, kind, owner, purpose, path=None, branch=None,
                          task_id=None, docker_id=None, track_attempt=False):
        self.only("orchestrator")
        identifier(resource_id)
        require(resource_id not in self.state["resources"], "Resource already recorded")
        require(kind in ("worktree", "directory", "container", "network") and owner and purpose,
                "Resource kind, owner and purpose required")
        require(self.state["lifecycle"] != "closed", "Feature closed")
        require((kind in ("worktree", "directory") and path and Path(path).is_absolute()) or
                (kind in ("container", "network") and docker_id and re.fullmatch(r"[a-f0-9]{64}", docker_id)),
                "Exact absolute path or full Docker ID required")
        require(purpose != "integration", "Integration worktrees are registered only by integration")
        if path and self.current_folder():
            self.protect_current_path(Path(path))
        if kind == "worktree" and self.current_folder():
            require(branch != self.state["feature_branch"], "Permanent feature branch is protected")
        if kind == "worktree" and purpose in ("task", "review"):
            worktree = Path(path)
            folder = "tasks" if purpose == "task" else "reviews"
            require(worktree.parent == self.path / folder and worktree.resolve() == worktree,
                    f"{purpose.capitalize()} worktree must be under {self.path / folder}")
        require(type(track_attempt) is bool, "track_attempt must be a boolean")
        resource = dict(kind=kind, owner=owner, purpose=purpose, path=path, branch=branch,
                        task_id=task_id, docker_id=docker_id, status="present")
        tracks_attempt = track_attempt or (kind == "worktree" and purpose in ("validation", "quality"))
        if kind == "worktree":
            self.verify_worktree_resource_path(resource, tracks_attempt)
        if tracks_attempt:
            self.start_worktree_attempt(resource_id, resource)
        self.state["resources"][resource_id] = resource

    def verify_worktree_resource_path(self, resource, needs_evidence=False):
        path = Path(resource["path"]).resolve()
        for registered in self.state["resources"].values():
            if (registered is resource or registered["kind"] != "worktree" or
                    registered["status"] == "removed"):
                continue
            evidence = any(r.get("attempt") or r.get("build_output") for r in (resource, registered))
            if needs_evidence or evidence:
                other = Path(registered["path"]).resolve()
                require(not (path.is_relative_to(other) or other.is_relative_to(path)),
                        "Worktree path overlaps a registered resource with cleanup evidence")

    def start_worktree_attempt(self, resource_id, resource):
        purpose, task_id = resource["purpose"], resource["task_id"]
        require(resource["kind"] == "worktree" and purpose in ("review", "validation", "quality"),
                "Only review, validation and quality worktrees can track an attempt")
        path = self.cleanup_path(resource["path"])
        head = self.cleanup_worktree_head(path, resource["branch"])
        if purpose == "review":
            task = self.state["tasks"][task_id]
            require(task["status"] == "review" and head == task["head"] and
                    resource["owner"] != task["owner"], "Worktree does not match the submitted review")
        else:
            require(path.relative_to(self.path).parts[0] not in
                    ("specs", "reports", "decisions", "checkpoints", "tasks", "reviews", "integrations", "planning"),
                    "Gate worktree must be separate from durable evidence and other worktree paths")
            require(task_id is None and head == self.state["integrated_head"] and
                    resource["owner"] not in {t["owner"] for t in self.state["tasks"].values()},
                    "Worktree does not match the integrated feature head or independent gate owner")
        resource["attempt"] = dict(resource_id=resource_id, purpose=purpose, owner=resource["owner"], path=resource["path"],
            branch=resource["branch"], task_id=task_id, head=head, spec_revision=self.state["spec_revision"],
            spec_sha256=self.state["spec_sha256"], report=None)

    def finish_worktree_attempt(self, resource_id, report):
        self.only("orchestrator")
        resource = self.state["resources"][resource_id]
        attempt = resource.get("attempt")
        require(resource["status"] == "present" and attempt and attempt["report"] is None,
                "No unfinished worktree attempt")
        head = self.cleanup_worktree_head(self.cleanup_path(resource["path"]), resource["branch"])
        self.verify_attempt_identity(resource, attempt, head)
        self.verify_attempt_report(attempt, report)
        attempt["report"] = self.record_report("attempt-" + resource_id, report)

    def verify_attempt_identity(self, resource, attempt, head):
        require(all(resource[k] == attempt[k] for k in ("purpose", "owner", "path", "branch", "task_id")) and
                head == attempt["head"], "Worktree attempt identity changed")
        spec = self.cleanup_path(self.path / "specs" / ("%04d.md" % attempt["spec_revision"]))
        require(spec.is_file() and digest(spec) == attempt["spec_sha256"],
                "Worktree attempt specification changed")

    def verify_attempt_report(self, attempt, report):
        require(isinstance(report, dict) and report.get("resource_id") == attempt["resource_id"] and
                report.get("agent") == attempt["owner"] and
                report.get("head") == attempt["head"] and report.get("spec_revision") == attempt["spec_revision"],
                "Report does not match the worktree attempt ID, owner, head or revision")
        if attempt["purpose"] == "review":
            require(report.get("task_id") == attempt["task_id"] and
                    report.get("verdict") in ("pass", "fail") and report.get("tests") and
                    isinstance(report.get("findings"), list), "Report does not prove the review attempt")
        else:
            require(report.get("kind") == attempt["purpose"] and type(report.get("passed")) is bool and
                    report.get("evidence"), "Report does not prove the gate attempt")

    def docker(self, *args):
        result = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8")
        require(result.returncode == 0, result.stderr.strip() or "Docker operation failed")
        return result.stdout

    def protect_current_path(self, path):
        checkout = Path(self.state["checkout"]["path"])
        path = path.resolve()
        require(not (path.is_relative_to(checkout) or checkout.is_relative_to(path)),
                "Permanent checkout is protected")

    def cleanup_path(self, value):
        raw = Path(value)
        path = raw.resolve()
        if self.current_folder():
            self.protect_current_path(path)
        require(raw.is_absolute() and path != self.path and inside(path, self.path) and
                path != Path(self.state["repo"]).resolve(), "Unsafe cleanup path")
        # Include Windows junctions and other reparse points in the link check.
        for part in (raw, *raw.parents):
            if part == self.path.parent:
                break
            require(not part.is_symlink() and not (part.exists() and
                    getattr(part.lstat(), "st_file_attributes", 0) & 0x400), "Linked cleanup path")
        return path

    def cleanup_worktree_head(self, path, branch):
        require(branch, "Worktree branch required")
        listing = git(self.state["repo"], "worktree", "list", "--porcelain", "-z")
        records = [block.split("\0") for block in listing.split("\0\0")]
        require(any(lines[0].startswith("worktree ") and Path(lines[0][9:]).resolve() == path and
                    "branch refs/heads/" + branch in lines for lines in records), "Worktree registration mismatch")
        top, common = git(path, "rev-parse", "--path-format=absolute",
                          "--show-toplevel", "--git-common-dir").splitlines()
        expected_common = git(self.state["repo"], "rev-parse", "--path-format=absolute", "--git-common-dir")
        require(Path(top).resolve() == path and Path(common).resolve() == Path(expected_common).resolve(),
                "Worktree repository mismatch")
        require(git(path, "symbolic-ref", "--short", "HEAD") == branch, "Worktree branch mismatch")
        head = git(path, "rev-parse", "HEAD")
        require(git(self.state["repo"], "rev-parse", "--verify", "refs/heads/" + branch) == head,
                "Worktree branch tip changed")
        return head

    def inspect_worktree_evidence(self, resource, head):
        purpose = resource["purpose"]
        attempt = resource.get("attempt")
        evidence = {}
        if attempt or purpose in ("validation", "quality"):
            require(attempt and attempt["report"], "Missing completed worktree attempt report")
            self.verify_attempt_identity(resource, attempt, head)
            report = self.preserved_report(attempt["report"])
            self.verify_attempt_report(attempt, report)
            evidence["attempt_report"] = attempt["report"]
        if purpose in ("validation", "quality"):
            return evidence
        if purpose == "feature":
            require(self.state["merge"] and head == self.state["merge"]["head"] and
                    resource["path"] == self.state["feature_worktree"], "Feature requires verified PR merge")
            return evidence
        if purpose == "integration":
            require(self.current_folder() and head == resource.get("integration_head") and
                    Path(resource["path"]).parent == self.path / "integrations",
                    "Integration worktree lacks reconciled evidence")
            return evidence
        require(purpose in ("task", "review"), "Unknown worktree cleanup purpose")
        task_id = resource["task_id"]
        task = self.state["tasks"][task_id]
        source_head = task["head"]
        require(task["status"] == "complete" and (head == source_head or purpose == "review" and attempt),
                "Unintegrated/changed source")
        if purpose == "task":
            require(resource["path"] == task["worktree"] and resource["branch"] == task["branch"] and
                    resource["owner"] == task["owner"], "Task resource mismatch")
        commit = task["integration_commit"]
        proof = task.get("integration_evidence", {})
        require(proof.get("source_head") == source_head and proof.get("commit") == commit and
                proof.get("tests") and all(t["exit_code"] == 0 for t in proof["tests"]) and
                git(self.state["repo"], "rev-parse", commit + "^") == proof.get("parent") and
                git(self.state["repo"], "rev-parse", commit + "^{tree}") == proof.get("tree"),
                "Missing recorded integration tree/check evidence")
        git(self.state["repo"], "merge-base", "--is-ancestor", commit, self.state["integrated_head"])
        message = git(self.state["repo"], "log", "-1", "--format=%B", commit).splitlines()
        require("Source-Head: " + source_head in message and "Task: " + task_id in message and
                "Feature: " + self.state["feature_id"] in message, "Missing squash integration evidence")
        if attempt:
            review = task.get("review")
            recorded = task.get("review_evidence")
            require(review and recorded and self.preserved_report(recorded) == review and
                    review["head"] == source_head and review["verdict"] == "pass" and
                    review["spec_revision"] == proof["spec_revision"] and
                    "Spec-Revision: " + str(proof["spec_revision"]) in message,
                    "Missing final review evidence for worktree attempt")
            require((head == source_head and report == review) or
                    (recorded["generation"] > attempt["report"]["generation"]),
                    "No later review superseded the worktree attempt")
            evidence["integrated_review"] = recorded
        return evidence

    def build_worktree_identity(self, resource_id, resource, head):
        return dict(resource_id=resource_id, head=head, **{
            key: resource[key] for key in ("path", "branch", "owner", "purpose", "task_id")
        })

    def output_directories(self, path, directories):
        require(isinstance(directories, list) and directories, "Declare worktree-relative output directories")
        roots = []
        for value in directories:
            require(isinstance(value, str) and value, "Invalid output directory path")
            relative = Path(value)
            require(not relative.anchor and relative.parts and all(
                part != ".." and part.casefold() != ".git" and ":" not in part for part in relative.parts
            ), "Unsafe output directory path")
            root = self.cleanup_path(path / relative)
            require(root.is_relative_to(path) and root != path and
                    not any(root.is_relative_to(other) or other.is_relative_to(root) for other in roots),
                    "Output directories must be distinct and inside the worktree")
            roots.append(root)
        return sorted(roots)

    def verify_output_tracked_state(self, path, roots):
        require(not git(path, "-c", "core.fsmonitor=false", "status", "--porcelain=v1",
                        "--untracked-files=no", "--ignore-submodules=none"), "Tracked or staged worktree changes")
        index = git(path, "ls-files", "-v", "-z", raw=True).split("\0")[:-1]
        require(all(entry[0] != "S" and not entry[0].islower() for entry in index),
                "Index flags can conceal tracked worktree changes")
        tracked_paths = [path / entry[2:] for entry in index]
        require(not any(tracked.is_relative_to(root) or root.is_relative_to(tracked)
                        for tracked in tracked_paths for root in roots),
                "Output directory overlaps a tracked worktree path")

    @staticmethod
    def output_file_state(info):
        return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
                info.st_size, info.st_mtime_ns, info.st_ctime_ns)

    def output_entries(self, path, roots, excluded=frozenset()):
        """Read exact contents of declared roots, including empty directories."""
        entries = {}
        pending = [root for root in roots if os.path.lexists(root)]
        while pending:
            entry = pending.pop()
            if entry in excluded:
                continue
            relative = entry.relative_to(path).as_posix()
            require(entry.name.casefold() != ".git" and ":" not in entry.name, "Unsafe output entry path")
            found = entry.lstat()
            require(not (stat.S_ISLNK(found.st_mode) or
                         getattr(found, "st_file_attributes", 0) & 0x400 or
                         os.path.ismount(entry)), "Linked output entry")
            require(found.st_ino != 0, "Output entry has no stable filesystem identity")
            identity = [found.st_dev, found.st_ino, found.st_mode]
            if stat.S_ISDIR(found.st_mode):
                verify_no_named_streams(entry, is_directory=True)
                pending.extend(entry.iterdir())
                entries[relative] = dict(kind="directory", identity=identity)
                continue
            require(stat.S_ISREG(found.st_mode) and found.st_nlink == 1, "Unsafe or linked output file")
            verify_no_named_streams(entry, is_directory=False)
            # Identify replaced files even when the replacement has the same contents.
            expected = self.output_file_state(found)
            with entry.open("rb") as stream:
                opened = self.output_file_state(os.fstat(stream.fileno()))
                # Windows can report different change times through pathname and handle APIs.
                matches = opened[:-1] == expected[:-1] if os.name == "nt" else opened == expected
                require(matches, "Output file changed during inspection")
                sha256 = hashlib.sha256()
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    sha256.update(block)
                require(self.output_file_state(os.fstat(stream.fileno())) == opened,
                        "Output file changed during inspection")
            require(self.output_file_state(entry.lstat()) == expected, "Output file changed during inspection")
            entries[relative] = dict(kind="file", identity=identity, size=found.st_size,
                                     mtime_ns=found.st_mtime_ns, ctime_ns=found.st_ctime_ns,
                                     sha256=sha256.hexdigest())
        return dict(sorted(entries.items()))

    def record_build_output(self, resource_id, directories, command):
        self.only("orchestrator")
        require(not self.state["integration"], "Recovery evidence still needed")
        require(isinstance(command, list) and command and command[0] and
                all(isinstance(arg, str) and "\0" not in arg for arg in command),
                "Build command must be a nonempty argument array")
        resource = self.state["resources"][resource_id]
        require(resource["kind"] == "worktree" and resource["status"] == "present",
                "Build evidence requires a present registered worktree")
        self.verify_worktree_resource_path(resource, needs_evidence=True)
        path = self.cleanup_path(resource["path"])
        head = self.cleanup_worktree_head(path, resource["branch"])
        roots = self.output_directories(path, directories)
        self.verify_output_tracked_state(path, roots)
        before = self.output_entries(path, roots)
        # A pre-existing file outside the snapshot could otherwise be moved into a declared root.
        self.verify_untracked_output(path, before)
        build = subprocess.run(command, cwd=path, stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
        require(build.returncode == 0, f"Build command failed with exit code {build.returncode}")
        require(self.cleanup_path(resource["path"]) == path and
                self.cleanup_worktree_head(path, resource["branch"]) == head, "Build changed the worktree identity")
        after_roots = self.output_directories(path, directories)
        require(after_roots == roots, "Build changed the output directories")
        self.verify_output_tracked_state(path, after_roots)
        after = self.output_entries(path, after_roots)
        self.verify_untracked_output(path, after)
        identity = self.build_worktree_identity(resource_id, resource, head)
        evidence = resource.get("build_output") or {}
        reports = evidence["reports"] if evidence.get("head") == head else []
        report = self.record_report("build-output-" + resource_id, dict(
            worktree=identity, directories=[root.relative_to(path).as_posix() for root in after_roots],
            before=before, after=after, command=command, exit_code=build.returncode))
        resource["build_output"] = dict(resource_id=resource_id, head=head, reports=[*reports, report])
        return report

    def build_output_inventory(self, resource, head):
        evidence = resource["build_output"]
        resource_id = evidence["resource_id"]
        require(self.state["resources"].get(resource_id) is resource and evidence["head"] == head and
                evidence["reports"], "Build evidence does not match the registered worktree tip")
        identity = self.build_worktree_identity(resource_id, resource, head)
        verified = {}
        for record in evidence["reports"]:
            report = self.preserved_report(record)
            require(report["worktree"] == identity and report["exit_code"] == 0,
                    "Build report does not match the registered worktree")
            before = {Path(name): entry for name, entry in report["before"].items()}
            before_objects = {tuple(entry["identity"][:2]): name for name, entry in before.items()}
            previous = {Path(name): entry for name, entry in verified.items()}
            verified = {}
            for name, entry in report["after"].items():
                # Both the old path and the same filesystem object can carry unknown content.
                old_path = before_objects.get(tuple(entry["identity"][:2]))
                sources = {Path(name), old_path} & before.keys()
                if all(previous.get(path) == before[path] for path in sources):
                    verified[name] = entry
        entries = report["after"]
        require(all(name in verified for name, entry in entries.items() if entry["kind"] == "file"),
                "Unknown files retained inside declared output directories")
        return dict(directories=report["directories"], entries=entries, generated=sorted(verified))

    def verify_untracked_output(self, path, entries):
        files = {Path(name) for name, entry in entries.items() if entry["kind"] == "file"}
        others = git(path, "ls-files", "--others", "-z", raw=True).split("\0")[:-1]
        require({Path(name) for name in others} == files, "Unverified untracked or ignored files retained")
        self.verify_remaining_worktree_streams(path, entries)

    def verify_remaining_worktree_streams(self, path, entries):
        if os.name != "nt":
            return
        # Output entries have already been checked, including their declared directory roots.
        checked = {path / name for name in entries}
        pending = [path]
        while pending:
            candidate = pending.pop()
            if candidate in checked:
                continue
            info = candidate.lstat()
            require(not (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) &
                         stat.FILE_ATTRIBUTE_REPARSE_POINT), "Linked Windows worktree path retained")
            directory = stat.S_ISDIR(info.st_mode)
            require(directory or stat.S_ISREG(info.st_mode), "Unsupported Windows worktree entry")
            if candidate.name.casefold() == ".git":
                require(candidate == path / ".git" and not directory, "Unexpected Git metadata in worktree")
            verify_no_named_streams(candidate, is_directory=directory)
            if directory:
                pending.extend(candidate.iterdir())

    def inspect_build_output(self, resource, path, head):
        inventory = self.build_output_inventory(resource, head)
        roots = self.output_directories(path, inventory["directories"])
        self.verify_output_tracked_state(path, roots)
        entries = self.output_entries(path, roots)
        require(entries == inventory["entries"], "Build output contents changed; record a new build")
        self.verify_untracked_output(path, entries)
        return inventory

    def inspect_resource(self, resource):
        r = dict(resource)
        require(not self.state["integration"], "Recovery evidence still needed")
        if r["kind"] in ("container", "network"):
            data = json.loads(self.docker(r["kind"], "inspect", r["docker_id"]))[0]
            labels = data.get("Config", {}).get("Labels", {}) if r["kind"] == "container" else data.get("Labels", {})
            require(data["Id"] == r["docker_id"] and labels and
                    labels.get("feature-workflow.feature") == self.state["feature_id"] and
                    labels.get("feature-workflow.owner") == r["owner"], "Docker ownership mismatch")
            require(not data.get("State", {}).get("Running") and not data.get("Containers"),
                    "Running application or shared network retained")
            return r
        path = self.cleanup_path(r["path"])
        if r["kind"] == "directory":
            require(path.is_dir() and not any(path.iterdir()), "Unknown files retained; directory must be empty")
            return r
        self.verify_worktree_resource_path(resource)
        head = self.cleanup_worktree_head(path, r["branch"])
        if r.get("build_output"):
            r["output_inventory"] = self.inspect_build_output(resource, path, head)
        else:
            require(not git(path, "status", "--porcelain", "--untracked-files=all", "--ignored"),
                    "Dirty/ignored files retained")
            self.verify_output_tracked_state(path, [])
            self.verify_remaining_worktree_streams(path, {})
        evidence = self.inspect_worktree_evidence(r, head)
        if evidence:
            r["worktree_evidence"] = evidence
        r["head"] = head
        return r

    def inspect_feature_branch(self, resource, switch_to):
        self.verify_closeout_merge()
        require(self.current_folder() and resource["branch"] == self.state["feature_branch"] and
                resource["path"] == self.state["checkout"]["path"], "Feature branch identity mismatch")
        branch = resource["branch"]
        head = self.cleanup_ref_head("refs/heads/" + branch)
        require(head == self.state["merge"]["head"], "Feature branch tip differs from the published HEAD")
        snapshot = dict(resource, head=head)
        if self.cleanup_branch_in_use("refs/heads/" + branch):
            require(switch_to, "Feature branch is in use; approve a checkout switch or switch it yourself")
            active_branch, active_head = clean_checkout(self.state["checkout"])
            require((active_branch, active_head) == (branch, head),
                    "Feature branch is in use outside the permanent checkout")
            require(git(self.state["repo"], "check-ref-format", "--branch", switch_to) == switch_to,
                    "Checkout switch requires an exact local branch name")
            require(switch_to != branch, "Checkout switch requires a different local branch")
            destination = "refs/heads/" + switch_to
            destination_head = self.cleanup_ref_head(destination)
            require(destination_head and not self.cleanup_branch_in_use(destination),
                    "Destination must be an available local branch")
            verify_checkout_transition(resource["path"], head, destination_head)
            snapshot["switch"] = dict(checkout=self.state["checkout"], branch=switch_to, head=destination_head)
        return snapshot

    def cleanup_plan(self, resource_ids=None, replaces_inventory_sha256=None, closeout=False, switch_to=None):
        self.only("orchestrator")
        require(type(closeout) is bool, "Closeout must be a boolean")
        require(switch_to is None or (self.current_folder() and closeout and isinstance(switch_to, str)
                                     and bool(switch_to)), "Checkout switch requires current-folder closeout")
        if closeout:
            require(resource_ids is None, "Closeout inventories all remaining resources")
            self.verify_closeout_merge()
            resource_ids = sorted(name for name, resource in self.state["resources"].items()
                                  if resource["status"] != "removed")
        else:
            require(resource_ids and len(resource_ids) == len(set(resource_ids)), "Unique inventory required")
        previous = self.state.get("cleanup")
        unfinished = {item["resource_id"]: (snapshot, item)
                      for snapshot, item in zip(previous["inventory"], previous["items"])
                      if item["status"] != "removed"} if previous else {}
        if unfinished:
            require(replaces_inventory_sha256 == previous["inventory_sha256"],
                    "Resume pending cleanup or identify the exact inventory to replace")
        else:
            require(replaces_inventory_sha256 is None, "No unfinished cleanup inventory to replace")

        inventory, items, deferred = [], [], {}
        for resource_id in resource_ids:
            resource = self.state["resources"][resource_id]
            require(resource["status"] == "present", "Cleanup requires a present registered resource")
            snapshot, item = unfinished.get(resource_id, (None, None))
            if resource["kind"] == "feature_branch":
                require(closeout, "Feature branch requires verified closeout")
                if item and item["status"] == "removing":
                    require(switch_to is None or snapshot.get("switch", {}).get("branch") == switch_to,
                            "Resume the approved checkout switch and deletion before changing the destination")
                    inventory.append(snapshot)
                    items.append(item)
                    continue
                try:
                    inventory.append(dict(resource_id=resource_id,
                                          **self.inspect_feature_branch(resource, switch_to)))
                except (ValueError, OSError) as error:
                    deferred[resource_id] = str(error)
                    continue
            elif item and item["status"] == "removing":
                require(resource["kind"] == "worktree",
                        "Resume interrupted directory or Docker removal before replacing it")
                try:
                    self.verify_removing_worktree(snapshot, item, resource)
                    inventory.append(snapshot)
                    items.append(item)
                    continue
                except (ValueError, OSError):
                    # A refreshed plan may include a still present and reverified checkout.
                    # Never abandon the published preservation ref or a missing checkout.
                    quarantine = self.output_quarantine_path(item, missing_ok=True)
                    require(quarantine is None or not any(quarantine.iterdir()),
                            "Reconcile quarantined output before replacing its inventory")
                    path = self.cleanup_path(resource["path"])
                    require(path.is_dir(), "Reconcile the interrupted worktree before replacing its inventory")
                    refreshed = self.inspect_resource(resource)
                    require(refreshed["head"] == snapshot["head"] and
                            self.cleanup_ref_head(self.recovery_ref(resource_id)) == snapshot["head"],
                            "Cannot replace a cleanup inventory with different preservation evidence")
                    inventory.append(dict(resource_id=resource_id, **refreshed))
            else:
                try:
                    inventory.append(dict(resource_id=resource_id, **self.inspect_resource(resource)))
                except (ValueError, OSError) as error:
                    if not (closeout and self.current_folder() and resource["purpose"] == "integration"):
                        raise
                    deferred[resource_id] = str(error)
                    continue
            items.append(dict(resource_id=resource_id, status="pending"))
        if closeout and not deferred:
            removal_heads = {snapshot["resource_id"]: snapshot["head"]
                              for snapshot in inventory if snapshot["kind"] in RECOVERABLE_KINDS}
            resources = self.state["resources"]
            legacy = {name for name, resource in resources.items()
                      if resource["kind"] == "worktree" and resource["status"] == "removed" and
                      not resource.get("recovery_head")}
            legacy_heads = self.legacy_recovery_heads(legacy)
            for name, resource in sorted(resources.items()):
                if resource["kind"] not in RECOVERABLE_KINDS or resource.get("recovery_retired"):
                    continue
                head = removal_heads.get(name) or legacy_heads.get(name) or resource["recovery_head"]
                if name in legacy_heads:
                    resource["recovery_head"] = head
                recovery_id = "recovery:" + name
                snapshot = dict(resource_id=recovery_id, kind="recovery_ref", worktree_id=name,
                                ref=self.recovery_ref(name), head=head,
                                reachable_from_merge=self.closeout_ancestor(head, self.state["merge"]["commit"]))
                old_snapshot, item = unfinished.get(recovery_id, (None, None))
                current = self.cleanup_ref_head(snapshot["ref"])
                may_be_missing = name in removal_heads or (item and item["status"] == "removing")
                require(current is not None or may_be_missing, "Recovery ref is missing: " + snapshot["ref"])
                require(current is None or current == head, "Recovery ref changed: " + snapshot["ref"])
                if item:
                    require(snapshot == old_snapshot, "Recovery inventory changed for " + name)
                inventory.append(snapshot)
                items.append(item or dict(resource_id=recovery_id, status="pending"))
        if closeout and not deferred:
            if previous:
                self.archive_cleanup_inventory(previous)
            inventory.append(self.inspect_workspace_purge(items))
            items.append(dict(resource_id=PURGE_ID, status="pending"))
        if not inventory:
            require(all(item["status"] != "removing" for _, item in unfinished.values()),
                    "Resume partially removed resources before deferring cleanup")
            require(deferred, "No registered resources or recovery refs left to remove")
            self.state["lifecycle"] = "cleanup_pending"
            if previous:
                self.archive_cleanup_inventory(previous)
            self.state["cleanup"] = None
            self.state["cleanup_authorization"] = None
            self.state["cleanup_deferred"] = deferred
            return dict(inventory=[], items=[], inventory_sha256=None, deferred=deferred)
        inventory_ids = {entry["resource_id"] for entry in inventory}
        require(all(item["status"] != "removing" or name in inventory_ids
                    for name, (_, item) in unfinished.items()),
                "Replacement must include every partially removed resource")

        token = self.inventory_digest(inventory)
        if previous:
            if unfinished:
                require(token != previous["inventory_sha256"], "Resume unchanged cleanup with its existing approval")
            if not closeout or deferred:
                self.archive_cleanup_inventory(previous)
        self.state["cleanup"] = dict(inventory=inventory, inventory_sha256=token, items=items)
        if self.current_folder():
            self.state["cleanup_deferred"] = deferred
        self.state["cleanup_authorization"] = None
        if closeout:
            self.state["lifecycle"] = "cleanup_pending"
        plan = self.state["cleanup"]
        return dict(plan, deferred=deferred) if self.current_folder() else plan

    def verify_closeout_merge(self):
        merge = self.state["merge"]
        require(merge and not self.state["integration"], "Closeout requires a verified PR merge")
        require(self.closeout_ancestor(merge["commit"], merge["base"]),
                "Recorded merge commit is no longer reachable from the recorded base")

    def closeout_ancestor(self, commit, base):
        result = subprocess.run(["git", "-C", self.state["repo"], "merge-base", "--is-ancestor", commit, base],
                                capture_output=True, text=True, encoding="utf-8")
        require(result.returncode in (0, 1), result.stderr.strip() or "Cannot verify commit ancestry")
        return result.returncode == 0

    def feature_recovery_refs(self):
        prefix = "refs/feature-workflow/" + self.state["feature_id"] + "/"
        return set(git(self.state["repo"], "for-each-ref", "--format=%(refname)", prefix).splitlines())

    def legacy_recovery_heads(self, resource_ids):
        """Recover exact OIDs from completed, approved schema-2 cleanup inventories."""
        if not resource_ids:
            return {}
        evidence = [dict(plan=self.state["cleanup"], authorization=self.state["cleanup_authorization"])]
        reports = self.cleanup_path(self.path / "reports")
        for report in sorted(reports.glob("cleanup-inventory-*.json")):
            evidence.append(json.loads(self.cleanup_path(report).read_text(encoding="utf-8")))

        heads = {name: set() for name in sorted(resource_ids)}
        for record in evidence:
            plan, authorized = record["plan"], record["authorization"]
            if not (plan and authorized and authorized.get("feature_id") == self.state["feature_id"] and
                    authorized.get("inventory_sha256") == plan["inventory_sha256"] ==
                    self.inventory_digest(plan["inventory"])):
                continue
            approval(authorized)
            for snapshot, item in zip(plan["inventory"], plan["items"]):
                name = snapshot["resource_id"]
                if name not in heads or item["resource_id"] != name or item["status"] != "removed":
                    continue
                resource = self.state["resources"][name]
                if (snapshot["kind"] == "worktree" and snapshot["path"] == resource["path"] and
                        snapshot["branch"] == resource["branch"]):
                    heads[name].add(snapshot["head"])
        for name, recorded in heads.items():
            require(len(recorded) == 1, "Missing or ambiguous recorded recovery commit for " + name)
        return {name: recorded.pop() for name, recorded in heads.items()}

    def archive_cleanup_inventory(self, plan):
        archive = dict(plan=plan, authorization=self.state["cleanup_authorization"])
        name = "cleanup-inventory-" + str(self.state["generation"]) + ".json"
        path = self.cleanup_path(self.path / "reports" / name)
        if path.exists():
            # Retry safely if the report was saved but the transaction did not commit.
            require(json.loads(path.read_text(encoding="utf-8")) == archive,
                    "Existing cleanup history differs from the inventory being replaced")
        else:
            self.save_report("cleanup-inventory", archive)

    @staticmethod
    def inventory_digest(inventory):
        return hashlib.sha256(json.dumps(inventory, sort_keys=True).encode()).hexdigest()

    def recovery_ref(self, resource_id):
        return "refs/feature-workflow/" + self.state["feature_id"] + "/" + resource_id

    def cleanup_ref_head(self, ref):
        repo = self.state["repo"]
        git(repo, "check-ref-format", ref)
        symbolic = subprocess.run(["git", "-C", repo, "symbolic-ref", "--quiet", ref], capture_output=True)
        require(symbolic.returncode == 1, "Cannot use a symbolic or unreadable cleanup ref")
        present = subprocess.run(["git", "-C", repo, "show-ref", "--verify", "--quiet", ref], capture_output=True)
        require(present.returncode in (0, 1), "Cannot inspect cleanup ref")
        return git(repo, "rev-parse", "--verify", ref) if present.returncode == 0 else None

    def preserve_cleanup_head(self, ref, head):
        saved = self.cleanup_ref_head(ref)
        if saved is None:
            git(self.state["repo"], "update-ref", "--no-deref", ref, head, "")
            saved = self.cleanup_ref_head(ref)
        require(saved == head, "Recovery ref does not match the approved worktree head")

    @staticmethod
    def verify_inventory_resource(snapshot, resource):
        require(resource["status"] == "present" and all(
            resource.get(key) == value for key, value in snapshot.items()
            if key not in ("resource_id", "head", "worktree_evidence", "output_inventory", "switch")
        ), "Resource inventory changed")

    @staticmethod
    def output_removal_order(output):
        # Keep pre-existing empty scaffolding for normal Git worktree removal. A
        # generated ancestor of scaffolding cannot be removed separately with rmdir.
        entries = output["entries"]
        generated = set(output["generated"])
        scaffolding = set(entries) - generated
        ancestors = {parent.as_posix() for name in scaffolding for parent in Path(name).parents}
        return sorted(generated - ancestors, key=lambda name: (-len(Path(name).parts), name))

    def inspect_remaining_output(self, path, output, item):
        roots = self.output_directories(path, output["directories"])
        self.verify_output_tracked_state(path, roots)
        live = self.output_entries(path, roots)
        done = item.get("removed_output", [])
        intent = item.get("removing_output")
        order = self.output_removal_order(output)
        require(done == order[:len(done)] and
                (intent is None or order[len(done):len(done) + 1] == [intent]),
                "Invalid build output removal journal")
        removed = set(done)
        remaining = {name: entry for name, entry in output["entries"].items() if name not in removed}
        quarantine = self.output_quarantine_path(item, missing_ok=done == order)
        if quarantine is not None and self.inspect_output_quarantine(quarantine, output, intent):
            require(intent not in live, "An output path reappeared during quarantined removal")
        if intent is not None and intent not in live:
            # The process may have stopped after capturing or deleting its journaled path.
            del remaining[intent]
        require(live == remaining, "Build output contents changed; create a new approved plan")
        self.verify_untracked_output(path, live)
        return live

    def verify_removing_worktree(self, snapshot, item, resource):
        self.verify_inventory_resource(snapshot, resource)
        self.verify_worktree_resource_path(resource)
        path = self.cleanup_path(resource["path"])
        head = snapshot["head"]
        require(self.cleanup_ref_head(self.recovery_ref(item["resource_id"])) == head,
                "Missing or changed recovery ref")
        evidence = self.inspect_worktree_evidence(resource, head)
        require(evidence == snapshot.get("worktree_evidence", {}), "Worktree evidence changed")
        output = snapshot.get("output_inventory")
        if output is not None:
            require(self.build_output_inventory(resource, head) == output, "Build output evidence changed")
        if os.path.lexists(path):
            require(self.cleanup_worktree_head(path, resource["branch"]) == head, "Worktree HEAD changed")
            if output is not None:
                self.inspect_remaining_output(path, output, item)
            else:
                require(self.inspect_resource(resource) == {k: v for k, v in snapshot.items() if k != "resource_id"},
                        "Inventory changed; create a new approved plan")
        else:
            # Older schema-2 removal intents journaled before the Git command,
            # without a separate worktree phase. Nonempty output could not start.
            require(item.get("worktree_removing", not (output or {}).get("entries")),
                    "Worktree disappeared before its removal was journaled")
        return path

    def verify_quarantine_location(self, path):
        path = self.cleanup_path(path)
        for resource in self.state["resources"].values():
            if resource["kind"] == "worktree" and resource["status"] != "removed":
                other = Path(resource["path"]).resolve()
                require(not (path.is_relative_to(other) or other.is_relative_to(path)),
                        "Output quarantine overlaps a registered worktree")
        return path

    def output_quarantine_path(self, item, missing_ok=False):
        record = item.get("output_quarantine")
        if record is None:
            return None
        path = self.verify_quarantine_location(record["path"])
        require(path.parent == self.path / "checkpoints" and path.name.startswith("cleanup-output-"),
                "Invalid cleanup output quarantine")
        if missing_ok and not os.path.lexists(path):
            return None
        info = path.lstat()
        require(stat.S_ISDIR(info.st_mode) and [info.st_dev, info.st_ino, info.st_mode] == record["identity"],
                "Cleanup output quarantine changed")
        return path

    def prepare_output_quarantine(self, item):
        if "output_quarantine" not in item:
            parent = self.verify_quarantine_location(self.path / "checkpoints")
            path = Path(tempfile.mkdtemp(prefix="cleanup-output-", dir=parent))
            info = path.lstat()
            item["output_quarantine"] = dict(path=str(path), identity=[info.st_dev, info.st_ino, info.st_mode])
            atomic_json(self.path / "state.json", self.state)
        return self.output_quarantine_path(item)

    def inspect_output_quarantine(self, quarantine, output, name):
        entries = list(quarantine.iterdir())
        if not entries:
            return False
        entry = quarantine / "entry"
        require(entries == [entry] and name in output["entries"], f"Unknown contents preserved in {quarantine}")
        try:
            captured = self.output_entries(quarantine, [entry])
            expected = output["entries"][name].copy()
            if expected["kind"] == "file":
                # Linux changes ctime when the exact file moves to quarantine.
                expected.pop("ctime_ns")
                captured.get("entry", {}).pop("ctime_ns", None)
            require(captured == {"entry": expected}, "Entry differs from approved output")
        except (OSError, ValueError) as error:
            raise ValueError(f"Unapproved output preserved at {entry}: {error}") from error
        return True

    def remove_output_entry(self, path, output, name, quarantine=None):
        target = path / name
        require(self.cleanup_path(target) == target and target.is_relative_to(path), "Unsafe output removal path")
        expected = output["entries"][name]
        if quarantine is not None and self.inspect_output_quarantine(quarantine, output, name):
            require(not os.path.lexists(target), "An output path reappeared during quarantined removal")
        else:
            self.verify_output_entry(path, target, expected, output)
        if quarantine is None:
            self.remove_windows_output(target, expected)
        else:
            self.remove_posix_output(path, target, name, output, quarantine)

    def verify_output_entry(self, path, target, expected, output):
        for parent in target.parents:
            if parent == path:
                break
            approved = output["entries"].get(parent.relative_to(path).as_posix())
            if approved:
                require(self.matches_output_entry(parent.lstat(), approved), "Build output parent changed before removal")
        name = target.relative_to(path).as_posix()
        require(self.output_entries(path, [target]) == {name: expected},
                "Build output entry changed before removal")

    def remove_posix_output(self, path, target, name, output, quarantine):
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        descriptor = os.open(quarantine, flags)
        try:
            require(os.path.samestat(os.fstat(descriptor), quarantine.lstat()), "Cleanup output quarantine changed")
            if not self.inspect_output_quarantine(quarantine, output, name):
                parent = os.open(target.parent, flags)
                try:
                    opened_parent = os.fstat(parent)
                    require(opened_parent.st_dev == os.fstat(descriptor).st_dev,
                            "Output quarantine is on another filesystem; approved entry retained")
                    approved = output["entries"].get(target.parent.relative_to(path).as_posix())
                    require(self.cleanup_path(target) == target and
                            os.path.samestat(opened_parent, target.parent.lstat()) and
                            (approved is None or self.matches_output_entry(opened_parent, approved)),
                            "Build output parent changed before removal")
                    info = os.stat(target.name, dir_fd=parent, follow_symlinks=False)
                    require(self.matches_output_entry(info, output["entries"][name]),
                            "Build output entry changed before removal")
                    # Rename captures whichever object won the pathname race. Only
                    # the exact approved object can be deleted from private storage.
                    os.rename(target.name, "entry", src_dir_fd=parent, dst_dir_fd=descriptor)
                    require(self.cleanup_path(target) == target and
                            os.path.samestat(opened_parent, target.parent.lstat()),
                            f"Changed output parent; captured content preserved in {quarantine}")
                finally:
                    os.close(parent)
            require(self.inspect_output_quarantine(quarantine, output, name),
                    "Captured cleanup output is missing")
            require(not os.path.lexists(target) and os.path.samestat(os.fstat(descriptor), quarantine.lstat()),
                    f"Output path changed; captured content preserved in {quarantine}")
            operation = os.rmdir if output["entries"][name]["kind"] == "directory" else os.unlink
            operation("entry", dir_fd=descriptor)
        finally:
            os.close(descriptor)

    def remove_windows_output(self, target, expected, root=None):
        directory = expected["kind"] == "directory"
        # Pin the checked entry itself and deny competing write/delete opens.
        # FileDispositionInfo removes that handle's object, not a new path occupant.
        handle = open_windows_entry(windows_extended_path(target), FILE_DELETE | GENERIC_READ,
                                    FILE_SHARE_READ, None, OPEN_EXISTING,
                                    FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT, None)
        if handle == INVALID_STREAM_HANDLE:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except OSError:
            close_windows_entry(handle)
            raise
        try:
            info = os.fstat(descriptor)
            safe_path = (self.cleanup_path(target) == target if root is None else
                         target.is_relative_to(root) and target.resolve() == target)
            require(safe_path and self.matches_output_entry(info, expected, handle=True),
                    "Build output entry changed before removal")
            verify_no_named_streams(target, is_directory=directory)
            if not directory:
                with os.fdopen(descriptor, "rb", closefd=False) as stream:
                    sha256 = hashlib.sha256()
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        sha256.update(block)
                require(sha256.hexdigest() == expected["sha256"], "Build output entry changed before removal")
            remove = ctypes.c_ubyte(1)  # FILE_DISPOSITION_INFO.DeleteFile is a BOOLEAN.
            if not set_windows_file_info(handle, FILE_DISPOSITION_INFO_CLASS, ctypes.byref(remove), ctypes.sizeof(remove)):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            os.close(descriptor)

    @staticmethod
    def matches_output_entry(info, expected, handle=False):
        identity = [info.st_dev, info.st_ino, info.st_mode]
        if identity != expected["identity"] or getattr(info, "st_file_attributes", 0) & 0x400:
            return False
        if expected["kind"] == "directory":
            return stat.S_ISDIR(info.st_mode)
        # Windows may expose different ctime through a pathname and a handle.
        return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
                (info.st_size, info.st_mtime_ns) == (expected["size"], expected["mtime_ns"]) and
                (handle or info.st_ctime_ns == expected["ctime_ns"]))

    def output_worktree_identity(self, path, snapshot):
        # The full preflight also checks the Git worktree registration, evidence and
        # contents. Recheck checkout metadata with one Git call for each mutation.
        require(self.cleanup_path(path) == path, "Worktree path changed before output removal")
        head, branch, top, gitdir = git(path, "rev-parse", "HEAD", "--symbolic-full-name", "HEAD",
                                        "--path-format=absolute", "--show-toplevel", "--absolute-git-dir").splitlines()
        require((head, branch, Path(top).resolve()) == (snapshot["head"], "refs/heads/" + snapshot["branch"], path),
                "Worktree branch or HEAD changed before output removal")
        return Path(gitdir).resolve()

    def remove_verified_output(self, path, snapshot, item):
        output = snapshot.get("output_inventory")
        if output is None:
            return
        done = item.setdefault("removed_output", [])
        remaining = self.output_removal_order(output)[len(done):]
        if not remaining:
            return
        gitdir = self.output_worktree_identity(path, snapshot)
        quarantine = self.prepare_output_quarantine(item) if os.name != "nt" else None
        for name in remaining:
            already_journaled = item.get("removing_output") is not None
            if not already_journaled:
                item["removing_output"] = name
                atomic_json(self.path / "state.json", self.state)
            captured = quarantine is not None and self.inspect_output_quarantine(quarantine, output, name)
            if not already_journaled or os.path.lexists(path / name) or captured:
                require(self.output_worktree_identity(path, snapshot) == gitdir,
                        "Worktree Git directory changed before output removal")
                self.remove_output_entry(path, output, name, quarantine)
            require(not os.path.lexists(path / name), "Build output entry still exists after removal")
            done.append(name)
            item.pop("removing_output", None)
            atomic_json(self.path / "state.json", self.state)

    def remove_cleanup_worktree(self, snapshot, item, resource):
        repo = self.state["repo"]
        recovery = self.recovery_ref(item["resource_id"])
        if item["status"] != "removing":
            require(self.inspect_resource(resource) == {k: v for k, v in snapshot.items() if k != "resource_id"},
                    "Inventory changed; create a new approved plan")
            self.preserve_cleanup_head(recovery, snapshot["head"])
            item.update(status="removing", worktree_removing=False)
            atomic_json(self.path / "state.json", self.state)
        path = self.verify_removing_worktree(snapshot, item, resource)
        if os.path.lexists(path):
            self.remove_verified_output(path, snapshot, item)
            quarantine = self.output_quarantine_path(item, missing_ok=True)
            if quarantine is not None:
                quarantine.rmdir()
            self.verify_removing_worktree(snapshot, item, resource)
            require(os.path.lexists(path), "Worktree disappeared before its removal was journaled")
            item["worktree_removing"] = True
            atomic_json(self.path / "state.json", self.state)
            try:
                self.verify_removing_worktree(snapshot, item, resource)
            except (ValueError, OSError):
                item["worktree_removing"] = False
                raise
            git(repo, "worktree", "remove", "--", resource["path"])
        self.verify_removing_worktree(snapshot, item, resource)
        require(not os.path.lexists(path), "Worktree still exists after removal")
        self.remove_cleanup_branch(snapshot, item, recovery)

    def cleanup_branch_in_use(self, ref):
        repo = self.state["repo"]
        listing = git(repo, "worktree", "list", "--porcelain", "-z", raw=True)
        attached = {field.removeprefix("branch ") for field in listing.split("\0")
                    if field.startswith("branch ")}
        if ref in attached:
            return True

        common = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        try:
            target = (common / ref).stat()
        except (FileNotFoundError, NotADirectoryError):
            # Packed refs and reftable use exact names. After loose-ref removal,
            # a now-unresolved attachment could have used an alias of that ref.
            stored = set(git(repo, "for-each-ref", "--format=%(refname)", raw=True).split("\n"))
            target_parts = (common / ref).resolve().parts
            for name in attached - stored:
                path = common / name
                if path.is_file():
                    continue
                parts = path.resolve().parts
                # ASCII path components differing by more than case prove the
                # names distinct. Non-ASCII folding depends on the filesystem.
                if len(parts) == len(target_parts) and all(
                        a.lower() == b.lower() or not (a.isascii() and b.isascii())
                        for a, b in zip(parts, target_parts)):
                    return True
            return False

        for name in attached:
            try:
                if os.path.samestat(target, (common / name).stat()):
                    return True
            except (FileNotFoundError, NotADirectoryError):
                continue
        return False

    def commit_branch_deletion(self, ref, recovery, expected):
        # Prepare locks both refs with exact old OIDs. An uncommitted transaction
        # aborts on EOF, including when the worktree check raises.
        with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as errors:
            with subprocess.Popen(["git", "-C", self.state["repo"], "update-ref", "--stdin"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors) as process:
                def request(commands, ack):
                    try:
                        process.stdin.write(commands.encode("utf-8"))
                        process.stdin.flush()
                        result = process.stdout.readline().decode("utf-8").strip()
                    except BrokenPipeError:
                        result = ""
                    if result != ack:
                        errors.seek(0)
                        raise ValueError(errors.read().strip() or "Git did not acknowledge branch transaction")

                try:
                    request("start\n", "start: ok")
                    request(f"option no-deref\nverify {recovery} {expected}\n"
                            f"option no-deref\ndelete {ref} {expected}\nprepare\n", "prepare: ok")
                    require(not self.cleanup_branch_in_use(ref), "Branch checked out in another worktree")
                    request("commit\n", "commit: ok")
                finally:
                    try:
                        process.stdin.close()
                    except BrokenPipeError:
                        pass
                require(process.wait() == 0, "Git branch transaction failed")

    def require_branch_unused(self, ref, recovery, expected, may_restore):
        if self.cleanup_branch_in_use(ref):
            # A noncooperating Git process can attach HEAD after an occupancy
            # check. Where removal was journaled, repair an absent branch only.
            if may_restore and self.cleanup_ref_head(ref) is None:
                require(self.cleanup_ref_head(recovery) == expected, "Missing or changed recovery ref")
                git(self.state["repo"], "update-ref", "--no-deref", ref, expected, "")
                raise ValueError("Branch checked out in another worktree; restored its approved tip")
            raise ValueError("Branch checked out in another worktree")

    def remove_cleanup_branch(self, snapshot, item, recovery):
        ref = "refs/heads/" + snapshot["branch"]
        expected = snapshot["head"]
        legacy_removal = "worktree_removing" not in item
        self.require_branch_unused(ref, recovery, expected, item.get("branch_removing", legacy_removal))
        current = self.cleanup_ref_head(ref)
        if current is None:
            return
        require(current == expected, "Branch tip changed after worktree removal")
        item["branch_removing"] = True
        atomic_json(self.path / "state.json", self.state)
        self.commit_branch_deletion(ref, recovery, expected)
        self.require_branch_unused(ref, recovery, expected, may_restore=True)
        require(self.cleanup_ref_head(ref) is None, "Branch reappeared after deletion")

    def apply_feature_switch(self, snapshot, item):
        target = snapshot["switch"]
        require(target["checkout"] == self.state["checkout"], "Permanent checkout identity changed")
        source_ref = "refs/heads/" + snapshot["branch"]
        target_ref = "refs/heads/" + target["branch"]
        actual = clean_checkout(target["checkout"])
        destination = (target["branch"], target["head"])
        require(self.cleanup_ref_head(target_ref) == target["head"], "Approved destination branch changed")
        if actual != destination or not item.get("switch_started"):
            require(actual == (snapshot["branch"], snapshot["head"]),
                    "Approved checkout switch preconditions changed")
            item["switch_started"] = True
            atomic_json(self.path / "state.json", self.state)
            verify_checkout_transition(target["checkout"]["path"], actual[1], destination[1])
            require(self.cleanup_ref_head(source_ref) == snapshot["head"] and
                    self.cleanup_ref_head(target_ref) == target["head"] and
                    not self.cleanup_branch_in_use(target_ref) and clean_checkout(target["checkout"]) == actual,
                    "Approved checkout switch preconditions changed")
            git(target["checkout"]["path"], "-c", "submodule.recurse=false",
                "switch", "--no-overwrite-ignore", "--no-guess", "--", target["branch"])
            require(clean_checkout(target["checkout"]) == destination, "Cannot verify the approved checkout switch")
        item["switched"] = True
        atomic_json(self.path / "state.json", self.state)

    def remove_feature_branch(self, snapshot, item, resource):
        self.verify_closeout_merge()
        recovery = self.recovery_ref(item["resource_id"])
        if item["status"] != "removing":
            if not item.get("switch_started"):
                switch_to = snapshot.get("switch", {}).get("branch")
                require(self.inspect_feature_branch(resource, switch_to) ==
                        {key: value for key, value in snapshot.items() if key != "resource_id"},
                        "Feature branch inventory changed; create a new approved plan")
            if snapshot.get("switch") and not item.get("switched"):
                self.apply_feature_switch(snapshot, item)
            require(self.cleanup_ref_head("refs/heads/" + snapshot["branch"]) == snapshot["head"],
                    "Approved feature branch tip changed")
            self.preserve_cleanup_head(recovery, snapshot["head"])
            item.update(status="removing", branch_removing=False)
            atomic_json(self.path / "state.json", self.state)
        require(self.cleanup_ref_head(recovery) == snapshot["head"], "Feature branch recovery ref changed")
        current = self.cleanup_ref_head("refs/heads/" + snapshot["branch"])
        require(current == snapshot["head"] or (current is None and item.get("branch_removing")),
                "Feature branch changed before its deletion was journaled")
        self.remove_cleanup_branch(snapshot, item, recovery)

    def purge_journal(self):
        return self.path.with_name("." + self.path.name + ".purge.json")

    def purge_stage(self):
        return self.path.with_name("." + self.path.name + ".purge-workspace")

    def purge_journal_update(self):
        return self.path.with_name("." + self.path.name + ".purge-writing.json")

    def purge_in_progress(self):
        return any(os.path.lexists(path) for path in (self.purge_journal(), self.purge_journal_update()))

    def purge_directory_identity(self, path):
        info = path.lstat()
        require(path.resolve() == path and stat.S_ISDIR(info.st_mode) and info.st_ino and
                not getattr(info, "st_file_attributes", 0) & 0x400 and not os.path.ismount(path),
                f"Unsafe purge directory: {path}")
        verify_no_named_streams(path, is_directory=True)
        return [info.st_dev, info.st_ino, info.st_mode]

    def inspect_workspace_purge(self, items):
        state = self.state
        workspace_destination(Path(state["repo"]), state["feature_id"], self.path, closeout=True)
        root = self.purge_directory_identity(self.path)
        resources = {name: {key: resource[key] for key in ("kind", "path", "branch", "docker_id")
                            if key in resource} for name, resource in state["resources"].items()}
        excluded = {self.path / name for name in PURGE_MUTABLE}
        for resource in state["resources"].values():
            if resource["kind"] in ("worktree", "directory") and resource["status"] != "removed":
                excluded.add(self.cleanup_path(resource["path"]))
        for item in items:
            if item.get("output_quarantine"):
                quarantine = self.output_quarantine_path(item, missing_ok=True)
                if quarantine is not None:
                    excluded.add(quarantine)
        roots = list(self.path.iterdir())
        for path in roots:
            require(path in excluded or path.name in PURGE_ROOTS,
                    f"Unexpected workspace path; reconcile before purge: {path}")
        return dict(resource_id=PURGE_ID, kind="workspace_purge", path=str(self.path), identity=root,
                    entries=self.output_entries(self.path, roots, excluded),
                    mutable=sorted(PURGE_MUTABLE), journal=str(self.purge_journal()),
                    journal_update=str(self.purge_journal_update()), stage=str(self.purge_stage()),
                    resources=resources, feature_id=state["feature_id"], checkout=checkout_identity(state["repo"]),
                    merge=state["merge"], pr_url=state["pr"]["url"])

    def verify_workspace_purge(self, snapshot, items):
        found = self.inspect_workspace_purge(items)
        if found != snapshot:
            changed = sorted(name for name in found["entries"].keys() | snapshot["entries"].keys()
                             if found["entries"].get(name) != snapshot["entries"].get(name))
            raise ValueError("Workspace purge inventory changed; create a new approved plan" +
                             (": " + ", ".join(changed) if changed else ""))

    def approved_workspace_purge(self, authorized, inventory):
        self.only("orchestrator")
        approval(authorized)
        require(isinstance(inventory, list) and
                authorized.get("inventory_sha256") == self.inventory_digest(inventory),
                "Exact approved purge inventory required")
        snapshots = [entry for entry in inventory if entry["kind"] == "workspace_purge"]
        require(len(snapshots) == 1, "Approved inventory does not include a workspace purge")
        snapshot, = snapshots
        require(snapshot["path"] == str(self.path) and snapshot["journal"] == str(self.purge_journal()) and
                snapshot["stage"] == str(self.purge_stage()) and
                snapshot["journal_update"] == str(self.purge_journal_update()) and
                snapshot["feature_id"] == authorized.get("feature_id") and self.path.resolve() == self.path,
                "Purge inventory does not match the selected workspace")
        repo = snapshot["checkout"]["path"]
        require(checkout_identity(repo) == snapshot["checkout"], "Purge repository identity changed")
        workspace_destination(Path(repo), snapshot["feature_id"], self.path, closeout=True)
        return snapshot

    def verify_purge_resources_gone(self, snapshot):
        self.state = dict(repo=snapshot["checkout"]["path"], feature_id=snapshot["feature_id"],
                          merge=snapshot["merge"], integration=None)
        self.verify_closeout_merge()
        require(not self.feature_recovery_refs(), "Feature recovery refs remain")
        for resource in snapshot["resources"].values():
            self.verify_removed_resource(resource)
        listing = git(self.state["repo"], "worktree", "list", "--porcelain", "-z")
        for record in listing.split("\0\0"):
            if record.startswith("worktree "):
                path = Path(record.split("\0", 1)[0][9:]).resolve()
                require(all(not (path.is_relative_to(root) or root.is_relative_to(path))
                            for root in (self.path, self.purge_stage())),
                        f"Git worktree overlaps a purge path: {path}")

    def start_workspace_purge(self, authorized, result, lease):
        plan = self.state["cleanup"]
        inventory = plan["inventory"]
        snapshot = self.approved_workspace_purge(authorized, inventory)
        self.verify_workspace_purge(snapshot, plan["items"])
        require(not self.purge_in_progress() and not os.path.lexists(self.purge_stage()),
                "A purge staging path or journal already exists; inspect before retrying")
        mutable = self.output_entries(self.path, [self.path / name for name in PURGE_MUTABLE])
        require(set(mutable) == PURGE_MUTABLE and all(entry["kind"] == "file" for entry in mutable.values()),
                "Workflow state or lock is missing or unsafe")
        self.verify_purge_resources_gone(snapshot)
        journal = dict(inventory=inventory, authorized=authorized, mutable=mutable, staged=False, result=result)
        self.write_purge_journal(journal)
        self.stage_workspace(snapshot, journal, lease)
        result.update(self.finish_workspace_purge(snapshot, journal))

    def stage_workspace(self, snapshot, journal, lease):
        stage = self.purge_stage()
        require(not os.path.lexists(stage) and not journal["staged"], "Purge stage already in use")
        require(self.purge_directory_identity(self.path) == snapshot["identity"] and
                self.output_entries(self.path, self.path.iterdir()) ==
                dict(snapshot["entries"], **journal["mutable"]), "Workspace changed before staging")
        # The workspace lock moves with the original directory. Once staged,
        # only the journaled purge may remove it.
        try:
            self.path.rename(stage)
        finally:
            lease["moved"] = os.path.lexists(stage) and not os.path.lexists(self.path / ".workflow.lock")

    def finish_workspace_purge(self, snapshot, journal):
        stage = self.purge_stage()
        require(not os.path.lexists(self.path), "Workspace still present after staging")
        self.verify_purge_resources_gone(snapshot)
        if os.path.lexists(stage):
            require(self.purge_directory_identity(stage) == snapshot["identity"], "Staged workspace identity changed")
            expected = dict(snapshot["entries"], **journal["mutable"])
            found = self.output_entries(stage, stage.iterdir())
            require(all(expected.get(name) == entry for name, entry in found.items()) and
                    (journal["staged"] or found == expected),
                    f"Staged workspace contents changed; retained at {stage}")
            if not journal["staged"]:
                journal["staged"] = True  # Persist intent for every approved entry before deleting any.
                self.write_purge_journal(journal)
            for name in sorted(found, key=lambda relative: (-len(Path(relative).parts), relative)):
                target = stage / name
                require(target.resolve() == target and target.is_relative_to(stage),
                        f"Unsafe staged workspace path: {target}")
                self.verify_output_entry(stage, target, found[name], {"entries": expected})
                if os.name == "nt":
                    self.remove_windows_output(target, found[name], root=stage)
                elif found[name]["kind"] == "directory":
                    target.rmdir()
                else:
                    target.unlink()
            require(self.purge_directory_identity(stage) == snapshot["identity"], "Staged workspace identity changed")
            stage.rmdir()
        else:
            require(journal["staged"], "The workspace and staging directory disappeared before purge started")
        self.verify_purge_resources_gone(snapshot)
        require(not any(os.path.lexists(path) for path in (self.path, stage)), "A workspace purge path reappeared")
        require(not os.path.lexists(self.purge_journal_update()), "A purge journal update is pending")
        self.read_purge_journal(self.purge_journal(), expected=journal)
        self.purge_journal().unlink()
        require(not self.purge_in_progress(), "A purge journal path reappeared")
        return self.closed_purge_result(snapshot, journal["authorized"], journal["result"])

    def write_purge_journal(self, journal):
        update = self.purge_journal_update()
        with update.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(journal, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        update.replace(self.purge_journal())

    def read_purge_journal(self, path, expected=None):
        found = self.output_entries(path.parent, [path])
        require(found.get(path.name, {}).get("kind") == "file", "Unsafe or missing workspace purge journal")
        try:
            journal = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeError) as error:
            raise ValueError(f"Incomplete workspace purge journal; reconcile {path}") from error
        require(expected is None or journal == expected, "Workspace purge journal changed")
        return journal

    def resume_workspace_purge(self, authorized, inventory=None):
        self.only("orchestrator")
        update = self.purge_journal_update()
        pending_update = os.path.lexists(update)
        if not self.purge_in_progress():
            snapshot = self.approved_workspace_purge(authorized, inventory)
            self.verify_purge_resources_gone(snapshot)
            require(not self.purge_in_progress() and not any(os.path.lexists(path) for path in
                        (self.path, self.purge_stage())), "Workspace purge paths still present")
            return self.closed_purge_result(snapshot, authorized)
        journal = self.read_purge_journal(update if pending_update else self.purge_journal())
        require(authorized == journal["authorized"] and (inventory is None or inventory == journal["inventory"]),
                "Resume with the exact recorded purge approval")
        snapshot = self.approved_workspace_purge(authorized, journal["inventory"])
        if pending_update:
            update.replace(self.purge_journal())
        if os.path.lexists(self.path):
            require(not journal["staged"], "Original workspace reappeared; preserve its contents")
            # A failed move releases the original lock. A killed process leaves
            # its lock for standard owner reconciliation before resuming.
            # Reacquisition creates a new lock with a different fingerprint.
            with workspace_lock(self.path, self.actor, self.role) as lease:
                lock = self.path / ".workflow.lock"
                journal["mutable"][lock.name] = self.output_entries(self.path, [lock])[lock.name]
                self.verify_purge_resources_gone(snapshot)
                self.write_purge_journal(journal)
                self.stage_workspace(snapshot, journal, lease)
        return self.finish_workspace_purge(snapshot, journal)

    @staticmethod
    def closed_purge_result(snapshot, authorized, result=None):
        return dict(result or {}, lifecycle="closed", workspace_purged=snapshot["path"],
                    pr_url=snapshot["pr_url"], merge_commit=snapshot["merge"]["commit"],
                    inventory_sha256=authorized["inventory_sha256"], preserved=["original checkout"])

    def cleanup_apply(self, authorized, inventory=None):
        self.only("orchestrator")
        approval(authorized)
        plan = self.state["cleanup"]
        require(plan and authorized.get("feature_id") == self.state["feature_id"] and
                authorized.get("inventory_sha256") == plan["inventory_sha256"] ==
                self.inventory_digest(plan["inventory"]), "Exact inventory approval required")
        require([snapshot["resource_id"] for snapshot in plan["inventory"]] ==
                [item["resource_id"] for item in plan["items"]], "Cleanup journal does not match inventory")
        require(inventory is None or inventory == plan["inventory"], "Supplied inventory differs from approved plan")
        purge = next((entry for entry in plan["inventory"] if entry["kind"] == "workspace_purge"), None)
        recovery_items = [(snapshot, item) for snapshot, item in zip(plan["inventory"], plan["items"])
                          if snapshot["kind"] == "recovery_ref"]
        if recovery_items or purge:
            self.verify_closeout_merge()
        if purge:
            require(not os.path.lexists(self.purge_stage()), "Workspace purge staging path already exists")
            self.verify_workspace_purge(purge, plan["items"])
        self.state["cleanup_authorization"] = authorized
        if purge:
            atomic_json(self.path / "state.json", self.state)
        else:
            atomic_json(self.path / "checkpoints" / ("cleanup-" + str(self.state["generation"]) + ".json"),
                        dict(plan=plan, authorized=authorized, actor=self.actor))
        if self.state["merge"]:
            self.state["lifecycle"] = "cleanup_pending"
        for snapshot, item in zip(plan["inventory"], plan["items"]):
            if item["status"] == "removed" or snapshot["kind"] in ("recovery_ref", "workspace_purge"):
                continue
            try:
                resource = self.state["resources"][item["resource_id"]]
                self.verify_inventory_resource(snapshot, resource)
                if resource["kind"] == "worktree":
                    self.remove_cleanup_worktree(snapshot, item, resource)
                elif resource["kind"] == "feature_branch":
                    self.remove_feature_branch(snapshot, item, resource)
                else:
                    if item["status"] != "removing":
                        self.inspect_resource(resource)
                    item["status"] = "removing"
                    atomic_json(self.path / "state.json", self.state)
                    if resource["kind"] == "directory":
                        if os.path.lexists(resource["path"]):
                            self.inspect_resource(resource)
                            Path(resource["path"]).rmdir()
                    else:
                        # Failed inspection never implies absence (daemon/auth failures are blockers).
                        ids = self.docker(resource["kind"], "ls", "--no-trunc", "--quiet", *
                                          (["--all"] if resource["kind"] == "container" else [])).splitlines()
                        if resource["docker_id"] in ids:
                            self.inspect_resource(resource)
                            self.docker(resource["kind"], "rm", resource["docker_id"])
                item.update(status="removed", error=None)
                resource["status"] = "removed"
                if resource["kind"] in RECOVERABLE_KINDS:
                    resource["recovery_head"] = snapshot["head"]
                atomic_json(self.path / "state.json", self.state)
            except (ValueError, OSError, KeyError, TypeError) as error:
                item["error"] = str(error)
                atomic_json(self.path / "state.json", self.state)
        if recovery_items:
            if purge:
                self.verify_workspace_purge(purge, plan["items"])
            self.retire_recovery_refs(recovery_items)
        result = self.cleanup_status()
        if purge and not any(result[key] for key in ("blocked", "retained", "recovery_refs",
                                                    "unregistered_recovery_refs", "deferred")):
            self.purge_request = (authorized, result)
        return result

    def verify_removed_resource(self, resource):
        if resource["kind"] in ("worktree", "directory"):
            require(not os.path.lexists(resource["path"]), "Removed path reappeared; preserve new contents")
        if resource["kind"] in RECOVERABLE_KINDS:
            ref = "refs/heads/" + resource["branch"]
            require(self.cleanup_ref_head(ref) is None and not self.cleanup_branch_in_use(ref),
                    "Removed branch reappeared or is checked out")
        if resource["kind"] in ("container", "network"):
            ids = self.docker(resource["kind"], "ls", "--no-trunc", "--quiet", *
                              (["--all"] if resource["kind"] == "container" else [])).splitlines()
            require(resource["docker_id"] not in ids, "Removed Docker resource still present")

    def retire_recovery_refs(self, recovery_items):
        resources = self.state["resources"]
        # None of the preservation refs may be released while another resource
        # still needs the cleanup journal or can reappear under its old identity.
        try:
            for name, resource in resources.items():
                require(resource["status"] == "removed", "Resource cleanup still pending: " + name)
                self.verify_removed_resource(resource)
        except (ValueError, OSError) as error:
            for _, item in recovery_items:
                if item["status"] != "removed":
                    item["error"] = str(error)
            return

        for snapshot, item in recovery_items:
            if item["status"] == "removed":
                continue
            try:
                name = snapshot["worktree_id"]
                resource = resources[name]
                ref, head = snapshot["ref"], snapshot["head"]
                require(resource["kind"] in RECOVERABLE_KINDS and resource.get("recovery_head") == head and
                        ref == self.recovery_ref(name), "Recovery ref ownership or commit changed")
                actual = self.cleanup_ref_head(ref)
                require(actual == head or (actual is None and item["status"] == "removing"),
                        "Recovery ref is missing or changed: " + ref)
                if actual is not None:
                    require(ref in self.feature_recovery_refs() and not self.cleanup_branch_in_use(ref),
                            "Recovery ref spelling changed or ref is checked out: " + ref)
                    item["status"] = "removing"
                    atomic_json(self.path / "state.json", self.state)
                    git(self.state["repo"], "update-ref", "--no-deref", "-d", ref, head)
                    require(self.cleanup_ref_head(ref) is None, "Recovery ref reappeared: " + ref)
                item.update(status="removed", error=None)
                resource["recovery_retired"] = True
                atomic_json(self.path / "state.json", self.state)
            except (ValueError, OSError, KeyError) as error:
                item["error"] = str(error)
                atomic_json(self.path / "state.json", self.state)

    def cleanup_status(self):
        self.only("orchestrator")
        plan = self.state.get("cleanup") or {"items": []}
        resources = self.state["resources"]
        removed = [name for name, resource in resources.items() if resource["status"] == "removed"]
        blocked = [dict(item, recovery_ref=snapshot["ref"]) if snapshot["kind"] == "recovery_ref" else dict(item)
                   for snapshot, item in zip(plan.get("inventory", []), plan["items"])
                   if item["status"] != "removed" and snapshot["kind"] != "workspace_purge"]
        retiring = {snapshot["worktree_id"] for snapshot, item in zip(plan.get("inventory", []), plan["items"])
                    if snapshot["kind"] == "recovery_ref" and item["status"] == "removing"}
        recovery_refs, retired_recovery_refs = [], []
        for resource_id in removed[:]:
            resource = resources[resource_id]
            try:
                self.verify_removed_resource(resource)
                if resource["kind"] in RECOVERABLE_KINDS:
                    ref = self.recovery_ref(resource_id)
                    recovered = self.cleanup_ref_head(ref)
                    if resource.get("recovery_retired"):
                        require(recovered is None, "Retired recovery ref reappeared: " + ref)
                        retired_recovery_refs.append(ref)
                    elif recovered and recovered == resource.get("recovery_head", recovered):
                        recovery_refs.append(ref)
                    else:
                        require(recovered is None and resource_id in retiring,
                                "Removed worktree recovery ref is missing or changed: " + ref)
            except (ValueError, OSError) as error:
                removed.remove(resource_id)
                blocked.append(dict(resource_id=resource_id, status="verification_blocked", error=str(error)))
        for snapshot, item in zip(plan.get("inventory", []), plan["items"]):
            if snapshot["kind"] not in RECOVERABLE_KINDS or item["status"] == "removed":
                continue
            ref = self.recovery_ref(item["resource_id"])
            try:
                if self.cleanup_ref_head(ref) == snapshot["head"]:
                    recovery_refs.append(ref)
                    next(b for b in blocked if b["resource_id"] == item["resource_id"])["recovery_ref"] = ref
            except (ValueError, OSError):
                pass  # The removal result already records the operative blocker.
        blocked_ids = {item["resource_id"] for item in blocked}
        retained = [name for name, resource in resources.items()
                    if resource["status"] != "removed" and name not in blocked_ids]
        unregistered_recovery_refs = []
        if self.state["merge"]:
            registered = {self.recovery_ref(name) for name, resource in resources.items()
                          if resource["kind"] in RECOVERABLE_KINDS}
            unregistered_recovery_refs = sorted(self.feature_recovery_refs() - registered)
        lifecycle = self.state["lifecycle"]
        if lifecycle == "closed":
            lifecycle = "cleanup_pending"  # Legacy closeout retained its workspace.
        return dict(lifecycle=lifecycle, removed=removed, retained=retained, blocked=blocked,
                    resources=resources, recovery_refs=recovery_refs, retired_recovery_refs=retired_recovery_refs,
                    unregistered_recovery_refs=unregistered_recovery_refs,
                    pr_url=(self.state["pr"] or {}).get("url"),
                    merge_commit=(self.state["merge"] or {}).get("commit"),
                    inventory_sha256=plan.get("inventory_sha256"), deferred=self.state.get("cleanup_deferred", {}),
                    preserved=["original checkout", "ticket/specs/reports/decisions/checkpoints/state"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["init", "recover-init", "add-task", "start-task", "submit", "review", "return-task",
                        "integrate", "recover", "revise", "gate", "pr-ready", "record-pr", "register-resource",
                        "finish-worktree-attempt", "record-build-output", "cleanup-plan", "cleanup-apply",
                        "cleanup-status"])
    parser.add_argument("--request", required=True, help="UTF-8 JSON file of arguments, or - for stdin")
    parser.add_argument("--workspace", help="Absolute external feature workspace (except init)")
    parser.add_argument("--actor", default="", help="Unique session/agent identity")
    parser.add_argument("--role", default="", help="planner or orchestrator; role is cooperative, not authentication")
    args = parser.parse_args()
    try:
        request = json.loads(sys.stdin.buffer.read().decode("utf-8-sig")) if args.request == "-" else json.loads(
            Path(args.request).read_text(encoding="utf-8-sig"))
        if args.operation == "init":
            require(args.workspace is None, "Init derives its workspace; omit --workspace")
            require(args.role == "planner", "Initialization requires planner")
            require(args.actor, "Actor identity required")
            result = initialize(**request)
        elif args.operation == "recover-init":
            require(args.role == "planner" and args.actor and request == {},
                    "Initialization recovery requires planner, actor and empty request")
            require(args.workspace and Path(args.workspace).is_absolute(), "Absolute workspace required")
            result = recover_initialization(Path(args.workspace).resolve(), args.actor)
        else:
            require(args.workspace and Path(args.workspace).is_absolute(), "Absolute workspace required")
            workspace = Workspace(args.workspace, args.actor, args.role)
            if args.operation == "cleanup-apply" and (
                    workspace.purge_in_progress() or not os.path.lexists(workspace.path)):
                result = workspace.resume_workspace_purge(**request)
            else:
                with workspace.transaction():
                    result = getattr(workspace, args.operation.replace("-", "_"))(**request)
        print(json.dumps(result if result is not None else {"ok": True}, indent=2))
        return 0
    except (ValueError, OSError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
