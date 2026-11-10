"""The improvement loop (Phases 3 and 4).

    mine.py       failure signatures and clusters
    attribute.py  model, harness or scoring cause for each failure
    propose.py    the proposer: a diff to skills/ plus a prediction of what it fixes
    gate.py       accept or reject a candidate using the verifier only
    run_loop.py   five iterations under V0 and five under V1, from the same starting skills

The loop may edit only the skills/ directory, capped at 2,000 tokens in total.
Nothing in this package may import harness.oracle. tests/test_isolation.py enforces it.
"""
