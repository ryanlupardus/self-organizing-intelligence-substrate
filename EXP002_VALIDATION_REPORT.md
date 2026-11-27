# SOIS Experiment 002 — Validation report

## Result

Decentralized custody preserved all four essential capabilities through the tested crash-recovery and network schedules. It also preserved **rare service** that the unconstrained peer-feedback policy lost. During the correlated founder outage, resilient custody completed **53 of 88 rare requests versus 2 of 88** with peer feedback. Overall outage completions fell from **792 to 666 of 1,664**. The protocol preserved collective memory while the mobile policy traded away some general service.

Extra rare replication recovered six more correlated-outage requests, from 53 to 59, while total outage completions fell from 666 to 517. Bounded replication also increased modeled cost in both profiles. Pinned-local custody was a stronger general-purpose control than either mobile policy. It preserved the same complete durable inventory with fewer transfers and lower service-adjusted cost. These results support conserving custody while letting caches and routing adapt more freely.

## Baseline and validation

Before implementation, all 12 Experiment 001 tests passed and both original five-seed runs replayed. Recomputed summaries matched 3,596 versus 87 discovery queries, a 27.144% modeled placement cost reduction, 466/1,020 versus 258/1,020 outage completions with and without peering, and 142 split outage jobs with only 354 total completions under peer feedback. The original handoff follow-up reproduced local-demand improvements of 376 to 402 varied and 348 to 366 repeat-heavy outage replies.

Experiment 002 passed **21 automated tests**, including the 12 baseline tests. It used **16 new seeds**, two fault profiles, and seven policies, for **224 paired runs** with **58,240 requests** and **43,653 verified completions**. The runner reuses the original Mealy learner, exact verifier, registry, and node package gate. Each new seed retains its candidate journals, exact admissions, hidden traces, and package bytes. Every returned trace was checked against an evaluator-owned reference. The complete held-out run and all 14 targeted fault schedules passed deterministic replay. A separate reducer checked receipt and retirement ordering from the event journal. The historical evidence checksum still matches all 774 original files.

[Held-out summaries and paired intervals](exp002-evidence/held-out-001/summary.json) · [Run settings](exp002-evidence/held-out-001/settings.json)

## Service, inventory, and work sharing

Each row sums 16 seeds and 4,160 requests. Founder-outage denominators include requests submitted to offline clients, matched across arms. There were 128 such submissions in drift and 320 in correlated runs. Rare service counts direct requests for the rare primitive. Ending losses sum essential capabilities with no durable copy at the end of each run. Reachability is the percentage of essential capability/client/tick opportunities with a directly reachable verified copy for an online client. Split work counts completed requests executed by more than one node.

| Profile | Policy | Completed | Founder outage | Rare outage | Ending losses | Reachability | Split work |
|---|---|---:|---:|---:|---:|---:|---:|
| Drift | A · No peering | 2,389 | 379/1,040 | 2/48 | 22 | 59.9% | 351 |
| Drift | B · Local demand | 3,451 | 738/1,040 | 1/48 | 23 | 73.8% | 909 |
| Drift | C · Pinned local | 3,712 | 753/1,040 | 40/48 | 0 | 95.9% | 1,360 |
| Drift | D · Peer feedback | 3,479 | 737/1,040 | 1/48 | 22 | 75.8% | 1,037 |
| Drift | E · Resilient custody | 3,662 | 705/1,040 | 40/48 | 0 | 96.8% | 1,519 |
| Drift | F · Bounded redundancy | 3,403 | 572/1,040 | 40/48 | 0 | 95.3% | 1,638 |
| Drift | Static | 3,607 | 744/1,040 | 40/48 | 0 | 96.6% | 1,903 |
| Correlated | A · No peering | 2,246 | 641/1,664 | 8/88 | 21 | 61.0% | 322 |
| Correlated | B · Local demand | 3,033 | 778/1,664 | 3/88 | 18 | 77.2% | 816 |
| Correlated | C · Pinned local | 3,107 | 762/1,664 | 38/88 | 0 | 92.4% | 1,067 |
| Correlated | D · Peer feedback | 3,025 | 792/1,664 | 2/88 | 19 | 76.0% | 822 |
| Correlated | E · Resilient custody | 2,983 | 666/1,664 | 53/88 | 0 | 93.0% | 1,170 |
| Correlated | F · Bounded redundancy | 2,754 | 517/1,664 | 59/88 | 0 | 92.2% | 1,227 |
| Correlated | Static | 2,802 | 603/1,664 | 38/88 | 0 | 91.6% | 1,391 |

