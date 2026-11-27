# SOIS Experiment 004 — Validation report

## Finding

**Continuous adaptation lowered modeled cost per successful request in all ten sustained-shift conditions, by 2.7–6.8%. None of the 12 conditions demonstrated both higher throughput and lower cost per completion.** At stable demand the cost difference was inconclusive. Under five alternating reversals, adaptation completed 0.40 more requests per run and cost 2.0% more per completion. The evidence supports a conditional cost advantage for the modeled execution slots under sustained change. It does not establish a joint throughput and cost crossover.

The protected reserve independently improved service for the usual rare task in most conditions. Its benefit should be assessed against the rare service target and common-work cost. In the correlated failure condition, scarce-task service improved while overall completion fell in the point estimates. Selective adaptation reduced switching in every secondary condition. It saved cost against continuous adaptation during stable and alternating demand, but was generally slower to capture the cost benefit of a sustained shift.

## Reproduction and validation

Before implementation, all 30 Experiment 003 tests passed and all 528 benchmark runs replayed. The prior findings matched, including the 12.6–13.4% modeled cost reduction, the correlated rare-service sequence of 56, 118, and 122 completions per 185 requests, and the 2–3 versus 9–20 completions per 336-request run from routing and caching. The optimized fixed-role control remained the prior throughput leader. Experiment 003 was replayed again after the shared execution and cache hooks were added.

Experiment 004 passed **38 automated tests**. The factorial completed **480 runs across 10 new seeds**, with **221,760 requests and 209,268 verified completions**. The post-factorial selective experiment completed **108 runs across six different seeds**, with **49,896 requests and 47,228 verified completions**. Both replayed. A separate journal reducer checked admission, receipt, and release ordering. The task evaluator verified every served output. With reserve level held constant, the storage and custody history digests matched for all role-policy comparisons, including the secondary arms. No role policy released a primary custody slot or lost an essential capability under the benchmark faults. The checksums of all 774, 1,136, and 2,124 historical evidence files in Experiments 001, 002, and 003 matched.

[Factorial results and intervals](exp004-evidence/held-out-001/summary.json) · [Selective results and rollback fixture](exp004-evidence/selective-001/summary.json) · [Development run](exp004-evidence/development-001/summary.json)

## Crossover across demand and resource conditions

The four completion columns give totals out of **4,620 requests per arm and condition**. A and B are fixed, C and D adaptive, and B and D have a reserve. Effects are adaptive minus fixed, averaged across the two reserve levels within each seed. Brackets are descriptive 95% intervals from 4,000 bootstrap resamples of the 10 paired seeds. Cost per successful request uses modeled lifecycle cost divided by verified completions within a run. The classification requires both intervals to support improvement. All 12 conditions failed that joint test.

| Condition | Mean regional TV | Shifts | A | B | C | D | Δ completions per run | Δ cost per completion |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Stable | 0.00 | 0 | 4,430 | 4,445 | 4,430 | 4,445 | +0.00 [−0.65, 0.55] | +0.005 [−0.0004, 0.010] |
| Gradual drift | 0.60 | 1 | 4,423 | 4,439 | 4,422 | 4,440 | +0.00 [−0.20, 0.25] | −0.043 [−0.053, −0.034] |
| Abrupt reversal | 0.89 | 1 | 4,384 | 4,418 | 4,385 | 4,424 | +0.35 [−0.05, 0.85] | −0.105 [−0.117, −0.095] |
| Alternating reversal | 0.48 | 5 | 4,381 | 4,413 | 4,384 | 4,418 | +0.40 [0.15, 0.70] | +0.033 [0.022, 0.045] |
| Rare task promoted | 0.90 | 1 | 4,435 | 4,434 | 4,433 | 4,428 | −0.40 [−0.85, 0.10] | −0.074 [−0.087, −0.060] |
| Novel compositions | 0.93 | 1 | 4,374 | 4,407 | 4,383 | 4,409 | +0.55 [0.00, 1.20] | −0.087 [−0.102, −0.070] |
| Reversal, higher latency | 0.89 | 1 | 4,271 | 4,290 | 4,269 | 4,296 | +0.20 [−0.95, 1.30] | −0.102 [−0.119, −0.084] |
| Reversal, higher transfer price | 0.89 | 1 | 4,384 | 4,418 | 4,385 | 4,424 | +0.35 [−0.05, 0.85] | −0.105 [−0.117, −0.095] |
| Reversal, tighter CPU | 0.89 | 1 | 4,384 | 4,416 | 4,386 | 4,423 | +0.45 [0.00, 1.10] | −0.112 [−0.123, −0.101] |
| Reversal, tighter storage | 0.89 | 1 | 4,371 | 4,401 | 4,374 | 4,403 | +0.25 [−0.40, 0.95] | −0.047 [−0.067, −0.032] |
| Reversal, regional isolation | 0.89 | 1 | 4,264 | 4,303 | 4,264 | 4,305 | +0.10 [−0.70, 0.75] | −0.110 [−0.121, −0.098] |
| Reversal, correlated failure | 0.89 | 1 | 4,085 | 4,045 | 4,082 | 4,041 | −0.35 [−1.40, 0.40] | −0.091 [−0.109, −0.071] |

