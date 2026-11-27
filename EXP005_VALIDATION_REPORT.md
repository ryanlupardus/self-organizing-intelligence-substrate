# SOIS Experiment 005 — Measured execution and the physical cost of adaptation

## Finding

**The verified fast path reduced kernel time, but neither adaptive policy reliably beat fixed roles on end-to-end time in any of the 45 measured conditions.** Continuous adaptation was slower in 25 conditions and inconclusive in 20. Selective adaptation was slower in 15 and inconclusive in 30. Across 1,215 runs, all three policies served the same matched work. All 1,990,656 requests, including 59,751 designated rare requests, matched the expected output and final state. The experiment found no crossover from 8 through 512 requests per demand phase on this worker and workload. [Paired estimates, uncertainty and service counts](exp005-evidence/held-out-001/summary.json)

In the idle 512-request reversal with cached kernels, continuous adaptation raised the fast-slot hit rate from 48.1% to 83.1%. It still added **0.253 µs per verified request**, with a paired 95% interval of **0.144–0.351 µs**. The selective rule added 0.347 µs [0.173, 0.535]. Demand detection and switching were part of the measured request stream. The kernel saved approximately 0.12 µs when selected, while observing demand and reevaluating each eight-request window had an estimated amortized cost of approximately 0.19–0.23 µs per arrival. [Recorded run and calibration](exp005-evidence/held-out-001/401-idle.json.gz)

## Baseline, provenance and experimental control

Before editing, 38 tests passed and the recorded 480 factorial and 108 selective Experiment 004 runs replayed. That replay retained the ten modeled cost reductions of 2.7–6.8% and the alternation result of slightly higher throughput with higher modeled cost per completion. All 5,724 historical evidence files matched the path-and-content SHA-256 manifests for Experiments 001–004. The 26 original Python files kept their aggregate SHA-256 of `fbc3f8d32f54d47fa5ec71f8dff0459fb1bf7fc5ba33fbd0b460e2425d34ff2f`. The workspace has no Git revision. The held-out measurement source manifest has SHA-256 `8ab64974524a062aee88e2af26792a0f416e73dab9a4b89b07692ecbaffc110a`. The measured runner source is archived alongside that manifest. [Experiment 004 report](EXP004_VALIDATION_REPORT.md) · [Recorded environment and source files](exp005-evidence/held-out-001/environment.json) · [Measurement source snapshot](exp005-evidence/held-out-001/source-measurement.py.snapshot)

The run used an Intel Core i7-1195G7 with eight logical CPUs, 16.74 GB of visible RAM, Windows 11 build 26300, and 64-bit CPython 3.14.7. The Windows High performance plan was active and the computer reported AC power. The worker and each injected contender ran on logical CPU 7. The nine separate workload seeds used retained references from Experiment 004 seeds 277, 281 and 283. Each seed crossed three contention levels, three initialization profiles, and five dwell schedules. Policy orders were balanced within each cell, and the condition and load block orders were randomized. The runner warmed the process and worker before measuring. Other system activity and thermal or frequency changes were uncontrolled. The file timings reflect the host's normal filesystem cache behavior. [Environment and experimental settings](exp005-evidence/held-out-001/environment.json) · [Design](EXP005_RESEARCH_DESIGN.md)

The 34 held-out files have aggregate SHA-256 `7703a04b9a4b00dc182dde71fd2c2840d247ad359b22ef1562407fc60e4d0f2d`. The CPU probe has aggregate SHA-256 `29e664a36c7a8e730f2fda338a2fe69b038ff6d1d2020f5734506bdd187728c7`. Both are hashes of canonical JSON maps from project-relative paths to content digests, using the same scheme as the historical evidence checks.

## Measured costs

Kernel-only times are medians across idle calibration blocks. The conventional indexed loop uses prebound columns. The hand-written binary loop specializes dispatch to two input symbols. These two controls and the new kernel return state and output on the same valid traces. The original interpreter performs additional per-call validation and returns only output. Runtime request timings include a common outside guard, locking and dispatch.

| Kernel on valid traces of 14–30 symbols | Median per trace |
|---|---:|
| Historical `Machine.run` | 2.153 µs |
| Prebound indexed interpreter | 1.398 µs |
| Hand-written binary interpreter | 1.363 µs |
| Verified per-state map | 1.275 µs |

The per-state map's median was about 9% below the prebound interpreter and 6% below the binary control in idle calibration. These are kernel-level point estimates on the three retained fixture families. They do not forecast the gains on different automata, alphabet sizes, or implementations. For local setup and I/O, the separate no-contender microbenchmark measured the following. [Raw calibration block](exp005-evidence/held-out-001/401-idle.json.gz) · [Microbenchmarks](exp005-evidence/held-out-001/micro.json)

