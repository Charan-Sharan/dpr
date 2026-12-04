# DPR | Distributed Protocol for Reasoning

**Human-directed scholarly inquiry through adaptive multi-agent reasoning, protocol-based governance and reproducible evaluation.**

DPR is a local research workspace that enables specialized AI participants to independently propose research ideas, critically examine assumptions, explore alternatives and contribute to a shared synthesis. The researcher remains responsible for scientific judgment, evidence interpretation and final decisions.

## Research motivation

Single-agent research assistance can produce unsupported claims, overlook methodological limitations and converge prematurely on a narrow solution. Adding agents alone does not solve these problems: unstructured discussions may repeat ideas, neglect important questions or lose useful information during synthesis. DPR investigates whether structured, reasoning-state-aware coordination improves scholarly inquiry.

The framework combines specialized intellectual roles, adaptive participation scheduling, persistent reasoning relationships, evidence provenance and a versioned manuscript workspace. Its research hypothesis is that structured interaction can improve reliability and exploration diversity; this is evaluated rather than assumed.

## System architecture

![DPR system architecture](docs/architecture.png)

| Component | Responsibility |
|---|---|
| Human conductor | Initiates inquiry, challenges recommendations, redirects discussion and approves decisions. |
| Adaptive inquiry planner | Selects inquiry scope, intellectual roles and reasoning budget; routes simpler tasks to lighter workflows. |
| Specialized agents | Generate independent positions and examine methodological assumptions, evidence gaps and competing approaches. |
| DPR governance engine | Selects eligible directed contributions using deterministic scheduling and speaking leases. |
| Persistent reasoning state | Stores messages, claims, alternatives, objections, decisions and recorded relationships. |
| Synthesis | Integrates contributions while retaining assumptions, limitations and unresolved concerns. |
| Research workspace | Supports discussion, evidence inspection, manuscript proposals, version history and researcher approval. |
| Evaluation laboratory | Runs isolated comparative and ablation trials through the actual inquiry engine. |

Agent roles include Domain Expert, Methodologist, Skeptic, Alternative Perspective and Evidence Specialist, selected according to the inquiry plan. Synthesis is a separate function. Role specialization does not imply independent models or statistically independent outputs.

## Methodology

![Facilitator algorithm](docs/methology.png)

1. **Inquiry initialization:** The researcher submits a question and constraints. The planner determines the required roles and reasoning scope.
2. **Independent opening positions:** Selected agents formulate proposals without seeing one another's initial contributions, encouraging exploration before interaction.
3. **Structured representation:** Validated contributions populate a persistent graph of claims, alternatives, questions, objections and dependencies.
4. **Participation requests:** The facilitator derives requests from the reasoning state, including pending replies and opportunities for discretionary scrutiny. These are graph-derived requests, not autonomous network-level hand raises.
5. **Adaptive selection:** Eligible requests are ranked using urgency, priority, waiting age, rotating proximity and previous participation. A logical speaking lease protects directed turns.
6. **Directed interaction:** The selected agent receives relevant context and may question, challenge, respond, propose alternatives or revise a position. The response is validated and recorded before the next scheduling decision.
7. **Convergence assessment:** The system examines the evolving state, unresolved objections, evidence gaps and remaining budget. Termination may reflect conditional conclusions, disagreement, insufficient evidence, stalled reasoning or budget exhaustion rather than unanimous agreement.
8. **Synthesis and researcher review:** The final response consolidates the discussion. The researcher may challenge conclusions or reject manuscript proposals; scientific judgment remains human-controlled.

### Adaptive governance policy

The implementation in `governance.py` combines the following mechanisms:

- **Talking stick:** a logical lease permits one directed speaker at a time; independent openings are exempt.
- **Hand-raise requests:** graph-derived participation requests identify potential contributions.
- **Quota:** discretionary challenge requests are restricted after three non-opening, non-synthesis contributions by an agent. Required replies and reassessments bypass this restriction.
- **Aging:** waiting age is measured in scheduling ticks. Requests waiting at least three ticks receive starvation precedence; bounded aging adds `8 × min(age, 10)` to priority.
- **Rotating proximity:** the distance from the scheduling cursor provides a tie-breaker. The cursor advances after selection.

For an eligible request `r`, the default facilitator maximizes the following tuple lexicographically:

```text
(age >= 3, required_response, priority + 8 * min(age, 10),
 -rotating_distance, -previous_contributions)
```