Total variation compares regional task probabilities with the calibration distribution. The alternating schedule had the same 0.89 peak TV as the sustained reversal, with a new direction every 15 ticks. Its mean TV was lower because some batches returned to the calibration pattern. Magnitude alone was therefore insufficient to explain cost advantage. This experiment compared dwell schedules. It did not locate a continuous minimum dwell time or a universal TV threshold.

The calibration model generated neither of the new held-out composition task IDs. The novelty shift therefore tests different work as well as a different distribution. The promotion condition raised a baseline-rare direct task from 3% to 73% and reduced the usual regional favorite to 3% direct demand. Its rare-service counts refer to the designated task, even after it became popular.

Reversal variants preserved the cost advantage under higher latency, tighter CPU, isolation, and correlated faults. Tighter storage reduced the modeled saving from 6.4% to 2.7%. The transfer-price case reprices the same matched storage actions, so throughput is identical to the reference reversal. It shows that the cost advantage was insensitive to this tariff change under the common cache policy. It does not establish which acquisition policy is preferable at high transfer prices.

## Reserve main effect and interaction

Every one-reserve run successfully provisioned a protected copy. Reserve placement was separate from role choice. The table gives direct designated-task completions by arm and selected reserve main effects, averaged across role policies within seed. These are across the full run. The raw results also record post-shift total and rare service, from which common service is derived.

| Condition | Rare denominator per arm | A | B | C | D | Reserve Δ rare per run | Reserve Δ total per run |
|---|---:|---:|---:|---:|---:|---:|---:|
| Stable | 144 | 125 | 137 | 124 | 137 | +1.25 [0.55, 2.10] | +1.50 [0.25, 2.85] |
| Reversal | 149 | 124 | 143 | 124 | 143 | +1.90 [1.40, 2.40] | +3.65 [1.90, 5.55] |
| Alternating | 149 | 126 | 142 | 126 | 142 | +1.60 [1.00, 2.30] | +3.30 [1.10, 5.85] |
| Promotion | 2,140 | 2,014 | 2,018 | 2,016 | 2,018 | +0.30 [−0.15, 1.05] | −0.30 [−1.50, 0.90] |
| Reversal with isolation | 149 | 117 | 141 | 117 | 140 | +2.35 [1.70, 2.95] | +4.00 [−0.90, 8.40] |
| Reversal with correlated failure | 149 | 114 | 132 | 114 | 131 | +1.75 [1.10, 2.40] | −4.05 [−12.00, 3.15] |

Under correlated failure, the reserve point estimate traded roughly 5.8 common completions per run for 1.75 additional designated-task completions. The interval for the net total difference includes zero. The reserve and role interaction for total completions crossed zero in all 12 conditions. For the reference reversal the interaction was +0.50 [−0.20, 1.30] completions per run, with zero interaction for rare service. In these settings, the reserve drove the rare-service improvement. The role change primarily affected operating cost.

## Accounting for reconfiguration

The table averages over seeds and reserve levels. Initializations include process restarts in both arms. Warmup node-ticks count time when the slot’s acceleration is unavailable while its node is online. A stage can still run normally. Route cost includes scoring candidate providers for either role policy, while adaptation score cost covers evaluating alternative local roles. Mean modeled total also includes execution, networking, verification, storage and record maintenance.

| Condition and mode | Role changes | Warmup node-ticks | Initialization cost | Route decision cost | Role candidate cost | Mean modeled total |
|---|---:|---:|---:|---:|---:|---:|
| Stable, fixed | 0 | 4.0 | 1.45 | 0.91 | 0.00 | 642.29 |
| Stable, adaptive | 3.35 | 10.7 | 3.61 | 0.90 | 0.72 | 644.65 |
| Reversal, fixed | 0 | 4.0 | 1.45 | 1.12 | 0.00 | 721.83 |
| Reversal, adaptive | 9.55 | 22.4 | 8.41 | 1.11 | 0.72 | 676.03 |
| Alternating, fixed | 0 | 4.0 | 1.45 | 1.40 | 0.00 | 713.51 |
| Alternating, adaptive | 19.35 | 42.0 | 15.38 | 1.40 | 0.72 | 728.53 |

