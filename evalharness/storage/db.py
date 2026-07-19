"""SQLite persistence for traces, spans, and eval results.

One database holds everything the harness produces: ``traces`` (one row per
agent invocation), ``spans`` (every LLM call, tool call, or logical step inside
a trace), ``eval_runs`` (one row per dataset sweep) and ``task_results`` (one
row per task per run, with cost/latency denormalized from the trace so the
dashboard never has to join spans for the common views).

The store is a thin synchronous wrapper; every public method opens its own
short-lived transaction, so a single ``TraceStore`` can be shared freely.
"""

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS traces (
    trace_id    TEXT PRIMARY KEY,
    agent       TEXT NOT NULL,
    task_id     TEXT,
    eval_run_id TEXT,
    started_at  REAL NOT NULL,
    ended_at    REAL,
    status      TEXT NOT NULL DEFAULT 'running',
    error       TEXT,
    metadata    TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS spans (
    span_id           TEXT PRIMARY KEY,
    trace_id          TEXT NOT NULL,
    parent_id         TEXT,
    kind              TEXT NOT NULL,
    name              TEXT NOT NULL,
    started_at        REAL NOT NULL,
    ended_at          REAL,
    latency_ms        REAL,
    status            TEXT NOT NULL DEFAULT 'ok',
    error             TEXT,
    input             TEXT,
    output            TEXT,
    model             TEXT,
    input_tokens      INTEGER,
    output_tokens     INTEGER,
    cache_read_tokens INTEGER,
    cache_write_tokens INTEGER,
    cost_usd          REAL
);
CREATE INDEX IF NOT EXISTS idx_spans_trace ON spans(trace_id, started_at);

CREATE TABLE IF NOT EXISTS eval_runs (
    run_id     TEXT PRIMARY KEY,
    dataset    TEXT NOT NULL,
    agent      TEXT NOT NULL,
    created_at REAL NOT NULL,
    metadata   TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS task_results (
    run_id        TEXT NOT NULL,
    task_id       TEXT NOT NULL,
    trace_id      TEXT,
    passed        INTEGER NOT NULL,
    score         REAL,
    checks        TEXT NOT NULL DEFAULT '[]',
    judge         TEXT,
    output        TEXT,
    error         TEXT,
    latency_ms    REAL,
    cost_usd      REAL,
    input_tokens  INTEGER,
    output_tokens INTEGER,
    PRIMARY KEY (run_id, task_id)
);
"""


def default_db_path() -> Path:
    return Path(os.environ.get("EVALHARNESS_DB", "harness.db"))


def _dumps(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, default=str)


def _loads(value: str | None) -> Any:
    if value is None:
        return None
    return json.loads(value)


class TraceStore:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else default_db_path()
        if self.path != Path(":memory:") and self.path.parent != Path():
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # -- traces ------------------------------------------------------------

    def start_trace(self, trace_id: str, agent: str, task_id: str | None = None,
                    eval_run_id: str | None = None,
                    metadata: dict | None = None,
                    started_at: float | None = None) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO traces (trace_id, agent, task_id, eval_run_id, "
                "started_at, metadata) VALUES (?, ?, ?, ?, ?, ?)",
                (trace_id, agent, task_id, eval_run_id,
                 started_at if started_at is not None else time.time(),
                 _dumps(metadata or {})))

    def end_trace(self, trace_id: str, status: str = "ok",
                  error: str | None = None,
                  ended_at: float | None = None) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE traces SET ended_at = ?, status = ?, error = ? "
                "WHERE trace_id = ?",
                (ended_at if ended_at is not None else time.time(),
                 status, error, trace_id))

    def get_trace(self, trace_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM traces WHERE trace_id = ?", (trace_id,)).fetchone()
        return self._trace_row(row) if row else None

    def list_traces(self, agent: str | None = None,
                    eval_run_id: str | None = None,
                    limit: int = 200) -> list[dict]:
        query = "SELECT * FROM traces"
        clauses, params = [], []
        if agent:
            clauses.append("agent = ?")
            params.append(agent)
        if eval_run_id:
            clauses.append("eval_run_id = ?")
            params.append(eval_run_id)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY started_at DESC LIMIT ?"
        params.append(limit)
        rows = self.conn.execute(query, params).fetchall()
        return [self._trace_row(r) for r in rows]

    @staticmethod
    def _trace_row(row: sqlite3.Row) -> dict:
        d = dict(row)
        d["metadata"] = _loads(d["metadata"]) or {}
        return d

    # -- spans -------------------------------------------------------------

    def add_span(self, span: dict) -> None:
        """Insert a finished span. Expects the field names of the ``spans``
        table; ``input``/``output`` may be any JSON-serializable value."""
        with self.conn:
            self.conn.execute(
                "INSERT INTO spans (span_id, trace_id, parent_id, kind, name, "
                "started_at, ended_at, latency_ms, status, error, input, "
                "output, model, input_tokens, output_tokens, "
                "cache_read_tokens, cache_write_tokens, cost_usd) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (span["span_id"], span["trace_id"], span.get("parent_id"),
                 span["kind"], span["name"], span["started_at"],
                 span.get("ended_at"), span.get("latency_ms"),
                 span.get("status", "ok"), span.get("error"),
                 _dumps(span.get("input")), _dumps(span.get("output")),
                 span.get("model"), span.get("input_tokens"),
                 span.get("output_tokens"), span.get("cache_read_tokens"),
                 span.get("cache_write_tokens"), span.get("cost_usd")))

    def get_spans(self, trace_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM spans WHERE trace_id = ? ORDER BY started_at",
            (trace_id,)).fetchall()
        spans = []
        for row in rows:
            d = dict(row)
            d["input"] = _loads(d["input"])
            d["output"] = _loads(d["output"])
            spans.append(d)
        return spans

    def trace_totals(self, trace_id: str) -> dict:
        """Aggregate tokens/cost/LLM+tool call counts over a trace's spans."""
        row = self.conn.execute(
            "SELECT COALESCE(SUM(input_tokens), 0) AS input_tokens, "
            "COALESCE(SUM(output_tokens), 0) AS output_tokens, "
            "SUM(cost_usd) AS cost_usd, "
            "SUM(CASE WHEN kind = 'llm' THEN 1 ELSE 0 END) AS llm_calls, "
            "SUM(CASE WHEN kind = 'tool' THEN 1 ELSE 0 END) AS tool_calls "
            "FROM spans WHERE trace_id = ?", (trace_id,)).fetchone()
        return dict(row)

    # -- eval runs ---------------------------------------------------------

    def create_eval_run(self, run_id: str, dataset: str, agent: str,
                        metadata: dict | None = None,
                        created_at: float | None = None) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO eval_runs (run_id, dataset, agent, created_at, "
                "metadata) VALUES (?, ?, ?, ?, ?)",
                (run_id, dataset, agent,
                 created_at if created_at is not None else time.time(),
                 _dumps(metadata or {})))

    def get_eval_run(self, run_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM eval_runs WHERE run_id = ?", (run_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["metadata"] = _loads(d["metadata"]) or {}
        return d

    def list_eval_runs(self, dataset: str | None = None,
                       limit: int = 100) -> list[dict]:
        query = "SELECT * FROM eval_runs"
        params: list = []
        if dataset:
            query += " WHERE dataset = ?"
            params.append(dataset)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        rows = self.conn.execute(query, params).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["metadata"] = _loads(d["metadata"]) or {}
            out.append(d)
        return out

    def add_task_result(self, result: dict) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO task_results (run_id, task_id, "
                "trace_id, passed, score, checks, judge, output, error, "
                "latency_ms, cost_usd, input_tokens, output_tokens) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (result["run_id"], result["task_id"], result.get("trace_id"),
                 int(bool(result["passed"])), result.get("score"),
                 _dumps(result.get("checks", [])), _dumps(result.get("judge")),
                 result.get("output"), result.get("error"),
                 result.get("latency_ms"), result.get("cost_usd"),
                 result.get("input_tokens"), result.get("output_tokens")))

    def get_task_results(self, run_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM task_results WHERE run_id = ? ORDER BY task_id",
            (run_id,)).fetchall()
        results = []
        for row in rows:
            d = dict(row)
            d["passed"] = bool(d["passed"])
            d["checks"] = _loads(d["checks"]) or []
            d["judge"] = _loads(d["judge"])
            results.append(d)
        return results

    def run_summary(self, run_id: str) -> dict:
        """Pass rate plus cost/latency totals for one eval run."""
        row = self.conn.execute(
            "SELECT COUNT(*) AS tasks, "
            "COALESCE(SUM(passed), 0) AS passed, "
            "SUM(cost_usd) AS cost_usd, "
            "AVG(latency_ms) AS avg_latency_ms, "
            "COALESCE(SUM(input_tokens), 0) AS input_tokens, "
            "COALESCE(SUM(output_tokens), 0) AS output_tokens "
            "FROM task_results WHERE run_id = ?", (run_id,)).fetchone()
        d = dict(row)
        d["run_id"] = run_id
        d["pass_rate"] = (d["passed"] / d["tasks"]) if d["tasks"] else 0.0
        return d
