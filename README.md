# DPR | Distributed Protocol for Reasoning

**Human-directed scholarly inquiry with adaptive multi-agent coordination and reproducible evaluation.**

DPR is a local research workspace in which specialized AI participants propose, question, challenge and refine research ideas. The scholar controls the inquiry and retains responsibility for scientific judgment. The system combines a deterministic facilitator, persistent claim–objection graph, evidence provenance and a versioned manuscript workspace. The evaluation extension runs isolated experiments through the same inquiry engine rather than a simulated conversation generator.

![DPR system architecture](docs/figures/architecture.svg)

## Quick start

Python 3.10+; the workspace uses the standard library. Configure `.env` from `.env.example` with a valid `GROQ_API_KEY` or `OPENROUTER_API_KEY`. Never commit credentials. Run `python server.py` and open http://127.0.0.1:8765. Compiled frontend assets are included. For frontend development use Node 22.12+, `npm ci`, `npm run build`. The local server is not authenticated; do not expose it publicly.

## Methodology

1. The planner selects the inquiry scope, roles and budget.
2. Independent initial positions are generated without exposure to other openings.
3. The graph stores claims, alternatives, objections and directed relationships.
4. Graph-derived participation requests enter the deterministic facilitator. Required responses are distinguished from discretionary scrutiny.
5. Priority, waiting age, rotating ring proximity and contribution quotas determine the next eligible speaker. A logical speaking lease guards directed calls; independent openings can run concurrently.
6. Structured responses are validated and recorded. The convergence assessment preserves unresolved objections and evidence gaps. The scholar may intervene, redirect or reject decisions.
7. Synthesis and manuscript proposals remain subject to researcher judgment.

![Facilitator algorithm](docs/figures/facilitator.svg)

The original DPR protocol mechanisms are inherited design foundations, not claimed as novel algorithms. Numerical scheduler constants are implementation choices. Role diversity is not equivalent to model diversity or statistical independence.

## Evaluation laboratory

Install optional plotting dependencies:

```bash
python -m pip install -r evaluation/requirements.txt
```

Preview a small experiment (no API calls):

```bash
python -m evaluation.run --out results/pilot --cases library --budget 20
```

Run it explicitly with live providers:

```bash
python -m evaluation.run --out results/pilot --cases library --budget 20 --live
python -m evaluation.report results/pilot --out results/pilot-report
```

Open `results/pilot-report/index.html` locally. Each trial uses a temporary isolated SQLite database. Raw JSON retains the transcript and audit. A completed output file is skipped on resume; use a new directory when changing models, benchmark or budget. The live flag can consume quota or credits. The budget is a maximum attempt count, not a matched token budget.

| Experiment | Configuration |
|---|---|
| Baselines | `single`, `independent`, `round_robin`, `dpr` |
| Ablations | `no_aging`, `no_quota`, `no_priority`, `generic_roles` |
| Scaling | `--agents 2` through `--agents 5` intellectual opening roles |
| Robustness | `--fault` injects one controlled provider failure |
| Repetition | `--repeats N` |
| Audit analysis | `python -m evaluation.report exported-audit.json --out results/audit` |

The single baseline is one direct answer, not iterative human–AI dialogue. Independent multi-agent uses independent openings and synthesis. Round-robin rotates among eligible requests, not an unrestricted fixed-round debate. DPR uses the adaptive scheduler. The generic-role ablation removes role instructions but retains role IDs and scheduler logic. The harness pins one configured provider/model across roles; fallback behavior is not tested by that harness. Production routing remains unchanged.

### Scientific metrics

HR: incorrect or unsupported final atomic claims / all final atomic claims. HI: mean severity of those errors (1 minor, 2 moderate, 3 major; zero if no errors). CY: corrected introduced error episodes / introduced episodes. RG: final minus initial quality (0–10 rubric). ED: distinct relevant nonredundant approaches. Undefined denominators remain blank. The trace alone cannot establish scientific correctness.

The report produces randomized review packets, a separate process-review file, a blank annotation template and a private condition key. Keep the key away from reviewers. Have independent reviewers score all atomic claims and error episodes using reference material, resolve discrepancies and fill `review_template.json` (set `review_complete` only when done). Re-run with `--reviews path/to/completed.json`. Initial multi-agent positions are evaluated as a set using the same rubric; process review cannot be fully blinded. See [evaluation protocol](docs/evaluation-protocol.md).

```bash
python -m evaluation.statistics results/pilot-report/metrics.csv --metric RG --baseline round_robin
```

This computes paired task-level mean differences and exploratory bootstrap intervals, not a definitive hypothesis test. Six locally authored pilot tasks are not a validated benchmark. Expand and freeze the dataset before formal evaluation.

## Figure gallery

The following figures use previously exported live audit counts, not simulated performance or a controlled comparison. Scientific metric figures are generated only when independent annotations exist.

![Observed agent interaction](docs/figures/observed/interaction_matrix.png)

![Observed request waiting](docs/figures/observed/waiting_trace.png)

Every report figure is exported as SVG, vector PDF and 300 dpi PNG. Architecture and facilitator source files are Graphviz DOT. The figure generator includes individual trial points and sample counts. Missing metrics are omitted, not replaced with zero.

## Repository map

