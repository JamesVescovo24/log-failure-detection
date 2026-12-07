"""Execute read-only SQL on one batch, preserving every returned status row."""
from contextlib import closing
from dataclasses import astuple
import sqlite3

from contract import JobStatus


def query_statuses(jobs, events, sql):
    if not isinstance(sql, str) or not sql.strip() or len(sql) > 8000:
        raise ValueError("expected a query of 1 to 8000 characters")
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE jobs (job_id TEXT PRIMARY KEY NOT NULL);
            CREATE TABLE events (
                job_id TEXT NOT NULL REFERENCES jobs, timestamp TEXT NOT NULL,
                sequence INTEGER NOT NULL UNIQUE, event TEXT NOT NULL
            );
        """)
        db.executemany("INSERT INTO jobs VALUES (?)", ((job,) for job in jobs))
        db.executemany("INSERT INTO events VALUES (?, ?, ?, ?)", (astuple(event) for event in events))
        db.execute("PRAGMA query_only = ON")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
        allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
        db.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY)
        steps = 0

        def budget_exceeded():
            nonlocal steps
            steps += 1
            return steps > 200

        db.set_progress_handler(budget_exceeded, 1000)
        cursor = db.execute(sql)
        if [column[0] for column in cursor.description or ()] != ["job_id", "status"]:
            raise ValueError("return columns job_id and status in that order")
        rows = cursor.fetchmany(501)
        if len(rows) > 500:
            raise ValueError("query returned more than 500 status rows")
        if any(not isinstance(job, str) or not isinstance(status, str) for job, status in rows):
            raise ValueError("job_id and status must both be text")
        return [JobStatus(job, status) for job, status in rows]
