# DPR Research Workspace

A local, single-researcher workspace for human-directed scholarly inquiry and document preparation, using Groq and/or OpenRouter models. Projects keep separate documents, sources, discussions, decisions, and version histories.

## Round-robin drafting and review

Give the agents a question or a writing task. Agent 1, Agent 2, and Agent 3 take turns on one draft with the same responsibilities. The starting agent rotates across new requests within each project and across planned editing tasks. Pausing preserves the next turn. Older sessions keep their saved participant names and order.

1. **Prepare evidence.** Identify the task, relevant uploaded material, missing support, and useful public scholarly searches.
2. **Discuss sequentially.** The first participant proposes text. Each subsequent participant reads the current candidate, earlier critiques, and relevant source passages, then explains what it accepts, challenges, or changes and returns a complete candidate.
3. **Check evidence.** Validate source quotations and passage identifiers, then assess whether the actual prose—including assertions missing from the claim list—is supported. Unsupported findings must be removed, supported, or genuinely reframed as hypotheses or prospective inquiry.
4. **Approve the exact final text.** Every configured participant, including the first drafter, explicitly approves the frozen candidate. Final votes are made independently of other current votes. Any revision requires new votes from the entire panel.
5. **Researcher decision.** In Paper, use **Allow** to save an agreed proposal. **Auto-save agreed proposals** applies the same checks automatically for new requests. Human approval cannot bypass dissent, missing evidence checks, or stale-document protection.

The protocol allows three revision cycles before asking for intervention, with at most 40 provider attempts per execution round, including retries and fallback. **Continue pending work** replenishes the budget and preserves completed contributions, review coverage, and valid votes. A disputed task can receive three additional cycles. **Continue round** / **Redirect** with a new objective starts follow-up work and invalidates previous approvals. Pause, stop, replies, injected context, and **Take a turn** remain available.

Contributions receive a 6,000-token output allowance. A truncated response is retried once on the same provider with up to 12,000 tokens before fallback; truncated JSON is never accepted. Other stages start with a smaller allowance and use the same bounded retry policy. Input packing removes duplicated history before reducing source context, preserving the exact candidate and cited passages. Sessions display the actual failure reason alongside the continuation action.

Sources are not required for editorial changes, explicit hypotheses, research questions, or proposed scope. Missing measurements cannot be filled by invented results or unrelated web research. Participants should identify concrete missing information and write useful qualified prose where possible. An unavailable or malformed mandatory evidence assessment prevents approval.

Chat uses the same sequential protocol to produce an **agreed answer** without modifying the paper. Interim contributions remain visible. **Use discussion in Paper** carries discussion into a writing request. Model agreement is not a correctness certification; the researcher remains responsible for conclusions.

## Free evidence discovery

The application uses the public Crossref REST API to discover scholarly records, then attempts to retrieve accessible linked HTML, PDFs, or plain text. No search subscription or additional API key is required. Model calls still consume the configured providers' quota or credits.

Crossref is a scholarly metadata index, not a general web search engine or a full-text library. Discovery may miss relevant material, and publisher pages may provide only an abstract, access notice, or no extractable content. Search metadata and snippets are not accepted as evidence of findings. Retrieved text is labeled `retrieved_text`, not certified full text. Upload original papers when automatic retrieval is insufficient.

Each task allows at most three search queries and five document retrieval attempts across its revision cycles. Failures are recorded visibly. Retrieval is bounded by time, size, and redirects; only public HTTP(S) destinations on standard ports are allowed. The connection uses the validated address to prevent DNS rebinding. No authentication, paywall bypass, or scanned-PDF OCR is implemented.

Sources retain title, URL/DOI when available, retrieval time, and a content hash. Uploaded and retrieved sources are divided into stable passages. Relevant passages are selected for the task and its unresolved objections. Claims record their kind, source, passage identifier, and quotation. An exact quotation match establishes passage existence, not semantic support; the evidence reviewer and panel must assess interpretation and omitted claims.

Evidence changes invalidate pending approval. The current implementation conservatively binds approval to the project's source snapshot; adding even unrelated evidence may require fresh review.

## Inspecting the work

The right panel has **Discussion**, **Decisions**, **Memory**, and **Activity** tabs. It shows protocol phase, current speaker, sequential candidate history, evidence assessment, retrieval failures, open issues, issue resolutions, and individual final votes. Source passages can be inspected from proposals or the project source list. **Export reasoning audit** includes sessions, working memory, and source text/provenance.

Memory records claims, assumptions, alternatives, open questions, and researcher decisions. Corrections retain history and clear previous citation assessments. Stale claims are excluded from model memory context; other stale notes carry an explicit marker. Prior conversations and model memory are editorial context, not evidence.

Whole-document review traverses every section in bounded chunks. Each configured participant reviews the passage and preceding findings sequentially. Rolling synthesis preserves review progress, and the final report passes through sequential revision, evidence assessment, and unanimous voting. Coverage, agreement on the report, and correctness of the paper are distinct. **Mark reviewed** applies only to the current document version.

Complete transcripts remain stored even when model context is shortened. Large exact candidates or target sections can exceed the safe context ceiling; narrow the task in that case. The source retrieval and review process cannot guarantee detection of all errors or shared model biases.

## Start

Python 3.10+; no Python packages required. Frontend development/builds require Node.js 22.12+ and npm. PDF extraction additionally needs `pdftotext` (Poppler).

