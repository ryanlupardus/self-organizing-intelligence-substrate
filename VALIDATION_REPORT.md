# Independent validation report

## Findings

- **Peers formed a division of computation.** In the varied workload, peers with local-demand retention completed 466 of 1,020 edge requests during the founder outage, including 82 split across both edges. The no-peering control completed 258 and could not split stages across edges. Both edges began empty and chose their component roles from previous windows' demand.
- **More coordination produced a worse result.** Adding unmet-demand feedback increased varied-workload outage jobs split across both edges from 82 to 142. It simultaneously reduced total outage completion from 466 to 354 and increased service-adjusted cost. The negative result separates how much the network coordinates from how much verified work it can complete.
- **Reusing learned components cut discovery.** All 20 held-out cascade and XOR tasks were independently admitted. Total oracle queries fell from 3,596 to 87, a 97.6% reduction. Discovery plus admission cost fell 94.6% for an already-available library under the modeled weights.
- **Placement gains depended on input repetition.** Under varied traces, cold predictive placement cut modeled communication bytes 58.4% and service-adjusted cost 27.1% relative to centralized table execution. Under repeated inputs, the safe prefix-result cache cost less than all tested capability placement policies.

## Evidence and methods

Experiment 001 used seeds 11, 29, 47, 71, and 101. Each seed generated four primitive transducers and two held-out tasks per composite family. Discovery ran in separate candidate subprocesses. The exact gate admitted 60 packages across the paired registries, with 5,820 separate hidden-trace checks. The audit rebuilt the references from seeds, checked package and executable hashes, independently replayed oracle responses and counterexamples, and checked the hidden-trace records and every served node response. It used the same product-equivalence implementation as admission. An independent external implementation or reviewer has yet to replicate it.

The two simulated workloads each had 720 requests per seed. Placement covered 100 runs and peer organization covered 30. Bootstrap intervals resample the five paired seeds 4,000 times. They describe variation across these synthetic instances. The five samples place significant limits on inference about wider populations. Wall-clock timings use the local Python interpreter and exclude queueing and transport. `CU` denotes a dimensionless modeled cost unit.

One retained example shows the complete transfer path. On seed 11 the learner discovered `component-2`. Its admitted bytes were transferred to edge A with the warm bundle. The simulator then executed it locally in window 3 while edge A was disconnected, and the evaluator verified that response. In a separate topology on the same seed, edge B and edge A each executed a branch of `xor-0` while the founder was down. [Capability package](evidence/experiment-001/seed-11/registry/library/d477417828adfedfad0688b17ae43608c1b4a26dfb6338c3ada0e78b7b1a33d4.json) · [Placement trace](evidence/experiment-001/seed-11/placement/varied-predictive-warm.json) · [Peer trace](evidence/experiment-001/seed-11/organization/varied-peer-feedback.json)

## Compositional reuse

| Discovery path | Tasks | Membership | Equivalence | Counterexamples | Discovery CU | Admission CU |
|---|---:|---:|---:|---:|---:|---:|
| Train primitive library | 20 | 683 | 41 | 21 | 1,042.560 | 66.560 |
| Learn held-out tasks from scratch | 20 | 3,517 | 79 | 59 | 5,253.950 | 75.760 |
| Reuse learned components | 20 | 67 | 20 | 0 | 210.226 | 75.760 |

Across the four held-out tasks per seed, mean savings were 701.8 oracle calls [95% bootstrap interval 557.4–858.8] and 1,008.7 CU [780.1–1,255.1]. Mean modeled savings per seed were 637.9 CU [417.3–845.2] for cascade and 370.9 CU [279.5–462.3] for XOR. Including primitive discovery and admission made the library route cost 1,395.1 CU versus 5,329.7 CU for scratch over these tasks, a 73.8% saving. Using each seed's average held-out saving, the modeled library setup broke even after one or two new solves. This calculation assumes future tasks yield the observed savings and recurring archive and maintenance costs are outside its scope.

Both arms produced the same canonical minimized tables, totaling 310 states across the 20 tasks. That gives the same transition count for a local call under either discovery arm. Reuse metadata increased aggregate held-out package bytes from 27,554 to 30,194. Bundled placement can require additional component bytes. Executing a split peer recipe also incurs two primitive passes for a composite task, intermediate transmission where applicable, and an XOR join. The experiment demonstrates discovery savings and the feasibility of a different execution structure. It does not show local execution speedup from composing these learned tables.

