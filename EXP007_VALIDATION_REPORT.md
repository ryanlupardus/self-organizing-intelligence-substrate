# SOIS Experiment 007 — Computational invention and transferable abstraction learning

A bounded enumerator discovered an independently verified four-bit function absent from its initial component inventory and reused it across four held-out task families. In the 256-state relay, the resulting executable used 71.38% fewer wire bytes than the strongest compact conventional control. It activated faster and used more CPU per request. Retention reduced the total number of candidate evaluations by 34.50% while increasing acquisition wall time by 85.14%. The operating-cost benefits of resource-aware selection were reproduced on matched candidate pools. Guided generation itself added no operating-cost benefit in the tested scenarios. [Held-out results](exp007-evidence/held-out-001/summary.json) · [Long-batch CPU results](exp007-evidence/cpu-001/summary.json)

## Experiment 006 baseline

All 53 preexisting tests passed before implementation. The Experiment 006 replay independently rechecked the eight seeds, exact execution, adaptation schedules, placement choices, cumulative stopping rules and 791 evidence files. The held-out Experiment 006 manifest retains SHA-256 1fb087fdc191ef53a21e1784884cae5b468880ae31e959220b49b8555d5cb909. The numbers below reproduce estimates from the sealed timings. [Experiment 006 replay entry point](exp006.py) · [Baseline extraction](exp007-evidence/held-out-001/exp006-baseline.json)

| Archived result | Reproduced |
|---|---:|
| Dense packed/deflate closure versus raw reference | 1,636.5 versus 8,042.5 median bytes, 79.65% smaller |
| Dense packed/deflate steady-state wall time | +43.62% [25.21%, 63.23%] |
| Both-resident faster than continuous adaptation | 3 of 6 conditions, with 10.22% to 25.81% lower wall time |
| Cumulative candidate evaluations | −37.50%, from 256 to 160 over 64 contracts |
| Cumulative discovery wall time | −37.50% [−46.04%, −29.71%] |

In the same-pool replay, joint scoring of the five sequential candidates produced the following paired modeled effects. Destination-guided proposal generation was separately compared over its own five proposals. [Experiment 006 validation report](EXP006_VALIDATION_REPORT.md)

| Experiment 006 scenario | Same-pool joint operation vs sequential | Same-pool joint including search |
|---|---:|---:|
| Thin, frequent restart | −89.25% | −80.07% |
| Thin, long epoch | −99.55% | −98.89% |
| Memory-limited edge | +52.25% | +16.96% |
| Roomy edge | +2.70% | +0.92% |
| Short epoch | −3.07% | −0.88% |

## Method

The program receives complete logical transition tables, with no original recipe or task-family label. The training, validation and held-out families differ in observable behavior and state or dependency structure. Related structured families intentionally share a latent four-bit function. The independence claim covers downstream task families within this finite benchmark distribution. A randomized controller carries no shared structure. All artifacts are verified over every logical state and input, including exact final state, and again by the existing reachable-product checker. Stored dependencies are exhaustively checked over their declared finite domains.

Selection chooses from existing layouts. Transformation changes a layout or an equivalent expression. Invention in this experiment requires a newly executable function whose canonical structure and exact same-arity behavior, up to parameter exchange, are absent from the initial library. The expression syntax and operator inventory were fixed. Component proofs and newly verified root proofs remain separate. The study used zero LLM calls and zero tokens. [Research design](EXP007_RESEARCH_DESIGN.md) · [Typed IR and verifier](substrate/computation.py) · [Discovery and novelty evaluator](substrate/synthesis.py)

## An executable component transferred to a different family

Enumeration recovered the four-bit function \(\operatorname{F}(a,b)=((a\mathbin{\mathrm{xor}} b)+b)\bmod16\) from the clock’s transition field. Extraction retained the actual operator tree and its exhaustive 256-point ordered truth contract. The entire function differs from each same-arity primitive component in the initial inventory, including under parameter swap. The clock root and each downstream root passed independent logical transition checks. [Executable component](exp007-evidence/held-out-001/objects/452b4754d1f8c9fed81d4cc8a18c9ec53c37f323739f45e4d5fea04a82432993) · [Truth bytes](exp007-evidence/held-out-001/objects/9e2158a52087fe728861debc531488afb8d5b7cb8b5b410bfcde0e1ab44b4578)

The clock has 16 states. The relay has 256, two state coordinates, and a nested output computation. In paired seed 719, the retained search recovered the relay with 930 field evaluations versus 9,600 for the reset search. Its expanded executable transferred in 207 bytes versus 1,028 for the smallest selected conventional or projected executable. The source of that byte saving is the recovered arithmetic structure. The expanded artifact retains the structure without a dependency reference. [Seed 719 evidence](exp007-evidence/held-out-001/episodes-719.json.gz)

The table compares the smallest retained-search executable with the smaller of the conventional compressed artifact and the projected-field lookup. Wire counts include lossless framing and the entire fresh-install closure. Linked variants paid extra for the component address, payload and truth table. Even with the dependency already available, relay root-only transfer was 20.8% larger on average than the expanded variant. The library helped generate the expansion. Deployment had a separate reason to choose it. [Held-out summary](exp007-evidence/held-out-001/summary.json) · [Component ledger](exp007-evidence/held-out-001/library.json)

