# When Reusable Computational Abstractions Do Not Pay Off

*An experimental study of self-organizing intelligence substrates*  
Ryan Lupardus  
Vajraya Labs ([vajraya.com](https://vajraya.com))  
v1.0.0-research

## Abstract

Can a distributed system lower future discovery and execution costs by retaining and sharing independently verified executable abstractions? We investigated this question through twelve sequential experiments and a frozen-catalogue internal replication. The discovery mechanisms used classical automata learning and bounded program synthesis. No trained LLM abstraction learner was evaluated. In the first experiment, component reuse reduced discovery queries from 3,596 to 87 across 20 held-out composition tasks. Later experiments showed that the benefits were sensitive to supplied structure, representation, and cost accounting. In a measured local adaptation study, neither adaptive policy reliably beat fixed roles across 45 conditions. Boundary-blind structural retention improved first-encounter coverage from 48/120 to 55/120, at higher lifecycle cost. On a new catalogue, it improved coverage from 63/168 to 66/168 and raised measured local lifecycle cost by 40.17% against complete-program retention at the ordinary 120-episode horizon. Historical components added no first solves. Matched conventional and synthesized paths emitted identical compact executables. Single-host measurement, modeled links, finite domains, and limited replication independence bound the conclusions.

## 1. Introduction

Repeated reasoning can sometimes be replaced by executing a discovered algorithm. A publisher might pay for discovery and verification once, retain the executable and a reference for admission, and let heterogeneous destinations select a useful representation. To test this idea, we asked whether retained programs improve later search, whether local custody can preserve access under faults, and whether acquisition and coordination costs are recovered through cheaper future service. A second question was whether verification at a separate deployment authority adds assurance with an observable workload benefit.

The study progressed from automata and simulated networks through measured local runtime and bounded typed synthesis. Designs were written for successive experiments, and several held-out sets or paired controls were sealed. Earlier results informed later designs. The sequence is exploratory, with confirmation limited to the endpoints and reproductions associated with each design.

## 2. Related work

Angluin's L* establishes learning through membership and equivalence queries. LearnLib and AALpy make active learning available in reusable libraries. Computational mechanics reconstructs predictive structure from observations under different assumptions about the process. SOIS used an evaluator-owned oracle and finite deterministic contracts for exact decisions. [1](#ref-angluin) [2](#ref-crutchfield) [3](#ref-learnlib) [4](#ref-aalpy)

Syntax-guided synthesis constrains program search through a grammar. DreamCoder learns libraries and recognition models from a task distribution. Equality saturation retains equivalent expressions for cost-based extraction, while stochastic superoptimization searches for lower-cost equivalent code. Partial evaluation specializes execution with known information. These approaches motivate distinct controls for search, representation, and compilation. SOIS measures where savings persist after accounting for their acquisition and service costs. [5](#ref-sygus) [6](#ref-dreamcoder) [7](#ref-eqsat) [8](#ref-egg) [9](#ref-stoke) [10](#ref-partial)

Proof-carrying code gives consumers independently checkable evidence relative to a policy. SOIS exhaustively checks bounded behavioral obligations and reuses proof information under specific composition rules. Content-addressed descriptors bind exact bytes. Publisher authentication, runtime isolation and behavioral equivalence are distinct properties. [11](#ref-necula) [12](#ref-oci) [13](#ref-wasm) [14](#ref-compcert)

Distributed scheduling, resource-aware edge placement and predictive caching provide precedents for the workload and placement comparisons. Presegmented inference stages or cached embeddings have different acquisition and verification costs from synthesized programs. Language-grounded automata and executable agent skills address related questions with learned grounding or residual model inference. The SOIS contribution is the paired comparisons of discovery, retention, admission, and service, including inconclusive results and the failure to recover acquisition costs against matched controls. [15](#ref-spawn) [16](#ref-edge) [17](#ref-dator) [18](#ref-fable) [19](#ref-cedar) [20](#ref-skillcompiler) [21](#ref-hasp) [22](#ref-antnet) [23](#ref-stabilisation)

## 3. Architecture

A learner proposes a deterministic machine or bounded typed expression. An authority compares it with an evaluator-owned reference and records a counterexample on the first disagreement. The early verifier traverses a reset Mealy product automaton. Later verifiers check finite input grids and bind verified source to exact compact executable bytes. Supported factor proofs reuse admitted obligations when the root's structure and dependencies satisfy the corresponding proof rule. The same compact compiler can process known conventional implementations. Simulated peers retain, replicate, and dispatch admitted capabilities under resource constraints. The receiver's admission step checks its own behavioral obligation before activating a derivative.

![Architecture overview](../figures/architecture.png)

## 4. Experimental methodology

Tasks progress from generated finite-state primitives and held-out cascades and XOR compositions to bounded computation families and typed finite contracts. Early experiments supplied decomposition or task-family information. Experiment 011 withheld sketches in its transfer comparison while the ABI still identified a wrapper template. Experiment 012 removed supplied boundaries for its blind arms and retained a privileged supplied-wiring control. Search policies were matched on observations and budgets where they answered the same question. In the later replication, each blind generator received the signature, up to 14 matched examples and its assigned memory. It could attempt 2,400 constructions and four exact checks. Evaluation withheld family labels, references and conventional expressions. A failed exact check returned a witness. Whole-program retention reused solutions only on exact contract identities.

Custody scenarios used paired demand, process outages, network partitions and correlated failures. Simulated costs are reported in modeled units or modeled serial time. Host timings separate acquisition, proofs, compilation, activation and service when instrumentation permits. Process memory measures process-level effects including allocation and working-set retention. The experiments did not measure physical link latency or electrical energy. Early modeled totals charge discovery, execution and selected placement and coordination overheads. Later ledgers charge local acquisition, verification, activation, retention and measured workload execution, with modeled communications added separately.

Inference uses matched seeds and retains the original bootstrap intervals for the endpoints that report them. The replication distinguishes seed resampling from resampling across contracts. Repeated episodes and different orders of a fixed catalogue provide observations of the same limited task set. Counts conditional on joint success describe that cohort. Replay reconstructs outcomes and summaries from retained inputs and clocks. A rerun executes the benchmark again and observes new clocks.

## 5. Results

### Persistent computation and custody

Experiment 001 admitted all 20 held-out compositions. Membership plus equivalence queries totaled 87 with a library and 3,596 from scratch. That is an acquisition result, with discovery of the initial library charged separately in the modeled setup calculation. Coordination increased split execution in an early outage comparison while reducing overall service. Experiment 002 protected four essential capabilities in the simulated custody schedules. During correlated outages, resilient custody served 666 of 1,664 total requests and 53 of 88 rare requests. The peer-feedback policy served 792 of 1,664 and 2 of 88, respectively. The dual-disk destruction counterexample lost a capability. Experiment 003 found that stable custody with caching cost less than matched mobile custody under modeled faults. Adding a protected reserve improved availability relative to pinned custody with caching. An optimized fixed control provided more overall service at lower cost than the reserve policy.

### Adaptation and representation

Experiment 004 found modeled adaptation savings under selected demand shifts, and unfavorable cost under repeated alternation. Experiment 005's fixed, continuous and selective policies served matched work on the local host. Under the paired interval rule, an interval entirely above zero favored fixed execution. The continuous policy was slower in 25 of 45 conditions and inconclusive in 20. These counts describe individual cells without a multiple-comparisons adjustment. The selective policy was slower in 15 and inconclusive in 30. In the idle cached 512-request reversal, the continuous policy added 0.253 microseconds per request, with a paired 95% interval of 0.144 to 0.351. The workload benefited from the fast path, while demand tracking and switching consumed those gains.

Experiment 006 found an approximately 80% reduction in dense packed wire size with slower warm execution relative to the reference. Retained layouts and component proofs reduced candidate evaluations by 37.5% on the cumulative comparison. Experiment 007 demonstrated a transferable representation with a 71.4% cold-wire reduction for the relay representation and increased CPU costs. Retention could reduce candidate evaluations and still raise measured acquisition time. Destination-guided synthesis did not improve on selection from the same verified candidate pool in the tested settings.

### Placement, cross-family discovery and proof reuse

Experiment 008 found a conditional short-horizon advantage under modeled constraints requiring destination service. Experiment 009 exposed a broader workload where the conventional origin-or-transfer selector beat synthesis-enabled policies. Experiment 010 found limited cross-family reuse and a persistent conventional cost advantage. Experiment 011 found that compositional verification reduced acquisition wall time by 94.20% [93.95%, 94.51%] on matched linked programs that met the proof rule. Its unsketched transfer comparison favored structural retention, with a wrapper type that still revealed information.

Experiment 012 found 55/120 structural first solves compared with 48/120 for complete-program retention or fresh boundary-blind search. The gain arose on one contract. At 120 episodes the structural arm cost 18.80% more than complete retention on the local ledger and 54.21% more than conventional selection in the ordinary modeled-link scenario. Admitted synthesized outputs matched conventional executable bytes. Search savings alone therefore could not repay the measured premium through later execution of those same bytes.

### Frozen-catalogue replication

A separately authored mathematical catalogue and analysis plan were frozen before comparison, with prior outcomes known to the author. Structural retention yielded 66/168 first solves, versus 63/168 for complete retention. Adding the historical library changed zero of 168 paired first-encounter outcomes. An online component supplied the three gains on one new contract, in orders where its teaching task came first. The contract-resampling 95% interval spanned 0.00 to 5.36 percentage points. At 120 ordinary episodes, structural retention cost 40.17% more locally [32.88%, 49.94%] than complete retention and 53.54% more [45.85%, 64.17%] than conventional selection on the serial ledger with modeled link. Shared service bytes imply equal execution and transfer cost for additional requests in that setup.


## 6. Negative results

The local adaptation measurements did not reproduce the modeled benefit at the tested timescales. Fine-grained workloads incur bookkeeping and reconfiguration overhead that can dominate kernel savings. Retaining structure changed search effort and first-solve coverage without bringing costs below conventional service. Search failures still consume resources, linked candidates can cost more per evaluation, and more successful candidates incur additional proof and compilation charges. Destination guidance offered no additional benefit with the tested candidate pools. Matched compiler access removed any claimed runtime advantage attributable solely to discovery. The frozen study reduced the case for transferable historical components.

## 7. Discussion

Whether reuse pays depends on the repeat rate, the availability of a conventional equivalent, the relative cost of an independent admission check, and the runtime properties of the emitted artifact. A useful component can improve bounded discovery while raising total cost. A conventional deployer can adopt the same independent behavioral checker. The observations motivate testing the checker and acquisition mechanism separately on workloads with different requirements. If competing arms emit identical executable bytes and use the same service path, a positive incremental acquisition cost has no finite request-only break-even.

## 8. Threats to validity

Host measurements used one host, and process isolation shared its OS trust boundary. Link latency and bandwidth were modeled, with no hardware network or physical energy measurement. Tasks use small internally authored catalogues and bounded languages. The replication catalogue was independently generated and sealed relative to the prior task set, with earlier findings known to the author. Its evidence comes from an internal replication with limited independence. Earlier successful experiments supplied structural information. A comparable neural-guidance arm was unavailable. Timing varies with machine load, interpreter, OS and clock resolution. Selection and development biases can result from sequentially changing designs. Failures and negative findings remain part of the record. The source workspace had no Git metadata. Existing SHA-256 fingerprints provide archival provenance without historical commits.

## 9. Conclusion

SOIS demonstrated bounded reusable computational knowledge and independent behavioral admission. It did not establish a general cost advantage over matched conventional choices. Standalone development was archived and autonomous decomposition paused after the cost and replication findings. A justified reopening requires an authorized real workload, a separate deployment authority, a checkable contract and measurable incremental value against conventional deployment with matched assurance.

## 10. Data and code availability

This version is a local release candidate. Repository and archival DOI links will be assigned after release approval. The reproduction guide distinguishes public semantic replay and fresh execution from full historical verification. The machine-readable claim register links results to evidence locators and scopes. Excluded archived material is held privately with its original hashes.

## Appendix A. Verification, counterexamples and baselines

Mealy equivalence explores reachable paired states from reset under a common alphabet and reports an input trace witnessing a different emitted symbol. Finite typed equality checks the declared ABI exhaustively and can return the disputed input and outputs. Both depend on the reference specification and declared domain. Examples and resource bounds are documented with the verifier. Baselines include scratch acquisition, exact full-program retention, static custody and fixed-role execution, and a conventional selector with access to native or compact execution. The supplied-wiring arm estimates the effect of access to revealed wiring under the tested budget.

## Appendix B. Evidence and decisions

The central evidentiary transitions were from small-task query savings to custody tradeoffs, from simulated adaptation to measured overhead, from compact artifacts to matched compilation, and from structural retention to the frozen-catalogue replication. Experiment-specific evidence, negative cases, commands, and availability are indexed in the reproduction guide and claim register. Proposed release metadata records an archival snapshot as its first Git history. Archive and release hashes are scoped separately.

## Appendix C. Supplementary figures

![Research progression across the experiments and follow-ups](../figures/progression.png)

![Modeled credits and local observed time in the same adaptive condition](../figures/adaptation.png)

![Wire bytes, warm execution and activation for dense idle Experiment 006](../figures/representation.png)

![Candidate effort and acquisition time relative to matched controls](../figures/acquisition.png)

![Lifecycle costs against conventional choice across distinct workloads](../figures/lifecycle.png)

![First-solve coverage in the original study and frozen replication](../figures/transfer.png)

![Byte identity and independent behavioral admission](../figures/admission.png)

![Research decision and reopening criteria](../figures/decision.png)

## Author and tools disclosure

Ryan Lupardus is Founder and Independent Researcher at Vajraya Labs.

AI coding and research agents assisted with implementation, experimental execution, analysis, and preparation of the publication candidate. Deterministic study runners and independent reference checkers produced the reported outcomes. The human author remains responsible for the accuracy, interpretation, and approved disclosure of the work.

The manuscript is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Embedded fonts retain their own terms.

## References

1. <a id="ref-angluin"></a> Dana Angluin. (1987). Learning regular sets from queries and counterexamples. Information and Computation. [10.1016/0890-5401(87)90052-6](https://doi.org/10.1016/0890-5401(87)90052-6)

2. <a id="ref-crutchfield"></a> James P. Crutchfield, Karl Young. (1989). Inferring statistical complexity. Physical Review Letters. [10.1103/physrevlett.63.105](https://doi.org/10.1103/physrevlett.63.105)

3. <a id="ref-learnlib"></a> LearnLib contributors. (n.d.). LearnLib. Software repository. [https://github.com/LearnLib/learnlib](https://github.com/LearnLib/learnlib)

4. <a id="ref-aalpy"></a> DES Lab contributors. (n.d.). AALpy. Software repository. [https://github.com/DES-Lab/AALpy](https://github.com/DES-Lab/AALpy)

5. <a id="ref-sygus"></a> Rajeev Alur, Rastislav Bodik, Garvit Juniwal, Milo M. K. Martin, Mukund Raghothaman, Sanjit A. Seshia, Rishabh Singh, Armando Solar-Lezama, Emina Torlak, Abhishek Udupa. (2013). Syntax-Guided Synthesis. FMCAD. [10.1109/FMCAD.2013.6679385](https://doi.org/10.1109/FMCAD.2013.6679385)

6. <a id="ref-dreamcoder"></a> Kevin Ellis, Catherine Wong, Maxwell Nye, Mathias Sablé-Meyer, Lucas Morales, Luke Hewitt, Luc Cary, Armando Solar-Lezama, Joshua B. Tenenbaum. (2021). DreamCoder: bootstrapping inductive program synthesis with wake-sleep library learning. PLDI. [10.1145/3453483.3454080](https://doi.org/10.1145/3453483.3454080)

7. <a id="ref-eqsat"></a> Ross Tate, Michael Stepp, Zachary Tatlock, Sorin Lerner. (2009). Equality Saturation: A New Approach to Optimization. POPL. [10.1145/1480881.1480915](https://doi.org/10.1145/1480881.1480915)

8. <a id="ref-egg"></a> Max Willsey, Chandrakana Nandi, Yisu Remy Wang, Oliver Flatt, Zachary Tatlock, Pavel Panchekha. (2021). egg: Fast and extensible equality saturation. Proceedings of the ACM on Programming Languages (POPL). [10.1145/3434304](https://doi.org/10.1145/3434304)

9. <a id="ref-stoke"></a> Eric Schkufza, Rahul Sharma, Alex Aiken. (2013). Stochastic Superoptimization. ASPLOS. [10.1145/2451116.2451150](https://doi.org/10.1145/2451116.2451150)

10. <a id="ref-partial"></a> Neil D. Jones, Carsten K. Gomard, Peter Sestoft. (1993). Partial Evaluation and Automatic Program Generation. Prentice Hall. [https://raspi.itu.dk/people/sestoft/pebook/pebook.html](https://raspi.itu.dk/people/sestoft/pebook/pebook.html)

11. <a id="ref-necula"></a> George C. Necula. (1997). Proof-Carrying Code. POPL. [10.1145/263699.263712](https://doi.org/10.1145/263699.263712)

12. <a id="ref-oci"></a> Open Container Initiative. (n.d.). Image specification descriptor. Specification. [https://github.com/opencontainers/image-spec/blob/main/descriptor.md](https://github.com/opencontainers/image-spec/blob/main/descriptor.md)

13. <a id="ref-wasm"></a> WebAssembly Community Group. (2019). WebAssembly Core Specification 1.0. World Wide Web Consortium. [https://www.w3.org/standards/history/wasm-core-1/](https://www.w3.org/standards/history/wasm-core-1/)

14. <a id="ref-compcert"></a> Xavier Leroy. (2009). Formal verification of a realistic compiler. Communications of the ACM. [10.1145/1538788.1538814](https://doi.org/10.1145/1538788.1538814)

15. <a id="ref-spawn"></a> Carl A. Waldspurger, Tad Hogg, Bernardo A. Huberman, Jeffrey O. Kephart, W. Scott Stornetta. (1992). Spawn: A Distributed Computational Economy. IEEE Transactions on Software Engineering. [10.1109/32.121753](https://doi.org/10.1109/32.121753)

16. <a id="ref-edge"></a> Ke Zhang, Yuming Mao, Supeng Leng, Quanxin Zhao, Longjiang Li, Xin Peng, Li Pan, Sabita Maharjan, Yan Zhang. (2016). Energy-Efficient Offloading for Mobile Edge Computing in 5G Heterogeneous Networks. IEEE Access. [10.1109/access.2016.2597169](https://doi.org/10.1109/access.2016.2597169)

17. <a id="ref-dator"></a> Manuel Schrauth, Moritz Thome, Torsten Ohlenforst, Felix Kreyß. (2025). Self-Organized Neural Network Inference in Dynamic Edge Networks. Applied Sciences. [10.3390/app152312615](https://doi.org/10.3390/app152312615)

18. <a id="ref-fable"></a> Yiming Zhang, Donglei Tao, Yunbi Wu, Shigui Li, Yi Ru. (2026). FABLE: federated adaptive belief learning for cloud-edge semantic caching. EURASIP Journal on Wireless Communications and Networking. [10.1186/s13638-026-02690-x](https://doi.org/10.1186/s13638-026-02690-x)

19. <a id="ref-cedar"></a> Lekai Chen, Alvaro Velasquez, Ashutosh Trivedi. (2026). CEDAR: Automata as Verifiable Interfaces for Language-Guided Embodied Action. Findings of EMNLP. [10.18653/2026.findings-emnlp.652](https://doi.org/10.18653/2026.findings-emnlp.652)

20. <a id="ref-skillcompiler"></a> Chengyu Yang, Yunxiang Zheng, Zongzheng Li, Jiamei Li, Boxun Lan, Xiaoyu Liu, Xiaoyu Zhang, Xiaohong Chen, Ming Hu. (2026). Compile Away Uncertainty: Self-Evolving Agent Skills via Programmatic Compilation. arXiv preprint. [10.48550/arXiv.2610.39508](https://doi.org/10.48550/arXiv.2610.39508)

21. <a id="ref-hasp"></a> Hongjun Liu, Yifei Ming, Shafiq Joty, Chen Zhao. (2026). Harnessing LLM Agents with Skill Programs. EMNLP. [10.18653/2026.emnlp-main.2086](https://doi.org/10.18653/2026.emnlp-main.2086)

22. <a id="ref-antnet"></a> G. Di Caro, M. Dorigo. (1998). AntNet: Distributed Stigmergetic Control for Communications Networks. Journal of Artificial Intelligence Research. [10.1613/jair.530](https://doi.org/10.1613/jair.530)

23. <a id="ref-stabilisation"></a> Mirko Viroli, Giorgio Audrito, Jacob Beal, Ferruccio Damiani, Danilo Pianini. (2018). Engineering Resilient Collective Adaptive Systems by Self-Stabilisation. ACM Transactions on Modeling and Computer Simulation. [10.1145/3177774](https://doi.org/10.1145/3177774)
