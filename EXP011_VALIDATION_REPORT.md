# SOIS Experiment 011 — Proof-carrying compilation and unassisted computational transfer

## Decision

The compositional proof reduced measured source acquisition **94.20%** on matched linked programs. Compiling those programs reduced warm execution wall time **45.41%** versus the linked interpreter and brought the pooled comparison with indexed execution within the study’s uncertainty. Without a supplied sketch, structural retention solved **272 of 344** first encounters versus **208 of 344** for fresh and complete-only search. The types still identified the wrapper template. The learner inferred layout and component choice within that grammar.

The compiled synthesis arm beat the original conventional portfolio in the lifecycle model. A conventional portfolio using the same compact backend was cheaper in every seed. Keep the typed IR for search, evidence and generic fallback. Use the proof and fused templates for supported contracts where compact deployment matters. For known algorithms, emit the same representation directly. The evidence leaves discovery of component boundaries and composition operators open. [Design and proof argument](EXP011_RESEARCH_DESIGN.md) · [Held-out evidence](exp011-evidence/held-out-001/manifest.json)

## Experiment 010 reproduction and bottleneck profile

Replaying Experiment 010 checked 206 archived files, 182 exact executable proofs and 960 matched episodes. The runtime and derived archives replayed independently. Their raw ledgers reproduce the conventional selector’s eight-of-eight wins over combined retention, the **27.63%** acquisition-inclusive lifecycle cost premium [23.15%, 32.10%], twelve distinct linked roots, and the linked executor’s **96.57%** warm wall-time premium over indexed [89.24%, 102.41%]. The before-and-after snapshot covered 13,783 historical evidence and source files with SHA-256 `947890fedaf255ff1223b70861e4f18ede1e5abf3401b2e4bb87c832f39bce6c`. All 87 original tests passed before the new implementation. [Baseline reproduction](exp011-evidence/bottleneck-001/baseline.json)

| Original operation | Median of per-root median wall measurements |
|---|---:|
| Fresh synthesis | 1.716 ms |
| Synthesis with retained component | 133 µs |
| Cold leaf verification | 56.4 µs |
| Cached leaf certificate check | 1.97 µs |
| Full-root verification | 9.86 ms |
| Composition serialization | 11.6 µs |
| In-process dependency linking | 9.90 µs |
| Cold linked activation | 66.6 µs |
| Library dictionary lookup, with benchmark call overhead | 57 ns |
| Direct scalar transition, with benchmark call overhead | 440 ns |
| Direct root kernel loop | 1.76 µs/request |
| Raw compiled-closure dispatch without boundary guards | 2.61 µs/request |
| Checked linked dispatch | 4.75 µs/request |
| Checked indexed dispatch | 2.33 µs/request |

The kernel and dispatch timings use the same 1,024-request traces. They overlap by construction and should not be added. Profiling shows the independent reference, checked type guards and interpreter callbacks dominating root exhaustion. For a representative 1,024-call scan, the profile records 4,096 updates, 4,096 intermediate list appends and 4,096 top-level value checks with additional element checks. The linked dispatch calls through the root, operand and scalar closures. Its scan accumulates into a temporary list and converts the list to the required tuple. In one record loop, traced Python peak above entry was 528 bytes linked versus 464 bytes indexed, with zero retained traced bytes at exit. The allocation peaks describe temporary Python allocations and cannot quantify aggregate allocation traffic or whole-process memory. [Per-root timing, call profiles and traced peaks](exp011-evidence/bottleneck-001/profiles.json.gz)

## H1 — Compositional verification

