# SOIS Experiment 003 — Stable memory, adaptive computation

## From Experiment 002

Before editing, all 21 tests and the 16-seed evidence replay passed. The saved summaries reproduced 53 versus 2 rare outage completions and 666 versus 792 total outage completions out of 1,664. A mobile backup raised rare completions to 59 and reduced total completions to 517. In correlated runs pinned local cost 857.94 modeled units per seed with service penalties, compared with 954.14 under mobile custody. The double-disk destruction replay showed one irrecoverable capability. Experiment 001 and 002 historical evidence digests are checked before and after each new run.

## System and separate hypotheses

1. **Durable custody.** The primary is an explicit, seed-selected holder. Pinned policies preserve the primary even when it executes little. The existing receipt protocol provisions reserve slots. The primary gives up only the allocated reserve slot and retains its own slot. A dormant slot on the primary does not count as physical redundancy. Reserve destinations must differ from the primary and any already assigned reserve by failure domain.
2. **Computation.** Nodes locally score verified stages they can serve using their own demand and recent execution, with a small penalty for switching an established preference. Advertisements expose soft role preferences, load estimates and execution prices. Requesters combine these with past replies, observed delays and advert age. A receiver still needs the actual verified executable and enough budget. Locally executable stages are tried first. Routing neither installs packages nor modifies slots.
3. **Cache.** Nodes independently acquire needed primitives from observed providers based on past request and execution counts. Same content-addressed admission and capacity limits apply. Protected copies and prepared transfer pins are excluded from eviction. An unresolved or stale advertisement confers no authority to execute or retire. A cache hit means a stage was executed using an unprotected local copy at its worker. It includes worker hits for peer RPCs.

The planned comparisons isolate three effects. Passive to adaptive routing holds package acquisition and custody constant. Adaptive to adaptive-plus-cache adds only cache acquisition. Zero, one and two reserves use the same adaptive computing and caching policy. An adaptive mobile arm shares those noncustodial policies and changes only whether primary custody can migrate. The success criterion is improvement in verified service with zero ordinary custody loss and reasonable lifecycle cost against mobile custody. Throughput and rare service are assessed separately. Fixed roles and an older pinned-local policy test whether adaptive behavior earns its cost.

## Benchmark

| Arm | Enabled policies |
|---|---|
| No peering | Experiment 002 founder spokes and local cache pulls |
| Peer feedback | Experiment 002 peer-demand and unprotected retention |
| Mobile resilient | Experiment 002 mobile custody and feedback |
| Pinned primary | Experiment 002 pinned-local custody and older demand routing and cache |
| Optimized fixed | Pinned custody and an assigned stage layout fitted on separately generated calibration requests. Fixed targets can be acquired from peers. |
| Pinned passive | Pinned custody, ordinary route selection, and initial cached copies only |
| Pinned adaptive | Pinned custody and adaptive route selection, with initial cached copies only |
| Pinned cache | Pinned adaptive plus demand-driven cache pulls |
| Mobile adaptive | Pinned cache policies with mobility enabled for primary slots |
| Pinned reserve | Pinned cache plus one protected rare reserve |
| Pinned two reserves | Pinned cache plus up to two protected rare reserves in distinct domains |

All arms share starting bytes, hardware budgets, request traces, recipes and process/link fault schedules. The independent workload seed stream gives two mixes. Mixed traces rotate regional demand over verified cascade and XOR tasks and primitive jobs. Repetitive traces reuse trace motifs and emphasize repeated local task families. Rare requests use a designated primitive with independent low-frequency sampling. These are executable caches rather than result caches. Optimized fixed sees only separate calibration requests, available package shapes, hardware budgets, and domain topology. Adaptive arms see observations to date and no unsent request or future fault.

The founder and five peers occupy four modeled domains. Independent-profile node failures have separately seeded onset times. Correlated-profile crashes hit both members of the rare primary’s site, with founder loss and a network split. This is an intentionally targeted test, and separate simulated domains do not establish statistically independent real risks. Both profiles measure service before, during, and after disruption.

Each run spans 128 ticks and uses the existing 13-tick job deadline. Demand rotates three times. The before, during and after phases classify jobs by submission tick, using boundaries at 41 and 79. Every node has 3,200 package bytes and nine installed machine states. A separate hardware seed assigns 145, 185 or 240 symbols per tick and a per-symbol price. Every arm on a seed receives the same assignment. Loss settings are 4% with one to two ticks of jitter in the independent profile and 8% with one to three ticks in the correlated profile. Policies generate different packets, so packet outcomes need not match even when process and link schedules do.

The fixed optimizer searches each node’s complete feasible layouts by four coordinate-ascent sweeps. Its calibration objective rewards local service, cheaper remote providers, scarce-stage coverage across domains, and lower copy count. It respects primary pins. The fixed target is chosen before serving held-out work. Filling it requires real simulator transfers, which count in the cost.

Measure verified completions, rare service, online and reachable inventory, losses, split execution, role persistence, worker-level custody/compute/cache occupancy, stage cache-hit rate, transfers, reserve byte-ticks, verified bytes, and recovery time with censoring. Pair arms by seed and report 95% seed-bootstrap intervals. Cost components are modeled; physical energy is outside the experiment.

## Safety and faults

Use the existing package verifier, staged custody protocol, and independent journal reducer. Check pinned primary identity and distinct reserve domains after simulator events. Exercise interruptions around reserve admission, stale advertisements, role changes while handoff is pending, reserve failure, concurrent primary and reserve crashes, dual disk destruction, and cache eviction between stages of an in-flight job. The simulation treats a single table evaluation as atomic. An irrecoverable disk event can erase all physical copies. Such an event is a recorded tolerance boundary, distinct from evicting a protected copy without authority. Bounded replay is evidence for the tested schedules.
