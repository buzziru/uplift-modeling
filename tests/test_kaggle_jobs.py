import ast
import json
import subprocess
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from uplift import kaggle_jobs
from uplift.kaggle_jobs import (
    DATA_FILES,
    DATASET,
    MAX_MISSES,
    USER,
    Job,
    JobQueue,
    Status,
    free_slots,
    load_jobs,
    parse_status,
    parse_version,
    read_manifest,
    save_jobs,
    slot_limited,
    slug_for,
    to_pull,
    update_status,
    write_kernel,
    write_manifest,
)

SLOT_LIMITED = "Kernel push error: Maximum batch CPU session count of 5 reached."
PUSHED = "Kernel version 3 successfully pushed.  Please check"


# 기대 slug는 Kaggle에 이미 올라간 kernel id 꼴이다(data/kaggle/state.json의 slug)
@pytest.mark.parametrize(
    ("part", "slug"),
    [(None, "uplift-exp-002"), ("s_learner", "uplift-exp-002-s-learner")],
    ids=["no_part", "with_part"],
)
def test_slug_for_formats(part, slug):
    assert slug_for("EXP-002-method-compare", part) == slug


SLUG_CASES = [
    ("EXP-001", "a"),
    ("EXP-002-method-compare", "s_learner"),
    ("EXP-010-a-b", "x_y_z"),
]


@pytest.mark.parametrize(("exp", "part"), SLUG_CASES)
def test_slug_for_part_extends_base_slug(exp, part):
    assert slug_for(exp, part).startswith(slug_for(exp, None) + "-")


@pytest.mark.parametrize(("exp", "part"), SLUG_CASES)
def test_slug_for_part_has_no_underscores(exp, part):
    assert "_" not in slug_for(exp, part)


# PUSHED, SLOT_LIMITED는 kaggle kernels push가 버전과 슬롯 제한을 알리는 출력 꼴이다
@pytest.mark.parametrize(("text", "version"), [(PUSHED, 3), (SLOT_LIMITED, None)])
def test_parse_version(text, version):
    assert parse_version(text) == version


@pytest.mark.parametrize(("text", "limited"), [(SLOT_LIMITED, True), (PUSHED, False)])
def test_slot_limited(text, limited):
    assert slot_limited(text) is limited


@pytest.mark.parametrize(
    ("raw", "status"),
    [
        ("NEW_SCRIPT", "running"),
        ("QUEUED", "running"),
        ("RUNNING", "running"),
        ("COMPLETE", "complete"),
        ("ERROR", "error"),
        ("CANCEL_REQUESTED", "error"),
        ("CANCEL_ACKNOWLEDGED", "error"),
    ],
)
def test_parse_status_maps(raw, status):
    assert parse_status(f'buzziru/x has status "KernelWorkerStatus.{raw}"') == status


@pytest.mark.parametrize(
    "form",
    ["KernelWorkerStatus.COMPLETE", "COMPLETE", "complete"],
    ids=["prefixed", "bare", "lower"],
)
def test_parse_status_accepts_forms(form):
    assert parse_status(f'buzziru/x has status "{form}"') == "complete"


def test_parse_status_missing_is_none():
    assert parse_status("404 Not Found") is None


def test_parse_status_rejects_unknown():
    with pytest.raises(ValueError, match="NEW_STATE"):
        parse_status('buzziru/x has status "KernelWorkerStatus.NEW_STATE"')


@pytest.mark.parametrize(
    ("misses", "status"), [(MAX_MISSES - 1, "running"), (MAX_MISSES, "unknown")]
)
def test_update_status_unknown_after_max_misses(misses, status):
    job = Job(slug="a", exp="E", sha="s", status="running")
    for _ in range(misses):
        update_status(job, None)
    assert job.status == status


def test_update_status_success_resets_misses():
    job = Job(slug="a", exp="E", sha="s", status="running", misses=MAX_MISSES - 1)
    update_status(job, "complete")
    assert (job.status, job.misses) == ("complete", 0)


@pytest.fixture
def failing_cli(monkeypatch):
    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, stdout="from-stdout", stderr="from-stderr")

    monkeypatch.setattr(kaggle_jobs.subprocess, "run", fake_run)