The verifier checks canonical root bytes and the exact contract, validates the typed context and layout, and exhausts the scalar relation on all 16 input pairs on first enrollment. Reuse rebinds the leaf executable and truth hashes to a local certificate. Each new root still pays for structural checking and an independently derived scalar obligation. The scan proof follows the four transitions by induction, including reset to zero. For records the packed fields, conditional swap, two lane calls and optional dependent call preserve exact equality. The trusted base includes those fixed rules, the leaf checker, the reference contract and the implementation of the two templates. Unsupported contexts go through complete independent checking. [Proof rules](substrate/proof_compilation/verification.py) · [Proof argument](EXP011_RESEARCH_DESIGN.md#independent-verification-and-compilation)

On identical linked bytes, the factor proof reduced source proof wall time **98.92%** [98.88%, 98.97%]. Including observations, synthesis, source serialization, proof, retention and packaging, source acquisition fell **94.20%** [93.95%, 94.51%], from a median paired-block mean of **10.43 ms to 0.595 ms per root**. The compiled arm paid a median **4.05 µs** to lower the verified root. Median source-plus-destination proof was **18.78 ms** for complete checking, **0.169 ms** for linked factor checking and **0.120 ms** with the compiled descriptor. The linked proof cells additionally measured leaf wire encoding and destination decoding. For the ordinary 120-episode model, changing the proof alone lowered total cost **17.65%** [16.07%, 19.51%] against the original linked path. [Matched proof measurements](exp011-evidence/held-out-001/physical-summary.json) · [Cost ledgers](exp011-evidence/held-out-001/lifecycle-summary.json)

The proof corpus rejected eleven deliberate faults. A branch with the right verified leaf and the wrong argument order returned 1 where the reference required 4 at `(0,1,1)`. A changed leaf with a forged truth certificate also failed. An invalid compiled factor was rejected after rehashing and packaging. A valid graph outside the factor rules passed the 1,024-point full checker. A separate process independently admitted twelve serialized descriptors and checked 96 service requests per descriptor. The receiver independently rejected a new, validly addressed descriptor with an incorrect factor. It had no source proof for the accepted descriptors, so their claimed ancestry remained unendorsed. The main replay binds them to the source root proof separately. [Rejected cases](exp011-evidence/held-out-001/negative-cases.json) · [Fresh destination](exp011-evidence/independent-001/fresh-destination.json)

## H2 — Compiled execution and resources

The fixed compiler inlines the 16-byte scalar relation into four specialized scan stages or two packed record lanes with an optional merge. It removes the interpreter’s inner calls and the scan’s intermediate list while preserving input and output guards. The 86-byte executable descriptor carries the contract hash, source root hash, template and layout identifiers, and transition factor. The template code ships with the trusted runtime in this experiment. Including its transport envelope the artifact is **123 bytes**. [Lowering templates](substrate/proof_compilation/lowering.py)

| Matched configuration | Warm wall, median µs/request | Pooled CPU µs/request | Median block activation µs | Median package wire bytes |
|---|---:|---:|---:|---:|
| A. Conventional indexed | 2.22 | 2.50 | 65.64 | 547 |
| B. Linked with exhaustive proof | 4.56 | 4.49 | 92.05 | 386 |
| C. Linked with factor proof | 4.79 | 4.89 | 80.80 | 386 |
| D. Compiled with factor proof | 2.55 | 2.30 | 4.60 | 123 |
| Conventional optimized native | 2.39 | 2.23 | 36.70 | 179 |

Each arm ran the same **393,216 requests** across eight shuffled blocks. The paired warm wall effect was **−45.41%** [−47.89%, −43.17%] for compiled versus linked and **+2.73%** [−15.16%, +13.92%] versus indexed. The paired estimate and the ratio of overall arm medians summarize the data differently. Packed records remained **17.47% slower** [9.92%, 25.54%] than indexed. The stream comparison was inconclusive. The two linked arms execute identical bytes through the same path, so their noisy warm difference measures run-order and host variability. The Windows CPU clock is coarse for small cells. [Matched physical measurements](exp011-evidence/held-out-001/physical-summary.json)

In three clean processes per mode, loading the twelve artifacts once changed working set by at most 8 KiB over the preactivation sample. An amplified residency probe kept 768 live activations. Median added working set was about **8 KiB compiled**, **80 KiB linked** and **1,020 KiB indexed**. Median added private commit was **0 KiB**, **120 KiB** and **1,220 KiB**, respectively. A process starting with committed allocator capacity can accommodate further activations without new commitment. These are observed process deltas with a common fixture catalogue preloaded. They are sensitive to allocator reuse and include the surrounding process. [Isolated process memory](exp011-evidence/held-out-001/process-memory.json)

## H3 — Transfer without supplied sketches

Each learner saw identical task-specific examples, with 24 observations, up to 96 proposals and at most three independent exact checks. The sketch fixed the layout. The partial hint gave layout parity. The behavior-only learner saw the typed signature and examples and enumerated all four layouts for its compatible wrapper. It received neither the evaluator contract ID nor the private scalar rule. The 43 final contracts are disjoint by exact behavior from the numeric teaching and development contracts. Some final contracts appeared in Experiment 010. First encounters refer to the Experiment 011 learner. [Exact split](exp011-evidence/held-out-001/split.json) · [Public search boundary](substrate/proof_compilation/discovery.py)

| Information | Fresh or complete-only, first encounters solved | Structural or combined, first encounters solved | Structural vs fresh discovery wall, including curriculum |
|---|---:|---:|---:|
| Sketch | 336/344 | 336/344 | −27.32% [−37.36%, −13.29%] |
| Partial hint | 208/344 | 272/344 | −26.40% [−32.53%, −17.86%] |
| Behavior only | 208/344 | 272/344 | −22.87% [−25.69%, −19.67%] |

On first encounters in the two taught scalar families, behavior-only structural retention solved **128/128** across sixteen distinct target contracts, versus **64/128** for fresh. It used **576** proposals versus **10,912**. On first encounters outside the taught behaviors, both solved **144/216**. Structural retention used **13,760** proposals versus **12,736** for fresh there, adding 8.04% search work at equal coverage. The behavior-only combined arm solved **599/768** across the entire stream, including repeats, versus **453/768** for complete-only. Its complete-program cache was useful on repeats. Curriculum-inclusive discovery wall fell **23.76%** [−29.69%, −18.06%] against complete-only. These are discovery outcomes. An unsolved episode represents failed search, with conventional service evaluated separately in the lifecycle comparison. [Paired search results](exp011-evidence/held-out-001/discovery-summary.json)

The bounds and priors matter. The types identify the wrapper, the fixed wiring already exposes the scalar call site, and the catalogue deliberately contains opportunities to reuse two known algorithms. The positive result establishes layout and component transfer from examples after withholding the supplied sketch. The unchanged coverage on other tasks and the complement-graph failures delineate the missing mechanism. The learner needs a way to infer intermediate interfaces, compose candidate graphs with more than one possible wiring for the same signature, and rule out wrong decompositions within a practical budget. The independent audit exhausted **58 distinct accepted programs on 73,728 inputs**, including programs outside the compilation fixture. The evidence retains **1,996** unsolved arm episodes and example and exact counterexamples. [Exhaustive discovery audit](exp011-evidence/independent-001/discovery-exact.json.gz)

## Lifecycle and amortization

The eight modeled streams use matched task, demand, restart and link schedules. Each uses measured acquisition, verification, lowering, retention, lookup, activation and service. Transport latency and bandwidth, route and storage schedules, and CPU multipliers are simulated. A source acquisition paid for both curriculum components and the first encounter with each root. A destination cold install paid for independently checking the received artifact, and bounded residency reduced subsequent transfer and proof. The model counts in-memory retention and invalidation and excludes persistent filesystem durability. The conventional control can run its standing origin kernel or transfer a native or indexed artifact. The compiler-parity control also offers an independently verified artifact with the same template and factor, directly encoded from an existing conventional algorithm. Both compact variants use the same measured parameters. [Scenario and cost ledgers](exp011-evidence/held-out-001/lifecycle.json.gz)

| Horizon | Compiled synthesis vs original control, ordinary load | Compiled synthesis vs compiler-parity control, ordinary load |
|---|---:|---:|
| 12 | −24.61% [−27.70%, −21.48%] | +2.97% [2.69%, 3.33%] |
| 36 | −24.41% [−28.44%, −20.87%] | +1.49% [1.41%, 1.57%] |
| 72 | −24.48% [−28.16%, −21.34%] | +1.50% [1.40%, 1.57%] |
| 120 | −32.83% [−35.13%, −30.75%] | +1.51% [1.41%, 1.60%] |

At 120 episodes the equivalent workloads account for **67,441** requests at ordinary load and **2,158,112** at 32-fold load across the seeds. At the higher load, compiled synthesis beat the original portfolio by **25.26%** [23.85%, 26.98%] and cost **0.91%** more [0.87%, 0.95%] than compiler parity. It had sustained modeled savings from the first episode against the original control and no crossover in any seed against compiler parity. In this design the conventional path can emit the same compact representation with no research search acquisition, so repeating that service alone offers no way for synthesis to recover its extra acquisition cost. [Model prefixes and sustained crossovers](exp011-evidence/held-out-001/lifecycle-summary.json)

For a forced cold transfer to the same destination, the compiled root had lower fixed cost than exhaustive indexed admission in all 96 measured cells across three modeled bandwidths. In the 81 cells where indexed execution had the lower per-request slope, the compiled advantage lasted a median **8,707 requests** at 20 MB/s, **17,317** at 260 kB/s and **289,806** at 6 kB/s. These are model thresholds computed from timed local acquisition and warm execution plus wire cost. They exclude the standing origin and compiler-parity route. Compared with retaining the proved linked form and recompiling each cold deployment, retaining the derivative reduced modeled 120-episode cost by roughly **0.08%** at ordinary load and **0.06%** at higher load. The compact descriptor and its retained evidence used a median **7,302 bytes** across curriculum and source roots, versus **9,954** for the general linked form and evidence. [Cold break-even cases and occupancy](exp011-evidence/held-out-001/lifecycle.json.gz)

## Validation and limits

The suite passed **93 tests**, including exhaustive compiler checks for both families, every layout and all six scalar rules. Independent replay checks exact output contracts, deterministic trace and search replay, source and destination byte identity, compiled lineage, rejected examples, and aggregate calculations. The initial pilot is preserved with its source snapshot. It preceded the compiler-parity control and was used for diagnosis. Bootstrap intervals are paired across eight seeds, with a shared task catalogue on one host. Proof generality extends only to the declared bounded template contracts. The two trusted template laws were established by explicit reasoning and exhaustive runtime checks on the contract catalogue, with no mechanized proof of the Python runtime. No model calls or hardware energy measurements were made. [Main manifest](exp011-evidence/held-out-001/manifest.json) · [Independent manifest](exp011-evidence/independent-001/manifest.json) · [Development evidence](exp011-evidence/development-001/manifest.json) · [Pilot source](exp011-evidence/development-001-source.zip)

```powershell
python -B -m unittest discover
python -B exp010.py verify exp010-evidence/held-out-001
python -B exp011.py verify exp011-evidence/held-out-001
python -B exp011_audit.py verify exp011-evidence/independent-001 exp011-evidence/held-out-001
```
