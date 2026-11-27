# SOIS Experiment 002 — Resilient collective memory

## Baseline and evidence custody

Experiment 002 begins from the existing isolated workspace. No Git repository was found in that workspace. The pre-change validation passed all 12 tests, the five original seeds, and the five peer-handoff follow-up seeds. The recorded summaries independently reproduce 3,596 versus 87 oracle queries, 27.144% varied-workload modeled cost reduction, and 466/1,020 versus 258/1,020 outage completions. Peer feedback produced 142 split outage executions and 354 completions. The follow-up's local-demand handoff increased outage completions from 376 to 402 on varied traces and 348 to 366 on repeat-heavy traces. Experiment 001 source and historical evidence remain the basis for the new experiment. The historical evidence tree contained 774 files with manifest digest `c1afe7165520b2ac516a126d5e6a91515455f61e22945b9ed4842a8a19653d9e`.

## Question and criteria

Can nodes choose their own execution roles while preserving the collective inventory of verified executable components? A useful result needs both a custody invariant and measured service effects. Improvement means lower durable capability loss and better verified service in at least one held-out workload against the corresponding unconstrained policy. Static and pinned-local baselines test whether moving custody adds value beyond preservation alone. Replication must report cost and availability against the same nonreplicating protocol, with unfavorable results retained. The study distinguishes durable inventory, online availability, reachability from a requesting partition, and useful completed work.

The executable packages, stage recipes, priors on task behavior, and verification trust root come from Experiment 001. The simulator handles timing, delivery, faults, and observation. Each participating node decides using its own storage, previous demand, authenticated neighbor messages, and local peer-success history. Nodes receive the catalog digests and recipe metadata. The catalog has no executable fallback during a run.

## Custody contract

A custody slot represents the obligation to retain an admitted copy of one capability. A node may evict ordinary cached copies under pressure. A node must preserve any slot it owns, as well as any prepared incoming copy, regardless of advertisements, demand, or timeout. During handoff the source owns the slot until a destination has verified the exact package and atomically admitted and pinned it. A receipt binds that durable prepare to the source, destination, transfer identity, capability, slot, package digest, and destination admission sequence. The transport supplies authenticated sender identity within this crash-fault model.

After validating the receipt, the source checks its local handoff state and atomically records its irrevocable commit and releases its own slot. It may retain the old executable as an ordinary cache copy. The destination converts the prepared pin into a custody slot upon receiving commit. Lost acknowledgments cause retries. The source may abort before commit while it still owns its slot. Only an authenticated abort removes a prepared pin without promotion. The destination keeps the pin during uncertainty. Durable records and tombstones survive process restarts. The prototype retains these records for the bounded run.

The inductive property under the modeled atomic durable transitions is that each initialized custody slot has either an owning installed node or an installed durable destination pin backing an irrevocable source commit. The observer separately checks that there is exactly one logical holder per slot, stored bytes match the catalog, and retirement records link to remote prepares. A process crash can remove online service while preserving storage. Permanent disk destruction is a separate fault that can defeat custody, especially if all copies share a failure domain. No receipt proves current reachability, and a source cannot use a timeout alone to establish successful handoff.

## Comparisons

| Policy | Local rule |
|---|---|
| A · No peering | Local-demand acquisition and execution through founder spokes. Edges execute their own copies and have no edge-to-edge route. |
| B · Local demand | Peer routing and cache acquisition from prior local demand. |
| C · Pinned local | B with immutable initial custody obligations. |
| D · Peer feedback | B with observed unmet peer demand and a discount for duplicate holdings. |
| E · Resilient custody | D with a transferable protected slot for each capability. |
| F · Bounded redundancy | E with one additional protected slot for the rare capability. The slots begin on the same existing copy, and the policy tries to move the second slot to a separate node. Physical copies remain subject to the shared budgets. |
| Static | Initial balanced copies with peer execution and no movement. |

All arms start with the same admitted bytes. Initial placement is seeded independently of request traces. Staged jobs use existing binary Mealy primitives and verified cascade or XOR recipes. Roles are observed through the components each peer executes, durable assignments, verified split jobs, role changes, and the association between component and executor.

## Evaluation and limits

Use held-out seeds and two schedules spanning routine churn and correlated outage. Each seed/profile shares an exogenous request sequence and faults across arms. Report ordinary and rare service, founder-outage service, split work, globally lost capabilities, online and per-requester reachability, recovery delay, package transfers, storage, and traffic. Controlled single-transfer scenarios exercise every protocol stage, concurrent pressure, corrupt bytes, and out-of-model disk destruction. Exact journal replay checks delivered events and outputs. Compute, verification, communication, storage and unserved-work charges are dimensionless model parameters. The comparison does not exercise an LLM or measure physical energy.

Each run uses a founder and four peers, with 3,200 durable package bytes, nine installed machine states, and 450 execution symbols per tick at each node. Seven initial executable copies cover four stages. The rare stage starts with one copy. Drift uses a 4% packet-loss setting and one- to two-tick delivery delays. Correlated faults use 8% and one- to three-tick delays, overlapping a founder outage and a partition with a process crash of the rare stage's *initial* custodian. The affected node is fixed before each paired run and does not follow the current owner. Seeded packet decisions use the local message and send time. Different policies generate different traffic, so only their exogenous jobs and process and link schedules match exactly.

The 119-tick benchmark uses a 13-tick service deadline and rotates the demand distribution three times. After a process crash, partial downloads, advertisements received by that node, and in-flight client jobs are lost. Package storage and protocol decisions persist. The simulator also retains prior demand and cooperation summaries. Byte and state limits apply to durable packages. Staging buffers and journal growth are bounded by the trial horizon, without a separate per-node memory or throughput model.
