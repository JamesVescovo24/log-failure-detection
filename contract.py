"""Structured event-log failure detection task and tool contracts."""
from dataclasses import dataclass
from enum import Enum
from typing import Annotated
from slimconfig import Output

class Tool(Enum):
    PIN = "pin_log_truth"
    READ = "read_job_logs"
    HISTORY = "inspect_job_history"
    QUERY = "run_job_query"
    SAVE = "save_job_statuses"

class Task(Enum):
    MAIN = "detect-failed-jobs"

@dataclass
class BatchInput(Output):
    batch: Annotated[str, "Event batch: retries, edge, or all-good"]

@dataclass
class Event(Output):
    job_id: str
    timestamp: str
    sequence: int
    event: Annotated[str, "QUEUED, START, ERROR or SUCCESS"]

@dataclass
class JobStatus(Output):
    job_id: str
    status: Annotated[str, "One of queued, running, failed, succeeded or missing"]

@dataclass
class ReadOutput(Output):
    batch: str
    jobs: list[str]
    events: list[Event]
    rules: str
    sample_job_id: str
    proposed_sql: str

@dataclass
class HistoryInput(Output):
    batch: str
    job_id: str

@dataclass
class HistoryOutput(Output):
    batch: str
    job_id: str
    events: Annotated[list[Event], "All events for this job in (timestamp, sequence) order"]

@dataclass
class ReferenceOutput(Output):
    batch: str
    jobs: list[str]
    events: list[Event]
    expected: list[JobStatus]
    failed: list[str]

@dataclass
class SaveInput(Output):
    batch: str
    statuses: Annotated[list[JobStatus], "A status for every registered job; order irrelevant"]
    failed: Annotated[list[str], "Every job with final state running, failed, or missing (order irrelevant)"]

@dataclass
class SaveOutput(Output):
    batch: str
    path: str
    digest: str
    count: int

@dataclass
class QueryInput(Output):
    batch: str
    sql: Annotated[str, "One read-only SQLite query returning columns job_id and status"]

@dataclass
class QueryOutput(Output):
    statuses: Annotated[list[JobStatus], "Every row returned by the query, including duplicates"]
    failed: list[str]
    receipt: Annotated[SaveOutput, "Submit this receipt when the rows and failed-job list are correct"]

TOOLS = {
    Tool.PIN: (BatchInput, ReferenceOutput), Tool.READ: (BatchInput, ReadOutput),
    Tool.HISTORY: (HistoryInput, HistoryOutput), Tool.QUERY: (QueryInput, QueryOutput),
    Tool.SAVE: (SaveInput, SaveOutput),
}
TASKS = {Task.MAIN: (BatchInput, SaveOutput)}
