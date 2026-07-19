import pytest

from evalharness.cli import main
from evalharness.evals.compare import compare_runs, render_markdown
from evalharness.storage import TraceStore


@pytest.fixture
def store(tmp_path):
    s = TraceStore(tmp_path / "test.db")
    yield s
    s.close()


def seed(store, run_id, results, cost=0.01, latency=1000.0):
    store.create_eval_run(run_id, dataset="d.jsonl", agent="a")
    for task_id, passed, extra in results:
        result = {"run_id": run_id, "task_id": task_id, "passed": passed,
                  "score": 1.0 if passed else 0.2, "cost_usd": cost,
                  "latency_ms": latency, "checks": [], "judge": None}
        result.update(extra)
        store.add_task_result(result)


def test_classification(store):
    seed(store, "base", [
        ("q1", True, {}), ("q2", True, {}), ("q3", False, {}),
        ("q4", False, {}), ("q5", True, {})])
    seed(store, "cand", [
        ("q1", True, {}),                         # pass -> pass
        ("q2", False, {"checks": [{"name": "min_citations", "passed": False,
                                   "detail": "0 found"}]}),  # regression
        ("q3", True, {}),                         # fixed
        ("q4", False, {}),                        # still failing
        ("q6", True, {})])                        # added (q5 removed)
    cmp = compare_runs(store, "base", "cand")
    assert cmp["regressions"] == ["q2"]
    assert cmp["fixes"] == ["q3"]
    assert cmp["still_failing"] == ["q4"]
    by_id = {t["task_id"]: t["status"] for t in cmp["tasks"]}
    assert by_id == {"q1": "pass", "q2": "regression", "q3": "fixed",
                     "q4": "fail", "q5": "removed", "q6": "added"}


def test_deltas(store):
    seed(store, "base", [("q1", True, {}), ("q2", True, {})],
         cost=0.01, latency=1000.0)
    seed(store, "cand", [("q1", True, {}), ("q2", False, {})],
         cost=0.03, latency=1500.0)
    cmp = compare_runs(store, "base", "cand")
    assert cmp["pass_rate_delta"] == pytest.approx(-0.5)
    assert cmp["cost_delta"] == pytest.approx(0.04)  # totals: 0.02 -> 0.06
    assert cmp["latency_delta_ms"] == pytest.approx(500.0)
    (q1,) = [t for t in cmp["tasks"] if t["task_id"] == "q1"]
    assert q1["score_delta"] == pytest.approx(0.0)


def test_missing_run_raises(store):
    seed(store, "base", [("q1", True, {})])
    with pytest.raises(ValueError, match="no such eval run"):
        compare_runs(store, "base", "nope")


def test_markdown_report(store):
    seed(store, "base", [("q1", True, {}), ("q2", True, {})])
    seed(store, "cand", [
        ("q1", True, {}),
        ("q2", False, {"checks": [{"name": "min_citations", "passed": False,
                                   "detail": "0"}],
                       "judge": {"verdict": "fail"}})])
    md = render_markdown(compare_runs(store, "base", "cand"))
    assert "# Eval comparison: `base` → `cand`" in md
    assert "## Regressions (1)" in md
    assert "`q2`" in md
    assert "failed checks: min_citations" in md
    assert "judge: fail" in md
    assert "**Verdict: REGRESSION**" in md


def test_markdown_no_regressions(store):
    seed(store, "base", [("q1", False, {})])
    seed(store, "cand", [("q1", True, {})])
    md = render_markdown(compare_runs(store, "base", "cand"))
    assert "OK — no regressions" in md
    assert "## Fixes (1)" in md


def test_cli_compare(store, tmp_path, capsys):
    seed(store, "base", [("q1", True, {})])
    seed(store, "cand", [("q1", False, {})])
    code = main(["--db", str(store.path), "compare", "base", "cand"])
    out = capsys.readouterr().out
    assert code == 1  # regression -> non-zero
    assert "Regressions (1)" in out

    out_file = tmp_path / "cmp.md"
    code = main(["--db", str(store.path), "compare", "cand", "base",
                 "--out", str(out_file)])
    assert code == 0  # base fixes cand's failure
    assert "## Fixes (1)" in out_file.read_text()


def test_cli_compare_missing_run(store, capsys):
    seed(store, "base", [("q1", True, {})])
    assert main(["--db", str(store.path), "compare", "base", "ghost"]) == 1
    assert "no such eval run" in capsys.readouterr().err
