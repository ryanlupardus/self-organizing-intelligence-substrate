# When Reusable Computational Abstractions Do Not Pay Off

SOIS is an archived experimental study of independently verified executable abstractions. It asks whether discovering, verifying, retaining, composing, and distributing bounded programs lowers future discovery or execution costs. Twelve sequential experiments and a frozen-catalogue internal replication found useful bounded reuse and independent admission. Acquisition and coordination costs often outweighed the gains against matched conventional controls.

![SOIS research architecture](figures/architecture.png)

## Findings

- **Bounded reuse worked.** Across 20 held-out Mealy composition tasks, oracle calls fell from 3,596 from scratch to 87 with the available component library.
- **Measured adaptation failed to cross over.** Neither adaptive policy reliably beat fixed roles across 45 local conditions. The legacy modeled projection could favor adaptation under the same request schedule.
- **Transfer weakened on replication.** First-solve coverage rose from 48/120 to 55/120 in Experiment 012 and from 63/168 to 66/168 on the frozen catalogue. One new contract accounted for the replication gain. Historical components added zero first solves.
- **Lifecycle cost remained higher.** At the 120-episode horizon, structural retention added 40.17% measured local lifecycle cost versus complete-program retention in the replication. Matching compiler access yielded the same compact executable bytes.

## Read and reproduce

[Paper PDF](paper/manuscript.pdf) · [Editable Markdown](paper/manuscript.md) · [LaTeX](paper/manuscript.tex) · [Claims and evidence](data/claims.csv) · [Experiment index](experiments/README.md) · [Reusable components](docs/components.md)

From the repository root, place and verify the evidence sidecar using the [reproduction guide](reproduction/README.md). Run with Python 3.14.7 in an isolated environment.

```text
python -B -m scripts.public_tests
python -B benchmark.py verify evidence/experiment-001
python -B -m scripts.public_replay replication --seed-limit 1
python -B -m scripts.extract_claims --check
```

The guide distinguishes retained evidence replay, fresh execution, and archive-only checks. Experiments used bounded internally authored tasks, one physical host, simulated links, and classical synthesis. The studies include no physical power measurements or comparison with a trained LLM abstraction learner.

## Status and citation

Standalone development is archived and autonomous decomposition is paused. See [Research status](RESEARCH_STATUS.md) for reopening conditions. The proposed archival version is `v1.0.0-research`. Ryan Lupardus is Founder and Independent Researcher at Vajraya Labs. See [citation metadata](CITATION.cff), [release license scope](LICENSING.md), and [provenance](docs/evidence.md).