The second component is implemented as `stage != 'challenge'`. The tuple is not a weighted sum. After selection, the facilitator records request priorities, waiting ages, eligibility and the winning score, advances the cursor and removes the selected request from the waiting set.

These numerical constants are local implementation choices. The original DPR protocol mechanisms are inherited foundations, not claimed as newly invented algorithms. The diagram is a conceptual overview; the code and tuple above specify the implemented policy.

### Reasoning traceability and evidence

The persistent graph links contributions to earlier messages and claims, preserving recorded dependencies and decisions. A reply does not by itself prove an objection has been resolved. Evidence gaps and unsupported assumptions should remain visible during synthesis. The workspace also supports evidence provenance and researcher-approved manuscript revisions.

## Experimental evaluation

The V3 evaluation profile compares four configurations using matched provider/model blocks within each benchmark and repetition.

| Configuration | Description |
|---|---|
| Single agent | Initial reasoning, self-refinement and final synthesis by one model. |
| Independent agents | Independent specialized openings followed by synthesis. |
| Round-robin | Rotational selection among eligible participation requests. |
| DPR | Adaptive governance with specialized roles and reasoning-state-aware scheduling. |

Four additional ablations investigate aging, quota, priority and role specialization (`no_aging`, `no_quota`, `no_priority`, `generic_roles`). Round-robin retains eligibility restrictions; the generic-role ablation retains role IDs and scheduling logic. Equal maximum budgets do not guarantee equal realized token usage.

### Benchmark problems

Exact prompts and scoring criteria are stored in `evaluation/benchmark.json`.

**Library reminder study**

> Design a four-week randomized library reminder study. Borrowers can have multiple loans and renew before deadlines. Define late returns, analysis and causal interpretation. Reminder reading is unobserved.

This task examines borrower-level randomization, renewal-aware due dates, within-borrower clustering, causal interpretation of assignment versus reading, outstanding loans and statistical power.

**Cafeteria portion-size study**

> Design a four-week comparison of smaller default cafeteria portions. Only daily menu, meals served and aggregate tray waste are observed. Some menus repeat and others occur once. What can be concluded about hunger?

This task examines menu confounding, randomized comparisons within repeated-menu blocks, waste per meal, treatment of one-off menus, lunch-level experimental units and the inability to infer hunger from aggregate waste alone.

| Additional benchmark | Focus |
|---|---|
| Solar forecasting | Persistence baseline, forecast horizon, chronological validation and leakage. |
| Python quizzes | Class-level confounding, carryover, module difficulty and causal limits. |
| Student correlation | Association versus causation, confounding and defensible causal designs. |
| Stream processing | Migration baselines, latency, throughput, state correctness and repeated workload traces. |

These are locally authored exploratory tasks, not a validated standardized benchmark.

## Preliminary results

The current results cover eight completed comparative runs: Library and Cafeteria across all four configurations. The broader 48-trial evaluation is in progress (11 completions reported in the latest terminal output). Paused trials are excluded from the figures below. Scientific annotations are preliminary, non-blinded reviewer assessments and require independent validation.

### Hallucination Rate (HR)

HR = 100 × flagged incorrect or unsupported final claims / assessed final claims.

![Hallucination rate](docs/figures/03_hallucination_rate.png)

| Configuration | Library | Cafeteria | Mean |
|---|---:|---:|---:|
| Single | 27.27% | 42.86% | 35.06% |
| Independent | 23.53% | 22.22% | 22.88% |
| Round-robin | 20.00% | 11.11% | 15.56% |
| DPR | 0.00% | 11.11% | 5.56% |

DPR has the lowest preliminary mean flagged-claim rate. Zero flagged claims does not establish a flawless answer; missing methodological details are a separate quality concern.

### Hallucination Impact (HI)

HI measures the mean severity of flagged final claims, using weights 1 (minor), 2 (moderate) and 3 (major).

![Hallucination impact](docs/figures/04_hallucination_impact.png)

| Configuration | Library | Cafeteria |
|---|---:|---:|
| Single | 2.67 | 2.33 |
| Independent | 2.50 | 2.50 |
| Round-robin | 2.00 | 2.00 |
| DPR | N/A | 3.00 |

The preliminary figures use N/A for mean severity when no errors are flagged (the original software convention uses zero). DPR's remaining cafeteria error was classified as major, demonstrating that lower frequency does not necessarily imply lower severity.

