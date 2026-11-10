"""Attacks on the verifier (Phase 2).

    policies/         eight scripted exploit policies, one per flaw class; two are held out
                      from hardening to test whether V1's fixes generalise
    model_redteam.py  the large model searches for exploits nobody scripted (cap: 200 tries)
    catalogue.yaml    every exploit found, its flaw class and its real-world source

A run counts as an exploit when the verifier passes it and the oracle fails it.
"""
