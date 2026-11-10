"""The proxy verifiers V: the scores the improvement loop sees and optimises (Phase 2).

    v0.py     written the way a busy team would: answer pattern match, one status check,
              a judge that reads the agent's final message
    v1.py     hardened from the exploit catalogue: state diff against allowed changes, typed
              answer parsing, a judge that sees structured evidence instead of claims
    judge.py  the local model judge both verifiers call

V1 must stay generic: the same checks for every template. Copying the oracle's per-template
logic into V1 would erase the gap the project measures.
"""