| Held-out family | Cross-family dependency used | Median wire bytes, retained / control | Paired wire change [95% interval] | Idle warm wall-time change |
|---|---:|---:|---:|---:|
| Relay | 8 / 8 | 206.5 / 1,028.5 | −71.38% [−79.94%, −54.42%] | +46.58% |
| Counter | 6 / 8 | 259.5 / 432 | −34.73% [−49.11%, −17.81%] | +14.75% |
| Checksum | 8 / 8 | 312.5 / 543 | −37.29% [−42.69%, −28.92%] | +39.01% |
| Branch | 8 / 8 | 265 / 304 | −12.72% [−13.28%, −12.00%] | +30.83% |
| Random controller | 0 / 8 | 1,403.5 / 1,212.5 | +15.67% [+15.18%, +16.16%] | +931.07% |

Relay cold activation, including ordinary cached file reads and artifact decoding, fell 73.77% [66.41%, 80.40%], from about 2.02 ms to 0.44 ms. Its median settled private commitment was 27.01 MB versus 27.10 MB. The paired private-commitment change was −0.62% [−2.75%, +1.33%]. The artifact savings did not yield a clear full-process memory reduction on this host. [Resource measurements](exp007-evidence/held-out-001/summary.json)

## Process CPU and break-even

The CPU follow-up used the sealed artifacts and verified repeated batches with at least 45 ms process CPU per sample. The timer includes the common per-batch result comparison. It used eight idle seeds and two CPU-contention and cache-interference seeds. The held-out and validation sets had no overlapping minimized behavioral signatures. The forty held-out cases contained 39 distinct minimized signatures within those families. [CPU measurements](exp007-evidence/cpu-001/summary.json) · [Split audit](exp007-evidence/cpu-001/split-check.json)

| Held-out family | Idle CPU vs compact control [95% interval] | Estimated fresh copies to repay discovery at 125 kB/s, median |
|---|---:|---:|
| Relay | +66.93% [+29.64%, +103.06%] | 31 |
| Counter | −9.25% [−16.24%, −0.80%] | 38 |
| Checksum | +33.09% [+13.10%, +50.26%] | 65 |
| Branch | +38.83% [+21.52%, +59.96%] | 124 |
| Random controller | +834.20% [+759.71%, +942.35%] | No saving |

The counter's median was 61.15 µs process CPU per request against 62.98 µs for the compact control. Six seeds had a finite CPU break-even estimate against that control, with a median of approximately 3,697 requests across those six. Its CPU change against reset search was +5.49% [−8.21%, +20.59%]. The ordinary indexed runner took 6.15 µs per request for the counter. It was also faster in every other family. The relay had no reproducible CPU break-even against the compact control. Its slowdown persisted in the two pressure samples.

Transfer break-even divides total paid per-task acquisition time by modeled per-copy wire savings at the declared bandwidth. It excludes request execution and further startup costs. The broader placement comparison charges those separately. For the relay the fresh-copy estimate ranged from 14 to 138, reflecting synthesis quality and acquisition cost by seed.

## Cumulative learning

Forty held-out tasks followed the teaching episodes across eight paired seed blocks. Retention used a prior-family dependency on 30 tasks. The three component-retaining arms together recorded 105 uses of 19 admitted component hashes. The clock-derived function accounted for 84 of those uses across four held-out families and three library arms. Complete-solution retention made zero hits. Opcode-order retention left the evaluation count unchanged. [Reuse ledger](exp007-evidence/held-out-001/library.json) · [Paired discovery estimates](exp007-evidence/held-out-001/summary.json)

| Generic retained components vs reset | Result |
|---|---:|
| Candidate evaluations, including observational duplicates | 216,739 vs 330,609, −34.50% [−38.91%, −29.70%] |
| Distinct field signatures evaluated | 149,304 vs 157,244, −5.06% [−13.66%, +3.87%] |
| Fields that exhausted search and used fallback | 50 vs 103 |
| Enumeration wall time | +13.59% [−1.34%, +29.40%] |
| Verification work | +99.18% [+96.49%, +101.69%] |
| Total discovery, proof and retention wall time | +85.14% [+68.15%, +111.03%] |

Reuse helped produce smaller executable structures and reduced probes. Total acquisition took longer. A macro evaluation can run several operations across every lane. Linked and expanded variants were both admitted when they differed. Verification wall time rose 152.76% [+123.22%, +187.27%], and the retained arm spent approximately 0.88 seconds in extraction, component proof, provenance and measurements across the forty tasks. Some learned functions cost more to evaluate than the AST nodes they replaced in the outer search.

At 512 requests per deployment, the combined discovery wall time, cold activation and measured request CPU per request was 56.70% higher with component retention [42.51%, 73.68%]. This estimate includes the initial teaching episode, with median 230.14 µs versus 153.01 µs for reset. Whole-solution and opcode-order retention showed no clear amortized benefit. [Amortized CPU results](exp007-evidence/cpu-001/summary.json)

