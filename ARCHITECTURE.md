# SOIS architecture and experimental controls

## Discovery and trust boundaries

```mermaid
flowchart LR
    Generator[Classical learner or model adapter] <-->|Membership and equivalence dialogue| Evaluator[Evaluator and hidden reference]
    Evaluator -->|Independent exact admission| Registry[Content-addressed registry]
    Registry -->|Trusted admission catalog and verified packages| Founder
    Founder <-->|Package and stage messages| EdgeA[Edge A]
    Founder <-->|Package and stage messages| EdgeB[Edge B]
    EdgeA <-->|Advertisements and stage execution| EdgeB
```

| Boundary | Interface and invariant |
|---|---|
| Task | A finite input alphabet, output alphabet, reset at the start of every trace, and one output per input. The evaluator owns the reference table and hidden trace seed. |
| Learner | A separate process in an empty working directory receives public contract data, optional admitted library artifacts, and a bounded JSON-lines oracle. `membership` reveals outputs for a chosen input trace. `propose` returns an exact success, a shortest mismatch with expected and actual outputs, or a schema error. The optional model adapter receives this same dialogue without filesystem tools. |
| Executable | A total deterministic Mealy table, canonically numbered in reachable breadth-first order and serialized as canonical JSON. Partition refinement merges equivalent states. Interpretation performs finite table transitions with explicit state and message limits. |
| Admission | The evaluator independently minimizes and checks the submitted table against the reference by reachable-product exploration. A dependency recipe is rebuilt and must reproduce the admitted minimized executable. Hidden traces are a separate empirical check. |
| Persistence | Executable SHA-256 identifies the artifact. The admissions index binds each executable ID to the full package SHA-256, covering the contract, dependencies, verification evidence, version, resources, and provenance. Oracle-journal hash and proposal ordinal identify the submitted candidate. Closed trial directories retain previous evidence. |
| Installation | Nodes validate the trusted catalog digest, executable digest, canonical format, contract, resources, and dependency availability before commit. Failed layouts preserve the prior state. Local revocation removes a component and installed dependent roots. Measured execution times are stored in the simulation records and keyed to the capability. |
| Policy | Nodes execute installed artifacts while isolated. The placement experiment uses a founder router. The organization experiment allows peers to advertise components and execute stages on one another without contacting the founder. The coordinator provides the clock, workload, links, and an initial trust root. |

The evaluator sends no reference tables or hidden traces through the candidate protocol. The built-in workers and custom adapters are trusted Python processes under the same OS account. The process split provides an information-flow boundary for the tested implementations. A hostile native adapter would require OS isolation and an inaccessible evidence store. Synthetic reference generation is reproducible for independent replay. Public seeds and audit directories must stay outside any future adversarial learner's environment. Catalog digests authenticate bytes against the experiment's trusted local catalog. Cross-organization identity, signatures, and federated revocation remain future work.

## Formal and empirical evidence

- The formal decision procedure explores pairs of reachable states. Equal transition outputs at every reachable pair establish equality for all finite traces under the declared reset semantics. Breadth-first mismatch search returns a shortest distinguishing trace.
- Bounded exhaustive checks in the automated suite enumerate short traces for composition and test the distinguishing-trace length independently of the product search.
- Each admission evaluates 97 separate hidden traces, including the empty trace. Node responses are checked individually against reference behavior. Distributed stage orchestration has this empirical validation plus a formal check of each recipe's finite-state semantics at admission.
- The comparison runner uses independently learned primitive components. The two held-out task families are cascade and binary XOR. A separate RNG per family selects unseen pairs, requires their minimized behavior to differ from earlier tasks, and discards collapsed composites. Each arm sees the same alphabets and oracle. Only the reuse arm receives the four independently admitted components. It enumerates a fixed recipe grammar, asks distinguishing membership queries, and falls back to L* if the grammar cannot explain the task.

## Placement and cost model

Each run replays the same jobs for all policies. Node configurations specify byte capacity, installed state capacity, per-window symbol budget, storage and compute costs, one-way link latency, link throughput, and transfer byte cost. Demand shifts after three windows. Edge A disconnects during windows 3–4, edge B during window 6, and two windows incur higher link latency and lower effective bandwidth. The repeat-heavy profile includes repeated traces and safe prefixes. The varied profile emphasizes new traces.