| Operation | Median | p95 | p99 |
|---|---:|---:|---:|
| In-memory artifact bytes lookup | 36 ns | 37 ns | 38 ns |
| Preinstalled package lookup under lock | 181 ns | 184 ns | 189 ns |
| Package file read | 99.5 µs | 127.1 µs | 295.1 µs |
| Verify package from in-memory bytes and catalog | 43.2 µs | 44.1 µs | 46.5 µs |
| Read and verify archive package with dependency checks | 325.4 µs | 398.3 µs | 651.9 µs |
| Cold local installation into an empty runtime | 327.5 µs | 532.2 µs | 599.8 µs |
| Lower and check one small table | 2.18 µs | 2.25 µs | 2.35 µs |
| Local pipe round trip with echoed 5-byte payload | 7.8 µs | 8.0 µs | 8.1 µs |
| Persist a state checkpoint with flush and replacement | 1.94 ms | 2.26 ms | 2.53 ms |
| Minimal Python child start and exit | 28.49 ms | 33.20 ms | 37.81 ms |

Retaining two warmed kernels added 896 traced Python heap bytes in the microbenchmark, with a 1,280-byte traced peak above the starting allocation. The final checkpoint was 188 bytes. Those counts exclude shared package and runtime allocations. Cold start for a three-capability worker was about 1.5 ms for the cache-reuse profile and 1.9 ms with revalidation in the idle runs, excluding new process startup. Setup and warmup preceded the operating measurement. The shared calibration probes took a median 96 ms idle, 131 ms under moderate contention and 292 ms under heavy contention. That shared calibration runs outside operating time. [Raw microbenchmarks](exp005-evidence/held-out-001/micro.json) · [Startup and calibration records](exp005-evidence/held-out-001/401-idle.json.gz)

| Representative cell and policy | Request median | p95 | p99 | Verified completions/s |
|---|---:|---:|---:|---:|
| Idle, cached kernels, dwell 512, fixed | 3.2 µs | 4.1 µs | 5.5 µs | 291,938 |
| Idle, cached kernels, dwell 512, continuous | 3.4 µs | 4.8 µs | 6.2 µs | 267,986 |
| Idle, cached kernels, dwell 512, selective | 3.4 µs | 5.0 µs | 7.5 µs | 270,064 |
| Idle, revalidate, dwell 8, fixed | 3.2 µs | 4.1 µs | 5.7 µs | 293,443 |
| Idle, revalidate, dwell 8, continuous | 3.7 µs | 382.5 µs | 459.3 µs | 19,683 |
| Idle, revalidate, dwell 8, selective | 3.5 µs | 5.0 µs | 7.0 µs | 264,063 |

Latency quantiles pool request samples within a cell and throughput is the median across nine runs. A switch occurs synchronously before the next request, so expensive switches show up in upper quantiles and in overall throughput. At dwell 8 the continuous controller switched about 183 times per 1,536 arrivals and its slot hit rate fell to 14.7% from the fixed policy's 49.0%. The selective rule performed zero revalidating switches. In a representative idle dwell-512 cell, measured median switch costs for continuous adaptation were 0.7 µs with reuse and 4.6 µs with rebuilding. In idle dwell 8, revalidation had a median of 370 µs and a p99 of 633 µs. Under heavy contention its p99 reached 32.2 ms. [Latency, transitions, and hit rates by cell](exp005-evidence/held-out-001/summary.json)

## CPU contention and crossover

Short Windows process CPU timestamps showed scheduler-accounting quantization. A supplementary probe used fresh seeds with three 0.6-second windows per policy and load level on cached-kernel, dwell-128 work. It sampled the process clock across the whole window and omitted per-request clock calls. The contender used median CPU shares of 0%, 29.6%, and 69.2% of one logical CPU in that probe. Idle near 100% includes roughly one percentage point of clock quantization. Working set at the end of those windows was 38.3–39.2 MiB across all arms, including the validation workload and measurement process. [CPU probe raw windows and provenance](exp005-evidence/cpu-001/cpu.json)

| Injected load | Process CPU utilization fixed / continuous / selective | Verified completions/s fixed / continuous / selective |
|---|---:|---:|
| Idle | 98.8% / 98.8% / 98.8% | 296,591 / 276,611 / 271,972 |
| Moderate | 72.7% / 69.8% / 71.1% | 217,584 / 198,613 / 195,687 |
| Heavy | 34.8% / 34.8% / 37.3% | 97,669 / 92,928 / 92,344 |

All values in the CPU table are medians from three windows. Heavy contention produced wide variation even at fixed dwell and profile. Fixed throughput ranged from 95,980 to 155,464 per second. No operating policy gain in the main factorial cleared its paired uncertainty. In many contended conditions the intervals also failed to establish a fixed-policy advantage. The separate CPU probe characterizes load and throughput at one workload point. The primary inference comes from the nine-seed factorial.

The setup-only payback is the median switch cost divided by the saved kernel time per additional fast-slot hit, estimated in independent calibration for each seed and contention level. One moderate block had a nonpositive kernel saving and therefore no setup-only payback. The table reports the median of the remaining per-block estimates. [Per-cell crossover estimates and sample counts](exp005-evidence/held-out-001/summary.json)

| Load | Extra slot hits to pay for reuse | Extra slot hits to pay for rebuild | Extra slot hits to pay for revalidation |
|---|---:|---:|---:|
| Idle | 3.1 | 28.1 | 3,269 |
| Moderate | 2.8 | 25.0 | 2,946 |
| Heavy | 3.2 | 28.1 | 3,346 |

