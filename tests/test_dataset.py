import pytest

from evalharness.evals import load_dataset


def write(tmp_path, text):
    p = tmp_path / "tasks.jsonl"
    p.write_text(text)
    return p


def test_load_tasks(tmp_path):
    path = write(tmp_path, '\n'.join([
        '{"id": "q1", "prompt": "Explain X", '
        '"checks": [{"type": "min_words", "n": 50}], '
        '"rubric": ["Grounded in sources"], "metadata": {"topic": "ml"}}',
        '',
        '# a comment line',
        '{"id": "q2", "prompt": "Explain Y"}',
    ]))
    tasks = load_dataset(path)
    assert [t.id for t in tasks] == ["q1", "q2"]
    assert tasks[0].checks[0]["type"] == "min_words"
    assert tasks[0].rubric == ["Grounded in sources"]
    assert tasks[0].metadata == {"topic": "ml"}
    assert tasks[1].checks == []
    assert tasks[1].rubric == []


def test_invalid_json_reports_line(tmp_path):
    path = write(tmp_path, '{"id": "q1", "prompt": "ok"}\n{broken')
    with pytest.raises(ValueError, match=":2"):
        load_dataset(path)


def test_missing_fields(tmp_path):
    path = write(tmp_path, '{"id": "q1"}')
    with pytest.raises(ValueError, match="needs 'id' and 'prompt'"):
        load_dataset(path)


def test_duplicate_ids(tmp_path):
    path = write(tmp_path,
                 '{"id": "q1", "prompt": "a"}\n{"id": "q1", "prompt": "b"}')
    with pytest.raises(ValueError, match="duplicate task id"):
        load_dataset(path)


def test_empty_dataset(tmp_path):
    path = write(tmp_path, "\n# only comments\n")
    with pytest.raises(ValueError, match="empty"):
        load_dataset(path)