def test_kaggle_raises_on_nonzero_exit(failing_cli):
    with pytest.raises(RuntimeError, match="exit 1"):
        kaggle_jobs.kaggle("kernels", "output")


def test_kaggle_unchecked_returns_both_streams(failing_cli):
    out = kaggle_jobs.kaggle("kernels", "status", check=False)
    assert "from-stdout" in out
    assert "from-stderr" in out


# 활성 작업 둘(pushed, running)을 손으로 센 값: 5 - 2, 1 - 2를 0에서 자른 값
@pytest.mark.parametrize(("limit", "free"), [(5, 3), (1, 0)])
def test_free_slots_counts_active(limit, free):
    statuses: list[Status] = ["pushed", "running", "complete", "queued", "error"]
    jobs = [Job(slug="a", exp="E", sha="s", status=s) for s in statuses]
    assert free_slots(jobs, limit=limit) == free


@pytest.mark.parametrize(
    ("statuses", "limit"),
    [([], 0), (["running"] * 7, 5), (["complete", "error", "queued"], 3)],
    ids=["no_jobs", "over_limit", "no_active"],
)
def test_free_slots_stays_within_limit(statuses, limit):
    jobs = [Job(slug="a", exp="E", sha="s", status=s) for s in statuses]
    assert 0 <= free_slots(jobs, limit=limit) <= limit


@pytest.mark.parametrize(
    ("job", "pulled"),
    [
        (Job(slug="j", exp="E", sha="s", args="--part s_learner", status="complete"), True),
        (Job(slug="j", exp="E", sha="s", args="--smoke", status="complete"), False),
        (Job(slug="j", exp="E", sha="s", status="complete", run_ids=["r1"]), False),
        (Job(slug="j", exp="E", sha="s", status="running"), False),
        (Job(slug="j", exp="E", sha="s", status="error"), False),
    ],
    ids=["full", "smoke", "pulled", "running", "failed"],
)
def test_to_pull_selects_job(job, pulled):
    assert (to_pull([job]) == [job]) is pulled


JOB = Job(
    slug="uplift-exp-002-s-learner",
    exp="EXP-002-x",
    sha="abc123",
    args='--part s_learner --note "x"',
    manifest={"train.parquet": "h1"},
)


def test_jobs_state_round_trip(tmp_path):
    save_jobs(tmp_path / "state.json", [JOB])
    assert load_jobs(tmp_path / "state.json") == [JOB]


def _entry_values(entry: Path) -> dict[str, object]:
    names = {"SHA", "EXP", "ARGS", "EXPECTED"}
    return {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in ast.parse(entry.read_text(encoding="utf-8")).body
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in names
    }


@settings(deadline=None, max_examples=15)
@given(
    sha=st.text(),
    exp=st.text(),
    args=st.text(),
    manifest=st.dictionaries(st.text(), st.text(), max_size=3),
)
def test_write_kernel_entry_carries_job_fields(sha, exp, args, manifest):
    job = Job(slug="s", exp=exp, sha=sha, args=args, manifest=manifest)
    with tempfile.TemporaryDirectory() as folder:
        write_kernel(job, Path(folder))
        values = _entry_values(Path(folder) / "entry.py")
    assert values == {"SHA": sha, "EXP": exp, "ARGS": args, "EXPECTED": manifest}


def test_write_kernel_metadata_is_private_kernel_on_dataset(tmp_path):
    write_kernel(JOB, tmp_path)
    meta = json.loads((tmp_path / "kernel-metadata.json").read_text(encoding="utf-8"))
    picked = {k: meta[k] for k in ("id", "is_private", "dataset_sources")}
    assert picked == {
        "id": f"{USER}/{JOB.slug}",
        "is_private": "true",
        "dataset_sources": [f"{USER}/{DATASET}"],
    }


@pytest.mark.parametrize(
    "contents",
    [(b"", b""), (b"a", b"b"), (b"same", b"same")],
    ids=["empty", "different", "same"],
)
def test_manifest_round_trip(tmp_path, contents):
    for file, content in zip(DATA_FILES, contents, strict=True):
        (tmp_path / file).write_bytes(content)
    written = write_manifest(tmp_path)
    assert read_manifest(tmp_path / kaggle_jobs.MANIFEST) == written


