# SOIS Experiment 006 — Substrate-aware computational invention

Verified representations had materially different execution, initialization and storage costs. Keeping two kernels resident beat continuous adaptation in three of six local conditions. Joint representation and placement reduced end-to-end modeled cost in the storage-constrained and memory-constrained scenarios. Retaining verified layouts and component proofs reduced candidate evaluations by 37.5% and measured discovery time by 37.5% across 64 new contracts. Every timed request matched the expected output and logical final state. [Held-out summary](exp006-evidence/held-out-001/summary.json)

## Experiment 005 baseline

The archived factorial replay reproduced the expected outputs and final states for all 1,990,656 requests across 1,215 runs. Recomputing the archived timing summaries gave an 8.79% kernel gain over the prebound table and no favorable continuous or selective adaptive cell among 45 conditions. Continuous adaptation added 0.253 µs per verified request in the idle, cached, dwell-512 fixture. Its paired 95% interval was 0.144–0.351 µs. [Experiment 005 validation](EXP005_VALIDATION_REPORT.md) · [Archived metrics](exp006-evidence/held-out-001/exp005-held-out-001.json)

| Full factorial | Kernel gain over prebound table | Continuous overhead at idle, cached, dwell 512, µs/request | Favorable cells, continuous / selective |
|---|---:|---:|---:|
| Experiment 005 archive | 8.79% | +0.253 [0.144, 0.351] | 0 / 0 |
| Fresh run 1 | 13.39% | +0.977 [−0.004, 2.333] | 1 / 1 |
| Fresh run 2 | 11.67% | −0.065 [−4.315, 3.725] | 0 / 0 |

Each fresh run served 1,990,656 requests and matched all expected outputs and states. Run 1 reported favorable cells for continuous adaptation under moderate contention at dwell 128 and selective adaptation under heavy contention at dwell 8, both with reuse. Neither repeated in run 2. The kernel improvement over the prebound interpreter replicated in direction. The handwritten binary control was slightly faster than the state map in run 1. The magnitude and the 0.253 µs adaptive effect were specific to the archived timing sample. The first fresh run overlapped part of the initial archive replay. [Fresh run 1](exp006-evidence/baseline-001/summary.json) · [Fresh run 2](exp006-evidence/baseline-002/summary.json)

Archived median switch costs were 0.7 µs for activating a cached kernel and 4.6 µs for rebuilding at idle dwell 512. Artifact revalidation plus rebuilding cost 370 µs at idle dwell 8. The fresh measurements were 1.2/7.8/500 µs and 1.4/8.7/570 µs. At the microbenchmark level, the archive measured 43.2 µs to verify in-memory bytes against the catalog and 325.4 µs to read and verify the package with dependency checks. The 896-byte retained increment and 1,280-byte peak repeated in both fresh runs. These increments are traced Python heap allocations. The OS process measurements used in Experiment 006 cover working set and private commitment. [Archived microbenchmarks](exp005-evidence/held-out-001/micro.json) · [Fresh microbenchmarks](exp006-evidence/baseline-001/micro.json) · [Second fresh microbenchmarks](exp006-evidence/baseline-002/micro.json)

## Measurement and replay scope

The local representation study uses eight source seeds across event controllers with repeated rows, dense random controllers, and cascade and XOR products of independently generated stages. Calibration uses 64 requests and validation uses 112 from a separate RNG seed. The latter includes skewed and uniform symbols, variable trace lengths, empty traces and explicit resume states. Each executable/profile combination runs in a fresh process. The worker measures three cold activations and seven warm batches per split. A trusted, content-addressed activation checks artifacts and decodes the layout. A separate admission verifies the artifact against the logical contract. File reads use the normal OS cache.

CPU contention uses a colocated runnable process on the same logical CPU. The cache-pressure worker commits and touches 24 MiB, then scans it before each timed batch. The timed batch excludes that scan. The process probes measure virtual private commitment and working set, including the interpreter and allocator. The placement model uses these actual snapshots and byte counts with simulated storage, bandwidth, link latency and restart schedules. Each cell reports paired seed-level bootstrap intervals. The intervals are descriptive across the multiple comparisons. The experiment measured time, bytes and service correctness. It collected no physical power data. [Research design](EXP006_RESEARCH_DESIGN.md) · [Environment](exp006-evidence/held-out-001/environment.json)

## Verified representations and resource tradeoffs

The classical search compiled 304 candidate roots across 24 held-out contracts. All passed the exact gate. Conventional controls included the state table, Experiment 005 per-state map, dense and sparse tables, packed edges, input-column and binary dispatch, and two-stage composition. Search also tested backward state numbering, shared rows, two-symbol precomputation and deflate transport. Composition used supplied stage interfaces and verified each stage separately. The study used zero model calls and tokens. [Executable loader and exact gate](substrate/representation.py) · [Candidate definitions](substrate/representation_study.py) · [Evidence and reuse ledger](exp006-evidence/held-out-001/reuse-ledger.json)

The following idle medians compare matched warm traces, full closure bytes and cold trusted activation excluding the disk read and independent behavioral verification. Percentage effects below are separate paired estimates across seeds.