The fixed recipe grammar contains the operators used to generate the held-out tasks. Held-out means novel pair and operator combinations drawn from those operators, with new behavior. It provides evidence within this grammar. There is no estimate yet for arbitrary tasks, hidden operators, noisy oracles, or applications without exact reference access. All offline arms logged zero LLM calls and tokens. The local model readiness attempt verified the classical arm, then both model arms hit a blocked loopback socket before receiving a model response. No usable preloaded model was found. The scripted protocol test establishes plumbing only. [Discovery and cost records](evidence/experiment-001/summary.json) · [Model readiness attempt](evidence/model-readiness-001/summary.json)

## Computational organization and failure analysis

Results below sum five seeds. An edge-only split involves both edge workers. Role changes count installed primitive additions and removals at the edges. The outage column counts requests submitted by reachable edge clients while the founder was absent. Each profile had another 180 founder-originated requests during the outage, which were unavailable by construction and stay in the all-job denominators and cost totals.

| Profile | Policy | Verified replies / 3,600 | Founder-outage replies / 1,020 | Edge-only splits during outage | Role changes | Total service-adjusted CU |
|---|---|---:|---:|---:|---:|---:|
| Varied | No peering | 2,658 | 258 | 0 | 42 | 11,768.4 |
| Varied | Local demand | 2,866 | 466 | 82 | 42 | 10,945.3 |
| Varied | Peer demand feedback | 2,754 | 354 | 142 | 80 | 11,875.5 |
| Repeat-heavy | No peering | 2,643 | 243 | 0 | 42 | 11,038.0 |
| Repeat-heavy | Local demand | 2,858 | 458 | 82 | 44 | 10,115.8 |
| Repeat-heavy | Peer demand feedback | 2,749 | 349 | 102 | 64 | 10,923.2 |

The replayed role snapshots show a loss of distinct reachable components. In varied outage windows, its mean was 2.73 under local-demand peering and 2.40 with feedback, out of four available primitives. The latter left 666 edge requests missing a required stage across the outage, up from 554, and increased aggregate network bytes from 305,475 to 539,063. Stage-to-node mutual information fell from 0.346 to 0.284 bits. The same feedback signal could lead both nodes to acquire the same high-demand stage and evict a uniquely held stage. On seed 11, varied demand, both edges converged to `component-0` and `component-2` in windows 4–5. The staged computations that remained routable could still split. Service-adjusted cost increased 186.0 CU per seed [57.5–370.3] for varied traces and 161.5 CU [51.7–354.1] for repeated traces against the local-demand control.

### Coverage-preserving handoff on fresh seeds

A follow-up used seeds 13, 31, 53, 73, and 103. During the founder outage, each edge took a turn, consulted the peer's current holdings and retained any uniquely available component before updating. The simulator records the request and response and verifies that the reachable component union stays stable while the peers can communicate.

| Profile | Retention rule | Outage replies before → after | Edge-only outage splits before → after | Paired change in service-adjusted CU per seed |
|---|---|---:|---:|---:|
| Varied | Local demand | 376 → 402 | 33 → 112 | −14.7 [−35.7, 6.9] |
| Varied | Peer feedback | 375 → 383 | 45 → 102 | +2.5 [1.5, 4.5] |
| Repeat-heavy | Local demand | 348 → 366 | 35 → 102 | −10.7 [−20.7, −0.7] |
| Repeat-heavy | Peer feedback | 358 → 366 | 39 → 102 | −0.7 [−5.0, 1.5] |

With local-demand retention, handoff improved mean total outage service by 5.2 jobs per seed [1.0–9.4] under varied traces and 3.6 [1.0–6.2] under repeated traces. It could preserve only what was available before the outage. Its extra messages left the varied cost effect uncertain and raised varied cost when layered on feedback. The base feedback policy's coverage penalty did not repeat at the same scale on these new seeds, although its service-adjusted cost remained higher than local demand in both profiles. The evidence supports testing the local coverage invariant under harder network conditions. [Follow-up summaries and intervals](evidence/organization-002/summary.json)

## Predictive placement and caching

Cold-start rows below give total verified replies across five seeds and mean per-seed costs and network bytes. The policy begins from empty edges except static, which pays its initial deployment before the first window. Placement has 510 disconnected edge requests per profile across the five seeds. All strategies served all 340 requests in each profile's first post-reconnection windows. Values are rounded.