@pytest.mark.parametrize(
    ("hashes", "named"),
    [
        ({"train.parquet": "h1"}, "folds.parquet"),
        ({"train.parquet": "h1", "folds.parquet": "h2", "extra.parquet": "h3"}, "extra.parquet"),
    ],
    ids=["missing", "extra"],
)
def test_read_manifest_requires_exactly_data_files(tmp_path, hashes, named):
    (tmp_path / "manifest.json").write_text(json.dumps(hashes), encoding="utf-8")
    with pytest.raises(ValueError, match=named):
        read_manifest(tmp_path / "manifest.json")


def queued(slug: str) -> Job:
    return Job(slug=slug, exp="E", sha="s")


@pytest.fixture
def kaggle_replies(monkeypatch):
    replies: dict[str, str] = {}

    def fake_run(cmd, **kwargs):
        words = cmd[cmd.index("kaggle") + 1 :]
        return subprocess.CompletedProcess(cmd, 0, stdout=replies.get(words[1], ""), stderr="")

    monkeypatch.setattr(kaggle_jobs.subprocess, "run", fake_run)
    return replies


def fill(tmp_path: Path, jobs: list[Job]) -> list[Job]:
    return list(JobQueue(tmp_path / "state.json", jobs).fill(tmp_path))


def test_fill_marks_pushed_job_with_version(tmp_path, kaggle_replies):
    kaggle_replies["push"] = PUSHED
    jobs = [queued("a")]
    fill(tmp_path, jobs)
    assert [(j.status, j.version) for j in jobs] == [("pushed", 3)]


def test_fill_stops_and_keeps_queue_when_slots_are_taken(tmp_path, kaggle_replies):
    kaggle_replies["push"] = SLOT_LIMITED
    jobs = [queued("a"), queued("b")]
    assert (fill(tmp_path, jobs), [j.status for j in jobs]) == ([], ["queued", "queued"])


def test_fill_raises_when_version_is_unreadable(tmp_path, kaggle_replies):
    kaggle_replies["push"] = "unexpected output"
    with pytest.raises(RuntimeError, match="uplift-x"):
        fill(tmp_path, [queued("uplift-x")])


def test_fill_yields_each_push_before_a_later_failure(tmp_path, kaggle_replies):
    kaggle_replies["push"] = PUSHED
    pushes = JobQueue(tmp_path / "state.json", [queued("a"), queued("b")]).fill(tmp_path)
    first = next(pushes)
    kaggle_replies["push"] = "unexpected output"
    with pytest.raises(RuntimeError):
        next(pushes)
    assert (first.slug, first.status) == ("a", "pushed")


def test_fill_pushes_only_into_free_slots(tmp_path, kaggle_replies):
    kaggle_replies["push"] = PUSHED
    running = [Job(slug=f"r{i}", exp="E", sha="s", status="running") for i in range(4)]
    waiting = [queued("a"), queued("b")]
    fill(tmp_path, running + waiting)
    assert [j.status for j in waiting] == ["pushed", "queued"]


def test_poll_returns_only_jobs_whose_status_changed(tmp_path, kaggle_replies):
    kaggle_replies["status"] = 'x has status "KernelWorkerStatus.COMPLETE"'
    active = Job(slug="a", exp="E", sha="s", status="running")
    waiting = queued("b")
    assert JobQueue(tmp_path / "state.json", [active, waiting]).poll() == [active]


@pytest.mark.parametrize(
    ("statuses", "unfinished", "unknown"),
    [
        ([], False, False),
        (["complete", "error"], False, False),
        (["complete", "unknown"], False, True),
        (["complete", "running"], True, False),
        (["queued"], True, False),
    ],
    ids=["empty", "all_done", "done_with_unknown", "one_running", "one_queued"],
)
def test_queue_reports_unfinished_and_unknown(tmp_path, statuses, unfinished, unknown):
    queue = JobQueue(
        tmp_path / "s.json", [Job(slug="a", exp="E", sha="s", status=s) for s in statuses]
    )
    assert (queue.unfinished(), queue.has_unknown()) == (unfinished, unknown)


def test_load_or_empty_starts_empty_without_state_file(tmp_path):
    assert JobQueue.load_or_empty(tmp_path / "missing.json").jobs == []