For example, the reversal’s zero-reserve arms each averaged six attempted executable sends, 5.9 cache admissions, 5.9 evictions, and 1,663,766 executable byte-ticks. Their wire bytes were 202,819 fixed and 202,736 adaptive. The role changes did not generate package moves. The one-reserve counterparts each averaged 7.2 attempted executable sends, 5.7 cache admissions, 6.7 evictions and 1,667,571 executable byte-ticks. The journal records distinguish attempts, confirmed installs, and protected commits. Common discovery, calibration and warmed bootstrap are setup outside the operating total. Initialization and decision charges are modeled costs. Controller operation counts are priced separately from the per-tick transducer capacity.

For the reference reversal, mean recovery by the two-batch criterion was 35 ticks for all four arms. The deliberate outages overlap the demand shift. The metric measures service recovery under both influences. Alternation censored 119 of 200 shift windows across the four arms, and most recovered windows did so in about five ticks. The results provide no evidence that changing roles materially shortened recovery.

## Selective adaptation on fresh seeds

The secondary study used one reserve for every mode. Cost is modeled per successful request. Completion counts are out of 2,772 in each cell. The selective policy evaluated two successive local windows, paid initialization on a trial, and retained or rolled back the assignment using an observed local work estimate. That counterfactual is approximate because selecting a role can change which work arrives at a worker.

| Condition | Completed, fixed / continuous / selective | Cost per completion, fixed / continuous / selective | Changes per run, continuous / selective | Selective rollbacks |
|---|---|---|---|---:|
| Stable | 2,676 / 2,675 / 2,675 | 1.468 / 1.478 / 1.466 | 6.67 / 1.33 | 3 |
| Reversal | 2,660 / 2,657 / 2,657 | 1.697 / 1.600 / 1.612 | 13.67 / 7.67 | 5 |
| Alternating | 2,654 / 2,656 / 2,654 | 1.678 / 1.713 / 1.695 | 21.50 / 8.67 | 18 |
| Novel | 2,642 / 2,643 / 2,642 | 1.964 / 1.899 / 1.907 | 11.33 / 5.17 | 5 |
| Reversal, tighter CPU | 2,657 / 2,655 / 2,655 | 1.704 / 1.607 / 1.622 | 14.33 / 8.17 | 6 |
| Reversal, correlated failure | 2,456 / 2,458 / 2,456 | 1.700 / 1.627 / 1.633 | 13.33 / 6.50 | 3 |

Against continuous switching, selective adaptation lowered cost per success on stable traces by 0.0122 [0.0018, 0.0216] and on alternating traces by 0.0180 [0.0018, 0.0372]. The selective versus fixed cost intervals for those two patterns included zero. On sustained reversal and the tight-CPU variant, selective saved against fixed and cost more than continuous. No selective comparison supported an improvement in total throughput. The directed rollback restored the previous slot and charged both initializations. [Rollback trace](exp004-evidence/selective-001/faults/rollback.json.gz)

## Safety and limits

The six directed factorial cases exercise a demand shift during partition, a crash during warmup, reserve failure, a dropped executable acquisition and retry, cache eviction after dispatch with a stale advertisement, and simultaneous adaptation by separate nodes. The stale route missed and retried without using absent bytes. The reserve failure left primary service available. The phase-change and crash traces retained all durable slots. Journal verification and replay are evidence for these bounded schedules. The destructive disk-loss boundary remains the one tested in Experiment 003.

The cost advantage depends on the declared warm-slot credit model, trusted local admission and simulated failure and transport behavior. The tests do not measure actual accelerated kernel performance, physical energy, or real domain independence. The development case for tight storage gave a positive single-seed crossover. Its held-out completion interval included zero. It remains in the archive as a check against single-seed decisions.

[Warmup interruption](exp004-evidence/held-out-001/faults/crash-during-warmup.json.gz) · [Partition shift](exp004-evidence/held-out-001/faults/shift-during-partition.json.gz) · [Stale cache trace](exp004-evidence/held-out-001/faults/eviction-stale-ad-between-stages.json.gz)

## Implications and Experiment 005

Keep protection and cache policy independent of execution roles. The reserve is justified by the rare service objective, and common-work cost can govern role policy. Fixed roles are a parsimonious control for steady and fast-cycling demand. Continuous adaptation buys modeled cost savings when a shift persists. The tested selective rule reduced unnecessary switches but did not beat both alternatives.

Experiment 005 should measure a real, independently verified fast path for an installed Mealy primitive, including initialization time and execution throughput. Then sweep demand dwell time, warmup delay, and CPU load independently while holding admission, cache policy, and reserve level fixed. Predefine a general service tolerance and a separate rare-service target. This will test whether the sustained-shift savings survive measured execution costs and where adaptation first earns its setup cost.
