# SOIS Experiment 003 — Validation report

## Result

Pinned memory with adaptive execution, opportunistic caches and one protected rare reserve improved verified service over the earlier mobile-resilient policy while lowering modeled cost. The stronger matched controls qualify the result. Pinned custody alone was cheaper than mobile custody with the same execution and caching policies, with similar or slightly lower throughput. The optimized fixed-role baseline completed the most requests in both fault profiles, and its modeled cost was below the adaptive pinned policies.

The layer ablations attribute most of the throughput gain to caching. Adaptive routing made a smaller gain without changing what was stored. A first protected reserve increased rare service during disruption from **96 to 149 of 185** requests under independent faults and from **56 to 118 of 185** under correlated faults. A second reserve added five and four rare completions respectively, reduced overall service, and cost more.

## Baseline and validation

Before editing, all 21 Experiment 002 tests passed and the 16-seed evidence replay reproduced all four protected capabilities, 53 versus 2 rare outage completions, 666 versus 792 total outage completions out of 1,664, and the six extra rare completions with lower total service under the mobile backup policy. The pinned-local cost advantage and the double-disk loss trace also matched.

Experiment 003 passed **30 automated tests**. Its held-out suite replayed **528 runs** across 12 new seeds, 11 arms, two workload mixes and two fault profiles. It included **177,408 submitted requests**, **146,344 verified completions**, and **10 directed fault schedules**. Every returned result was independently checked against its evaluator reference. The separate journal reducer checked exact-byte delivery, durable prepare, receipt and release ordering. An additional audit checked that pinned runs never released a primary slot and allocated each reserve to a distinct declared domain.

The first held-out attempt stopped on seed 257 with Windows access denied during atomic index replacement. Eight completed seeds and the pending index remain in that attempt. A bounded retry now repeats the same atomic replacement on temporary Windows access or sharing errors. The fresh run completed all 12 seeds and replayed. The historical digests still cover all 774 Experiment 001 and 1,136 Experiment 002 evidence files.

[Complete results](exp003-evidence/held-out-002/summary.json) · [Settings](exp003-evidence/held-out-002/settings.json) · [Interrupted first attempt](exp003-evidence/held-out-001/failure.json)

## Service and availability

Rows pool the mixed and repetitive workloads within each fault profile. Each arm received 8,064 requests, including 490 direct rare requests. The disruption window contained 3,072 requests, including 185 direct rare requests. Requests submitted to an offline client stay in the denominators. Losses count essential capabilities with no durable copy at run end, summed across runs. Online availability is the fraction of essential capability-ticks with at least one online verified copy.

| Policy | Independent total | Independent during | Independent rare during | Independent losses | Correlated total | Correlated during | Correlated rare during | Correlated losses |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| No peering | 5,137 | 1,635 | 16 | 38 | 4,692 | 1,174 | 18 | 23 |
| Peer feedback | 6,903 | 2,249 | 24 | 30 | 6,345 | 1,736 | 20 | 26 |
| Mobile resilient | 7,336 | 2,376 | 131 | 0 | 6,423 | 1,705 | 86 | 0 |
| Pinned primary | 7,373 | 2,399 | 94 | 0 | 6,484 | 1,730 | 58 | 0 |
| Optimized fixed | 7,416 | 2,455 | 102 | 0 | 6,656 | 1,875 | 70 | 0 |
| Pinned passive | 7,125 | 2,186 | 90 | 0 | 5,913 | 1,405 | 50 | 0 |
| Pinned adaptive | 7,174 | 2,235 | 90 | 0 | 5,976 | 1,429 | 50 | 0 |
| Pinned cache | 7,382 | 2,416 | 96 | 0 | 6,464 | 1,701 | 56 | 0 |
| Mobile adaptive | 7,394 | 2,425 | 119 | 0 | 6,533 | 1,757 | 70 | 0 |
| Pinned reserve | 7,406 | 2,439 | 149 | 0 | 6,481 | 1,711 | 118 | 0 |
| Pinned two reserves | 7,355 | 2,389 | 154 | 0 | 6,376 | 1,632 | 122 | 0 |

