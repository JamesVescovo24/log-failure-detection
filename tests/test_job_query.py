from collections import Counter
from dataclasses import asdict
import json
import sqlite3

import pytest

from contract import BatchInput, HistoryInput, QueryInput, SaveInput
from plugin.logic import inspect_history, pin_reference, read_dataset, run_query, save_candidate
from verifier import verify_input, verify_output, verify_task


RANKED_SQL = """WITH ranked AS (
    SELECT job_id, event, ROW_NUMBER() OVER (
        PARTITION BY job_id ORDER BY timestamp DESC, sequence DESC
    ) AS position FROM events
)
SELECT j.job_id, CASE r.event
    WHEN 'QUEUED' THEN 'queued' WHEN 'START' THEN 'running'
    WHEN 'ERROR' THEN 'failed' WHEN 'SUCCESS' THEN 'succeeded'
    ELSE 'missing' END AS status
FROM jobs AS j LEFT JOIN ranked AS r ON r.job_id = j.job_id AND r.position = 1"""


def test_max_timestamp_join_preserves_both_t_rows_and_fails(tmp_path):
    task = BatchInput("edge")
    batch = read_dataset(task, tmp_path)
    assert batch.sample_job_id == "T"
    sample = HistoryInput(task.batch, batch.sample_job_id)
    history = inspect_history(sample, tmp_path)
    assert verify_output("inspect_job_history", sample, history, tmp_path)["valid"]
    assert [(e.sequence, e.event) for e in history.events] == [(1, "START"), (7, "ERROR"), (8, "SUCCESS")]
    assert history.events[1].timestamp == history.events[2].timestamp

    query = QueryInput(task.batch, batch.proposed_sql)
    output = run_query(query, tmp_path)
    assert Counter(row.status for row in output.statuses if row.job_id == "T") == {"failed": 1, "succeeded": 1}
    assert set(output.failed) == {"S", "M", "T"}
    saved = json.loads((tmp_path / output.receipt.path).read_text())
    assert saved == {"batch": task.batch, "sql": query.sql, "statuses": [asdict(s) for s in output.statuses],
                     "failed": output.failed}
    assert verify_output("run_job_query", query, output, tmp_path)["valid"]
    ref = pin_reference(task, tmp_path)
    assert not verify_task("detect-failed-jobs", task, output.receipt, ref, tmp_path)["valid"]
    # Correcting only the failed list must still fail the one-status-per-job check.
    duplicate = save_candidate(SaveInput(task.batch, output.statuses, ["M", "S"]), tmp_path)
    assert not verify_task("detect-failed-jobs", task, duplicate, ref, tmp_path)["valid"]


@pytest.mark.parametrize(("batch", "expected", "failed"), [
    ("edge", {"T": "succeeded", "S": "failed", "Q": "queued", "M": "missing"}, {"S", "M"}),
    ("all-good", {"Y": "succeeded", "Z": "succeeded"}, set()),
    ("retries", {"A": "succeeded", "B": "failed", "C": "running", "D": "queued", "E": "running", "F": "missing"},
     {"B", "C", "E", "F"}),
])
def test_ranked_repair_agrees_with_replay_for_every_job(tmp_path, batch, expected, failed):
    task = BatchInput(batch)
    query = QueryInput(batch, RANKED_SQL)
    assert verify_input("run_job_query", query)["valid"]
    output = run_query(query, tmp_path)
    assert verify_output("run_job_query", query, output, tmp_path)["valid"]
    assert len(output.statuses) == len(expected)
    assert {row.job_id: row.status for row in output.statuses} == expected
    assert len(output.failed) == len(failed) and set(output.failed) == failed
    assert verify_task("detect-failed-jobs", task, output.receipt, pin_reference(task, tmp_path), tmp_path)["valid"]


def test_earlier_tie_does_not_invalidate_max_timestamp(tmp_path):
    task = BatchInput("all-good")
    batch = read_dataset(task, tmp_path)
    events = inspect_history(HistoryInput(task.batch, batch.sample_job_id), tmp_path).events
    assert [(e.sequence, e.event) for e in events] == [(3, "START"), (5, "ERROR"), (4, "SUCCESS")]
    assert events[0].timestamp == events[1].timestamp < events[2].timestamp
    ran = run_query(QueryInput(task.batch, batch.proposed_sql), tmp_path)
    assert [r.status for r in ran.statuses if r.job_id == "Y"] == ["succeeded"]
    assert verify_task("detect-failed-jobs", task, ran.receipt, pin_reference(task, tmp_path), tmp_path)["valid"]


def test_retry_history_includes_the_error_and_later_success(tmp_path):
    task = BatchInput("retries")
    batch = read_dataset(task, tmp_path)
    events = inspect_history(HistoryInput(task.batch, batch.sample_job_id), tmp_path).events
    assert [e.event for e in events] == ["QUEUED", "START", "ERROR", "START", "SUCCESS"]
    ran = run_query(QueryInput(task.batch, batch.proposed_sql), tmp_path)
    assert [r.status for r in ran.statuses if r.job_id == "A"] == ["succeeded"]
    assert "A" not in ran.failed
    assert verify_task("detect-failed-jobs", task, ran.receipt, pin_reference(task, tmp_path), tmp_path)["valid"]


def test_registered_job_without_events_has_empty_history(tmp_path):
    request = HistoryInput("edge", "M")
    history = inspect_history(request, tmp_path)
    assert history.events == []
    assert verify_output("inspect_job_history", request, history, tmp_path)["valid"]
    with pytest.raises(ValueError, match="unknown job_id"):
        inspect_history(HistoryInput("edge", "unknown"), tmp_path)


@pytest.mark.parametrize("sql", [
    "DELETE FROM events",
    "SELECT job_id, 'missing' AS status FROM jobs; SELECT 1",
    "SELECT job_id, sequence AS status FROM events",
])
def test_query_requires_a_single_read_only_status_query(tmp_path, sql):
    with pytest.raises((ValueError, sqlite3.DatabaseError)):
        run_query(QueryInput("edge", sql), tmp_path)
    assert not (tmp_path / "reports").exists()