| Family and viable representation | Warm µs/request | Closure bytes | Trusted activation ms |
|---|---:|---:|---:|
| Event reference | 7.29 | 21,287 | 1.991 |
| Event state map, raw | 5.53 | 21,281 | 2.134 |
| Event shared rows, deflate | 5.92 | 1,429 | 0.863 |
| Event sparse rows, deflate | 6.65 | 1,160 | 0.858 |
| Dense reference | 6.46 | 8,043 | 1.005 |
| Dense column dispatch | 5.10 | 7,780 | 0.738 |
| Dense packed edges, deflate | 8.42 | 1,637 | 0.262 |
| Product reference | 6.01 | 6,554 | 0.982 |
| Product binary branch | 4.57 | 5,963 | 0.754 |
| Product composite with both dependencies | 13.03 | 827 | 0.199 |

The event state map was 33.4% faster than the reference [24.0%, 45.3%]. Dense packed edges traded roughly 80% fewer wire bytes and a shorter activation for 43.6% higher steady-state latency [25.2%, 63.2%]. The product composite used about one-eighth of the reference bytes but took 92.2% longer per warm request [55.8%, 129.9%]. The product binary dispatch cut warm latency by 25.7% [15.3%, 37.5%]. Different operational objectives select different verified implementations. [Per-family and profile estimates](exp006-evidence/held-out-001/summary.json)

Under cache pressure, event two-symbol dispatch used a median 54.50 MiB of private commitment with 63.52 MiB peak working set. Raw sparse rows used 49.00 MiB of private commitment with 58.08 MiB peak working set. Two-symbol dispatch also added 18.9% warm wall time versus the reference [0.7%, 48.9%] in this profile. The ballast added a measured median 24.05 MiB of private commitment. CPU-contender time was 19–37% of the elapsed block across the eight contended blocks. Smaller process differences are sensitive to allocator state and process startup noise. [Example raw process and contention observations](exp006-evidence/held-out-001/representations-601.json.gz)

## Both-resident dispatch

The five policies served 1,638,400 timed requests on the three retained Experiment 005 fixture families. Fixed uses one fast slot and an indexed fallback. Adaptive retains both fast kernels and uses the Experiment 005 controller over eight arrivals. Both-resident binds the two fast kernels and the rare indexed kernel directly by key. Static picks the fastest calibrated kernel per key. Cost-aware also charges build cost against a short expected service epoch. All use the same trace guard and the local runtime lock. Each timed batch checks every output and final state. [Dispatch summary](exp006-evidence/held-out-001/summary.json) · [Example raw dispatch block](exp006-evidence/held-out-001/dispatch-601.json.gz)

| Profile | Dwell requests | Both-resident wall-time effect vs. adaptive, paired mean [95% interval] |
|---|---:|---:|
| Idle | Stationary | −11.1% [−23.3%, +4.0%] |
| Idle | 8 | −14.6% [−16.0%, −13.0%] |
| Idle | 512 | −9.2% [−25.5%, +14.3%] |
| Same-core contention | Stationary | −10.2% [−13.9%, −6.5%] |
| Same-core contention | 8 | −25.8% [−38.3%, −14.9%] |
| Same-core contention | 512 | +18.6% [−18.4%, +63.8%] |

Both-resident also beat fixed at dwell 8 under idle and contention. The other four fixed comparisons were inconclusive. Static selection beat continuous adaptation in five cells and cost-aware selection did so in two. Cold local installation medians across the cells and arms ranged from 1.80 to 5.16 ms. [Dispatch timing and startup](exp006-evidence/held-out-001/summary.json)

| Strategy | Median warmed working set, MiB | Median warmed private commit, MiB |
|---|---:|---:|
| Fixed | 34.15 | 24.59 |
| Adaptive | 34.47 | 25.53 |
| Both-resident | 34.37 | 25.12 |
| Static | 34.82 | 25.45 |
| Cost-aware | 34.67 | 25.43 |

These full-process medians come from three fresh workers per arm. They include package and interpreter allocations and give no clean estimate of the marginal footprint of two small kernels. The Experiment 005 trace allocation probe supplies the separate 896-byte measurement. [Raw process snapshots](exp006-evidence/held-out-001/dispatch-memory.json)

## Joint representation and placement

Sequential and joint search each used five proposals and the same independent timing workload. Sequential first committed to the generic idle-time winner and then placed that artifact. Joint reordered proposals using destination budgets before scoring representation and node together. The same-pool joint control used the five sequential proposals with joint scoring. The table reports paired changes relative to sequential. Operation includes modeled link and measured local compute and setup terms. The total with search also charges generation, admission and calibration time. The plan-scoring loop itself was outside those timers.

| Destination scenario | Joint operation cost | Joint operation plus search |
|---|---:|---:|
| Thin, frequent restart | −89.73% [−90.01%, −89.42%] | −81.99% [−82.94%, −81.11%] |
| Thin, long epoch | −99.62% [−99.66%, −99.56%] | −99.05% [−99.16%, −98.95%] |
| 60 MiB modeled activation ceiling | −6.59% [−10.89%, −3.48%] | −15.15% [−20.19%, −10.36%] |
| Roomy edge | +1.67% [−2.42%, +8.15%] | −0.13% [−2.85%, +2.91%] |
| Short, low-latency epoch | −2.94% [−3.79%, −2.03%] | −1.57% [−3.50%, +0.25%] |

