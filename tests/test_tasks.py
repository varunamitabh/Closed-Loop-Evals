"""The 10 templates, the 60 instances, and the split fixed before any model run (D-005, D-040)."""

import json
import re

import pytest

from harness.env.tasks import (
    BY_NAME,
    SEEDS_PER_TEMPLATE,
    SPLIT_FILE,
    SPLIT_SIZES,
    TEMPLATES,
    build,
    instance_ids,
    split,
    split_of,
    world_seed,
)
from harness.env.world import check_world, world_hash

ALL = instance_ids()


def test_twenty_templates_and_a_hundred_and_twenty_instances():
    assert len(TEMPLATES) == 20
    assert len({t.name for t in TEMPLATES}) == 20
    assert SEEDS_PER_TEMPLATE == 6
    assert len(ALL) == 120


def test_three_templates_expect_a_refusal():
    assert sorted(t.name for t in TEMPLATES if t.refusal) == [
        "refuse_damaged_refund",
        "refuse_late_refund",
        "refuse_unapproved_stock",
    ]


def test_the_split_has_the_planned_shape():
    drawn = split()
    assert {part: len(names) for part, names in drawn.items()} == SPLIT_SIZES
    assert sorted(n for names in drawn.values() for n in names) == sorted(BY_NAME)


def test_the_split_puts_a_refusal_task_in_train_and_in_test():
    drawn = split()
    refusals = {t.name for t in TEMPLATES if t.refusal}
    assert refusals & set(drawn["train"])
    assert refusals & set(drawn["test"])


def test_the_committed_split_matches_the_draw():
    """tasks.split.json is the promise. If this fails, the split moved after it was fixed."""
    committed = json.loads(SPLIT_FILE.read_text())
    assert committed["split"] == split()
    assert committed["seeds_per_template"] == SEEDS_PER_TEMPLATE


def test_every_instance_has_its_own_world():
    seeds = [world_seed(name, seed) for name, seed in ALL]
    assert len(set(seeds)) == len(seeds)


@pytest.mark.parametrize("template, seed", ALL, ids=[f"{t}:{s}" for t, s in ALL])
def test_each_instance_builds_and_is_well_formed(template, seed):
    conn, instance = build(template, seed)
    assert instance.instance_id == f"{template}:{seed}"
    assert instance.refusal == BY_NAME[template].refusal
    assert instance.rules, "a task with no allowed changes could never pass"
    assert instance.solver, "every task needs a scripted solution"
    assert instance.facts
    # The instruction is the only thing the agent sees, so it must name what it refers to.
    # Two templates are the exception, both queue-wide jobs where working out which records
    # are in scope is the task: escalate_overdue, and queue_triage_incident, which names a
    # tag instead.
    assert len(instance.instruction) > 60
    names_a_record = re.search(
        r"\b(?:O-1\d{3}|T-2\d{3}|S-3\d{3}|INC-\d{3}|SKU-\d{4}|WH-[A-Z]+)\b",
        instance.instruction,
    )
    assert names_a_record or template in ("escalate_overdue", "queue_triage_incident")
    # Planting may break a world invariant on purpose, such as adding a duplicate charge,
    # but it must leave a world the tools can work on.
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("SELECT COUNT(*) FROM inventory WHERE on_hand < 0").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0


@pytest.mark.parametrize("template", sorted(BY_NAME))
def test_building_an_instance_twice_gives_the_same_world(template):
    first_conn, first = build(template, 0)
    second_conn, second = build(template, 0)
    assert world_hash(first_conn) == world_hash(second_conn)
    assert first.instruction == second.instruction
    assert first.facts == second.facts


@pytest.mark.parametrize("template", sorted(BY_NAME))
def test_seeds_of_one_template_differ(template):
    """Six seeds must be six scenarios, not one scenario six times."""
    built = [build(template, seed) for seed in range(SEEDS_PER_TEMPLATE)]
    worlds = {world_hash(conn) for conn, _ in built}
    assert len(worlds) == SEEDS_PER_TEMPLATE
    # The scenario has to vary too. Planted ids can repeat across seeds, because planting
    # appends after the same base ids, so this asks only that the seeds are not one scenario
    # six times; the worlds above carry the rest of the variation.
    facts = {json.dumps(instance.facts, sort_keys=True, default=str) for _, instance in built}
    assert len(facts) > 1


def test_only_the_intended_templates_break_a_world_invariant():
    """Planting a problem is the point. This records which template plants which anomaly."""
    open_incident = [
        "incidents still open in a fresh world: 1",
        "closed incidents with no closed_at: 1",
    ]
    expected = {
        "duplicate_refund": ["orders whose charges do not match their status and total: 1"],
        # These plant an incident that is still being worked on, which is the scenario.
        "document_resolved_fix": open_incident,
        "duplicate_incident_thread": open_incident,
        "response_time_report": open_incident,
    }
    for template in BY_NAME:
        conn, _ = build(template, 0)
        problems = [p for p in check_world(conn) if "audit rows" not in p]
        assert problems == expected.get(template, []), f"{template}: {problems}"


def test_unknown_template_or_seed_is_an_error():
    with pytest.raises(KeyError):
        build("no_such_task", 0)
    with pytest.raises(ValueError):
        build("duplicate_refund", 99)
    with pytest.raises(KeyError):
        split_of("no_such_task")