The paired 95% bootstrap intervals resample the 16 seeds 4,000 times per profile. Against peer feedback, resilient custody gained **2.44 rare outage replies per seed [1.69, 3.19]** in drift and **3.19 [2.56, 3.81]** in correlated runs. The changes in all outage replies were **−2.00 [−7.19, 3.38]** and **−7.88 [−12.81, −2.75]**. Correlated resilient custody also gained 11.31 ordinary and rare completions combined per seed over static [5.06, 17.69], at a service-adjusted cost difference of 1.37 units [−37.91, 39.16]. Pinned local gave more total completions than resilient custody in both profiles and paid less. Under correlated faults, resilient custody gained 0.94 rare outage replies per seed over pinned local [0.50, 1.31]. These estimates apply to the two synthetic schedules and service budgets.

### What organized

Each policy could route any verified recipe stage to a peer it discovered. Adaptive policies chose what to hold based on local demand, advertisements, and prior cooperation. Their roles changed as demand and connectivity shifted. In correlated runs the most-executed component per node persisted across 61.9% of consecutive observed windows under resilient custody, 66.0% under bounded redundancy, and 89.1% under static placement. Stage-to-executor mutual information was 0.477, 0.601, and 1.135 bits respectively. Fixed inventory can produce the strongest role signal. The resilient policy's 1,170 correlated split completions versus peer feedback's 822 show that role changes supported staged cooperation even during a decline in overall completions.

The failure the experiment sought to prevent appears directly in the control. On drift seed 127, north evicted the rare primitive at tick 41 to install a more demanded stage from a cache transfer. North was the only durable holder, and the observer recorded a durable loss immediately after the atomic replacement. On the same trace the resilient arm ended with all four essential capabilities and recorded no custody violation. [Unprotected loss trace](exp002-evidence/held-out-001/seed-127/drift-peer-feedback.json.gz) · [Paired custody trace](exp002-evidence/held-out-001/seed-127/drift-resilient.json.gz)

## Recovery and overhead

| Profile | Policy | Network bytes per seed | Executable storage byte-ticks per seed | Time to recover online availability, ticks | Modeled cost per seed | Service-adjusted cost per seed |
|---|---|---:|---:|---:|---:|---:|
| Drift | A · No peering | 63,411 | 1,248,540 | 4.5 | 273.2 | 937.4 |
| Drift | B · Local demand | 159,022 | 1,275,506 | 6.5 | 448.4 | 714.2 |
| Drift | C · Pinned local | 198,985 | 1,278,867 | 14.2 | 509.5 | 677.5 |
| Drift | D · Peer feedback | 161,856 | 1,253,071 | 8.2 | 453.9 | 709.2 |
| Drift | E · Resilient custody | 247,932 | 1,261,689 | 11.1 | 575.1 | 761.9 |
| Drift | F · Bounded redundancy | 297,893 | 1,275,891 | 18.3 | 629.1 | 912.9 |
| Drift | Static | 188,661 | 932,127 | 6.0 | 497.5 | 704.9 |
| Correlated | A · No peering | 56,738 | 1,246,031 | 13.0 | 252.3 | 970.1 |
| Correlated | B · Local demand | 153,851 | 1,266,005 | 14.6 | 423.4 | 846.0 |
| Correlated | C · Pinned local | 181,538 | 1,269,128 | 19.7 | 463.1 | 857.9 |
| Correlated | D · Peer feedback | 151,596 | 1,248,408 | 23.6 | 420.9 | 846.5 |
| Correlated | E · Resilient custody | 224,277 | 1,254,534 | 22.6 | 512.8 | 954.1 |
| Correlated | F · Bounded redundancy | 263,383 | 1,264,260 | 31.9 | 556.2 | 1,083.4 |
| Correlated | Static | 170,595 | 932,127 | 12.7 | 443.5 | 952.8 |