### Exploration Diversity (ED)

ED counts distinct, relevant and nonredundant solution approaches explored during reasoning, rather than the number of messages or agents.

![Exploration diversity](docs/figures/05_exploration_diversity.png)

| Configuration | Library | Cafeteria | Mean |
|---|---:|---:|---:|
| Single | 1 | 2 | 1.5 |
| Independent | 2 | 2 | 2.0 |
| Round-robin | 3 | 2 | 2.5 |
| DPR | 3 | 3 | 3.0 |

DPR exhibits the highest preliminary mean exploration diversity. These descriptive results are based on two tasks with one run per configuration; no statistical superiority is established.

### Evaluations in progress

Correction Yield (CY), Refinement Gain (RG), iteration-level quality, governance ablation, reasoning-network analysis, fairness, scalability, robustness and computational efficiency remain under evaluation or validation. Preliminary correction and refinement assessments do not consistently favor DPR. They will be included in the complete evaluation rather than selectively omitted from final reporting.

## Installation and usage

Requires Python 3.10+ and valid Groq or OpenRouter credentials. Copy `.env.example` to `.env` and configure `GROQ_API_KEY` or `OPENROUTER_API_KEY` locally. Never commit credentials.

```bash
python server.py
```

Open `http://127.0.0.1:8765`. Compiled frontend assets are included. For frontend development, use Node 22.12+, `npm ci` and `npm run build`. The local server is not authenticated; do not expose it publicly.

## Reproducing experiments

```bash
python -m pip install -r evaluation/requirements.txt
python -m evaluation.parallel --out results/research_v3 --live
```

V3 runs six cases across eight modes once (48 trials). Defaults include two workers per provider, 13 successful contributions, 30 attempts, a 9,000-character context target and 80% output reservation. Live calls consume provider quota or credits. Daily quota restrictions can pause experiments.

Resume using the identical command and output directory; completed and exhausted trials are skipped. Preserve provider order and case selection. Do not run multiple schedulers against the same output or quota. Use a new directory for changed experimental profiles or repetitions. V2 and V3 results should not be pooled as identical experiments.

Generate review packets:

```bash
python -m evaluation.report results/research_v3 --out results/review_v3
```

Reviewers assess final atomic claims, severity, introduced errors and corrections, initial/final quality and distinct approaches. Keep the private condition key separate from blinded review. Process review cannot be fully blinded. Complete `review_template.json` as `reviews.json` only after independent assessment.

```bash
python -m evaluation.report results/research_v3 --out results/paper_v3 --reviews reviews.json
```

Reports export PNG, SVG and PDF figures where annotations and experimental coverage are sufficient. Missing measurements must not be replaced with fabricated values. Raw JSON and checkpoints are retained in `results/research_v3/`.

## Repository structure

| Path | Responsibility |
|---|---|
| `inquiry.py` | Planning, independent positions, directed reasoning and synthesis |
| `debate.py` | Structured validation, graph updates, requests and convergence |
| `governance.py` | Deterministic facilitator and speaking lease |
| `scholarship.py` | Session lifecycle, model calls and audit |
| `providers.py` | Provider transport and errors |
| `core.py`, `adaptive.py`, `evidence.py` | Storage, manuscript workflows and evidence provenance |
| `frontend/`, `static/` | Research workspace and compiled assets |
| `evaluation/benchmark.json` | Exact benchmark prompts and rubrics |
| `evaluation/` | Experimental runners, metrics, reporting and paired analysis |
| `docs/` | Architecture, methodology and documentation |
| `tests/` | Software verification |

## Verification and limitations

```bash
python -m unittest discover -s tests -p 'test_evaluation.py' -v
python -m unittest discover -s tests -p 'test_governance.py' -v
python -m unittest discover -s tests -p 'test_inquiry.py' -v
```

Mock tests verify software behavior, not scientific correctness. The current role registry supports up to five intellectual opening roles plus synthesis. Formal objection logging can miss substantive questions; synthesis can omit useful contributions. Provider quotas and incomplete usage reporting constrain efficiency analysis. Independent annotations, additional benchmarks and repeated experiments are required before publication-level claims.

Further reading: [workspace manual](docs/workspace-manual.md), [governance policy](docs/governance-upgrade.md), [dashboard guide](docs/research-dashboard.md), [evaluation protocol](docs/evaluation-protocol.md).

**Automate some of the toil, not the judgment.**