The protected arms preserved every essential capability under benchmark process and network faults. Unconstrained peer feedback ended with 30 and 26 lost capabilities, respectively. The one-reserve policy raised online availability from 96.10% to 98.08% under independent faults and from 92.46% to 94.95% under correlated faults. Reachability from online clients rose from 95.61% to 97.81% and from 93.89% to 96.43%. For interruptions that recovered within the run, mean recovery times fell from 15.0 to 9.1 ticks and from 20.6 to 14.4 ticks. There were 32 versus 26 recovered intervals under independent faults and 45 versus 43 under correlated faults. All intervals in those arms resolved. Peer feedback still had 30 and 26 unresolved intervals at the end.

| Fault profile | Policy | Before / 2,688 | During / 3,072 | After / 2,304 | Rare overall / 490 |
|---|---|---:|---:|---:|---:|
| Independent | Optimized fixed | 2,669 | 2,455 | 2,292 | 403 |
| Independent | Pinned cache | 2,669 | 2,416 | 2,297 | 396 |
| Independent | Mobile adaptive | 2,672 | 2,425 | 2,297 | 421 |
| Independent | Pinned reserve | 2,669 | 2,439 | 2,298 | 452 |
| Correlated | Optimized fixed | 2,529 | 1,875 | 2,252 | 339 |
| Correlated | Pinned cache | 2,526 | 1,701 | 2,237 | 320 |
| Correlated | Mobile adaptive | 2,528 | 1,757 | 2,248 | 341 |
| Correlated | Pinned reserve | 2,519 | 1,711 | 2,251 | 409 |

## Attribution by paired ablation

Each comparison below averages the two workload mixes within a seed before resampling the 12 paired seeds. Brackets give 95% bootstrap intervals from 4,000 resamples. A run submits 336 requests. The evidence also provides separate intervals for all four workload and fault combinations.

| Change | Independent completions per run | Correlated completions per run | Independent rare during per run | Correlated rare during per run |
|---|---:|---:|---:|---:|
| Adaptive routing with the original copy set | +2.04 [1.29, 2.71] | +2.62 [1.38, 4.21] | 0 | 0 |
| Add opportunistic cache acquisition | +8.67 [5.33, 13.38] | +20.33 [15.25, 26.33] | +0.25 [0, 0.54] | +0.25 [0, 0.67] |
| Pin primaries with the same adaptive routing and caching | −0.50 [−2.71, 2.00] | −2.88 [−7.21, 0.29] | −0.96 [−1.62, −0.38] | −0.58 [−0.92, −0.25] |
| Add first protected rare reserve | +1.00 [0.21, 1.71] | +0.71 [−1.92, 3.42] | +2.21 [1.54, 2.88] | +2.58 [1.88, 3.29] |
| Add second protected rare reserve | −2.12 [−3.46, −0.88] | −4.38 [−6.17, −2.75] | +0.21 [0, 0.38] | +0.17 [−0.04, 0.38] |

Pinning with matched execution and caching saved **25.39 modeled cost units per run [15.53, 38.15]** under independent faults and **22.73 [12.21, 36.80]** under correlated faults. With one reserve, the comparison against older mobile resilience improved total service by 70 and 58 requests across each profile and reduced modeled cost by 13.4% and 12.6%. The paired total completion difference was +2.92 [0.42, 6.04] and +2.42 [−1.12, 6.04] per run. Against the stronger mobile-adaptive control, the one-reserve arm improved rare disruption service with uncertain total throughput and cost differences. Against optimized fixed, it increased rare disruption service at a cost premium, and completed 175 fewer overall requests under correlated faults.

## Lifecycle overhead and realized roles

Mean values below are per seed and workload run. Transfer packets count attempted sends carrying an executable, including retries. Cache installs and reserve grants count completed admissions. Cache-use share is the fraction of successful stage evaluations performed on unprotected copies, including preloaded ordinary copies and stages served to peers. Every arm shares the same initial executable bytes and simulated capacity limits. The other arms and per-profile cost components are recorded in the machine-readable summary.

