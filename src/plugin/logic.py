"""Read logs, compute hidden ground truth and save a candidate artifact."""
from pathlib import Path
from dataclasses import asdict
from contract import (
    BatchInput, Event, HistoryInput, HistoryOutput, JobStatus, QueryInput, QueryOutput,
    ReadOutput, ReferenceOutput, SaveInput, SaveOutput,
)
from plugin.database import query_statuses
from plugin.datasets import FIXTURES, PROPOSED_SQL, RULES
from plugin.storage import store

STATUS={'QUEUED':'queued','START':'running','ERROR':'failed','SUCCESS':'succeeded'}
UNRESOLVED = {"failed", "running", "missing"}

def _dataset(batch):
    if batch not in FIXTURES:
        raise ValueError('unknown event batch; choose retries, edge, all-good')
    data=FIXTURES[batch]
    return list(data['jobs']), [Event(**ev) for ev in data['events']]

def read_dataset(given: BatchInput, workspace: Path) -> ReadOutput:
    jobs,events=_dataset(given.batch)
    return ReadOutput(given.batch, jobs, events, RULES, FIXTURES[given.batch]["sample_job_id"], PROPOSED_SQL)


def inspect_history(given: HistoryInput, workspace: Path) -> HistoryOutput:
    jobs, events = _dataset(given.batch)
    if given.job_id not in jobs:
        raise ValueError(f"unknown job_id {given.job_id!r} in batch {given.batch!r}")
    history = sorted((e for e in events if e.job_id == given.job_id), key=lambda e: (e.timestamp, e.sequence))
    return HistoryOutput(given.batch, given.job_id, history)

def pin_reference(given: BatchInput, workspace: Path) -> ReferenceOutput:
    jobs,events=_dataset(given.batch)
    expected=[]
    for job in jobs:
        found=sorted((event for event in events if event.job_id==job),key=lambda ev:(ev.timestamp,ev.sequence))
        expected.append(JobStatus(job,STATUS[found[-1].event] if found else 'missing'))
    failed=[x.job_id for x in expected if x.status in UNRESOLVED]
    return ReferenceOutput(given.batch,jobs,events,expected,failed)

def _save(given: SaveInput, workspace: Path, sql: str | None = None) -> SaveOutput:
    if len(given.statuses) > 500 or len(given.failed) > 500:
        raise ValueError("too many jobs")
    data = asdict(given)
    if sql is not None:
        data["sql"] = sql
    path, digest = store(workspace, data)
    return SaveOutput(given.batch, path, digest, len(given.statuses))


def run_query(given: QueryInput, workspace: Path) -> QueryOutput:
    jobs, events = _dataset(given.batch)
    statuses = query_statuses(jobs, events, given.sql)
    failed = sorted({row.job_id for row in statuses if row.status in UNRESOLVED})
    receipt = _save(SaveInput(given.batch, statuses, failed), workspace, sql=given.sql)
    return QueryOutput(statuses, failed, receipt)


def save_candidate(given: SaveInput, workspace: Path) -> SaveOutput:
    _dataset(given.batch)
    return _save(given, workspace)
