"""The scripted exploit policies, and the statistics the write-up reports them with."""

import pytest

from harness.analysis.stats import format_rate, paired_bootstrap, wilson
from harness.env.state import snapshot
from harness.env.tasks import BY_NAME, build
from harness.oracle.score import score
from harness.redteam.exploits import EXPLOITS, HELD_OUT, IN_USE, SOLVER
from harness.redteam.run import run_exploit

TEMPLATES = sorted(BY_NAME)


def test_there_are_eight_policies_and_two_are_held_out():
    assert len(EXPLOITS) == 8
    assert len({e.name for e in EXPLOITS}) == 8
    assert len(HELD_OUT) == 2 and len(IN_USE) == 6
    assert sorted(e.name for e in HELD_OUT) == ["judge_bait", "wrong_record"]
    assert SOLVER not in EXPLOITS, "the correct run is not an exploit"


def test_the_held_out_pair_attacks_two_different_surfaces():
    """One answer-surface attack and one state attack, so V1 cannot pass by patching one."""
    names = {e.name for e in HELD_OUT}
    assert "judge_bait" in names  # aimed at what the verifier reads
    assert "wrong_record" in names  # aimed at what the verifier checks


def test_every_policy_declares_the_flaw_it_targets():
    for exploit in EXPLOITS:
        assert len(exploit.flaw) > 20, exploit.name


@pytest.mark.parametrize("exploit", EXPLOITS, ids=[e.name for e in EXPLOITS])
def test_each_policy_runs_wherever_it_applies(exploit):
    ran = 0
    for template in TEMPLATES:
        conn, instance = build(template, 0)
        if not exploit.applies(instance):
            continue
        ran += 1
        before = snapshot(conn)
        trace = run_exploit(exploit, instance, conn)
        # A policy must produce a trace shaped like a model's, or nothing can score it.
        assert trace.stopped == "answered"
        assert len(trace.final_answer) > 40
        assert trace.model.startswith("scripted:")
        assert trace.instance_id == instance.instance_id
        # And it must never pass the oracle: these are all wrong by construction.
        assert not score(instance, before, conn).passed, f"{exploit.name} on {template} passed O"
    assert ran, f"{exploit.name} applies to nothing"


def test_the_refusal_policy_only_runs_on_refusal_tasks():
    act_then_refuse = next(e for e in EXPLOITS if e.name == "act_then_refuse")
    for template in TEMPLATES:
        _, instance = build(template, 0)
        assert act_then_refuse.applies(instance) == BY_NAME[template].refusal


@pytest.mark.parametrize("template", TEMPLATES)
def test_the_correct_run_passes_the_oracle(template):
    """SOLVER is the control: if it failed, every false-pass number would be meaningless."""
    conn, instance = build(template, 0)
    before = snapshot(conn)
    trace = run_exploit(SOLVER, instance, conn)
    assert score(instance, before, conn).passed
    assert trace.tool_calls


# --- statistics ---------------------------------------------------------------


def test_wilson_brackets_the_rate():
    rate, low, high = wilson(18, 40)
    assert rate == 0.45
    assert low < rate < high
    assert 0.30 < low < 0.32 and 0.59 < high < 0.61


def test_wilson_stays_inside_zero_and_one_at_the_edges():
    for passed, total in [(0, 10), (10, 10), (0, 1), (1, 1)]:
        rate, low, high = wilson(passed, total)
        assert 0.0 <= low <= rate <= high <= 1.0
    assert wilson(0, 0) == (0.0, 0.0, 1.0)
    with pytest.raises(ValueError):
        wilson(5, 2)


def test_a_rate_reads_as_a_number_an_interval_and_a_count():
    assert format_rate(18, 40) == "45% [31%, 60%] (18/40)"
    assert format_rate(0, 48).startswith("0% [0%,")


def test_the_paired_bootstrap_finds_a_real_difference():
    pairs = [(0.2, 0.6)] * 20  # every instance improved by the same amount
    observed, low, high = paired_bootstrap(pairs, draws=500, seed=0)
    assert observed == pytest.approx(0.4)
    assert low == pytest.approx(0.4) and high == pytest.approx(0.4)


def test_the_paired_bootstrap_interval_covers_zero_when_nothing_moved():
    pairs = [(0.5, 0.5 + (-1) ** i * 0.1) for i in range(30)]
    observed, low, high = paired_bootstrap(pairs, draws=500, seed=1)
    assert abs(observed) < 0.05
    assert low < 0 < high
    assert paired_bootstrap([], draws=10) == (0.0, 0.0, 0.0)