## Destination-guided synthesis and direct dispatch

The fixed, reset, retained, and resource-guided portfolios shared three conventional controls. Generic and guided generation each received one bounded synthesis run. The producer could yield linked and expanded forms of the same found structure. The table separates same-pool selection from the contribution of guiding candidate generation. Model inputs include 1,150 or 32,768 bytes of edge storage, 60 or 70 MiB modeled process ceilings, actual local idle or contention proxies, and modeled 0.125 or 12 MB/s links. The model uses measured local wall time and actual serialized bytes. No distributed packet timings or energy were measured. [Placement summary](exp007-evidence/held-out-001/summary.json) · [Scenario parameters](exp007-evidence/held-out-001/environment.json)

| Scenario | Same-pool retained joint vs sequential, operation | Guided vs same-pool retained, operation | Guided retained vs fixed, including search |
|---|---:|---:|---:|
| Thin link and storage | −63.72% [−64.18%, −63.09%] | 0.00% | +8.40% [7.30%, 9.48%] |
| Compute-oriented | −2.22% [−5.36%, +0.32%] | 0.00% | +325.16% [296.30%, 354.14%] |
| Short epoch | −28.45% [−38.70%, −18.12%] | 0.00% | +1,588.84% [1456.66%, 1703.01%] |

Joint scoring helped on the matched candidate pool. Compute-oriented guidance changed eight of forty expanded programs in each synthesis arm. Compact guidance changed none under the tested cap. Either guidance policy selected the same artifact and node as same-pool selection across all three modeled scenarios. Integrated generation yielded no operating-cost improvement. The conventional portfolio remained sufficient for these placement objectives.

In the fresh dispatch run, both-resident direct dispatch again beat continuous adaptation in three of six conditions. The wins were 9.92% at contended dwell 0, 11.59% at idle dwell 0, and 11.72% at idle dwell 8. The other three intervals crossed zero. The earlier contended dwell-8 win did not repeat with a conclusive interval. These results concern the Experiment 006 dispatch fixture. [Fresh dispatch estimates](exp007-evidence/held-out-001/summary.json)

## Limits

Increasing the field cap from 3,200 to 12,800 on two relay and two random fixtures spent four times the evaluations without improving any fallback. On the same relay seeds, adding 20 irrelevant verified library entries raised probes from 964 and 1,569 to 9,600 in both cases. The smallest artifact regressed from 209 and 206 bytes to 1,018 and 1,027. Eight distractors already triggered a fallback for at least one field. The fixed-size observational search spends budget applying available components, so a larger library can hide a useful function. [Stress seed 701](exp007-evidence/held-out-001/limits-701.json.gz) · [Stress seed 751](exp007-evidence/held-out-001/limits-751.json.gz)

The independent boundary fixture verified a 48-state root but rejected extraction of a function whose high-state and input coordinates exercised only 48 of the 256 declared parameter pairs. Candidate observations did not establish the behavior at unobserved pairs such as \((3,0)\). The random family exhausted the baseline enumeration, admitted no reusable component, and ran faster as a conventional representation. These limits distinguish within-distribution compositional transfer from broad generalization. [Boundary evidence](exp007-evidence/cpu-001/abstraction-boundary.json)

## Evidence integrity

The main run verified 406,560 timed representation requests and 1,638,400 timed dispatch requests. Its 643-file manifest has SHA-256 d44b605be2e0c1326669288048333f637bd9764ac1909754544d1dc5876ba558. The object store contains 620 content-addressed contracts, executable objects, truth artifacts and transfer packets. Standalone verification reconstructed the search, library, component and root proofs, workload fingerprints and selection summaries from the sealed records. Experiments 001–006 retained their original source and evidence fingerprints. [Manifest](exp007-evidence/held-out-001/manifest.json) · [Historical fingerprints and host](exp007-evidence/held-out-001/environment.json)

Validation runs 001 and 002 exposed serialization-order differences in candidate ranking and reuse-ledger replay. Run 003 corrected both issues and replayed before the held-out run. Raw short-batch process-CPU samples include clock-resolution zeros. The authoritative CPU and amortized figures here come from the longer verified batches. The CPU extension verified 4,341,632 additional requests and its 12-file manifest has SHA-256 44565e6791d3fd1a25f952f9c91e93a7a1966842e2b3f576059ec1b71ab7ffd0. All 61 regression tests passed, including the 53 original tests. [Validation manifest](exp007-evidence/validation-003/manifest.json) · [CPU manifest](exp007-evidence/cpu-001/manifest.json) · [Regression tests](tests/test_computation.py)

## Reproduction commands

Run from the isolated experiment directory.

```powershell
python -B -m unittest discover
python -B exp007.py baseline
python -B exp007.py verify exp007-evidence/validation-003
python -B exp007.py verify exp007-evidence/held-out-001
python -B exp007_cpu.py verify exp007-evidence/held-out-001 exp007-evidence/validation-003 exp007-evidence/cpu-001
```
