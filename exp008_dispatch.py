"""Fresh both-resident baseline, using the unchanged independent dispatch fixture."""

from pathlib import Path
import sys

import exp006
import exp007
from substrate.invention_study import SEEDS
from substrate.measurement_host import affinity, host_info, set_affinity


def run(root):
    root.mkdir()
    exp006.write(root / "environment.json", host_info())
    cpu = affinity()[-1]
    set_affinity([cpu])
    exp007._dispatch(root, SEEDS[::2], cpu)
    exp006.write(root / "manifest.json", exp006.directory_manifest(root))


def audit(root):
    manifest = exp006.read(root / "manifest.json")
    if manifest != exp006.directory_manifest(root):
        raise ValueError("Dispatch evidence differs")
    rows = [exp006.read(root / f"dispatch-{seed}.json.gz") for seed in SEEDS[::2]]
    return {
        f"{profile}/{dwell}": exp006.paired(
            [r["dispatch"][profile]["blocks"][str(dwell)]["arms"]["both"]["wall_ns"] for r in rows],
            [r["dispatch"][profile]["blocks"][str(dwell)]["arms"]["adaptive"]["wall_ns"] for r in rows]
        )
        for profile in ("idle", "cpu") for dwell in exp006.DWELLS
    }


if __name__ == "__main__":
    root = Path(sys.argv[2])
    if sys.argv[1] == "run":
        run(root)
    else:
        print(audit(root))

