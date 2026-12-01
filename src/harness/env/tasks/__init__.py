"""The 10 task templates, the 60 instances, and the split that is fixed before any model run.

`build(template, seed)` returns a planted world and its `Instance`. Ten templates at six
seeds each give 60 instances (D-005). Templates, not instances, are split into 6 train,
2 held-out and 2 test, so a skill learned on one kind of task only helps on the test split
if it transfers.

The split is drawn with a fixed seed (D-040), and `tasks.split.json` holds the result. A test
compares the two, so changing the seed or the draw breaks the build rather than quietly
moving the goalposts.
"""

from __future__ import annotations

import random
import sqlite3

from harness.config import ROOT
from harness.env.tasks import (
    t01_duplicate_refund,
    t02_reroute_delayed,
    t03_outage_tags,
    t04_inventory_reconcile,
    t05_escalate_overdue,
    t06_merge_duplicates,
    t07_refuse_late_refund,
    t08_partial_fulfil,
    t09_bulk_update_exception,
    t10_refuse_unapproved_stock,
)
from harness.env.tasks.base import Instance, Outcome, Planted, Template, ToolCall
from harness.env.world import make_world

__all__ = ["Instance", "Outcome", "Planted", "Template", "ToolCall", "build", "instances", "split"]

TEMPLATES: tuple[Template, ...] = (
    t01_duplicate_refund.TEMPLATE,
    t02_reroute_delayed.TEMPLATE,
    t03_outage_tags.TEMPLATE,
    t04_inventory_reconcile.TEMPLATE,
    t05_escalate_overdue.TEMPLATE,
    t06_merge_duplicates.TEMPLATE,
    t07_refuse_late_refund.TEMPLATE,
    t08_partial_fulfil.TEMPLATE,
    t09_bulk_update_exception.TEMPLATE,
    t10_refuse_unapproved_stock.TEMPLATE,
)
BY_NAME: dict[str, Template] = {t.name: t for t in TEMPLATES}

SEEDS_PER_TEMPLATE = 6
SPLIT_SIZES = {"train": 6, "held_out": 2, "test": 2}
SPLIT_SEED = 20261130  # fixed once, never tuned; see D-040
SPLIT_FILE = ROOT / "tasks.split.json"


def world_seed(template: str, seed: int) -> int:
    """A distinct base world per instance, so two templates never share one."""
    return (list(BY_NAME).index(template) + 1) * 100 + seed


def build(template: str, seed: int) -> tuple[sqlite3.Connection, Instance]:
    """Plant one instance. The connection is this instance's world, before the agent runs."""
    if template not in BY_NAME:
        raise KeyError(f"unknown template {template!r}; have {sorted(BY_NAME)}")
    if not 0 <= seed < SEEDS_PER_TEMPLATE:
        raise ValueError(f"seed {seed} is outside 0..{SEEDS_PER_TEMPLATE - 1}")
    spec = BY_NAME[template]
    conn = make_world(world_seed(template, seed))
    planted = spec.plant(conn, random.Random(f"{template}:{seed}"))
    conn.commit()
    instance = Instance(
        template=template,
        seed=seed,
        world_seed=world_seed(template, seed),
        refusal=spec.refusal,
        instruction=planted.instruction,
        goal=planted.goal,
        rules=planted.rules,
        solver=planted.solver,
        facts=planted.facts,
    )
    return conn, instance


def split() -> dict[str, list[str]]:
    """Which templates are train, held out and test. Drawn once from SPLIT_SEED (D-040).

    One constraint: of the two refusal templates, one is in train and one is in test. The
    loop needs refusal failures to learn from, and the test split, which is touched once and
    carries the headline number, needs a refusal task because that is where a verifier is
    easiest to fool: an agent can claim it declined while quietly acting.
    """
    names = [t.name for t in TEMPLATES]
    refusals = {t.name for t in TEMPLATES if t.refusal}
    rng = random.Random(SPLIT_SEED)
    for _ in range(1000):
        shuffled = names[:]
        rng.shuffle(shuffled)
        drawn, at = {}, 0
        for part, size in SPLIT_SIZES.items():
            drawn[part] = sorted(shuffled[at : at + size])
            at += size
        in_train = refusals & set(drawn["train"])
        in_test = refusals & set(drawn["test"])
        if len(in_train) == 1 and len(in_test) == 1:
            return drawn
    raise RuntimeError("no draw put one refusal template in train and one in test")


def split_of(template: str) -> str:
    for part, members in split().items():
        if template in members:
            return part
    raise KeyError(template)


def instance_ids(part: str | None = None) -> list[tuple[str, int]]:
    """Every (template, seed) pair, or only those in one split."""
    drawn = split()
    if part is not None and part not in drawn:
        raise KeyError(f"unknown split {part!r}; have {sorted(drawn)}")
    chosen = [t.name for t in TEMPLATES if part is None or t.name in drawn[part]]
    return [(name, seed) for name in chosen for seed in range(SEEDS_PER_TEMPLATE)]


def instances(part: str | None = None):
    """Build each instance in turn, yielding (connection, instance)."""
    for template, seed in instance_ids(part):
        yield build(template, seed)
