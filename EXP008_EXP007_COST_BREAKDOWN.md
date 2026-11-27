# Experiment 007 acquisition cost breakdown

The Experiment 007 held-out replay reconstructed all eight seed blocks and verified 643 evidence files. The CPU replay verified the independent long-batch evidence and the original family split. The historical source and evidence snapshot through Experiment 007 is preserved. [Baseline data](exp008-evidence/baseline-001/archive.json) · [Baseline manifest](exp008-evidence/baseline-001/manifest.json)

## Attribution from original noninstrumented wall timings

The 40 held-out tasks exclude the clock teaching episodes. Candidate counts were 216,739 with retention and 330,609 with reset. The average paired change was −34.50%. Total acquisition was 3.736 versus 1.994 s across the two arms. The reported +85.14% is the mean of eight paired relative effects [68.15%, 111.03%]. Direct division of pooled totals gives +87.39%. The archived relay comparison reproduced −71.38% wire bytes, −73.77% activation wall time and +66.93% request CPU. Destination guidance changed candidate generation without improving operation relative to same-pool selection.

| Acquisition wall stage | Retain components | Reset | Added with retention | Share of added time |
|---|---:|---:|---:|---:|
| Root and dependency verification | 1,012.8 ms | 403.6 ms | 609.2 ms | 35.0% |
| Extraction and component retention | 879.1 ms | 0.04 ms | 879.1 ms | 50.5% |
| Remaining work, including enumeration and sealing | 1,844.1 ms | 1,590.1 ms | 254.0 ms | 14.6% |
| Total | 3,736.0 ms | 1,993.7 ms | 1,742.4 ms | 100% |

The retained arm rapidly spent fewer probes on expensive word vectors. It still checked both linked and expanded roots when different. A linked root also rechecked each leaf's 256-point truth table. New leaves passed through more than one exact check, and the novelty check recalculated the initial inventory's truth signatures both at call sites and in admission. Setup and reporting were part of retention time. [Experiment 007 implementation](exp007.py) · [Archive](exp008-evidence/baseline-001/archive.json)

## Fresh instrumentation before changing the implementation

We ran the original search on four of the eight archived seeds, across all five held-out families, with the original teaching and sequential order. The original candidate programs were unchanged. The table sums approximately attributed exclusive profiler time over 20 tasks per arm. Caller contexts share profiler aggregates, especially for the common compiler, so these columns describe the shape of overhead and should not be substituted for the original wall times above. Repeated function call counts and the raw top-call records are retained. [Profiler](exp008_profile.py) · [Raw profiles](exp008-evidence/baseline-001/profile.json)

| Operation | Retain, profiled ms | Reset, profiled ms | Scaling factors |
|---|---:|---:|---|
| Root equivalence, compiler preparation and product | 1,078 | 417 | Root variants, logical edges, expanded instructions and reachable edges |
| Candidate vector evaluation | 627 | 153 | Proposals, observation lanes and primitive operations per candidate |
| Structural and behavioral novelty scan | 441 | 0 | Repeated per proposal over a fixed initial inventory. Legacy semantic deduplication separately scans retained entries. |
| Observation and projection | 361 | 333 | Logical edges and supported coordinates |
| Evaluation bookkeeping and search loop | 196 | 346 | Evaluations and observed duplicate rate |
| Leaf equivalence | 195 | 0 | Dependency count, truth domain and component instruction count |
| Artifact writes and wire framing | 102 | 36 | Distinct objects, dependencies, serialization and file cache |
| Candidate generation and tree construction | 100 | 212 | Operator and argument enumeration |
| Extraction, truth preparation and retained component measurement | 93 | 0 | Examined subtrees, exercised parameter domains and emitted proposals |
| Canonicalization and hashing outside the groups above | 22 | 9 | Encoded bytes and calls |
| Dependency lookup and expansion | 4 | 1 | Dependency edges, expansion shape and repeated serialization |
| Library indexing and semantic deduplication outside novelty | 4 | 0 | Legacy in-memory iteration over retained entries |
| Other orchestration | 22 | 21 | Fixed overhead per attempted root plus loop costs |

The original root timings already showed where to intervene. Experiment 008 indexes the fixed initial semantics once per retaining learner, tests proposed novelty by indexed truth, and reuses exact locally enrolled leaf certificates. Full finite logical verification still runs on each new root. The workload policy can avoid acquisition, including extraction, when expected demand does not pay for it.

## Controlled growth and complexity

The follow-up held the relay field and query cap fixed. With the same useful component present, zero distractors required 578 evaluations and about 4.2 ms. Four required 1,798 and about 18.8 ms. With eight or more distractors the search hit its 3,200-evaluation cap at about 30–33 ms. Indexed lookup stayed near 0.75–0.79 µs per hit, including instrumentation. Search over the entries, rather than hash lookup, drove the slowdown. The new fixed initial index took about 1.2–1.5 ms per learner. Per-leaf legacy novelty remained around 2.1 ms over the fixed initial inventory. [Growth and proof samples](exp008-evidence/checks-001/scaling.json)

For the same 256-point domain, the median of eight exact leaf enrollments rose from 2.34 ms with one operator to 12.64 ms with twelve. Repeated cached leaf resolutions averaged about 6 µs per measured call including digest checks, against roughly 0.42–0.51 ms for each new exact two-operator leaf check. File invalidation, insertion and candidate composition still have to be paid. These fixtures isolate stage behavior and do not estimate lifespan savings.

