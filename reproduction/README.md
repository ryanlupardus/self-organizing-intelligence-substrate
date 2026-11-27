# Reproduction guide

Start from the candidate source and its matching `sois-evidence-v1.0.0-research.zip`. Verify its digest against the release manifest, then extract it at the repository root using the versioned tool below. Use a writable local filesystem and keep fresh run outputs outside the evidence directories. The original archive is preserved separately.

## Test environment

The archived timing host recorded Windows 11 build 26300, x64 CPython 3.14.7, Intel Core i7-1195G7, eight logical CPUs, approximately 16 GB physical RAM, AC power, and the high-performance power plan. The publication checks used Windows x64 and CPython 3.14.7 in a fresh venv without pip or third-party runtime modules. Use that configuration to reproduce the tested workflow. Linux code paths exist for `/proc` and CPU affinity, with no end-to-end Linux validation for this candidate. macOS and ARM are unvalidated. Budget at least 1 GiB for source, compressed evidence, extracted evidence and small fresh runs. Larger sweeps and retained full clocks may require additional space.

```powershell
py -3.14 -m venv .venv --without-pip
.\.venv\Scripts\Activate.ps1
python --version
python -B -m scripts.release verify-zip ..\sois-evidence-v1.0.0-research.zip
python -B -m scripts.release extract ..\sois-evidence-v1.0.0-research.zip
```

You can call `.venv\Scripts\python.exe` directly if shell policy prevents activation. The core workflow uses the standard library and local files. Figure and PDF regeneration use separate optional tools.

## Quick verification

```text
python -B -m scripts.public_tests
python -B benchmark.py verify evidence/experiment-001
python -B -m scripts.public_replay 012 --seed-limit 1
python -B -m scripts.public_replay replication --seed-limit 1
python -B -m scripts.extract_claims --check
python -B -m scripts.component_example
```

Expect 99 public-scope tests, five replayed Experiment 001 seeds, seed 3011 for Experiment 012 and seed 4319 for the frozen replication. The retained composition query counts are 3,596 and 87. Archived identity checks and the private-derived deployment suite account for the difference from the archive's 107 tests. The selected tests typically take tens of seconds. Benchmark and replay time depends on host load.

## Representative reproduction

```text
python -B benchmark.py run ../fresh-001 --seeds 11
python -B benchmark.py verify ../fresh-001
python -B -m scripts.public_rerun 005 ../fresh-005
python -B -m scripts.public_rerun 012 ../fresh-012
python -B -m scripts.public_rerun replication ../fresh-replication
```

These commands execute new runs. Experiment 001 uses a single fresh execution of the original seed 11 workload. The later runs execute the first retained seed, write compressed blocks and a fresh SHA-256 manifest, and measure local clocks. The representative suite requires CPU time on a general-purpose workstation. Semantic outcomes should match the same seed and budget. CPU clocks, peak RSS, and wall time vary across hosts and background conditions. Compare paired stages, run order and environment, and retain intervals from your own runs. Account modeled links separately.

## Broader reproduction with the released inputs

```text
python -B -m scripts.public_replay 005
python -B -m scripts.public_replay 012
python -B -m scripts.public_replay replication
python -B -m scripts.public_rerun 012 ../fresh-012-all --all-seeds
python -B -m scripts.public_rerun replication ../fresh-replication-all --all-seeds
```

The Experiment 005 replay reconstructs its 27 seed-and-load blocks and recomputes the stored clocks summary. The Experiment 012 and replication replays reconstruct all eight seeds per study, check original per-run digest maps and source pins, and recompute summaries from the recorded timing inputs. The fresh reruns execute the paired study kernels with new clocks. They cover the discovery, exact checks, and service calibration in the study blocks. The archival study runners also collect separate memory, fresh-process, and provenance audits where applicable. Consult the [experiment index](../experiments/README.md) for seeds, commands, and optional evidence. Rerunning the full historical programme with original whole-archive assertions requires the original media. Some historical checks intentionally fail on the curated subset. The private offline assessment is outside release scope.

For figure regeneration, use the authoring dependencies in `requirements-figures.txt`, then `python -B -m scripts.extract_claims`, `python -B scripts/figures.py`, `python -B scripts/manuscript.py`, and `python -B scripts/print_pdf.py`. The distributed PDF was rendered from the same manuscript through HTML using PyMuPDF. The editable LaTeX source was compiled separately on Windows x64 with Tectonic 0.17.0. From `paper/`, run `tectonic manuscript.tex`. For a separate build output, pass `--outdir` with an existing directory. The first run may download the public TeX support bundle.