| Profile | Policy | Verified / 3,600 | Verified disconnected | Network bytes | Modeled CU | Service-adjusted CU |
|---|---|---:|---:|---:|---:|---:|
| Varied | Central table | 3,090 | 0 | 132,408 | 1,152.0 | 1,764.0 |
| Varied | Exact cache | 3,090 | 0 | 132,408 | 1,157.1 | 1,769.1 |
| Varied | Safe prefix cache | 3,090 | 0 | 132,337 | 1,156.6 | 1,768.6 |
| Varied | Static | 3,139 | 49 | 89,682 | 1,002.1 | 1,555.3 |
| Varied | Reactive | 3,249 | 159 | 307,382 | 1,256.3 | 1,677.5 |
| Varied | Predictive | 3,271 | 181 | 55,143 | 890.4 | 1,285.2 |
| Varied | Joint | 3,267 | 177 | 49,149 | 880.5 | 1,280.1 |
| Repeat-heavy | Central table | 3,090 | 0 | 117,445 | 1,002.1 | 1,614.1 |
| Repeat-heavy | Exact cache | 3,238 | 148 | 41,412 | 448.6 | 883.0 |
| Repeat-heavy | Safe prefix cache | 3,242 | 152 | 39,269 | 434.2 | 863.8 |
| Repeat-heavy | Static | 3,127 | 37 | 78,591 | 861.9 | 1,429.5 |
| Repeat-heavy | Reactive | 3,316 | 226 | 190,148 | 961.5 | 1,302.3 |
| Repeat-heavy | Predictive | 3,251 | 161 | 46,099 | 748.4 | 1,167.2 |
| Repeat-heavy | Joint | 3,251 | 161 | 40,921 | 745.5 | 1,164.3 |

For varied traces, central and predictive mean execution costs were 845.2 and 762.6 CU, communication costs 301.1 and 114.8 CU, and storage costs 5.7 and 9.7 CU. Predictive paid another 1.0 CU for directory lookups, 1.6 for install verification, and 0.8 for planning. Mean per-seed served modeled p95 fell from 49.7 ms to 23.0 ms and Python table median was 3.1–3.4 μs across those two seed-level averages. Mean varied service-adjusted savings over central were 478.8 CU [467.7–490.7]. The runs retain a shared mean discovery and admission charge of 279.0 CU per seed before traffic. All policies use the same already-learned tables at the origin.

Predictive warm startup averaged 1,232.9 CU varied and 1,116.7 CU repeat-heavy, including the paid initial bundle. Joint with standalone packages and bounded compression used fewer bytes but served four fewer varied cold requests and cost slightly more than predictive in both warm profiles. The extra outage coverage of repeat-heavy reactive placement came with more bytes than central execution. Together these controls show why correctness, workload coverage, bandwidth, and modeled cost must be examined together. [Placement costs, timings, and recovery records](evidence/experiment-001/summary.json)

## Hypothesis status and unresolved limitations

| Hypothesis | Status after the experiments |
|---|---|
| H1 Persistent intelligence | Classical learning, verified persistence, offline transfer, and deterministic execution demonstrated in this synthetic domain. The LLM-specific discovery claim remains untested. |
| H2 Compositional intelligence | Supported within the two published operators and four known primitives per seed. Learner distributions with novel structure, optimized TTT/SyGuS baselines, and model token comparisons remain open. |
| H3 Distributed intelligence | Conditional support for past-demand placement on varied traces. Caching wins the repeat-heavy modeled cost comparison. Local roles can split verified work and survive founder loss. Added feedback made coordination costlier and less reliable on the initial seeds. |
| H4 Architectural adaptation | A bounded hand-designed deployment alternative was selected and measured against bundled placement. The system did not invent new representations, verifiers, or policies. The peer study tested policies and a handoff invariant under controlled failures. |
| H5 Cumulative efficiency | Open. No physical energy was measured. Costs are modeled with fixed weights over short runs. Model energy, storage wear, idle power, calibration, maintenance, hardware counters, and long-run cumulative efficiency remain unmeasured. |

The trusted catalog is currently a single-writer local authority. Transfers check hashes and membership in that catalog. Nodes have no protocol for federated issuance or revocation. CPU and memory limits are simulated with symbol and state budgets. Local revocation, corrupt transfer rollback, invalid schemas, and candidate budget failures have targeted tests. The time-stepped simulator omits packet queues, stale messages, concurrent crashes inside a handoff, and multiple topology sizes. The network computes inside one host process, so peer timing and modeled communication should not be extrapolated to physical links. Full adversarial learner isolation, persistent node state, automated promotion of architectural changes, and formal distributed-protocol proofs remain open.

The test suite passed 12 tests. Both five-seed evidence sets passed replay with their recorded references and workloads. The initial smoke evidence, oracle counterexamples, and model readiness failures are retained in the workspace. [Original benchmark evidence](evidence/experiment-001/summary.json) · [Handoff follow-up evidence](evidence/organization-002/summary.json)
