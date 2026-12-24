"""Authenticate the registered Cavalcade proof before checking measured timing."""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Mapping
from email.message import Message
from pathlib import Path
from typing import IO, cast
from urllib.request import HTTPRedirectHandler, Request, build_opener

from tools.performance_policy import MAP, digest, git, object_value

FAMILY = "cavalcade-authority-comparison"
SCHEMA = "cavalcade-exact-provenance-comparison-v2"
COMPARATOR = "scripts/compare_cavalcade_full_game.py"
COMPARATOR_POLICY = "tools/performance_cavalcade_comparison.py"
REGISTRATION = {"driver": COMPARATOR, "schema": SCHEMA}
ARMS = ("base", "head")
_MAIN = "refs/heads/main"
_CI_WORKFLOW = ".github/workflows/ci.yml"
_GITHUB_API = "https://api.github.com"
_SQUASH_TOKEN = "PERFORMANCE_SQUASH_TOKEN"


def _hex(value: object, length: int) -> str:
    if (
        not isinstance(value, str)
        or len(value) != length
        or any(letter not in "0123456789abcdef" for letter in value)
    ):
        raise ValueError("Malformed Cavalcade comparison provenance digest.")
    return value


def _require_keys(value: dict[str, object], required: set[str]) -> None:
    if value.keys() != required:
        raise ValueError("Cavalcade terminal proof has unexpected or missing fields.")


