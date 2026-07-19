from evalharness.evals import run_checks

REPORT = """## Summary

Open-weight LLMs grew rapidly in 2025 [1]. Enterprises adopted them for
cost control and data privacy [2]. Release cadence doubled [1].
"""


def one(output, spec):
    (result,) = run_checks(output, [spec])
    return result


def test_contains_all():
    assert one(REPORT, {"type": "contains_all",
                        "values": ["cost control", "privacy"]}).passed
    r = one(REPORT, {"type": "contains_all", "values": ["cost", "quantum"]})
    assert not r.passed
    assert "quantum" in r.detail


def test_contains_all_case_sensitivity():
    assert one(REPORT, {"type": "contains_all", "values": ["OPEN-WEIGHT"]}).passed
    assert not one(REPORT, {"type": "contains_all", "values": ["OPEN-WEIGHT"],
                            "case_sensitive": True}).passed


def test_contains_any():
    assert one(REPORT, {"type": "contains_any",
                        "values": ["quantum", "privacy"]}).passed
    assert not one(REPORT, {"type": "contains_any",
                            "values": ["quantum", "blockchain"]}).passed


def test_not_contains():
    assert one(REPORT, {"type": "not_contains", "values": ["lorem ipsum"]}).passed
    r = one(REPORT, {"type": "not_contains", "values": ["privacy"]})
    assert not r.passed


def test_regex():
    assert one(REPORT, {"type": "regex", "pattern": r"cadence \w+"}).passed
    assert not one(REPORT, {"type": "regex", "pattern": r"\d{4}-\d{2}-\d{2}"}).passed


def test_word_bounds():
    assert one(REPORT, {"type": "min_words", "n": 10}).passed
    assert not one(REPORT, {"type": "min_words", "n": 1000}).passed
    assert one(REPORT, {"type": "max_words", "n": 1000}).passed
    assert not one(REPORT, {"type": "max_words", "n": 5}).passed


def test_min_citations_counts_distinct_markers():
    # REPORT cites [1] twice and [2] once -> 2 distinct
    assert one(REPORT, {"type": "min_citations", "n": 2}).passed
    r = one(REPORT, {"type": "min_citations", "n": 3})
    assert not r.passed
    assert "2 distinct" in r.detail


def test_min_citations_linked_form():
    # the deep_research_agent reporter emits [\[1\]](url) linked markers
    linked = ("Claim one [\\[1\\]](https://e.org/a). "
              "Claim two [\\[2\\]](https://e.org/b).")
    assert one(linked, {"type": "min_citations", "n": 2}).passed
    assert not one(linked, {"type": "min_citations", "n": 3}).passed


def test_has_heading():
    assert one(REPORT, {"type": "has_heading"}).passed
    assert one(REPORT, {"type": "has_heading", "level": 2}).passed
    assert not one(REPORT, {"type": "has_heading", "level": 1}).passed
    assert not one("no headings here", {"type": "has_heading"}).passed


def test_json_valid():
    assert one('{"a": 1}', {"type": "json_valid"}).passed
    assert not one("not json", {"type": "json_valid"}).passed


def test_unknown_check_fails_loudly():
    r = one(REPORT, {"type": "sentiment_positive"})
    assert not r.passed
    assert "unknown check type" in r.detail


def test_bad_spec_fails_not_raises():
    r = one(REPORT, {"type": "min_words"})  # missing "n"
    assert not r.passed
    assert "bad check spec" in r.detail


def test_multiple_checks_ordered():
    results = run_checks(REPORT, [{"type": "min_words", "n": 5},
                                  {"type": "min_citations", "n": 99}])
    assert [r.passed for r in results] == [True, False]
    assert [r.name for r in results] == ["min_words", "min_citations"]
