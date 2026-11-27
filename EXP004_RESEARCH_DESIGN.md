# SOIS Experiment 004 — When does adaptation earn its cost?

## Baseline

Before editing, all 30 tests and all 528 Experiment 003 runs replayed. Independent aggregation reproduced the 12.6–13.4% modeled cost reduction against mobile resilience, 56 → 118 → 122 correlated-window rare completions per 185 requests, approximately 2–3 completions per run from adaptive routing, and approximately 9–20 from cache acquisition. Optimized fixed was the throughput leader in both fault profiles. Historical evidence is checked by path and digest before and after new runs.

## Factorial identification

| Arm | Role assignment | Additional protected rare copy |
|---|---|---|
| A | Calibrated fixed | Zero |
| B | Calibrated fixed | One, in a separate declared domain |
| C | Continuous local adaptation | Zero |
| D | Continuous local adaptation | One, in a separate declared domain |

Every arm starts with the same approved packages and calibrated role per node. Routing feedback, common cache acquisition and eviction rules, per-node capacity, custody, and exogenous faults match. The cache policy uses only the requester’s own demand and package advertisements. It does not use worker preferences or execution history. Reserve placement uses capability and domain metadata and advert freshness. A journal digest over package and custody changes must match between fixed and adaptive arms at each reserve level.

A role accelerates an existing verified primitive in the cost model. The underlying interpreter executes exactly the same table. A warm stage uses approximately 60% of the baseline symbol credits. Switching or restarting initializes the role at a charge of 16 symbol credits at the node’s compute price. Warm acceleration is unavailable for two ticks. Ordinary execution remains available. These are experimental resource assumptions, including an already-warm initial slot shared by all arms.

The calibrated assignment selects the highest expected modeled savings at each node under an additive training surrogate. The surrogate gives local installed stages to their requester and apportions unhosted work to existing peers by price and compute capacity. The training sample is independently generated from the steady regional distribution. The continuous policy can change an assignment after a recent local demand and execution score exceeds the current role’s score by eight. It can only choose an installed key. Adaptive and fixed routing both use the same observed reply and delay estimates, including for failure recovery.

## Shift and resource comparisons

Cross the four arms with 12 predeclared conditions and 10 independent held-out seeds. Cases are stable, gradual drift, abrupt reversal, alternating reversal, rare promotion, novel compositions, and one-factor reversal variants with higher latency, higher package-transfer prices, tighter CPU, tighter storage, temporary regional isolation, and correlated failure. Rare promotion swaps baseline popularity so a usual regional favorite becomes infrequent. Novel compositions use verified task IDs excluded from calibration. Case parameters are in the recorded settings and journals.

Magnitude is mean regional total variation between each scheduled workload distribution and calibration, with the maximum reported across batches. Alternation frequency is the number of scheduled high-demand direction changes. Also record empirical total variation for the pooled post-shift period as a sampling check. Process and link events are independent inputs. The controllers receive requests, advertisements and outcomes only as events occur. The transfer-price case changes the economic tariff while leaving the shared cache schedule rule in place. It measures sensitivity to price without training a different acquisition policy.

## Outcomes and decision rule

Per seed and condition, report verified total and direct baseline-rare completions, plus common-work completions derived by subtraction. Keep rare service separate in all policy conclusions. Measure modeled cost and cost per verified completion, route and policy candidate evaluations, initialization work, warmup exposure, role changes, cache acquisition and eviction, transfer attempts, wire bytes, storage and recovery. Count transmission attempts including failures. Model score evaluations at 0.003 cost units and observation operations at 0.002. Shared learning and fixed calibration are setup outside the operating totals and recorded separately. No physical energy is measured.

Report adaptation main effects, reserve main effects, their interaction, and the contrasts at each reserve level. Resample matched seeds to form 95% bootstrap intervals. A measured net crossover requires the interval for adaptation’s total-completion effect to be above zero and the interval for its cost per verified completion to be below zero. A lower-cost policy with fewer completions is a tradeoff. A condition without a supported advantage stays inconclusive. Regime intervals are descriptive and do not imply a universal threshold.

Recovery is the first two consecutive request batches at or above the arm’s pre-shift completion rate minus five percentage points, with at least 15 ticks of scheduled follow-up for each shift and censoring at the next shift or horizon. Delay uses the qualifying batches’ submission time. Preserve interruption, stale advertisement, crash, and concurrent adaptation traces.

## Post-factorial selective policy

After closing the factorial result, evaluate a selective policy on six additional seeds and six conditions, all with one reserve. It starts from the same fixed assignment. Two consecutive local planning windows must favor the same candidate, with projected symbol-credit gains above startup, lost acceleration and a fixed margin. A twelve-tick trial charges the same initialization and uses a local estimate of marginal saved work. If that estimate fails to cover startup, the node restores the previous assignment and pays initialization again. A crash during probation also restores the previous assignment upon restart. A twelve-tick cooldown follows the decision. Cache and custody histories must still match exactly across all three modes. Trial evaluation operations count toward modeled cost. The trial estimates counterfactual execution from observed local stage volumes, which can themselves change because of the new role.
