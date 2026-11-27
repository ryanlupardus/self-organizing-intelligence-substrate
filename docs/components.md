# Reusable research implementations

## Exact verification

`substrate.machine.equivalent(left, right)` searches the reachable product of two total deterministic reset Mealy machines with equal input/output alphabets. It returns a shortest distinguishing trace or reports equivalence over all finite input traces from reset. Product search visits at most the product of the internal state counts. The specified starting state and alphabet are part of the obligation. Nondeterminism, external side effects and real service conformance lie outside this contract.

`substrate.structure_discovery.authority.Authority.root` checks a declarative typed expression against independently produced bytes in canonical grid order. The Experiment 012 ABI supports one to four ports drawn from `b` (one bit), `w` (two bits), and `p` (four bits), with at most 256 points. Parsing and type checking constrain tree size and dependencies. Invalid bindings raise a validation error. An exact behavioral mismatch returns the point, required value and observed value. The success receipt binds artifact and truth digests, the contract and dependencies. For supported Experiment 011 templates see `substrate/proof_compilation/verification.py` and the proof argument in its design document.

## Compact compiler and loader

`compile_table` enumerates the bounded ABI points using a checked declarative expression and supplied admitted leaves. The compact executable uses four format bytes, a 32-byte contract ID, and one output byte per grid point. `language.activate` checks the envelope, domain size and valid outputs. Invocation requires an integer tuple of the declared arity with each value in its bit range. The interpreter performs table lookup. `Authority.derivative` verifies every compiled output independently against the receiver's expected bytes before using the returned callable. SHA-256 by itself establishes correspondence with a digest held by an authority. Publisher authentication, release freshness, privilege isolation and deployment policy require separate controls.

Run `python -B -m scripts.component_example` for a Mealy witness, exact Boolean verification, and compact execution. The verifiers and bounded loader can be reused with independent contracts. Schedules, baselines, registry fixtures, and archived cost models are study-specific.

## Evidence

`scripts.release` verifies and installs the curated evidence sidecar. `benchmark.py verify` replays an archived Mealy experiment and `scripts.public_replay` reconstructs later bounded search. The original runners implement more extensive archive-only lineage checks. [Reproduction guide](../reproduction/README.md)
