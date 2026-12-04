# Evaluation protocol

## Design and research questions

RQ1: Does structured peer interaction improve independently assessed reasoning relative to direct answers and independent synthesis? RQ2: Does adaptive request scheduling improve relevant participation and waiting compared with rotating eligibility? RQ3: What are the computational costs and recovery behavior? RQ4: Does scholar-directed interaction improve unaided understanding? RQ4 requires a separate human study, not automated scoring.

Use the same frozen question, provider/model, evidence scope and maximum attempt budget. Record actual calls, model, usage coverage and failures. Randomize trial order for a formal study (the pilot runner uses deterministic order). Repeat across tasks and model runs. Do not treat multiple turns from one session as independent samples. For the main analysis use task-level paired differences, confidence intervals and pre-specified primary outcomes. Expand beyond the six development tasks and keep held-out tasks separate. Match actual tokens or report budget-quality trade-offs. No real human interventions occur in the automated runner.

## Annotation

Two independent reviewers should enumerate final atomic claims, assign supported/incorrect/unsupported with reference justification, and assign error impact 1–3. Review full transcript for distinct error episodes, recording where introduced and whether corrected before final answer. An omission is not necessarily correction: require explicit correction or demonstrably corrected final reasoning. Score initial and final reasoning on a 0–10 scale: correctness 0–4, completeness 0–3, clarity and justified uncertainty 0–3. Record distinct feasible alternatives, not paraphrases. Use reference rubrics in benchmark.json as starting points, not exhaustive ground truth. Reviewers may use independent authoritative evidence. Keep condition key separate. Record reviewer identity pseudonymously, disagreement and adjudication outside the template; report agreement (e.g. weighted kappa for severity). Process review is not fully blinded.

Optional annotation fields: speaker_relevance (fraction of scheduled turns appropriate to state), redundant_rate (fraction of substantive turns repeating existing reasoning without progress), premature_convergence (0/1), false_consensus (0/1). Define and apply consistently before reviewing. These are not inferred from the scheduler's own scores. Formal objection resolution is a trace metric, not verified correctness.

## Governance and efficiency

Fairness is Jain index over peer contributions (including configured opening roles with zero turns); equal participation is not always desirable. Dominance is largest peer contribution share. Waiting uses scheduling steps, not seconds; maximum observed request age is not a proof of starvation freedom. Eligibility violations compare selected key against logged eligible keys; this is not independent quota verification. Lease violations inspect acquire/release trace; old audits lack release events and remain undefined. Provider seconds sum call durations and can exceed wall time with parallel calls. Cost and token counts are provider-reported partial totals. The scheduler timing excludes network latency. Completion is session status, not quality.

## Experiment matrix

Run the four baseline modes, then the four ablations separately. Scaling uses 2–5 opening roles; role composition changes with count, so this is not pure scaling. Controlled 503 injection tests recovery under one failure, not arbitrary outage or provider fallback. No objection-convergence ablation, multi-fault suite, or 7–10 role support is implemented. For stronger testing add those explicitly, plus iterative human–AI baseline and true fixed-round debate. Avoid using pilot results as confirmatory evidence.

## Human study plan (not executed)

Obtain appropriate institutional approval and informed consent. Randomize participants to conventional AI or DPR, balance prior expertise, use equivalent tasks and time. Collect pretest and unaided posttest on identifying confounders, evaluating evidence, explaining choices and recognizing uncertainty. Use blinded rubric scoring, report attrition, effect sizes and uncertainty. Do not collect identifiable participant data in the repository. A separate study is required to establish learning benefits.

## Publication figures

Architecture and facilitator workflow are static method diagrams. Report plots are descriptive observed data with individual points and sample sizes, not synthetic examples. Interaction matrix counts directed messages, not correctness. Waiting trace pools event sequences across sessions. Use vector PDF/SVG in manuscript, PNG for slides. Separate baseline, ablation, scaling and fault runs into different output directories to avoid misleading aggregation. Do not interpret absent metrics as zero. The included observed gallery comes from the previously supplied live library-project audit and is not a controlled experiment.
