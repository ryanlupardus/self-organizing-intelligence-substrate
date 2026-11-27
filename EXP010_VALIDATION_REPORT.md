# SOIS Experiment 010 — Generalizable computational invention

## Result

Classical synthesis constructed two independently verified scalar functions that were absent from the initial executable component library. Both transferred from numeric tasks to held-out event scans and binary record transformations. Keeping the components reduced the cost of searching for those tasks. It also reduced the full 120-episode lifecycle cost by **0.97%** against fresh synthesis. Keeping reusable components, full solutions and search history together reduced cost by **1.89%** against complete-program retention alone. The conventional origin-or-transfer selector remained cheapest. Combined retention cost **27.63% more**, and no seed recorded a sustained crossover against conventional. [Main evidence](exp010-evidence/held-out-001/summary.json) · [Crossover analysis](exp010-evidence/analysis-001/derived.json.gz)

## Experiment 009 reproduction

The 144-episode shift ledgers reproduced −74.44% [−79.55%, −69.33%] versus always remote and −0.42% [−1.11%, −0.005%] versus always transfer for the conventional selector. Both synthesis-enabled forecast policies cost more than the conventional selector in all three regimes. On the 4 kB/s rare-reserve fixture, synthesis won six of six seeds. Median modeled completion costs were 61.24 ms for synthesis, 70.68 ms for known transfer, and 132.01 ms for RPC. Paid centralized coordination added 17.04%, 0.39% and 0.48% over independent forecast selection in fast RPC, bulk and shift. [Recomputed effects](exp010-evidence/baseline-001/reproduction.json)

The historical auditors replayed 379 main evidence files, 425 exact admissions and 18 matched blocks. The independent supplement replayed 24 compositional proofs, 24 custody controls, eight IPC cells and 18 physical CPU cases. A new live capture repeated source synthesis, transfer, independent admission and reuse in two separate processes. Both requests returned 64 verified results using the same 188-byte executable. The first call used 451 source proposals and the second used zero. All 80 original tests passed. A before-and-after content inventory covered 13,502 historical files with SHA-256 `e2eb28b34649f2f1a6de055c9aeebf4f1ac2afd7f122a25dcc6c425c0a668fb2`. The workspace had no Git metadata, so source revisions use file hashes. [Live reproduction](exp010-evidence/baseline-001/physical-live-reproduction.json) · [Prior validation](EXP009_VALIDATION_REPORT.md)

## Discovery boundary and exact contracts