| Policy | Decision |
|---|---|
| Centralized table execution | Run a minimized table at the founder on every remote request. The endpoint is known, so remote execution pays a single RPC and no per-request directory lookup. |
| Exact LRU cache | Reuse a response for the same capability hash and trace. Cache entries pay the local byte budget and occupancy. |
| Safe prefix cache | Extend exact caching with same-capability prefix implication. Reset Mealy semantics imply that the cached output prefix is valid for an input prefix. |
| Static placement | Pay startup transfer for a fixed initial pair of regional composite roots, including their dependencies. |
| Reactive replication | Replicate on the second cumulative local request for a missing hash and evict least recently used roots to fit. |
| Predictive placement | Smooth previous windows' job counts and symbols. Choose a feasible set of installed roots by enumerating bounded subsets and ranking two-window modeled benefit, including retention, transfer, and local verification. A warm startup pays for the same initial placement as static. |
| Joint placement and representation | Search over roots with compiled standalone tables. Dependency IDs and provenance remain in each package. Choose raw or lossless compressed transport by byte size and validate bounded decoding against the original admitted package. Compare with bundled predictive placement under the same workload. |

Discovery charges weight membership queries at 1 unit, membership symbols at 0.05, equivalence queries at 5, product transitions at 0.02, and counted recipe/search steps at 0.002. Model calls and tokens have explicit coefficients for optional comparisons. The independent gate charges reachable-product transitions and the hidden checks separately. L* table bookkeeping and minimization CPU time are outside the discovery-cost model. These event-weighted rates are sensitivity parameters, never estimates of joules.

Placement accounts for table symbols, transfer/RPC messages, bytes and modeled link delays, directory lookups for installs, package checks, storage byte-windows, and bounded prediction work. Compute and link costs are intentionally heterogeneous. Storage occupancy is sampled at each window end. The service-adjusted total adds six units per unserved job, so dropped requests remain visible in cost comparisons. Pure modeled costs and correctness counts are also retained. The shared discovery/admission cost is shown separately for each paired placement run. Actual Python execution timings come from `perf_counter_ns` and cover table interpretation only. Modeled request latency excludes queueing and startup/prefetch outside the request path. Energy, power, idle hardware, model training, and long-term maintenance were outside this run's measurements.

## Computational organization

The organization experiment installs primitive components only. A verified task recipe names stage behavior, while the requesting node chooses a route using reachable peers' advertisements, current per-window work capacity, and link and execution costs. A cascade can send the intermediate symbol stream directly from its first stage to its second. An XOR dispatches both components and combines their streams at the requester. Each edge has a nine-state limit and starts empty, so no edge receives an assigned role. The founder starts with all four primitives and is absent in windows 3–5. The edge link also fails in window 7.

Compare founder-only routing, peer routing with local-demand retention, and peer routing with unmet-demand signals plus a discount for duplicate holdings. Observe which components each peer actually computes, how often those roles change, split jobs, role mutual information, services completed during the founder outage, and which missing stages account for rejections. Route selection reads the instantaneous budget counters of reachable peers as an idealized local signal. The follow-up adds a turn-taking handoff during the founder outage. Each peer keeps its last reachable copy of a component until the other peer confirms it currently holds one. The simulator orders the two decisions and records the protocol messages. This tests an invariant with live neighboring peers in a simple topology. An actual asynchronous lease algorithm with stale messages and node crashes remains unverified.

## Extension points

Use the oracle protocol for alternative learners, exact package schema versions for new declarative representations, and independent behavior checks for candidate replacement. The current runtime interprets finite transition tables with bounded inputs in the benchmark. A richer executable representation needs separate verification, instruction and memory budgets, and a reviewed trust policy. Lossless transport selection is the current bounded representation comparison. The learners have no interface to alter the evaluator, catalog authority, runtime, or source.

## Stable custody and adaptive execution

Experiment 003 adds three local policy layers to the existing event simulator and exact package verifier. The same node can hold a protected capability, temporarily cache another, and execute both. A node's current role preference changes route scoring and carries no write authority over custody.

| Layer | Owns | Reads | Can change |
|---|---|---|---|
| Custody | Primary slots, reserve slots, durable prepares and receipts | Admission catalog, local slots, observed peers and declared failure domains | Provision a reserve through the Experiment 002 protocol. In the pinned policies, primary slots remain on their original nodes. |
| Computation | Local stage preferences, recent load and peer outcomes | Installed packages, demand, advertisements and observed replies | Select an actual verified worker and route individual stages. |
| Cache | Noncustodial byte occupancy and admission preferences | Installed packages, past demand, and observed providers | Request an ordinary copy and evict an unprotected copy under pressure. |

Primary custody and reserve placement use the same receipt, commit and replay rules as Experiment 002. The rare primary originates reserve slots, which become redundancy only after placement in separate declared domains. A crashed node may keep a durable copy while unavailable. Destroyed disks are reported as physical loss. Neither covered failures nor clocks are interpreted as proof of real-world domain independence.

The scheduler processes each Mealy stage atomically. A job can span several ticks and peers, so an earlier advertisement may outlive a cache copy. The receiver validates actual availability on each stage request and a miss can trigger a retry. Local budgeting and costs apply to failed traffic and stage work as well as verified completed requests. [Experiment 003 design](EXP003_RESEARCH_DESIGN.md)

