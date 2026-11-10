"""The seeded world: roadmap step 1.1's done-when, as tests."""

from harness.env.world import N_CUSTOMERS, N_ORDERS, N_TICKETS, check_world, make_world, world_hash


def test_same_seed_gives_the_same_world():
    assert world_hash(make_world(7)) == world_hash(make_world(7))


def test_different_seeds_give_different_worlds():
    assert len({world_hash(make_world(seed)) for seed in range(20)}) == 20


def test_one_hundred_seeds_are_consistent():
    broken = {seed: found for seed in range(100) if (found := check_world(make_world(seed)))}
    assert not broken


def test_world_has_the_expected_size_and_an_empty_audit_log():
    conn = make_world(0)

    def count(table: str) -> int:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    assert (count("customers"), count("orders"), count("tickets")) == (
        N_CUSTOMERS,
        N_ORDERS,
        N_TICKETS,
    )
    assert count("audit_log") == 0


def test_each_rollout_gets_its_own_copy():
    first, second = make_world(3), make_world(3)
    first.execute("UPDATE tickets SET status = 'closed'")
    assert world_hash(first) != world_hash(second)


def test_the_checker_catches_a_broken_world():
    conn = make_world(0)
    conn.execute("UPDATE orders SET total_cents = total_cents + 1 WHERE order_id = 'O-1001'")
    assert any("total" in problem for problem in check_world(conn))