| Faults | Policy | Total modeled cost | Network bytes | Package sends / cache installs / reserve grants across profile | Cache-use share | Reserve byte-ticks |
|---|---|---:|---:|---:|---:|---:|
| Independent | Optimized fixed | 682.6 | 208,058 | 145 / 133 / 0 | 75.4% | 0 |
| Independent | Pinned cache | 701.7 | 214,548 | 276 / 263 / 0 | 72.4% | 0 |
| Independent | Pinned reserve | 729.9 | 232,921 | 282 / 244 / 24 | 69.9% | 132,343 |
| Independent | Pinned two reserves | 750.7 | 249,832 | 300 / 232 / 48 | 65.6% | 249,801 |
| Independent | Mobile adaptive | 727.1 | 232,343 | 388 / 278 / 0 | 70.6% | 0 |
| Correlated | Optimized fixed | 640.4 | 194,214 | 160 / 133 / 0 | 75.8% | 0 |
| Correlated | Pinned cache | 647.7 | 197,471 | 234 / 215 / 0 | 72.7% | 0 |
| Correlated | Pinned reserve | 677.3 | 216,480 | 263 / 209 / 24 | 69.7% | 126,427 |
| Correlated | Pinned two reserves | 703.4 | 234,741 | 299 / 204 / 48 | 67.3% | 229,382 |
| Correlated | Mobile adaptive | 670.5 | 211,581 | 320 / 230 / 0 | 72.9% | 0 |

The first reserve added 28.18 and 29.54 modeled units per run. Dividing those marginal costs by the additional rare disruption replies gives about **12.8 and 11.4 units per additionally served rare request**, respectively. Whether it is worth that cost depends on the service objective. The second reserve occupied more capacity and raised cost by another 20.81 and 26.09 units, while its extra rare service was small. In correlated runs, the one-reserve arm used a mean of 1,636,444 executable byte-ticks versus 1,620,910 with no reserve. The reserve byte-ticks in the table are the protected subset of that total. Some reserves occupy bytes that caching would otherwise use.

The modeled lifecycle charges cover execution, communication including failures and retries, incremental package verification, storage and custody record maintenance. Common discovery and exact admission records are retained per seed. They are shared setup, outside the policy totals, as are initial installation and the fixed optimizer's offline calibration. The tables use plain modeled cost and report service separately. No physical energy was measured.

Nodes with no primary custody performed 55.8% of stage executions under pinned caching, up from 47.8% with adaptive routing and the starting inventory. They were the busiest worker in 31 of 48 pinned-cache runs, compared with 12 of 48 under adaptive routing without cache growth. Under the one-reserve policy, workers with reserve duty but no primary slot performed 630 of 1,498 rare stage executions. These counts include verified stage evaluations on jobs that later timed out. The optimized fixed arm assigned roles and still achieved 56.9% of stage executions on non-primary workers and a non-primary busiest worker in 34 runs. Stable custody can coexist with distinct computational roles, and the fixed control shows that separation alone does not establish an advantage for autonomous role formation.

## Fault boundary and limits

| Directed schedule | Result |
|---|---|
| Interruptions before and after reserve admission, plus a lost receipt | Each provisioned one reserve after retry. The source never released the primary. |
| Role change during reserve handoff | The computation preference changed while the transfer remained open. The pinned primary stayed in place through commit. |
| Reserve crash, partition, and simultaneous process crash | The primary could cover a single reserve failure. The simultaneous crash caused a seven-tick online gap followed by recovery from durable storage. The partition trace served from the verified reserve and completed again after healing. |
| Stale advertisement during in-flight composition | The requested cache had been evicted by arrival. One RPC missed, then the protected worker executed the second stage and the independent verifier accepted the result. |
| Primary and only reserve disks destroyed | Zero copies remained and one capability was lost. This is a physical redundancy boundary. |
| Same two disks destroyed after two reserves were provisioned | The remaining domain supplied the requested rare stage. |

The simulation trusts sender identity, assumes atomic local durable transactions, and evaluates a single Mealy stage atomically. Jobs can straddle eviction, message reordering and crash events between stages. The benchmark covers process faults and connectivity. It does not estimate real failure rates, infer independence of physical domains, or repair permanent storage loss. The two disk-destruction scenarios are directed evidence. Bootstrap intervals describe the tested synthetic workloads.

[In-flight cache miss and recovery](exp003-evidence/held-out-002/faults/inflight-cache-eviction-stale-ad.json.gz) · [Dual-disk loss](exp003-evidence/held-out-002/faults/dual-disk-destruction.json.gz) · [Surviving second reserve](exp003-evidence/held-out-002/faults/two-reserve-one-survivor.json.gz)

## Experiment 004

Cross the optimized fixed-role control and adaptive execution with the same zero- and one-reserve policies. Add held-out regional patterns that differ from calibration, a budget for common-work deadline regressions, and a separately stated target for rare service. This tests whether the reserve gains survive alongside the cheaper common-work policy and whether adaptive execution earns its overhead when the fixed prior becomes inaccurate. Include physical-disk loss schedules with different failure-domain overlap to estimate where a second reserve is justified.