## Modeled execution slots and reconfiguration

Experiment 004 gives each worker an optional warm execution slot for one primitive that is already installed. Fixed and adaptive arms start from the same calibrated slot and share adaptive routing feedback. The slot changes modeled compute credits while the verified table interpreter continues to execute the same bytes. Switches and restarts incur initialization cost and temporarily remove warm acceleration. During that period workers can still execute the stage through the ordinary path.

The role controller reads local recent work and requests. The cache controller reads only local request demand and package advertisements. Reserve placement uses observed inventory and declared domain constraints. The benchmark compares journal digests over package installs, evictions and custody changes so role-policy effects can be interpreted with the same storage history. Selective role trials keep the prior assignment and can restore it after insufficient gains or an interrupted trial. These actions have no custody authority. [Experiment 004 design](EXP004_RESEARCH_DESIGN.md)

## Measured local execution

Experiment 005 adds a local worker for the existing `capability-v1` package format. It validates content addresses, catalog evidence, and dependency files before in-memory installation. The ordinary path binds symbol columns once. An execution slot selects a verified per-state symbol map for one installed capability. A switch prepares its kernel before publishing the new slot under the worker lock. The worker has read access to the admission registry. Invalidation discards a local kernel while preserving the installed interpreter and the underlying registry.

Reset requests follow the existing Mealy contract. A separate bounded checkpoint API advances a logical trace in chunks with an expected revision and a checkpoint bound to its exact capability hash. The checkpoint write flushes a temporary file before atomic replacement. One runtime owns a checkpoint directory and serializes threads in that process. Shared writers, power-loss durability of directory metadata, authenticated checkpoints, and online catalog revocation are outside this interface. [Experiment 005 design](EXP005_RESEARCH_DESIGN.md)

## Behavioral contracts and executable representations

Experiment 006 assigns a content address to the logical Mealy contract independently of its executable representation. The contract retains every logical state ID, the reset state and each typed transition. Requests can name a valid resume state and receive the exact resulting logical ID. An executable can reverse state numbering, pack edges, change table layout, precompute two-symbol dispatch, or use a pair of independently verified components. Its envelope identifies the logical contract and its executable bytes have their own address.

The loader accepts a finite set of data layouts with bounded dimensions, compressed expansion and dependency work. The admission gate reads the loaded runner's behavior for every logical state and input, checks two-symbol entries for block dispatch, and applies the existing reachable-product decision procedure. Exact logical state checks also cover states outside the reset-reachable subgraph. Composition verifies leaves before the root. Retained stage proofs are reused within an experiment only for the same content addresses and component contracts. The experiment's artifact directory and replay tooling provide a local evidence store. Installation in the earlier custody and checkpoint protocols would require a separate schema integration.

Discovery enumerates bounded typed descriptors. Candidate timing and verification evidence feed a static selector. A worker can retain verified kernels and dispatch by capability key without repeatedly planning placement. The heterogeneous study combines actual local execution and process measurements with modeled link costs and destination budgets. The cumulative study retains successful layouts and verified component artifacts across new contracts. [Experiment 006 design](EXP006_RESEARCH_DESIGN.md) · [Experiment 006 validation](EXP006_VALIDATION_REPORT.md)

## Typed synthesis and reusable computational functions

Experiment 007 reuses the logical Mealy contract and separates it from a typed transition program. The program reads two four-bit state coordinates and an input column. It computes the next-state coordinates and an output column using bounded word expressions. The interpreter validates opcode types and expansion budgets before lowering to a shared instruction sequence. Component bodies are pure one- or two-parameter word functions. A transition can pass an intermediate result into another invocation. The loader checks dependency bytes and their full-domain truth contracts. Independent root admission observes every logical transition, including unreachable resume states, and runs the existing reachable-product verifier.

The synthesizer enumerates typed expressions from the source transition table and deduplicates candidates by their finite observations. It uses projected lookups when enumeration reaches its bound. Once a root passes admission, extraction proposes arithmetic subtrees whose full parameter domain was exercised. The local library records each function, its exhaustive proof, source, resources and downstream uses. Structural and full-domain behavioral novelty are checked against the initial component inventory. A downstream task still requires its own root proof. Complete-program retention, search-order retention and component reuse have separate controls.

The placement comparison gives generic and destination-guided search matched proposal budgets and an identical conventional portfolio. Same-pool selection isolates the contribution of the placement rule. Artifacts retain both linked and expanded forms where applicable. The replay verifies deterministic synthesis, transport bytes, proofs and request results, and recalculates modeled costs from sealed timings. This research library has no authority in the earlier custody or execution protocols. [Experiment 007 design](EXP007_RESEARCH_DESIGN.md) · [Experiment 007 validation](EXP007_VALIDATION_REPORT.md)

## Lifecycle accounting and selective invention