To amortize setup and decision costs, a sustained shift needs enough additional slot hits per arriving request to pay for ongoing observations and decisions before any setup can be recovered. Even after perfect detection of the tested 84% versus 13% reversal, the best phase can gain 0.71 slot hits per arrival. With a typical 116–124 ns of kernel savings, that is about 82–88 ns per arrival during that phase. Observation alone measured approximately 100 ns per arrival. Window decisions added about 88–100 ns per arrival, before reconfiguration. Thus the median calibrated model has no finite break-even dwell in the tested operating regimes. A sustained shift might pay for itself with a larger kernel gain or cheaper demand signal. This study did not measure such a crossover. [Recorded calibration and sample variability](exp005-evidence/held-out-001/summary.json)

## Simulation versus measurement

Experiment 004 assigned the warm path about 60% of normal symbol credits, charged 16 symbol credits per initialization and modeled two ticks of warmup. The 2.7–6.8% savings applied to complete historical simulator runs with separate communication, caching, and custody terms. Experiment 005 times a single worker. It also calculates a matched-trace legacy projection using the original rounded warm-symbol credits and 16-credit setup for the observed local role history. That projection isolates those two coefficients. It has no simulated tick downtime or network costs. [Historical factorial](exp004-evidence/held-out-001/summary.json) · [Matched-trace projections](exp005-evidence/held-out-001/summary.json)

- On the measured role histories, the legacy credit projection favored continuous adaptation in 27 of 45 cells, covering all dwell-32, dwell-128 and dwell-512 combinations. In 14 of those cells the wall-clock interval instead favored fixed. In the other 13 the elapsed comparison was inconclusive. At idle dwell 512 with reuse, the projection gave continuous adaptation 16.2% fewer credits. The measured paired effect added 0.253 µs per completion.
- At idle dwell 8 with reuse, the original credit direction held. The score increased by 26.8% and wall time increased by 0.756 µs per verified request [0.426, 1.216]. Revalidation made the same bad switching sequence much more expensive and was outside the old fixed initialization assumption.
- The historical speedup assumption overestimated the benefit of warming a short trace on this runtime. The common 16-credit switch charge missed orders-of-magnitude differences between activating a retained kernel, rebuilding it and revalidating the artifact. Local setup medians are useful for calibration. Contention and filesystem scheduling still made expensive switches unpredictable.
- The revised additive cost model uses independently sampled kernel, observation, decision and setup costs with observed switch counts and slot hits. It predicts a fixed advantage in all 45 conditions for each adaptive arm. The paired wall-time data support that direction in 25 continuous and 15 selective conditions. The revised model significantly underpredicted overhead in 18 continuous and 11 selective conditions by the paired residual interval. The remaining residual intervals included zero. No interval supported overprediction. This is a retrospective local calibration using observed choices. It has not been validated as a forecast for a distributed workload.

## Verification, failure records and interpretation

All 47 tests passed. The replay reconstructs references, validates the three retained package families, checks all replayed outputs and states, and recomputes the timing summaries from raw retained samples. Fault tests cover concurrent revision races and role changes, malformed packages, missing dependencies, initialization failure, cache invalidation, storage and trace limits, interrupted checkpoint replacement, and restart recovery. A failed initialization keeps the previous slot and ordinary execution remains available. Switching and invalidation cannot write the admission registry or custody data. The initial fixture expected a flat task list and the first archive replay compared JSON lists with Python tuples. Both failures were retained. Fixing replay required canonical schedule comparison and left the primary timings and measurement code unchanged. [Directed failure and recovery sequence](exp005-evidence/held-out-001/faults.json) · [Fixture failure](exp005-evidence/development-001/initial-fixture-failure.json) · [Replay discrepancy](exp005-evidence/held-out-001/replay-discrepancy.json)

Retained automata completed the workload locally with zero inference calls. The study demonstrates a reusable, content-addressed executable and a small kernel gain over two local conventional interpreters. It contains no direct measurement of repeated LLM latency, model energy, new discovery costs, network transfer or compositional reuse. Discovery and composition remain supported by earlier experiments under their own measures. The 7.8 µs pipe echo characterizes same-machine communication only. The experiment measured no joules. A physical energy claim requires an available calibrated power measurement, coverage of host idle and active power, matched work and service levels, and accounting for setup, transfers, storage and persistence. Process time, utilization and lower latency do not provide that measurement.

## Experiment 006 recommendation

Start with alternative representations of the same verified function. Compare a prebound indexed table, per-state maps, and an optimized hand-written baseline with a compact indexed encoding or an independently checked composed representation. Capture initialization, steady-state latency, memory footprint and encoded bytes on heterogeneous local resource profiles. Compare representation-only and placement-only optimization with a joint search on held-out workloads. Include the simpler policy that keeps both kernels resident and chooses by capability key when the memory budget permits. Two kernels used less than 1 KiB of incremental traced heap in this fixture, so a single adaptive slot must justify its restriction. Charge search, verification, warmup and migration separately. Measure physical energy only after a meter or counter with documented domain coverage becomes available. [Roadmap](ROADMAP.md)
