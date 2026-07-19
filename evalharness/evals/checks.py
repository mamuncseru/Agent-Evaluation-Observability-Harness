"""Programmatic output checks.

Each check takes the agent's final output string plus its spec params and
returns a ``CheckResult``. Checks are deterministic and cheap — they catch
structural failures (too short, missing citations, banned content) so the
LLM judge only has to assess quality. Unknown check types fail loudly rather
than silently passing.
"""

import json
import re
from dataclasses import dataclass, field


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "passed": self.passed, "detail": self.detail}


def _contains_all(output: str, spec: dict) -> tuple[bool, str]:
    haystack = output if spec.get("case_sensitive") else output.lower()
    missing = [v for v in spec["values"]
               if (v if spec.get("case_sensitive") else v.lower())
               not in haystack]
    return not missing, f"missing: {missing}" if missing else "all present"


def _contains_any(output: str, spec: dict) -> tuple[bool, str]:
    haystack = output if spec.get("case_sensitive") else output.lower()
    found = [v for v in spec["values"]
             if (v if spec.get("case_sensitive") else v.lower()) in haystack]
    return bool(found), f"found: {found}" if found else "none present"


def _not_contains(output: str, spec: dict) -> tuple[bool, str]:
    haystack = output if spec.get("case_sensitive") else output.lower()
    hits = [v for v in spec["values"]
            if (v if spec.get("case_sensitive") else v.lower()) in haystack]
    return not hits, f"banned content found: {hits}" if hits else "clean"


def _regex(output: str, spec: dict) -> tuple[bool, str]:
    match = re.search(spec["pattern"], output, re.MULTILINE)
    return bool(match), (f"matched: {match.group(0)[:80]!r}" if match
                         else f"no match for {spec['pattern']!r}")


def _min_words(output: str, spec: dict) -> tuple[bool, str]:
    n = len(output.split())
    return n >= spec["n"], f"{n} words (need >= {spec['n']})"


def _max_words(output: str, spec: dict) -> tuple[bool, str]:
    n = len(output.split())
    return n <= spec["n"], f"{n} words (limit {spec['n']})"


def _min_citations(output: str, spec: dict) -> tuple[bool, str]:
    """Distinct numeric citation markers in the text — bare ``[1]`` or the
    linked form ``[\\[1\\]](url)`` that citation post-processors emit."""
    normalized = output.replace("\\[", "[").replace("\\]", "]")
    cites = set(re.findall(r"\[(\d+)\]", normalized))
    return (len(cites) >= spec["n"],
            f"{len(cites)} distinct citations (need >= {spec['n']})")


def _has_heading(output: str, spec: dict) -> tuple[bool, str]:
    pattern = r"^#{1,6}\s+\S" if "level" not in spec else (
        rf"^#{{{spec['level']}}}\s+\S")
    match = re.search(pattern, output, re.MULTILINE)
    return bool(match), ("markdown heading present" if match
                         else "no markdown heading")


def _json_valid(output: str, spec: dict) -> tuple[bool, str]:
    try:
        json.loads(output)
        return True, "valid JSON"
    except json.JSONDecodeError as e:
        return False, f"invalid JSON: {e}"


CHECKS = {
    "contains_all": _contains_all,
    "contains_any": _contains_any,
    "not_contains": _not_contains,
    "regex": _regex,
    "min_words": _min_words,
    "max_words": _max_words,
    "min_citations": _min_citations,
    "has_heading": _has_heading,
    "json_valid": _json_valid,
}


def run_checks(output: str, specs: list[dict]) -> list[CheckResult]:
    results: list[CheckResult] = []
    for spec in specs:
        check_type = spec.get("type", "")
        fn = CHECKS.get(check_type)
        if fn is None:
            results.append(CheckResult(name=check_type or "<missing type>",
                                       passed=False,
                                       detail=f"unknown check type "
                                              f"{check_type!r}"))
            continue
        try:
            passed, detail = fn(output, spec)
        except (KeyError, TypeError, re.error) as e:
            passed, detail = False, f"bad check spec: {type(e).__name__}: {e}"
        results.append(CheckResult(name=check_type, passed=passed,
                                   detail=detail))
    return results
