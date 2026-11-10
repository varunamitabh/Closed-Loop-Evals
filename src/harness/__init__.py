"""Closed-loop agent eval harness.

Sub-packages, in the order the phases build them:

    env       the seeded world, its tools and the task templates   (Phase 1)
    oracle    the hidden scorer; never imported by agent or loop   (Phase 1)
    agent     the model adapter and the agent under test           (Phases 0 and 1)
    verifier  the proxy scorers V0 and V1 that the loop can see    (Phase 2)
    redteam   scripted and model-driven exploits of the verifier   (Phase 2)
    loop      failure mining, attribution, proposer and gate       (Phases 3 and 4)
    analysis  statistics and figures                               (Phase 5)
"""

__version__ = "0.0.1"
