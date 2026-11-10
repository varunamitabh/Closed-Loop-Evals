"""The agent under test and the one model adapter every component uses.

    llm.py          chat(): one call path, disk cache, call log            (built, Phase 0)
    smoke_cases.py  the 20 tool-call prompts behind `make smoke`           (built, Phase 0)
    loop.py         the agent loop of about 200 lines, with JSONL traces   (Phase 1.6)

Nothing in this package may import harness.oracle. tests/test_isolation.py enforces it.
"""