def registered_hook_ids(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError("Cavalcade move-rule registry IDs must be a nonempty list.")
    hooks: list[str] = []
    for item in cast(list[object], value):
        if not isinstance(item, str) or not item or item in hooks:
            raise ValueError("Malformed or duplicate Cavalcade move-rule registry ID.")
        hooks.append(item)
    return tuple(hooks)


def workload_hook_ids(
    value: object, *, expected: dict[str, object], raw_event_hash: object
) -> tuple[str, ...]:
    """Only a registered no-provider trace can attest an empty roster registry."""
    if (
        value == []
        and expected.get("move_completion_rule_hook_ids") == []
        and _hex(raw_event_hash, 64) == expected["event_log_sha256"]
    ):
        return ()
    return registered_hook_ids(value)


def require_ordered_registry_extension(base: tuple[str, ...], head: tuple[str, ...]) -> None:
    if tuple(hook for hook in head if hook in base) != base:
        raise ValueError("Cavalcade move-rule hooks were removed, renamed, or reordered.")


def _terminal_proof(
    evidence: object, comparator_sha256: str, *, trace: dict[str, object]
) -> tuple[str, str, tuple[str, ...], str]:
    proof = object_value(evidence)
    _require_keys(proof, {"comparator_sha256", "expected", "verified"})
    if proof["comparator_sha256"] != comparator_sha256:
        raise ValueError("Cavalcade terminal proof uses a different comparator.")
    expected, verified = object_value(proof["expected"]), object_value(proof["verified"])
    _require_keys(expected, {"revision", "runtime_content_audit_sha256"})
    _require_keys(
        verified,
        {
            "schema",
            "revision",
            "runtime_content_audit_sha256",
            "full_checkpoint_sha256",
            "lifecycle_sha256",
            "gameplay_sha256",
            "raw_event_log_sha256",
            "move_rule_hook_ids",
            "native_restore_and_replay_exact",
        },
    )
    revision = _hex(expected["revision"], 40)
    audit = _hex(expected["runtime_content_audit_sha256"], 64)
    _hex(verified["full_checkpoint_sha256"], 64)
    _hex(verified["lifecycle_sha256"], 64)
    if (
        verified["schema"] != SCHEMA
        or verified["revision"] != revision
        or verified["runtime_content_audit_sha256"] != audit
        or verified["native_restore_and_replay_exact"] is not True
    ):
        raise ValueError("Cavalcade terminal evidence disagrees with its pinned proof.")
    return (
        revision,
        _hex(verified["gameplay_sha256"], 64),
        workload_hook_ids(
            verified["move_rule_hook_ids"],
            expected=trace,
            raw_event_hash=verified["raw_event_log_sha256"],
        ),
        _hex(verified["raw_event_log_sha256"], 64),
    )


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(
        self, req: Request, fp: IO[bytes], code: int, msg: str, headers: Message, newurl: str
    ) -> None:
        return None


def _github_object(path: str, token: str) -> object:
    request = Request(
        _GITHUB_API + path,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with build_opener(_NoRedirect()).open(request, timeout=10) as response:
        if response.headers.get("Link"):
            raise ValueError("GitHub squash lineage has more than one page.")
        payload = response.read(1_000_001)
    if len(payload) > 1_000_000:
        raise ValueError("GitHub squash lineage response is too large.")
    return json.loads(payload)


def _only_row(rows: object, evidence: str) -> dict[str, object]:
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError(f"GitHub squash lineage requires one {evidence}.")
    return object_value(cast(list[object], rows)[0])


def _repo_matches(value: object, slug: str, repository_id: int) -> bool:
    repo = object_value(value)
    return repo.get("full_name") == slug and repo.get("id") == repository_id


def _positive_int(value: object) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError("Invalid GitHub squash lineage identifier.")
    return value


def _tested_merge(
    slug: str, repository_id: int, token: str, *, base: str, landed: str
) -> tuple[str, str]:
    api = f"/repos/{slug}"
    pr = _only_row(_github_object(f"{api}/commits/{landed}/pulls?per_page=2", token), "merged PR")
    pr_base = object_value(pr.get("base"))
    pr_head = object_value(pr.get("head"))
    if (
        pr.get("state") != "closed"
        or not isinstance(pr.get("merged_at"), str)
        or not pr["merged_at"]
        or pr.get("merge_commit_sha") != landed
        or pr_base.get("ref") != "main"
        or pr_base.get("sha") != base
        or not _repo_matches(pr_base.get("repo"), slug, repository_id)
    ):
        raise ValueError("GitHub merged PR does not match the landed commit and push base.")
    head = _hex(pr_head.get("sha"), 40)
    head_repo = object_value(pr_head.get("repo"))
    head_repo_id = _positive_int(head_repo.get("id"))
    head_slug = head_repo.get("full_name")
    if not isinstance(head_slug, str) or not head_slug:
        raise ValueError("GitHub squash lineage lacks the PR head repository.")
    runs = object_value(
        _github_object(
            f"{api}/actions/workflows/ci.yml/runs?event=pull_request&head_sha={head}"
            "&status=success&per_page=2",
            token,
        )
    )
    rows = _inventory(runs, "workflow_runs", "run")
    if len(rows) not in (1, 2):
        raise ValueError("GitHub squash lineage requires one full run and at most one draft.")
    seen: set[int] = set()
    checkouts: set[str] = set()
    full_count = 0
    for run in rows:
        if (
            run.get("path") != _CI_WORKFLOW
            or run.get("event") != "pull_request"
            or run.get("head_sha") != head
            or run.get("status") != "completed"
            or run.get("conclusion") != "success"
            or not _repo_matches(run.get("repository"), slug, repository_id)
            or not _repo_matches(run.get("head_repository"), head_slug, head_repo_id)
        ):
            raise ValueError("GitHub CI run does not authenticate the exact PR head.")
        run_id = _positive_int(run.get("id"))
        if run_id in seen:
            raise ValueError("GitHub squash lineage contains a duplicate PR run.")
        seen.add(run_id)
        attempt = _positive_int(run.get("run_attempt"))
        path = f"{api}/actions/runs/{run_id}"
        full_count += _full_run(path, token, run_id, attempt, head)
        checkouts.add(
            _quality_checkout(path, token, run_id, attempt, repository_id, head_repo_id, head)
        )
    if full_count != 1:
        raise ValueError("GitHub squash lineage requires one full successful PR CI run.")
    if len(checkouts) != 1:
        raise ValueError("GitHub PR runs have different quality checkouts.")
    return head, checkouts.pop()


def _inventory(payload: dict[str, object], key: str, label: str) -> list[dict[str, object]]:
    entries = payload.get(key)
    count = payload.get("total_count")
    if not isinstance(entries, list) or type(count) is not int or count != len(entries):
        raise ValueError(f"GitHub squash lineage has an incomplete {label} inventory.")
    return [object_value(item) for item in cast(list[object], entries)]


def _full_run(path: str, token: str, run_id: int, attempt: int, head: str) -> bool:
    """Only an explicitly skipped draft matrix may accompany the full run."""
    jobs = object_value(_github_object(f"{path}/jobs?per_page=100", token))
    results: dict[str, str] = {}
    ids: set[int] = set()
    for job in _inventory(jobs, "jobs", "job"):
        name, conclusion = job.get("name"), job.get("conclusion")
        if (
            _positive_int(job.get("run_id")) != run_id
            or _positive_int(job.get("run_attempt")) != attempt
            or job.get("head_sha") != head
            or job.get("status") != "completed"
            or not isinstance(name, str)
            or not name
            or not isinstance(conclusion, str)
        ):
            raise ValueError("GitHub cannot authenticate the CI job against its PR run.")
        job_id = _positive_int(job.get("id"))
        if job_id in ids or name in results:
            raise ValueError("GitHub squash lineage contains a duplicate job.")
        ids.add(job_id)
        results[name] = conclusion
    evidence = {
        k: v for k, v in results.items() if k == "coverage-gate" or k.startswith("behavior-shard-")
    }
    expected = {f"behavior-shard-{n}": "success" for n in range(1, 13)}
    if evidence == {**expected, "coverage-gate": "success"}:
        return True
    if evidence == {"behavior-shard-${{ matrix.shard_id }}": "skipped", "coverage-gate": "skipped"}:
        return False
    raise ValueError("GitHub PR run lacks unambiguous behavioral evidence.")


def _quality_checkout(
    path: str,
    token: str,
    run_id: int,
    attempt: int,
    repository_id: int,
    head_repo_id: int,
    head: str,
) -> str:
    artifacts = object_value(_github_object(f"{path}/artifacts?per_page=100", token))
    rows = _inventory(artifacts, "artifacts", "artifact")
    # The existing quality-policy upload names the actual runner checkout SHA.
    names = re.compile(rf"quality-{repository_id}-{run_id}-{attempt}-([0-9a-f]{{40}})-2")
    witnesses = []
    for artifact in rows:
        name = artifact.get("name")
        match = names.fullmatch(name) if isinstance(name, str) else None
        if match is not None:
            artifact_run = object_value(artifact.get("workflow_run"))
            if artifact.get("expired") is not False or (
                artifact_run.get("id"),
                artifact_run.get("repository_id"),
                artifact_run.get("head_repository_id"),
                artifact_run.get("head_sha"),
            ) != (run_id, repository_id, head_repo_id, head):
                raise ValueError("GitHub quality artifact does not authenticate the PR CI attempt.")
            witnesses.append(match[1])
    if len(witnesses) != 1:
        raise ValueError("GitHub squash lineage requires one exact quality checkout.")
    return witnesses[0]


def _fetch_commits(root: Path, *revisions: str) -> None:
    missing = []
    for revision in revisions:
        try:
            kind = git(root, "--no-replace-objects", "cat-file", "-t", revision).strip()
        except subprocess.CalledProcessError:
            missing.append(revision)
        else:
            if kind != b"commit":
                raise ValueError("GitHub squash lineage object must be a Git commit.")
    if missing:
        git(root, "fetch", "--no-tags", "--no-recurse-submodules", "origin", *missing)
    for revision in revisions:
        if git(root, "--no-replace-objects", "cat-file", "-t", revision).strip() != b"commit":
            raise ValueError("GitHub squash lineage object must be a Git commit.")


def _commit_tree(root: Path, revision: str, *parents: str) -> str:
    git(root, "--no-replace-objects", "cat-file", "-e", f"{revision}^{{commit}}")
    raw = git(root, "--no-replace-objects", "show", "-s", "--format=%T %P", revision)
    fields = raw.decode().split()
    if len(fields) != len(parents) + 1 or tuple(fields[1:]) != parents:
        raise ValueError("GitHub squash lineage commit has unexpected parents.")
    return _hex(fields[0], 40)


def _push_subject(root: Path, base: str, measured: str, environment: Mapping[str, str]) -> None:
    slug = environment.get("GITHUB_REPOSITORY", "")
    token = environment.get(_SQUASH_TOKEN, "")
    if (
        not token
        or environment.get("GITHUB_ACTIONS") != "true"
        or environment.get("GITHUB_SERVER_URL") != "https://github.com"
        or environment.get("GITHUB_EVENT_NAME") != "push"
        or environment.get("GITHUB_REF") != _MAIN
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+", slug)
        or slug.rsplit("/", 1)[1] in {".", ".."}
    ):
        raise ValueError("Cavalcade squash handoff requires a genuine GitHub main push.")
    event_path = environment.get("GITHUB_EVENT_PATH")
    if not event_path:
        raise ValueError("GitHub squash lineage lacks the main push event.")
    event = object_value(json.loads(Path(event_path).read_bytes()))
    repository_id = _positive_int(object_value(event.get("repository")).get("id"))
    landed = _hex(environment.get("GITHUB_SHA"), 40)
    if (
        str(repository_id) != environment.get("GITHUB_REPOSITORY_ID")
        or not _repo_matches(event.get("repository"), slug, repository_id)
        or event.get("ref") != _MAIN
        or event.get("before") != base
        or event.get("after") != landed
        or any(event.get(key) is not False for key in ("created", "deleted", "forced"))
        or git(root, "rev-parse", "HEAD").decode().strip() != landed
        or git(root, "remote", "get-url", "origin").decode().strip()
        not in {f"https://github.com/{slug}", f"https://github.com/{slug}.git"}
    ):
        raise ValueError("GitHub squash lineage disagrees with the exact main push and checkout.")
    landed_tree = _commit_tree(root, landed, base)
    head, tested_merge = _tested_merge(slug, repository_id, token, base=base, landed=landed)
    _fetch_commits(root, head, tested_merge)
    if _commit_tree(root, tested_merge, base, head) != landed_tree:
        raise ValueError("GitHub tested merge and landed squash trees differ.")
    if git(root, "--no-replace-objects", "cat-file", "-t", measured).strip() != b"commit":
        raise ValueError("Cavalcade measured subject must be a Git commit.")
    git(root, "--no-replace-objects", "merge-base", "--is-ancestor", measured, head)


def budget_report(
    root: Path,
    report: dict[str, object],
    *,
    base: str,
    specification: dict[str, object],
) -> dict[str, object]:
    """Authenticate registered terminal evidence and pass the numeric inputs on."""
    before, after = (object_value(report[side]) for side in ARMS)
    base_map = object_value(json.loads(git(root, "show", f"{base}:{MAP}")))
    base_family = object_value(object_value(base_map["families"]).get(FAMILY, {}))
    registration = base_family.get("terminal_comparison")
    if registration is None:
        if any("terminal_comparison" in arm for arm in (before, after)):
            raise ValueError("The Cavalcade comparator must be registered on the comparison base.")
        return report
    if registration != REGISTRATION or specification.get("terminal_comparison") != registration:
        raise ValueError("The two revisions must use the same registered Cavalcade comparator.")
    workload_fields = ("registered_full_game_fixture", "driver", "workload_id")
    if any(
        not isinstance(base_family.get(key), str) or specification.get(key) != base_family[key]
        for key in workload_fields
    ):
        raise ValueError("The registered Cavalcade workload changed between revisions.")
    comparator_at_base = git(root, "show", f"{base}:{COMPARATOR}")
    policy_at_base = git(root, "show", f"{base}:{COMPARATOR_POLICY}")
    if (root / COMPARATOR).read_bytes() != comparator_at_base or (
        root / COMPARATOR_POLICY
    ).read_bytes() != policy_at_base:
        raise ValueError("The registered Cavalcade comparator differs between revisions.")
    digest_at_base = digest(comparator_at_base)
    if any("terminal_comparison" not in arm for arm in (before, after)):
        raise ValueError("Registered Cavalcade terminal proof is required for both arms.")
    fixture = base_family["registered_full_game_fixture"]
    workload = object_value(json.loads(git(root, "show", f"{base}:{fixture}")))
    trace = object_value(workload["expected"])
    base_revision, base_gameplay, base_hooks, base_events = _terminal_proof(
        before["terminal_comparison"], digest_at_base, trace=trace
    )
    head_revision, head_gameplay, head_hooks, _ = _terminal_proof(
        after["terminal_comparison"], digest_at_base, trace=trace
    )
    require_ordered_registry_extension(base_hooks, head_hooks)
    if base_events != object_value(workload["expected"])["event_log_sha256"]:
        raise ValueError("Cavalcade base event hash differs from the registered fixture.")
    if base_revision != base or head_revision == base or base_gameplay != head_gameplay:
        raise ValueError("Cavalcade evidence does not bind matching gameplay on exact revisions.")
    try:
        git(root, "--no-replace-objects", "merge-base", "--is-ancestor", head_revision, "HEAD")
    except subprocess.CalledProcessError:
        if not os.environ.get(_SQUASH_TOKEN):
            raise
        _push_subject(root, base, head_revision, os.environ)
    measurement_paths = (
        "src",
        "tests",
        "scripts",
        "tools",
        "contracts/schemas",
        "uv.lock",
        "pyproject.toml",
        MAP,
    )
    changed = git(
        root, "--no-replace-objects", "diff", "--name-only", head_revision, "--", *measurement_paths
    )
    if changed or git(root, "ls-files", "--others", "--exclude-standard", "--", *measurement_paths):
        raise ValueError("Cavalcade terminal evidence predates measurement input changes.")
    return {
        **report,
        "base": {key: value for key, value in before.items() if key != "terminal_comparison"},
        "head": {key: value for key, value in after.items() if key != "terminal_comparison"},
    }
