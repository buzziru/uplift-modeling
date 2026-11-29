import argparse
import json
import os
import subprocess
import time
from collections.abc import Iterable
from pathlib import Path

import duckdb

from uplift import runs
from uplift.kaggle_jobs import (
    DATASET,
    MANIFEST,
    USER,
    Job,
    JobQueue,
    kaggle,
    read_manifest,
    slug_for,
    write_manifest,
)
from uplift.train_data import from_duckdb, to_parquet

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("UPLIFT_DATA", ROOT / "data"))
STATE = DATA / "kaggle" / "state.json"


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def dataset(version_message: str | None) -> None:
    out = DATA / "kaggle" / "dataset"
    with duckdb.connect(str(DATA / "uplift.duckdb"), read_only=True) as con:
        data = from_duckdb(con)
    to_parquet(data, out)
    write_manifest(out)
    meta = {"title": DATASET, "id": f"{USER}/{DATASET}", "licenses": [{"name": "unknown"}]}
    (out / "dataset-metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print({"train_rows": len(data.frame), "fold_rows": len(data.folds)})
    if version_message:
        print(kaggle("datasets", "version", "-p", str(out), "-t", "-q", "-m", version_message))
    else:
        print(kaggle("datasets", "create", "-p", str(out), "-t", "-q"))


def check_pushable(exp: str) -> str:
    runs.require_clean([str(ROOT / "src"), str(ROOT / "experiments" / exp)])
    sha = runs.git_commit()
    if not git("branch", "-r", "--contains", sha):
        raise RuntimeError(f"{sha}가 origin에 없다. 먼저 push한다")
    design = git("show", f"{sha}:experiments/{exp}/experiment.md")
    if "## 질문" not in design or "## 설계" not in design:
        raise RuntimeError("push한 커밋의 experiment.md에 질문·설계 절이 없다")
    return sha


def log(jobs: Iterable[Job], what: str) -> None:
    for job in jobs:
        print(time.strftime("%H:%M:%S"), job.slug, what.format(job=job), flush=True)


def check_dataset() -> dict[str, str]:
    status = kaggle("datasets", "status", f"{USER}/{DATASET}").strip()
    if status != "ready":
        raise RuntimeError(f"dataset이 ready가 아니다: {status}")
    local = DATA / "kaggle" / "dataset" / MANIFEST
    if not local.exists():
        raise RuntimeError("로컬 dataset manifest가 없다. scripts/kaggle.py dataset부터")
    remote_dir = DATA / "kaggle" / "dataset-remote"
    kaggle(
        "datasets",
        "download",
        f"{USER}/{DATASET}",
        "-f",
        MANIFEST,
        "-p",
        str(remote_dir),
        "--force",
    )
    expected = read_manifest(local)
    if read_manifest(remote_dir / MANIFEST) != expected:
        raise RuntimeError("Kaggle dataset 최신 버전이 로컬 dataset과 다르다")
    return expected


def push(exp: str, parts: list[str], args: str) -> None:
    if not (ROOT / "experiments" / exp / "run.py").exists():
        raise ValueError(f"experiments/{exp}/run.py가 없다")
    sha = check_pushable(exp)
    manifest = check_dataset()
    queue = JobQueue.load_or_empty(STATE)
    for part in parts or [None]:
        extra = f"--part {part} {args}".strip() if part else args
        queue.jobs.append(
            Job(slug=slug_for(exp, part), exp=exp, sha=sha, args=extra, manifest=manifest)
        )
    log(queue.fill(DATA / "kaggle"), "v{job.version} pushed")
    queue.save()


def watch(interval: int) -> None:
    queue = JobQueue.load(STATE)
    while queue.unfinished():
        log(queue.poll(), "{job.status}")
        log(queue.fill(DATA / "kaggle"), "v{job.version} pushed")
        queue.save()
        if queue.unfinished():
            time.sleep(interval)
    for job in queue.jobs:
        print(job.slug, job.status, f"v{job.version}")
    if queue.has_unknown():
        raise SystemExit("상태를 읽지 못한 작업이 있다")


def pull(db: Path) -> None:
    queue = JobQueue.load(STATE)
    for job in queue.to_pull():
        out = DATA / "kaggle" / job.slug / "output" / f"v{job.version}"
        print(kaggle("kernels", "output", f"{USER}/{job.slug}", "-p", str(out)))
        with duckdb.connect(str(db)) as con:
            job.run_ids = runs.merge_records(con, out / "run.duckdb")
        print(job.slug, "run_ids", job.run_ids)
    queue.save()


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("dataset")
    p.add_argument("--version-message")
    p.set_defaults(func=lambda a: dataset(a.version_message))
    p = sub.add_parser("push")
    p.add_argument("exp")
    p.add_argument("--part", action="append", default=[])
    p.add_argument("--args", default="")
    p.set_defaults(func=lambda a: push(a.exp, a.part, a.args))
    p = sub.add_parser("watch")
    p.add_argument("--interval", type=int, default=60)
    p.set_defaults(func=lambda a: watch(a.interval))
    p = sub.add_parser("pull")
    p.add_argument("--db", type=Path, default=DATA / "uplift.duckdb")
    p.set_defaults(func=lambda a: pull(a.db))
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