The prior engine could invent bounded expressions over three four-bit coordinates, call typed scalar functions, and fall back to a projected transition table. It searched expressions by size and oracle truth lanes. Its representation and verifier remained tied to a finite Mealy transition contract. On the four main Experiment 009 families, it emitted the same executable bytes as the strong projected baseline. [Discovery boundary audit](EXP010_RESEARCH_DESIGN.md#baseline-and-discovery-boundary)

Experiment 010 exposes numeric functions, ordered stateful scans, binary field transformations, and directed reachability with explicit finite inputs. A scan takes four events, a two-bit accumulator and a reset bit. Record transforms unpack, reorder, combine and repack fields in a typed binary format. Graph tasks use labeled directed graphs on three vertices, a seed set, and a direction bit. Reference reachability uses a distance-bounded graph traversal. IR execution uses bounded set propagation. Numeric, record, graph and stream roots have 16, 512, 1,024 and 2,048 exhaustive input cases, respectively. The reference is independently implemented and exact for these declared domains. The main archive contains 182 distinct admitted executables covering 221,824 root input cases and 1,601,472 measured service calls. [Contracts](substrate/bounded_contracts.py) · [Executable profiles](exp010-evidence/held-out-001/profiles.json.gz)

The numeric curriculum used saturation and absolute difference. The held-out catalogue contained 39 stream, record and graph contracts. The nine development contracts and the 41-contract final catalogue had zero exact behavioral overlap. Development exercised different layouts and some of the same primitive operations. The evaluation workload reused complete roots intentionally. Across families the scalar semantics are shared by design, with different root inputs, outputs and dependency structures. The search receives the sketch, layout and sampled root examples. Only the independent verifier uses the private rule after proposal generation. In particular, this evaluates transfer into supplied compositions. It leaves learning the composition itself open. [Split evidence](exp010-evidence/held-out-001/split.json)

## Invention and transfer

| Numeric induction | Synthesized typed structure | Exact equivalence to a known algorithm |
|---|---|---|
| Two-bit saturating sum | `cap(sum(a,b))` | Saturating addition |
| Two-bit distance | `sub(max(a,b),min(a,b))` | Absolute difference |

Both structures and both full-domain semantic signatures were absent from the primitive starting library. Semantic comparison exhausts both input orders and identifies swapped parameters. Both functions have optimized conventional equivalents. The invention claim is relative to the initial library and bounded grammar. A table generated from an existing function is counted as a known transformation. Changing graph layout, traversal budget or syntax alone carries no algorithmic novelty claim.

Structural retention composed reusable calls into 12 distinct held-out executable roots, six in each of the scan and record families. Across all seeds this produced 292 linked solutions in 764 scan and record episodes. On those linked episodes, proposal counts dropped from 16,278 to 437 and measured generation wall time dropped from 500.31 ms to 56.67 ms. Rechecking the linked roots still cost 2.84 s in source proof time, including dependency processing. The graph family produced no scalar transfer. Classical enumeration could verify bounded propagation, but failed on all 53 episodes requiring reachability over the complement graph. Conventional service handled those episodes. An independent local-process fixture admitted a streaming root and then a different record root using the same locally verified leaf. It rejected an intentionally wrong third root with a valid content address at packed input `(0,5,0)`, where the required output was 1 and execution returned 9. [Family and acquisition ledgers](exp010-evidence/analysis-001/derived.json.gz) · [Local destination trace](exp010-evidence/analysis-001/local-ipc.json)

## Lifecycle economics and crossover

Eight paired seeds ran 960 matched episodes and 65,210 equivalent verified requests per policy. A policy pays for observed examples, candidate generation, successful and failed exact source checks, library operations, destination admission, activation and service. Dependency decoding and resolution are charged within proof and activation. Source catalogue capacity is bounded, and destination maintenance includes evictions and invalidation after restarts. The main model transfers leaf envelopes with each cold linked root. Within a resident root there is no second transfer. Library and destination capacities record payload sizes under conservative modeled memory envelopes. The physical IPC fixture separately demonstrates a receiver reusing the leaf across roots.

The endpoint adds local measured wall costs and modeled serial transport, queue and resource costs. It excludes offline experimental calibration shared by the counterfactual arms. The established conventional origin is already verified and resident. Cold conventional transfers pay for proof. Windows process CPU and process working set are separate measures. The main process began with a 59.8 MB working set and ended at 74.4 MB, with sampled peak working set 147.1 MB and final private commit 61.8 MB. These numbers cover the whole benchmark process. [Cost design](EXP010_RESEARCH_DESIGN.md#economics-and-substrate-comparisons) · [Process memory](exp010-evidence/held-out-001/process-memory.json)

| 120-episode comparison | Paired change in lifecycle cost | Paired change in proposal count |
|---|---:|---:|
| Structural retention vs fresh | −0.97% [−1.59%, −0.28%] | −51.53% |
| Complete retention vs fresh | −28.26% [−30.10%, −26.35%] | See seed ledgers |
| Combined retention vs complete | −1.89% [−3.79%, −0.76%] | −47.15% |
| History only vs fresh | +0.57% [−1.25%, +2.11%] | See seed ledgers |
| Combined retention vs conventional | +27.63% [+23.15%, +32.10%] | Conventional makes zero proposals |
| Selective synthesis vs conventional | +23.46% [+20.14%, +27.54%] | Conventional makes zero proposals |

Intervals are paired 95% seed bootstrap intervals over eight workload sequences. The seed blocks share the task catalogue. At episode 12 the combined effect against complete retention was inconclusive. It was −0.62% at 36 and −0.62% at 72. By episode 120 combined retention cost less than complete-only in all eight seeds, with last uninterrupted crossovers beginning between episodes 4 and 112. Complete-program reuse accounts for most of the advantage over fresh search. The structural-only comparison isolates the policy with retained components and their local leaf certificates. History alone showed no clear cost advantage. At the full horizon structural retention paid 8.63 s of pooled source exact proof versus 0.51 s of proposal generation. The selective threshold avoided many attempts, yet paid acquisition costs that the conventional selector avoided. [Paired seed results](exp010-evidence/held-out-001/summary.json)

## Physical service and substrate-aware search

In a separate physical check, each of the four representations served the same 196,608 requests under randomized matched order. The linked runtime took 96.57% more wall time per request than the indexed control [89.24%, 102.41%] and 73.37% more than optimized native code [69.47%, 76.64%]. Compared with the same synthesized body inlined, linked execution was comparable at −0.11% [−1.69%, +1.62%]. Process CPU timing was coarser, especially for individual record batches. Indexed execution also led on pooled CPU. Median cold linked packages used 386 bytes versus roughly 189–190 bytes for inlined bodies. Even with a destination-resident leaf, the linked root alone was larger in all 12 observed pairs, so there was no copy-only break-even from smaller wire size. [Matched CPU and wall study](exp010-evidence/runtime-001/summary.json) · [Package analysis](exp010-evidence/analysis-001/derived.json.gz)

The 216 placement cases matched candidate caps across generic and destination-guided search. Fast links favored the known portfolio. The resource-guided alternative used a known scalar lookup rewrite under the highest simulated CPU penalty. It changed 48 candidate pools and five route choices. In that regime it reduced operating cost by 0.32% [0.07%, 0.59%] versus joint choice over the generic pool. Including acquisition and verification raised total cost by 8.49% [3.72%, 13.20%] against that same comparator. Joint choice over the identical generic pool produced zero operating-cost improvement over sequential selection. Over all placement cases only eight operating choices deployed a synthesized candidate from the guided pool. The reported link costs, CPU multipliers and placement caps are scenario parameters. [Placement evidence](exp010-evidence/held-out-001/summary.json) · [Resource breakdown](exp010-evidence/analysis-001/derived.json.gz)

## Limits and reproducibility

The shared scalar interface and composition sketches create controlled opportunities for reuse and set a strong prior on what the learner can find. Untaught scalar rules and complement reachability test poor or absent reuse. The experiment remains finite and narrowly bounded. Two-bit arithmetic is exact. The study offers no evidence for scalable graph synthesis, emergent decomposition, numerical error guarantees, performance on other physical hosts, or energy consumption. The classical pipeline used zero model calls and tokens. No usable configured local model was found in the local checks, so neural guidance was unevaluated.

The full suite passed 87 tests. Main replay independently rechecked 206 sealed files, 182 executable proofs and 960 episodes. Additional replay checked the matched runtime trials, crossover arithmetic, retained refutations and IPC outputs. The pilot is preserved separately and replays 36 episodes and 42 proofs. No historical artifact was edited. [Main evidence manifest](exp010-evidence/held-out-001/manifest.json) · [Runtime evidence manifest](exp010-evidence/runtime-001/manifest.json) · [Development evidence](exp010-evidence/development-001/manifest.json)

```powershell
python -B -m unittest discover
python -B exp010.py verify exp010-evidence/held-out-001
python -B exp010_analysis.py verify exp010-evidence/analysis-001 exp010-evidence/held-out-001
python -B exp010_runtime.py verify exp010-evidence/runtime-001 exp010-evidence/held-out-001
```