Recovery averages include only intervals that recovered within the run. Across the 16 runs, D left 22 drift and 19 correlated availability interruptions unresolved, while all availability interruptions under E recovered. The open intervals and their elapsed times are retained in the summary. Online inventory averaged 97.7% and 95.3% of possible capability-ticks under E, versus 75.8% and 75.5% under D. Partition reachability and actual deadline completion differed even when copies remained online.

Under correlated faults E started 103 handoffs, promoted 76, recorded 20 source aborts and ended with nine unsettled transactions. An unsettled transaction can have already committed on either side with an acknowledgment still outstanding. F started 184 handoffs, promoted 120, recorded 48 aborts and had 20 unsettled. It spent approximately 77,827 transfer bytes per seed versus 50,285 under E, and logged 73 rejected admissions versus zero under E. F increased rare replica-ticks from 72.4 to 177.9 per seed for a small outage service gain of **0.38 rare replies [−0.06, 0.81]**. F cost **129.3 more units per seed [83.7, 177.8]** and completed **14.31 fewer requests [−22.25, −6.94]**. The evidence shows the cost of this policy under shared storage pressure. It does not isolate backup placement from primary movement or admission contention. In correlated outages, E missed 502 deadlines compared with 419 for D, despite having more reachable capabilities.

The model charges compute per executed symbol, 0.0012 units per attempted wire byte and 0.025 per packet, 0.00001 per executable byte-tick, 0.00012 per verified byte, and 0.0003 per custody record-tick. Service-adjusted totals add six units per unserved request. Shared discovery and initial verification cost averaged 254.5 modeled units per seed and can be added to each arm. Starting contents are identical and have no charged startup transfer. Retries and traffic incurred during failures are included. The model uses latency ticks rather than wall time and has no global bandwidth contention model. No physical energy was measured.

## Faults and protocol limits

| Targeted fault | Observed result |
|---|---|
| Normal transfer | Exact bytes were admitted and pinned before a receipt was emitted. Source release followed the receipt, and destination promotion followed the source decision. |
| Source crash before data or after sending | Source recovered its open custody record and settled one transfer in each case. An in-flight package could still reach the destination. |
| Destination crash before admission or immediately after it | The first case lost volatile staging and retried. The second recovered the durable pin. Each promoted one slot. |
| Both processes crashed after prepare | The capability was unavailable for five ticks. Durable storage recovered and the handoff completed once. |
| Delay, reordering, duplicate package, lost receipt and lost commit acknowledgment | Retransmission recovered a single admission and one source release per transfer. |
| Partition through timeout | Source retained its slot, and the destination kept the prepared copy pinned until a later authenticated abort arrived. |
| Invalid bytes and storage exhaustion | Invalid bytes failed digest validation. Capacity failure aborted without evicting a protected copy. Concurrent offers for different capabilities to a single-slot destination produced one commit and one abort. |
| Stale advertisement | An advertising peer evicted its cached copy before use. Three RPC attempts missed, and the source's custody obligation remained intact. |
| Both disks destroyed after commit | The observer found zero owners for the slot and recorded one durable capability loss at tick nine. The counterexample is retained. |

The evidence retains ordered send, receive, drop, fault, digest, admission, release, and result events. The journal reducer also rejects a test trace that moves source release ahead of destination prepare. The tested crash model trusts simulated sender identity, models durable writes atomically, and retains tombstones. It has a fixed membership and one shared trusted catalog. The protocol can remain blocked during a long partition. It supplies no guarantee of online service and no general proof for arbitrary schedules, Byzantine peers, or irreversible loss of every failure domain that holds a copy. [Fault-case metrics](exp002-evidence/held-out-001/summary.json) · [Disk-destruction counterexample](exp002-evidence/held-out-001/faults/both-disks-destroyed.json.gz) · [Partition trace](exp002-evidence/held-out-001/faults/partition-through-timeout.json.gz)

## Next experiment

Keep primary custody pinned and let ordinary compute roles and cache placement adapt. Then add a single protected reserve for the rare capability on a separate failure domain. Compare this against pinned local, mobile custody, and mobile custody with replication using the same byte budgets. Move an obligation only when it measurably improves partition reachability, and measure whether the reserve protects rare jobs without increasing general deadline failures. This is the smallest ablation that separates cheap redundancy from the role churn and admission conflicts seen here.
