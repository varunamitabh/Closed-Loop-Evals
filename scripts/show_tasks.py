"""`make tasks`: show the 60 instances and the committed split (roadmap step 1.3).

`--write` refreshes `tasks.split.json`, which is the committed record of the split. A test
compares the file with the draw, so the split cannot change without the change being visible
in a diff.
"""

from __future__ import annotations

import argparse
import json

from harness.env.tasks import (
    BY_NAME,
    SEEDS_PER_TEMPLATE,
    SPLIT_FILE,
    SPLIT_SEED,
    build,
    instance_ids,
    split,
    split_of,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="refresh tasks.split.json")
    parser.add_argument("--instructions", action="store_true", help="print every instruction")
    args = parser.parse_args()

    drawn = split()
    print(
        f"{len(BY_NAME)} templates x {SEEDS_PER_TEMPLATE} seeds = {len(instance_ids())} instances"
    )
    print(f"split drawn from seed {SPLIT_SEED}\n")
    print(f"{'template':<26} {'split':<9} refusal  summary")
    for name, template in BY_NAME.items():
        print(
            f"{name:<26} {split_of(name):<9} {'yes' if template.refusal else 'no':<8} "
            f"{template.summary}"
        )
    print()
    for part, names in drawn.items():
        refusals = [n for n in names if BY_NAME[n].refusal]
        print(
            f"{part:<9} {len(names)} templates, {len(names) * SEEDS_PER_TEMPLATE} instances, "
            f"refusal tasks: {', '.join(refusals) or 'none'}"
        )

    if args.instructions:
        print()
        for template, seed in instance_ids():
            _, instance = build(template, seed)
            print(f"--- {instance.instance_id} ({split_of(template)})")
            print(f"    {instance.instruction}")

    if args.write:
        payload = {
            "note": "Committed before any model run. Drawn by harness.env.tasks.split().",
            "split_seed": SPLIT_SEED,
            "seeds_per_template": SEEDS_PER_TEMPLATE,
            "split": drawn,
            "refusal_templates": sorted(n for n, t in BY_NAME.items() if t.refusal),
        }
        SPLIT_FILE.write_text(json.dumps(payload, indent=2) + "\n")
        print(f"\nwrote {SPLIT_FILE.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
