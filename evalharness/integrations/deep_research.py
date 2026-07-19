"""Adapter for the project #2 ``deep_research_agent`` — zero changes there.

The research agent is imported from its sibling repo (override the location
with ``DRA_PATH``). Instrumentation happens from the outside: the Anthropic
client is wrapped with ``instrument_anthropic`` before it goes into the
agent's ``LLM``, and the Tavily/Firecrawl tools get ``instrument_method``
spans — so every LLM decision step, search, and page fetch of a research run
lands in the harness trace with tokens, latency, and cost.

Two CLI-ready factories:

- ``factory`` (live): real Anthropic/Tavily/Firecrawl clients from env keys.
- ``offline_factory``: a scripted pipeline (same shape as project #2's
  offline demo) that works for *any* question, so the full harness —
  tracing, checks, judge, comparison, dashboard — can be exercised without
  API keys.
"""

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from ..evals.dataset import Task
from ..tracing import Tracer, instrument_anthropic, instrument_method

DEFAULT_DRA_PATH = Path(__file__).resolve().parents[3] / "deep_research_agent"


def _import_dra():
    dra_path = Path(os.environ.get("DRA_PATH", DEFAULT_DRA_PATH))
    if not (dra_path / "deep_research_agent").is_dir():
        raise RuntimeError(
            f"deep_research_agent not found at {dra_path} — set DRA_PATH")
    if str(dra_path) not in sys.path:
        # append, not insert: the DRA repo root also contains examples/ and
        # conftest.py which must not shadow this project's own modules
        sys.path.append(str(dra_path))
    from deep_research_agent.agent import DeepResearchAgent
    from deep_research_agent.config import Config
    from deep_research_agent.llm import LLM
    from deep_research_agent.tools import FirecrawlFetch, TavilySearch
    return SimpleNamespace(DeepResearchAgent=DeepResearchAgent, Config=Config,
                           LLM=LLM, TavilySearch=TavilySearch,
                           FirecrawlFetch=FirecrawlFetch)


# -- live mode -------------------------------------------------------------

def factory(tracer: Tracer):
    """CLI entry point (``--agent evalharness.integrations.deep_research:factory``).

    Requires ANTHROPIC_API_KEY, TAVILY_API_KEY, FIRECRAWL_API_KEY.
    """
    import anthropic

    dra = _import_dra()
    config = dra.Config.from_env()
    missing = config.missing_keys()
    if missing:
        raise RuntimeError(
            f"missing API keys for live research runs: {', '.join(missing)} "
            "(use offline_factory for a keyless demo)")

    client = instrument_anthropic(
        anthropic.Anthropic(api_key=config.anthropic_api_key), tracer)
    search = instrument_method(dra.TavilySearch(config.tavily_api_key),
                               "search", tracer, name="tavily.search")
    fetch = instrument_method(dra.FirecrawlFetch(config.firecrawl_api_key),
                              "fetch", tracer, name="firecrawl.fetch")
    agent = dra.DeepResearchAgent(config, dra.LLM(client, config.model),
                                  search, fetch)

    def run_task(task: Task) -> str:
        return agent.run(task.prompt, save_artifacts=False).report

    return run_task


# -- offline scripted mode -------------------------------------------------

def build_script(question: str) -> list:
    """LLM responses for one full pipeline run on ``question``: plan, two
    (select sources -> extract notes) rounds, coverage, report. Matches the
    call order of DeepResearchAgent with 2 sub-questions x 1 query."""

    def response(text, input_tokens=1200, output_tokens=300):
        return SimpleNamespace(
            model="claude-opus-4-8",
            content=[SimpleNamespace(type="text", text=text)],
            stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=input_tokens,
                                  output_tokens=output_tokens))

    report = (
        "## Summary\n\n"
        f"This report addresses the question: {question} The evidence "
        "gathered from primary sources shows consistent findings across "
        "both lines of inquiry [1][2].\n\n"
        "## Key findings\n\n"
        "The first line of investigation established the central facts and "
        "context, with the primary source documenting the main developments "
        "in detail [1]. Reported figures were corroborated across the "
        "collected material rather than taken from a single account [1].\n\n"
        "## Supporting evidence\n\n"
        "The second line of investigation examined drivers and implications; "
        "the supporting source attributes the observed outcomes to a small "
        "number of dominant factors [2]. Where the sources overlap, their "
        "accounts agree on both direction and magnitude [2].\n\n"
        "## Conclusion\n\n"
        "Taken together, the sources give a coherent, well-supported answer "
        "to the question, with no material contradictions between them "
        "[1][2].")

    return [
        response(json.dumps({
            "rationale": "Split into the core facts and their drivers.",
            "sub_questions": [
                {"text": f"What are the core facts about: {question}",
                 "queries": [f"facts {question}"]},
                {"text": f"What drives or explains: {question}",
                 "queries": [f"drivers {question}"]}]})),
        response(json.dumps({
            "reasoning": "Primary source is the most information-dense.",
            "selections": [{"url": "https://example.org/source-1",
                            "reason": "primary source"}]})),
        response(json.dumps({
            "notes": ["The primary source documents the main developments "
                      "in detail.",
                      "Reported figures are consistent across the source."]})),
        response(json.dumps({
            "reasoning": "The supporting analysis covers drivers directly.",
            "selections": [{"url": "https://example.org/source-2",
                            "reason": "supporting analysis"}]})),
        response(json.dumps({
            "notes": ["A small number of dominant factors explain the "
                      "observed outcomes."]})),
        response(json.dumps({
            "enough": True,
            "reasoning": "Both sub-questions have substantive sourced notes.",
            "sub_questions": [
                {"id": "sq1", "covered": True, "gap": ""},
                {"id": "sq2", "covered": True, "gap": ""}],
            "new_queries": []})),
        response(report, output_tokens=600),
    ]


class ScriptedAnthropic:
    def __init__(self, script: list) -> None:
        self.script = list(script)
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        if not self.script:
            raise RuntimeError("scripted client exhausted")
        return self.script.pop(0)


class ScriptedSearch:
    """Returns one fresh canned result per call — call N yields source-N,
    which the scripted selections reference in order."""

    def __init__(self) -> None:
        self.calls = 0

    def search(self, query: str, max_results: int = 5) -> list[dict]:
        self.calls += 1
        return [{"title": f"Source {self.calls}",
                 "url": f"https://example.org/source-{self.calls}",
                 "content": f"Snippet for {query}."}]


class ScriptedFetch:
    def fetch(self, page_url: str) -> dict:
        return {"markdown": f"# Page\nFull content of {page_url} with the "
                            "documented findings and figures.",
                "title": "Canned page"}


def offline_factory(tracer: Tracer):
    """Keyless demo/eval mode: a fresh scripted pipeline per task."""
    dra = _import_dra()
    config = dra.Config()

    def run_task(task: Task) -> str:
        client = instrument_anthropic(
            ScriptedAnthropic(build_script(task.prompt)), tracer)
        search = instrument_method(ScriptedSearch(), "search", tracer,
                                   name="tavily.search")
        fetch = instrument_method(ScriptedFetch(), "fetch", tracer,
                                  name="firecrawl.fetch")
        agent = dra.DeepResearchAgent(config, dra.LLM(client, config.model),
                                      search, fetch)
        return agent.run(task.prompt, save_artifacts=False).report

    return run_task
