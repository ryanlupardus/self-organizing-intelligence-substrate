"""Measure unclassified decision overhead and audit behavioral split independence."""

from collections import defaultdict
from pathlib import Path
import sys
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

import exp006
import exp008
from substrate.lifecycle_study import DEVELOPMENT, REGIMES, SEEDS, problem, schedule
from substrate.machine import canonical_json, digest
from substrate.measurement_host import affinity, set_affinity


def audit_shape():
    def key(contract):
        machine = contract.machine
        labels = {name: index for index, name in enumerate(machine.outputs)}
        return digest(canonical_json([[(state, labels[out]) for state, out in row] for row in machine.rows]))
    groups = {name: {} for name in ("teaching", "development", "held-out")}
    for seeds, split in ((DEVELOPMENT, "development"), (SEEDS, "held-out")):
        for seed in seeds:
            for regime in REGIMES:
                for family, variant in set(schedule(seed, regime)):
                    found = key(problem(family, seed, variant))
                    group = "teaching" if family == "teach" else split
                    groups[group].setdefault(found, set()).add((family, seed, variant))
    teaching, dev, hold = (set(groups[n]) for n in ("teaching", "development", "held-out"))
    mixed = {signature: sorted(items) for signature, items in groups["held-out"].items() if len(items) > 1}
    return {"signatures": {key: len(val) for key, val in groups.items()},
            "teaching_heldout_overlap": sorted(teaching & hold),
            "development_heldout_overlap": sorted(dev & hold),
            "heldout_reused_transition_tables": mixed,
            "heldout_cross_family_overlaps": {k: v for k, v in mixed.items() if len({row[0] for row in v}) > 1},
            "signature": "exact logical transition rows, omitting initial state and symbol labels"}


def calibration(root):
    raw = defaultdict(list)
    original = exp008.Learner.decide
    def wrapped(self, assets, forecast, i, setup, flexible):
        now = perf_counter_ns()
        row = original(self, assets, forecast, i, setup, flexible)
        elapsed = perf_counter_ns() - now
        reported = sum(row["acquisition_wall"].values()) - setup
        raw[self.arm].append(max(0, elapsed - reported))
        return row

    with TemporaryDirectory(prefix="exp008-overhead-", dir=exp008.ROOT) as tmp_dir:
        tmp = Path(tmp_dir)
        (tmp / "objects").mkdir()
        with patch.object(exp008.Learner, "decide", wrapped):
            for seed, regime in zip(DEVELOPMENT, ("thin", "thin-flex")):
                exp008.run_block(tmp, seed, regime, 12, {})
    out = {arm: {"raw_ns": values, "median_ns": median(values), "max_ns": max(values)}
           for arm, values in raw.items()}
    exp006.write(root / "decision-overhead.json", out)


def main(root):
    root.mkdir()
    set_affinity([affinity()[-1]])
    exp006.write(root / "split-check.json", audit_shape())
    calibration(root)
    exp006.write(root / "manifest.json", exp006.directory_manifest(root))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

