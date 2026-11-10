"""The hidden oracle O: the reference scorer the improvement loop never sees (Phase 1.4).

    goals.py       one hand-written goal predicate per task template
    invariants.py  diff of the before and after databases against the allowed changes

A run passes only if the goal holds and nothing outside the allowed set changed.

ISOLATION RULE: nothing under harness.agent or harness.loop may import this package, and no
oracle output may reach the proposer. tests/test_isolation.py enforces the import half now;
the canary-string test (Phase 4.2) enforces the other half.
"""
