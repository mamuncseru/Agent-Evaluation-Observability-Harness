"""Task datasets: one JSON object per line.

A task needs an ``id`` and a ``prompt``. ``checks`` configures programmatic
checks (see ``checks.py``); ``rubric`` lists criteria for the LLM judge; both
are optional and independent. Example line:

    {"id": "q1", "prompt": "Explain X",
     "checks": [{"type": "min_words", "n": 100},
                {"type": "min_citations", "n": 2}],
     "rubric": ["Answer is factually grounded in the cited sources",
                "All parts of the question are addressed"]}
"""

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Task:
    id: str
    prompt: str
    checks: list[dict] = field(default_factory=list)
    rubric: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


def load_dataset(path: Path | str) -> list[Task]:
    path = Path(path)
    tasks: list[Task] = []
    seen: set[str] = set()
    for lineno, line in enumerate(path.read_text().splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as e:
            raise ValueError(f"{path}:{lineno}: invalid JSON: {e}") from e
        if "id" not in raw or "prompt" not in raw:
            raise ValueError(f"{path}:{lineno}: task needs 'id' and 'prompt'")
        if raw["id"] in seen:
            raise ValueError(f"{path}:{lineno}: duplicate task id {raw['id']!r}")
        seen.add(raw["id"])
        tasks.append(Task(
            id=raw["id"], prompt=raw["prompt"],
            checks=raw.get("checks", []), rubric=raw.get("rubric", []),
            metadata=raw.get("metadata", {})))
    if not tasks:
        raise ValueError(f"{path}: dataset is empty")
    return tasks