```bash
cp .env.example .env
npm ci
npm run build
python3 server.py
```

Configure `GROQ_API_KEY`, `OPEN_ROUTER_API_KEY` (or `OPENROUTER_API_KEY`) in `.env`. Either provider works alone. Placeholder keys are rejected. Existing process environment variables take precedence; restart after configuration changes. Never paste keys into the web page or commit them.

Open `http://127.0.0.1:8765`. The database defaults to `workspace.sqlite3`; set `DPR_DB` to use another location. Set `PORT` to change the port. Run one server process per database on loopback only. No authentication or multi-user authorization is provided.

For frontend development, run `npm run dev` with the Python server running. Vite proxies `/api` to port 8765. Production assets in `static/` are included so `python3 server.py` can serve the app without Node at runtime. Rebuild after frontend edits.

## Documents and projects

- **Delete chat** removes a request, its discussion, decisions, activity, and working memory; saved document edits and text already copied into other chats remain. **Delete project** removes the project and all its workspace records. Both actions ask for confirmation and require active requests to be paused or stopped. Deleting the last project creates an empty replacement. Existing backup files are not erased.
- Create and switch projects using the top bar. The URL retains the selected project. Background work stays in its originating project.
- **Edit Markdown** writes directly; a first-line `#` sets the title and `##` starts sections. Direct human edits create versions and do not run agent approval. Changed blocks lose old claim annotations.
- Writing requests can append text, replace blocks or sections, create sections, set titles, and move sections. Structural edits require panel approval but do not initiate unnecessary evidence searches.
- Select a unique passage within a block to request a bounded edit. Changes outside the selection are rejected. Ambiguous or cross-block selections need a narrower request.
- **Add reference** places a source mention in the prompt and prioritizes its source ID, keeping duplicate filenames distinct.
- Inspect before/after text and diffs, reject proposals, or request revision. Saved changes have version history, undo, and restore-as-new-version support.
- **Export Markdown** exports the current prose. Claim provenance remains in the reasoning audit; this version does not generate a formatted bibliography. The legacy LaTeX export endpoint remains available.

Rendering uses React Markdown with GFM support. Raw HTML is escaped and unsafe links are disabled. Images are represented by alt text; equation rendering and journal templates are not provided. PDF extraction supports text-based PDFs rather than scanned pages or structured table extraction.

## Providers

`DPR_PROVIDER=auto` tries Groq first and OpenRouter second for every request stage. Set it to `groq` or `openrouter` to change that shared preference. `DPR_GROQ_MODEL` and `DPR_OPENROUTER_MODEL` set provider-wide fallback models; they do not assign different jobs to participants. `DPR_AGENT_1_PROVIDER` / `DPR_AGENT_1_MODEL` and corresponding Agent 2/3 settings set initial panel defaults. Edit individual models in the paused session's panel or before creating a request. A failed preferred provider can fall back to the other configured provider. Actual models/providers and fallback warnings are recorded. The UI checks key presence, not authentication, model availability, or credits.

Pause to edit or request recommendations for the two-to-five-member panel. Changing the panel invalidates pending approvals and requires the new panel to review the work. Relevant paper text, source passages, and reasoning are transmitted to configured model providers. Public search queries go to Crossref and source retrieval contacts publishers; source files and transcripts are stored locally.

## Persistence and API compatibility

`scholarship.py` manages sessions and controls; `protocol.py` implements sequential candidate development; `evidence.py` handles retrieval, passages, and citation diagnostics; `core.py` owns documents and commits; `providers.py` handles model transport; `server.py` exposes project-scoped APIs.

The database migration is additive, takes a backup, and performs no model or web calls. Session schema 2 remains readable; new tasks additionally carry `protocol_version: 1`. Historical sessions and saved documents remain inspectable. Pending proposals without the new protocol marker require a fresh revision before saving. Restart recovery marks active work interrupted; continuation is explicit.

Existing project-scoped upload, session, decision, document, source, and audit endpoints remain. `POST /api/sessions/{id}/continue_pending` resumes checkpointed work with a replenished budget; it does not change the objective. Session responses add `phase`, `current_speaker`, `answer_task`, and actual provider metadata. Tasks add evidence preparation, candidate history, issues, mandatory evidence assessment, and an evidence snapshot. Source responses expose retrieval provenance; claim citations add `passage_id` and claims add `kind`.

## Validation

```bash
python3 -m unittest discover -s tests -v
npm test
npm run build
```

Tests use temporary databases and mocked model/search/retrieval responses. They cover sequential handoff, exact candidate approval, dissent, missing/invalid evidence assessments, invalid quotations, source changes, stale memory, budget continuation, review coverage, project isolation, and document safety. Browser tests use Chromium and temporary local servers; they skip if Chromium is unavailable.

`python3 check_providers.py` performs an opt-in live provider check; `--models`, `--workflow`, and `--writing-intent` provide additional diagnostics. These use provider quota/credits. Live model quality, real-world source-retrieval coverage, and researcher learning benefits have not been established by the mocked tests.

The original reasoning workflow is an independent adaptation of [Multi-Agent-Reasoning](https://github.com/Skanda-P-R/Multi-Agent-Reasoning/tree/3bf193915b3a557637b7c8e6867e1c9a369bbd0e). UI primitives in `frontend/components/ui/` are adapted from shadcn/ui under the included MIT license.
