import json

import pytest

from evalharness.cli import main
from evalharness.storage import TraceStore

AGENT_MODULE = '''
def factory(tracer):
    def agent(task):
        return "X is good. It has cost control and privacy."
    return agent
'''


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A temp cwd with a dataset and an agent module importable by the CLI."""
    (tmp_path / "toy_agent.py").write_text(AGENT_MODULE)
    dataset = tmp_path / "tasks.jsonl"
    dataset.write_text("\n".join([
        json.dumps({"id": "q1", "prompt": "Explain X",
                    "checks": [{"type": "contains_all",
                                "values": ["cost control"]}]}),
        json.dumps({"id": "q2", "prompt": "Explain Y",
                    "checks": [{"type": "min_words", "n": 500}]}),
    ]))
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    return tmp_path


def test_run_command_end_to_end(project, capsys):
    code = main(["--db", "test.db", "run", "--dataset", "tasks.jsonl",
                 "--agent", "toy_agent:factory", "--agent-name", "toy",
                 "--run-id", "r1", "--label", "baseline", "--no-judge"])
    out = capsys.readouterr().out
    assert code == 1  # q2 fails -> non-zero exit
    assert "[PASS] q1" in out
    assert "[FAIL] q2" in out
    assert "1/2 passed" in out

    store = TraceStore(project / "test.db")
    run = store.list_eval_runs()[0]
    assert run["run_id"] == "r1"
    assert run["metadata"]["label"] == "baseline"
    assert len(store.get_task_results("r1")) == 2
    store.close()


def test_run_limit(project, capsys):
    code = main(["--db", "test.db", "run", "--dataset", "tasks.jsonl",
                 "--agent", "toy_agent:factory", "--run-id", "r1",
                 "--limit", "1", "--no-judge"])
    assert code == 0  # only q1 runs, and it passes
    store = TraceStore(project / "test.db")
    assert len(store.get_task_results("r1")) == 1
    store.close()


def test_runs_and_show_commands(project, capsys):
    main(["--db", "test.db", "run", "--dataset", "tasks.jsonl",
          "--agent", "toy_agent:factory", "--run-id", "r1", "--no-judge"])
    capsys.readouterr()

    assert main(["--db", "test.db", "runs"]) == 0
    out = capsys.readouterr().out
    assert "r1" in out
    assert "1/2 passed" in out

    assert main(["--db", "test.db", "show", "r1"]) == 0
    out = capsys.readouterr().out
    assert "[FAIL] q2" in out
    assert "check min_words" in out


def test_show_missing_run(project, capsys):
    assert main(["--db", "test.db", "show", "nope"]) == 1


def test_bad_agent_target(project):
    with pytest.raises(SystemExit):
        main(["--db", "test.db", "run", "--dataset", "tasks.jsonl",
              "--agent", "no_colon", "--no-judge"])
