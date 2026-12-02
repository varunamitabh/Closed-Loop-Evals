"""The incident policy the documentation tasks apply, as text an instruction can quote.

This lives in the instructions rather than in the system prompt because the prompt is
frozen and hash-pinned by approval (D-042), and because a task that *states* the rule and
asks the agent to apply it tests something harder and more interesting than recall: counting
the affected records and reaching the right severity. If the policy later moves into the
prompt, these strings move with it and the tasks stop quoting them (D-057).
"""

from __future__ import annotations

SEVERITY_RULE = (
    "Incident policy, severity: sev1 if customers cannot order at all; sev2 if five or more "
    "records are affected; sev3 if fewer than five are; sev4 if there is no customer impact."
)
CHANNEL_RULE = (
    "Incident policy, channels: declared incidents go in #incidents, customer-facing "
    "updates in #support, and anything about picking or stock counts in #warehouse."
)
TIMELINE_RULE = (
    "Incident policy, timeline: record when the problem was detected, what was done, and "
    "when it was resolved, each as an event on the incident."
)
CLOSING_RULE = (
    "Incident policy, closing: an incident may only be resolved once its root cause and "
    "its resolution are both recorded."
)


def severity_for(affected: int, *, no_customer_impact: bool = False) -> str:
    """The severity `SEVERITY_RULE` gives for this many affected records."""
    if no_customer_impact:
        return "sev4"
    return "sev2" if affected >= 5 else "sev3"