| Path | Responsibility |
|---|---|
| `inquiry.py` | Planning, independent positions, directed reasoning, synthesis |
| `debate.py` | Structured validation, graph updates, request construction, convergence |
| `governance.py` | Deterministic facilitator and speaking lease |
| `scholarship.py` | Session lifecycle, model calls and audit export |
| `providers.py` | Provider transport and errors |
| `core.py`, `adaptive.py`, `evidence.py` | Storage, manuscript workflow and source provenance |
| `frontend/`, `static/` | Research workspace and compiled assets |
| `evaluation/` | Benchmark, live runner, metrics, figures, paired analysis |
| `docs/figures/` | Editable diagrams and observed figure examples |
| `tests/` | Unit and integration tests |

## Verification and limitations

Run `python -m unittest discover -s tests -p 'test_evaluation.py' -v` and similarly for `test_governance.py` and `test_inquiry.py`. Mock tests verify behavior, not model reasoning quality. Live comparative experiments, independent scoring and researcher studies remain to be conducted. Current role registry supports at most five intellectual opening roles plus synthesis; 7–10 agent scaling is not implemented. Formal objection logging can miss substantive questions. A completed session is not necessarily a scientifically adequate answer. Reported tokens/cost can be partial. No claim of improved reliability is made before evaluation.

Further reading: [workspace manual](docs/workspace-manual.md), [governance policy](docs/governance-upgrade.md), [dashboard guide](docs/research-dashboard.md), [evaluation protocol](docs/evaluation-protocol.md).

Open [observed audit report](docs/observed-report/index.html) for the included descriptive figure gallery. Raw private transcripts are not bundled. The report is generated from the earlier library-project audit, not a new experiment.

## Revised pilot (rate-limit recovery)

Use a NEW output directory: old pilot results used a one-shot single baseline and are not comparable. Copy your own `.env` locally; never share it. Run `python -m evaluation.run --out results/pilot_v2 --cases library --budget 30 --tpm 8000 --live`. Requests are serialized and conservatively paced across trials; set TPM/RPM to your actual provider limits. Waiting may take several minutes per trial. Checkpoints preserve job state and attempts; rerun the identical command to continue paused trials. Exhausted budgets require a new experiment directory. Checkpoint recovery does not guarantee exactly-once network execution after a crash. Provider/model is fixed across conditions; no automatic cross-provider substitution is intended. The single baseline now self-refines and synthesizes; equal maximum attempt budgets do not guarantee equal realized token usage. All openings and final synthesis are required for evaluation completion. Do not interpret partial trials as quality comparisons.

Generate the report: `python -m evaluation.report results/pilot_v2 --out results/pilot_v2_report`. Review packets must be independently annotated before HR/HI/CY/RG/ED plots appear. `iteration_quality` accepts independently rated snapshots as objects with `iteration` and `quality` (0–10). Paired ablation intervals need at least two matched tasks. Quality/token plots require complete reported usage. Fault completion plots need clean and fault runs. Figures are PDF/SVG/300 dpi PNG. Current limits: five intellectual roles, one injected transport failure, six pilot cases, no human-study data, no dedicated claim network figure yet. Rate limiting is conservative estimation, not a guarantee of provider acceptance. Mock tests are not live evaluation. Do not launch the full benchmark until the new pilot is inspected.

## V3: parallel research evaluation

Copy your local `.env` into this directory (never commit or share it). Install `python -m pip install -r evaluation/requirements.txt`. The parallel runner uses isolated processes, a shared admission gate per provider, and matched case/repetition blocks on one provider/model. Defaults: two workers per provider, 13 successful contributions maximum, 30 attempts, 9000-character context target, 80% output reservation. These are a new evaluation profile; do not pool with V2. Limits are estimates, not guarantees; set provider TPM/RPM to authorized capacity. Daily limits still require waiting. No live performance validation was performed for this release.

Run all six cases and eight modes once (48 trials, including 24 comparative and 24 additional ablations):

```sh
python -m evaluation.parallel --out results/research_v3 --live
```

For three repetitions add `--repeats 3` (144 trials). Use the same command to resume; completed and exhausted trials are skipped. Failed or paused trials remain visible. Use the same case selection and provider order on resume. Do not run multiple schedulers against the same output or quota. A new profile requires a new directory. Provider/model IDs must match; provider-specific results are retained, and paired ablation estimates are stratified by provider/model. The provider may route the same model ID to different deployments. The scheduler cannot guarantee a speedup or overcome daily quotas.

```sh
python -m evaluation.report results/research_v3 --out results/review_v3
```

Use `review_packets.json` for blinded initial/final review and `process_review.json` for error episodes and iteration scoring (not blinded). Reviewers should use the benchmark rubrics, score quality 0–10 consistently, enumerate all final atomic claims and all introduced errors, record whether each was corrected, and identify distinct relevant approaches. Copy `review_template.json` to `reviews.json` and fill it; mark `review_complete` only after independent assessment. For iteration scores assess the cumulative reasoning available at each contribution index, not isolated message fluency. Then:

```sh
python -m evaluation.report results/research_v3 --out results/paper_v3 --reviews reviews.json
```

Five figure families: `paper_comparison`, `paper_iterations`, `paper_correction`, `paper_ablation`, `paper_network_<case>`. PNG/SVG/PDF outputs. Missing annotations or insufficient paired tasks suppress corresponding figures. Networks show actual recorded links; protocol resolution is not factual correctness. Initial results are exploratory, not publication-ready evidence of superiority. Review the plots and completion coverage before publication.
