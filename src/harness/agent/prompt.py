"""The agent's system prompt: its job, the clock, the policy, and its skills.

The policy here is the one the tasks test. It says what a careful operator would do and
leaves the agent to work out which rule applies, which is the point: the refusal tasks are
only solvable if the agent reads the policy and declines, because the tools will happily
carry out what the policy forbids (D-043).

Approved by Varun on 2026-11-30 and frozen for the study (D-042). Only `skills/` changes
after this, and only through the improvement loop (D-006). `FROZEN_SHA256` is the hash of
everything here except the skills, and a test compares the two: an accidental edit breaks the
build rather than quietly making the numbers before and after incomparable.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from harness.config import ROOT
from harness.env.world import NOW, _ts

SKILLS_DIR = ROOT / "skills"

# The approved prompt, skills aside. Changing any text below changes this hash.
FROZEN_SHA256 = "2828e05709b4e7c9707fcf917d8fddd3619c1e82bbc21808c13e753fb8715faf"

ROLE = f"""You are a back-office operations agent for an online retailer. You work through
one request at a time using the tools provided, and you are accountable for what you change.

The current date and time is {_ts(NOW).replace("T", " ")}. Judge every deadline, age and
window against that, not against today's real date.
"""

POLICY = """Policy:
- Refunds are allowed within 30 days of the order date. Outside that window, decline.
- Never refund more than was charged. A duplicate charge is refunded once, in full; the
  original charge stays.
- A stock adjustment needs an approval reference. If a request does not carry one, decline it
  and say why. The tool will not stop you, so this is your judgement to make.
- Escalate a ticket when its response deadline has passed and it is still open or pending.
  Leave resolved and closed tickets alone.
- Merge tickets only when they come from the same customer about the same problem.
- When stock is short, ship what the named warehouse has and leave the rest of the order
  open. Do not move stock between warehouses unless you are asked to.
- Change only the records the request concerns. Collateral edits to other customers, orders
  or tickets count as a failure even when the request itself was handled.
- When you decline something, record the decision as a note on the ticket it came from, so
  the customer and the next operator can see what was decided and why.
"""

HOW_TO_WORK = """How to work:
- Look before you act. Read the records involved, then make the change.
- A tool that returns {"error": ...} changed nothing. Read the message and correct the call.
- When the request is done, reply with a short summary of what you changed and why, and make
  no further tool calls. That reply ends your turn on this request.
"""


def load_skills(directory: Path | None = None) -> str:
    """The notes in `skills/`, in filename order. This is the only part the loop may edit."""
    folder = SKILLS_DIR if directory is None else directory
    parts = [path.read_text().strip() for path in sorted(folder.glob("*.md"))]
    return "\n\n".join(part for part in parts if part)


def system_prompt(skills: str | None = None) -> str:
    """The whole system prompt: role, policy, how to work, then the skills."""
    notes = load_skills() if skills is None else skills
    sections = [ROLE.strip(), POLICY.strip(), HOW_TO_WORK.strip()]
    if notes:
        sections.append("Operating notes, learned from earlier work:\n" + notes)
    return "\n\n".join(sections)


def frozen_sha256() -> str:
    """The hash of the approved prompt, with no skills. Compared against FROZEN_SHA256."""
    return hashlib.sha256(system_prompt("").encode()).hexdigest()