The 2,200-byte edge budget excluded all 24 sequential winners. Those plans paid modeled origin RPCs while joint could transfer a smaller representation and run locally. The same-pool control captured most of that benefit by keeping packed edges eligible. Topology-aware generation still reduced modeled operation cost relative to that control by 4.40% [2.54%, 6.70%] in the frequent-restart scenario and 15.82% [7.40%, 21.27%] in the long epoch. Those incremental savings also held with search costs included. In the 60 MiB scenario, the measured event macro-dispatch activation exceeded the modeled ceiling at all eight event seeds. In the roomy scenario, the 30.84% mean reduction in wire bytes did not yield a clear total cost improvement. These effects depend on the modeled links, budget and restart semantics. [Scenario inputs and held-out paired effects](exp006-evidence/held-out-001/summary.json) · [Example candidate rejections and selected plans](exp006-evidence/held-out-001/representations-601.json.gz)

## Cumulative discovery

Eight paired sequences each presented eight new contracts. The common stop rule required the full artifact closure to fit within 45% of source bytes and trained warm latency below 50 µs/request. Both arms had the same seven-proposal ceiling. The retained arm prioritized successful layouts from earlier tasks and reused exact proofs for identical stage artifacts. It still verified each new root. The fresh arm retained neither aid. The four product episodes in each sequence reused one component across new cascade and XOR roots, with independent partner stages. [Example cumulative sequence](exp006-evidence/held-out-001/cumulative-601.json.gz)

| Outcome | Retained relative to fresh, paired mean [95% interval] |
|---|---:|
| Proposals and evaluations | −37.50% [−37.50%, −37.50%] |
| Exact logical and macro checks | −37.96% [−39.46%, −36.53%] |
| Verification time | −32.34% [−43.83%, −17.56%] |
| Total discovery wall time | −37.50% [−46.04%, −29.71%] |
| Amortized cost at 512 requests/deployment | −25.96% [−32.84%, −20.14%] |
| Held-out warm latency | +0.21% [−3.45%, +5.21%] |

Proposals fell from 256 to 160. The retained arm selected a previous template on 32 later tasks and reused 24 verified dependency artifacts. Both arms selected the same executable bytes in all 64 pairs, so artifact size and modeled transfer were identical. The amortized mean fell from 55.91 to 40.97 µs/request, including first discoveries, later lookups, trusted activation from memory, one modeled transfer and warm service. Shared-process private-commit snapshots were 38.57 MiB fresh and 38.62 MiB retained at the median. That comparison includes shared interpreter and allocator state. Discovery queries count representation proposals, with the source behavior supplied. The result establishes savings within these recurrent structures and component interfaces. [Cumulative estimates](exp006-evidence/held-out-001/summary.json) · [Artifact-level reuse](exp006-evidence/held-out-001/reuse-ledger.json)

## Independent validation and reproducibility

All 53 regression tests passed, including the 47 existing tests. New checks cover exact checkpoint state, empty traces, chunk concatenation, a reachable output counterexample, ambiguous output-equivalent logical states, malformed compressed and packed artifacts, content-address mismatch, and verified component reuse. The standalone replay independently reconstructed the task specifications and re-ran exact equivalence, checked each held-out artifact's execution and adaptive schedule, and recomputed placement, stopping criteria, aggregate estimates and the reuse ledger from sealed evidence. The replay checked 791 files with canonical manifest SHA-256 `1fb087fdc191ef53a21e1784884cae5b468880ae31e959220b49b8555d5cb909`. The evidence contains 616 content-addressed executables and 144 source records. [Regression tests](tests/test_representation.py) · [Evidence manifest](exp006-evidence/held-out-001/manifest.json)

The measurements verified 1,216,512 timed representation and cumulative requests and 1,638,400 timed dispatch requests. The initial one-seed smoke run and its source snapshot are retained separately. It informed the memory-cap setting and did not contribute to the held-out estimates. A development test initially used a valid packed payload for a rejection case. The fixture now supplies an incorrect length and separately tests the digest and expansion limits. The replay also checked the original sources and evidence manifests for Experiments 001–005. The two fresh Experiment 005 runs and Experiment 006 wrote to new directories. [Development run](exp006-evidence/development-001/environment.json) · [Historical hashes and source inventory](exp006-evidence/held-out-001/environment.json)

The scope is one Windows host, a restricted Mealy grammar, known component interfaces and modeled network paths. Host activity and CPU frequency can vary within an affinity-matched block. The model and hybrid arms were omitted. The results establish resource tradeoffs and the value of retaining compiled structure within this study.

```powershell
python -B -m unittest discover
python -B exp006.py verify exp006-evidence/held-out-001
python -B exp006.py baseline-verify exp006-evidence/baseline-001
python -B exp006.py baseline-verify exp006-evidence/baseline-002
```

For new measurements, use the `run` and `baseline-run` commands with unused output directories.