Experiment 008 adds a separate lifecycle ledger for finite executable artifacts. It records acquisition, exact root and leaf checking, retention, maintenance, modeled bytes in transit, activation and execution. Lifetime component histories bind executable and truth content addresses to proof, source, measured acquisition, residency and reuse. Root-operation savings associated with multiple dependencies are divided across those dependencies for description. This association is separate from decision-arm effects.

A local certificate authority enrolls a leaf only after exhausting its finite contract. Resolution rechecks executable and truth hashes. Each new composition checks the actual compiled step against every logical transition, including unreachable resume states. Equality of the transition rows and initial state implies the same rooted reachable product. Independent replay uses the Experiment 007 verifier to check the sealed root and dependencies again. A cache eviction invalidates the corresponding in-process certificate, protects retained prerequisites, and cannot remove a protected entry. The bounded research cache has no authority over the earlier durable custody protocol.

Demand-aware selection sees the contract table, current forecasts, advertised resources and past observations. It can choose an indexed or compact conventional implementation, reuse an identical cached program, fit a previously verified component to a new contract, or spend a bounded budget on synthesis. Destination execution and service over a modeled RPC route are compared on identical workloads. The outcome ledger separates local measurements from the link model and contains no energy estimate. [Experiment 008 design](EXP008_RESEARCH_DESIGN.md) · [Experiment 008 validation](EXP008_VALIDATION_REPORT.md)

## Computation mobility and local admission

Experiment 009 compares indexed execution at the origin, transfer of an already verified executable, and bounded destination-guided synthesis followed by deployment. All paths implement the same finite contract. The RPC ledger includes payloads, batching, round trips, origin queues, and an interruption path. Deployments independently decode and verify the exact executable against the destination-owned contract before use. Destination residency permits dispatch on a local admission record. Re-admission can reuse a process-local proof scoped to contract, executable and loader only after validating received bytes. Leaves may reuse independently enrolled certificates. Each new root still receives an exhaustive transition check.

The simulator separates source acquisitions, each destination's scratch replicas, and pinned primary and reserve identity. A destination's eviction logic cannot retire the protected reserve. Source retention is bounded and subsequent use of that artifact becomes a transfer of an existing capability. The earlier custody protocol retains authority over durable replicas. The mobility harness models repair, cold activation and independent link views. It charges the centralized comparator for exchanging current offers and compares that choice with independent local policies under fresh and stale advertisements.

Decision policies receive point-in-time demand hints, resource commitments and network advertisements. An online correction can learn from completed requests after dispatch. The hindsight comparator and optimistic residency bound are evaluation-only. There is a separate local process test for RPC, independent destination admission, and live synthesis followed by reuse of its verified executable. Modeled transport and hardware scaling are recorded separately from host process measurements. [Experiment 009 design](EXP009_RESEARCH_DESIGN.md) · [Experiment 009 validation](EXP009_VALIDATION_REPORT.md)

## Typed bounded computation beyond transition tables

Experiment 010 extends the safe executor with typed words, event vectors, packed records, graph masks and vertex sets. Pure scalar programs can be bound inline or by content address inside scans and record transforms. Graph operators use an explicit iteration bound. The root format binds canonical bytes and its dependency manifest to a contract whose reference lives outside the synthesizer. Load-time checks enforce types, expression bounds and validated dependencies. Destination admission exhausts the declared root domain and can reuse a local exact scalar certificate while checking every new root in full.

The search enumerates typed scalar structures and bounded graph plans against public examples. A learner can retain complete roots, retain independently verified scalar functions, or keep proposal ordering history. The benchmark uses the existing lifecycle timer and mobility cost functions with exact native and indexed conventional controls for the new domains. It separates physical execution, process memory and local IPC from modeled network and destination resource costs. [Experiment 010 design](EXP010_RESEARCH_DESIGN.md) · [Experiment 010 validation](EXP010_VALIDATION_REPORT.md)

## Factor proofs and bounded compilation

Experiment 011 adds an independent admission path for a single scalar factor inside a recognized bounded scan or packed record. It binds the root and dependency bytes to the contract and independently checks the root’s type, argument wiring, layout and required scalar truth. A local leaf certificate can discharge the scalar obligation for matching artifact and truth addresses. The root always receives its own structural check or a full independent check where a factor rule cannot apply.

The compiled path serializes a transition factor and specializes fixed, checked execution templates. A receiver validates the compact descriptor against its own contract. A matching source proof separately establishes lineage from the linked program. The generic interpreter remains available for research and fallback. The lifecycle study keeps the original conventional route selector and adds conventional parity with the compiled backend. Example-driven search can infer layouts and reuse factors with no supplied sketch inside a typed wrapper grammar. [Experiment 011 design](EXP011_RESEARCH_DESIGN.md) · [Experiment 011 validation](EXP011_VALIDATION_REPORT.md)
