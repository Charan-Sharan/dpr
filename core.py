"""Document-first DPR revision engine. No third-party runtime dependencies."""
import copy
import difflib
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import providers
import evidence

providers.load_env()
DB = Path(os.environ.get("DPR_DB", Path(__file__).with_name("workspace.sqlite3")))
LOCK = threading.RLock()
PROJECT = ContextVar("project", default="default")
RUN = ContextVar("run", default=None)
MODEL_CALL = ContextVar("model_call", default=None)


def record_kind(kind):
    # Keep legacy records in place: the original workspace becomes the default project.
    return kind if kind in ("project", "deleted_project") or PROJECT.get() == "default" else PROJECT.get() + ":" + kind


def ensure_projects():
    with LOCK:
        if not all_items("project"):
            put("project", {"id": "default", "name": "My first project", "at": time.time()})


@contextmanager
def project_scope(project_id):
    ensure_projects()
    if not isinstance(project_id, str) or not get("project", project_id):
        raise ValueError("Unknown project")
    token = PROJECT.set(project_id)
    try:
        yield
    finally:
        PROJECT.reset(token)


def create_project(name):
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
        raise ValueError("Enter a project name of 1–120 characters")
    ensure_projects()
    item = {"id": uid(), "name": name.strip(), "at": time.time()}
    with LOCK, connect() as db:
        put("project", item, db)
        token = PROJECT.set(item["id"])
        try:
            first = {"id": uid(), "number": 1, "parent": None, "at": time.time(),
                     "prompt": "Created document", "title": item["name"], "sections": []}
            put("version", first, db)
            put("meta", {"id": "current", "version": first["id"]}, db)
        finally:
            PROJECT.reset(token)
    return item


def delete_project():
    """Delete the selected project atomically; always leave a navigable workspace."""
    project_id = PROJECT.get()
    with LOCK, connect() as db:
        if any(j.get("status") in ("running", "queued") for j in all_items("job")):
            raise ValueError("Pause or stop active requests before deleting this project")
        if not get("project", project_id):
            raise ValueError("Unknown project")
        if project_id == "default":
            db.execute("DELETE FROM records WHERE kind NOT IN ('project', 'deleted_project') AND instr(kind, ':') = 0")
        else:
            prefix = project_id + ":"
            db.execute("DELETE FROM records WHERE substr(kind, 1, ?) = ?", (len(prefix), prefix))
        db.execute("DELETE FROM records WHERE kind='project' AND id=?", (project_id,))
        put("deleted_project", {"id": project_id, "at": time.time()}, db)
        remaining = db.execute("SELECT id FROM records WHERE kind='project' ORDER BY rowid LIMIT 1").fetchone()
        next_id = remaining["id"] if remaining else uid()
        if not remaining:
            put("project", {"id": next_id, "name": "My first project", "at": time.time()}, db)
        return {"deleted": project_id, "next_project": next_id}


def uid():
    return uuid.uuid4().hex[:12]


class Connection(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=30, factory=Connection)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS records (kind TEXT, id TEXT, data TEXT, PRIMARY KEY(kind,id))")
    db.commit()
    return db


def put(kind, item, db=None):
    if db is None:
        with LOCK, connect() as conn:
            put(kind, item, conn)
        return
    if kind not in ("project", "deleted_project") and db.execute(
            "SELECT 1 FROM records WHERE kind='deleted_project' AND id=?", (PROJECT.get(),)).fetchone():
        raise ValueError("Unknown project")
    db.execute("INSERT INTO records VALUES (?,?,?) ON CONFLICT(kind,id) DO UPDATE SET data=excluded.data",
               (record_kind(kind), item["id"], json.dumps(item)))


def get(kind, id):
    with LOCK, connect() as db:
        row = db.execute("SELECT data FROM records WHERE kind=? AND id=?", (record_kind(kind), id)).fetchone()
    return json.loads(row[0]) if row else None


def all_items(kind):
    with LOCK, connect() as db:
        rows = db.execute("SELECT data FROM records WHERE kind=? ORDER BY rowid", (record_kind(kind),)).fetchall()
    # Creation timestamps are authoritative, including legacy rows moved by REPLACE.
    # Stable sorting retains insertion order when timestamps tie or are absent.
    return sorted((json.loads(r[0]) for r in rows), key=lambda item: item.get("at", 0))


def paper():
    current = get("meta", "current")
    if current:
        return get("version", current["version"])
    with LOCK, connect() as db:
        current = get("meta", "current")
        if current:
            return get("version", current["version"])
        first = {"id": uid(), "number": 1, "parent": None, "at": time.time(),
                 "prompt": "Created document", "title": "Untitled document", "sections": []}
        put("version", first, db)
        put("meta", {"id": "current", "version": first["id"]}, db)
        db.commit()
        return first


def events(job_id, role, message, **extra):
    event = {"id": uid(), "job_id": job_id, "role": role, "message": message,
             "at": time.time(), **extra}
    put("event", event)
    return event


def llm(role, system, payload):
    if MODEL_CALL.get():
        return MODEL_CALL.get()(role, system, payload)
    report = (lambda message: events(RUN.get(), role, message)) if RUN.get() else None
    return providers.llm(role, system, payload, report=report)


def source_context():
    return all_items("evidence")


def validate_source_ids(ids, sources):
    if not isinstance(ids, list) or len(ids) > 20 or any(not isinstance(item, str) for item in ids):
        raise ValueError("Choose up to 20 sources from this project")
    known = {source["id"] for source in sources}
    if len(set(ids)) != len(ids) or any(item not in known for item in ids):
        raise ValueError("A referenced source is not available in this project")
    return ids


def prioritize_sources(sources, ids):
    by_id = {source["id"]: source for source in sources}
    return [by_id[item] for item in ids] + [source for source in sources if source["id"] not in ids]


def document_outline(version):
    return {"id": version["id"], "title": version["title"],
            "sections": [{"id": s["id"], "heading": s["heading"],
                          "preview": " ".join(b["text"][:120] for b in s["blocks"])[:240]}
                         for s in version["sections"]]}


def model_sources(sources, instruction, selected_ids=()):
    """Keep model context within provider limits while checking quotes against full files."""
    terms = [word.casefold() for word in re.findall(r"[\w-]{5,}", instruction)]
    result = []
    remaining = 12000
    selected_limit = min(4500, max(600, remaining // max(1, len(selected_ids))))
    for source in sources:
        if remaining <= 0:
            break
        full = source["text"]
        limit = min(selected_limit if source["id"] in selected_ids else 4500, remaining)
        if len(full) <= limit:
            excerpt = full
        else:
            head = min(1200, limit // 3)
            matches = [(full.casefold().find(word), word) for word in terms]
            positions = [position for position, word in matches if position >= head]
            start = max(0, min(positions) - 300) if positions else head
            excerpt = full[:head] + "\n[…]\n" + full[start:start + limit - head - 5]
        result.append({"id": source["id"], "title": source["title"], "text": excerpt})
        remaining -= len(excerpt)
    return result


WRITING_POLICY = (
    "Distinguish scholarly assertions from editorial work. Research questions, proposed scope, aims, "
    "outlines, hypotheses explicitly presented as hypotheses, and prospective discussion are valid writing tasks. "
    "Uploaded sources and citations are optional; their absence must not prevent drafting or reviewing text. "
    "A topic alone is enough to draft a provisional abstract about the paper's intended question and scope. "
    "Do not invent completed studies, findings, statistics, or references. "
    "When user-specific results are absent, write useful prospective prose rather than claiming research was conducted. "
    "Assess only the document text, not the proposal's rationale or descriptions of editing actions. "
    "The document, user instructions and request history establish editorial context; they are not proof of empirical claims. "
)


def request_context():
    recent = [{"prompt": job["prompt"], "status": job["status"]}
            for job in all_items("job") if job["id"] != RUN.get()][-6:]
    if MODEL_CALL.get():
        recent.append({"reasoning_memory": [item for item in all_items("memory")
                       if item.get("status") not in ("superseded", "resolved")][-30:]})
    return recent


def section_name(value):
    value = re.sub(r"[^\w\s-]", " ", value.casefold()).strip()
    value = re.sub(r"^(?:the\s+)?(?:section\s+)?", "", value)
    value = re.sub(r"\s+section$", "", value)
    return " ".join(value.split())


def find_section(name, sections):
    name = section_name(name)
    if name == "intro":
        name = "introduction"
    exact = [s for s in sections if section_name(s["heading"]) == name]
    if len(exact) == 1:
        return exact[0]
    candidates = sorted(((difflib.SequenceMatcher(None, name, section_name(s["heading"])).ratio(), s)
                         for s in sections), key=lambda pair: pair[0], reverse=True)
    if candidates and candidates[0][0] >= 0.8 and (len(candidates) == 1 or candidates[0][0] - candidates[1][0] >= 0.1):
        return candidates[0][1]
    return None


def move_task(prompt, version):
    """Recognize a complete move instruction without sending paper text to a model."""
    instruction = prompt.strip()
    if not re.match(r"^(?:please\s+)?(?:move|reposition)\b", instruction, re.I):
        return None
    prefix = r"^(?:please\s+)?(?:move|reposition)\s+(?:the\s+)?"
    relation = re.match(prefix + r"(.+?)\s+(?:from\s+(?:the\s+)?(?:bottom|end)\s+)?(?:to\s+)?(?:immediately\s+)?(after|before)\s+(?:the\s+)?(.+?)[.!?]*$", instruction, re.I)
    edge = re.match(prefix + r"(.+?)\s+(?:to|at)\s+(?:the\s+)?(top|bottom|end)[.!?]*$", instruction, re.I)
    if not relation and not edge:
        return {"operation": "clarify", "instruction": "Which section should move, and where should it go?"}
    source = find_section((relation or edge)[1], version["sections"])
    if not source:
        return {"operation": "clarify", "instruction": "I could not find the section to move. Check its heading in the paper outline."}
    placement = relation[2].lower() if relation else ("start" if edge[2].lower() == "top" else "end")
    anchor = find_section(relation[3], version["sections"]) if relation else None
    if relation and not anchor:
        return {"operation": "clarify", "instruction": "I could not find the destination section. Check its heading in the paper outline."}
    if anchor and source["id"] == anchor["id"]:
        return {"operation": "clarify", "instruction": "Choose a different section to move before or after."}
    return {"operation": "move_section", "section_id": source["id"], "anchor_id": anchor["id"] if anchor else None,
            "placement": placement, "instruction": instruction}


def task_for_move(prompt, version):
    move = move_task(prompt, version)
    if move is None:
        return None
    return [{"id": uid(), "section_id": move.get("section_id"), "anchor_id": move.get("anchor_id"),
             "placement": move.get("placement"), "base_order": [s["id"] for s in version["sections"]],
             "operation": move["operation"], "instruction": move["instruction"], "depends_on": [],
             "change_requested": move["operation"] == "move_section", "status": "created"}]


def requested_placement(prompt, sections):
    for match in re.finditer(r"\b(after|before)\s+(?:the\s+)?", prompt, re.I):
        rest = prompt[match.end():].casefold()
        for section in sorted(sections, key=lambda item: len(item["heading"]), reverse=True):
            if re.match(re.escape(section["heading"].casefold()) + r"\b", rest):
                return match[1].lower(), section["id"]
            if section_name(section["heading"]) == "introduction" and re.match(r"intro\b", rest):
                return match[1].lower(), section["id"]
    return None, None


def commit_move(task, job):
    with LOCK, connect() as db:
        require_consensus(task, job)
        current = paper()
        sections = list(current["sections"])
        if [s["id"] for s in sections] != task["base_order"]:
            task.update(status="blocked", reason="The paper outline changed since this request started. Please request the move again.")
            put("job", job, db)
            return False
        section = next((s for s in sections if s["id"] == task["section_id"]), None)
        anchor = next((s for s in sections if s["id"] == task.get("anchor_id")), None)
        if not section or task["placement"] not in ("after", "before", "start", "end") or (task["placement"] in ("after", "before") and (not anchor or anchor is section)):
            task.update(status="blocked", reason="The requested section or destination is no longer available.")
            put("job", job, db)
            return False
        sections.remove(section)
        position = (sections.index(anchor) + (task["placement"] == "after") if anchor else
                    0 if task["placement"] == "start" else len(sections))
        sections.insert(position, section)
        if [s["id"] for s in sections] == task["base_order"]:
            task.update(status="committed", version=current["id"], changed=False)
        else:
            updated = dict(current, id=uid(), number=current["number"] + 1, parent=current["id"],
                           at=time.time(), prompt=job["prompt"], sections=sections)
            put("version", updated, db)
            put("meta", {"id": "current", "version": updated["id"]}, db)
            task.update(status="committed", version=updated["id"], changed=True)
        put("job", job, db)
    events(job["id"], "system", "Section moved" if task["changed"] else "Section already in the requested position", task_id=task["id"])
    return True


def plan_tasks(prompt, version, selection=None, selected_sources=None):
    if selection is None:
        direct = task_for_move(prompt, version)
        if direct is not None:
            return direct
    system = ("Break the user's instruction into independently commit-able tasks. Inquiry alone must never edit the paper. "
               "Return {tasks:[{operation:'set_title'|'create_sections'|'revise_section'|'inquiry'|'clarify', title:null|string, "
               "section_id:null|string, heading:null|string, headings:[string], instruction:string, depends_on:[], change_requested:boolean}]}. "
               "depends_on contains zero-based indices of earlier tasks. "
               "Use set_title to update the document title, with the exact requested title in title, section_id:null, "
               "change_requested:true. Never put a title into a section. "
               "'Let's work on a paper titled X', 'Project title is X', and similar statements request set_title, "
               "even with spelling mistakes. A question used as a title is still a title, not an inquiry. "
               "A title-only request must not create sections or write an abstract unless requested. "
               "Resolve references such as 'update the title' using recent user requests and the document. "
               "If a title was already provided there, use it instead of asking again. "
               "Use supplied source passages as reference material. When the requested records are supplied, plan the review. "
               "If particular evidence is missing, identify the missing detail. "
               "Use clarify only when necessary information cannot be found in that context; instruction must be a specific question. "
               "For an abstract request with only a topic/title, plan a provisional scope-based abstract without invented findings. "
               "For a starter template or an outline of an entire research paper, use create_sections once with the "
               "ordered document headings, section_id:null. Do not write an Outline section containing a list unless "
               "the author explicitly asks for that kind of section. Keep the existing title unless a change was requested. "
               "A request to draft or write a named section needs prose. Use revise_section with the existing section ID "
               "or section_id:null plus the requested heading. create_sections only creates headings and template guidance. "
               "For a multi-section edit create one task per target with its own instruction and section ID. "
               "Use existing section IDs; for a requested NEW section set section_id:null and heading to its name. "
               "If a new section was requested after or before another section, keep that requested placement. "
               "Inquiry can use section_id:null. A selection limits edits to that exact passage. "
               "A request to review pasted text and show a corrected version in the answer is one inquiry unless the "
               "user also asks to change the saved paper. Source references do not imply a new section. "
               "Do not invent a requested document change. Preserve the human's judgment; distinguish inquiry from editing.")
    payload = {"prompt": prompt, "document": document_outline(version), "selection": selection,
               "selected_sources": selected_sources or [], "recent_requests": request_context()}
    for attempt in range(2):
        data = llm("planner", system, payload)
        tasks = data.get("tasks")
        if selection is None and isinstance(tasks, list) and len(tasks) == 1:
            task = tasks[0]
            if (isinstance(task, dict) and task.get("operation") == "revise_section"
                    and isinstance(task.get("heading"), str)
                    and section_name(task["heading"]) in ("outline", "template")
                    and re.search(r"\b(?:outline|template)\b", prompt, re.I)
                    and re.search(r"\b(?:research paper|manuscript|research work)\b", prompt, re.I)
                    and not re.search(r"\b(?:outline|template) section\b|\b(?:add|insert|replace|update)\b|\b(?:with|including|include|only|using)\b", prompt, re.I)):
                data = {"tasks": [{"operation": "create_sections", "headings": list(STARTER_SECTIONS),
                                   "instruction": "Create the research paper template"}]}
        try:
            return validate_plan(data, prompt, version, selection)
        except MissingSectionTarget:
            if attempt:
                return validate_plan({"tasks": [{"operation": "clarify", "instruction":
                    "Would you like the corrected text in a discussion reply, or applied to a named section of the paper?"}]},
                    prompt, version, selection)
            payload = dict(payload, correction="Your plan included a section edit without a target. Replan the entire "
                           "request. For a review and suggested wording, return one inquiry. For an explicit edit, "
                           "use the saved section ID or the heading the author requested. If ambiguous, ask for clarification.")


class MissingSectionTarget(ValueError):
    pass


STARTER_SECTIONS = {
    "Abstract": "Summarize the research question, approach, and contributions. Add findings once available.",
    "Keywords": "List the main topics that someone would search for to find this work.",
    "Introduction": "Introduce the problem, motivation, research questions, and intended contributions.",
    "Related Work": "Summarize relevant research, cite original sources, and identify the gap this work addresses.",
    "Methodology": "Describe the study design, data collection, and analysis methods.",
    "Results": "Report the findings after collecting and analyzing the data.",
    "Discussion": "Interpret the findings and describe limitations and alternative explanations.",
    "Conclusion": "Summarize what the study established and identify open questions.",
    "References": "Add the sources cited in the paper.",
}


def named_section_draft(prompt):
    command = re.sub(r"Source: “[^”]+”\s*", "", prompt)
    match = re.match(
        r'''\s*(?:please\s+)?(?:draft|write|compose)\s+(?:a|the|one)\s+(new\s+)?section\s+'''
        r'''(?:titled|called|named)\s+(?:"([^"\r\n]+)"|“([^”\r\n]+)”|'([^'\r\n]+)'|‘([^’\r\n]+)’)''',
        command, re.I,
    )
    if not match or re.search(r"\b(?:headings? only|outline only|empty section|without (?:body )?text)\b",
                              command[match.end():], re.I):
        return None
    return next(part.strip() for part in match.groups()[1:] if part is not None), bool(match[1])


def validate_plan(data, prompt, version, selection):
    tasks = data.get("tasks", [])
    if not isinstance(tasks, list) or not tasks or len(tasks) > 12:
        raise ValueError("Planner returned an invalid task list")
    ids = {s["id"] for s in version["sections"]}
    named_draft = named_section_draft(prompt) if len(tasks) == 1 and not selection else None
    result = []
    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            raise ValueError("Planner returned an invalid task")
        # Models sometimes omit the redundant instruction on a title-only task.
        if not task.get("instruction") and task.get("operation") == "set_title":
            task["instruction"] = "Set the requested document title"
        if not isinstance(task.get("instruction"), str) or not task["instruction"].strip():
            raise ValueError("Planner returned a task without an instruction")
        operation = task.get("operation", "revise_section" if task.get("change_requested") is True else "inquiry")
        if operation not in ("set_title", "create_sections", "revise_section", "inquiry", "clarify"):
            raise ValueError("Planner returned an unsupported task operation")
        requires_prose = bool(named_draft and operation in ("create_sections", "revise_section"))
        if requires_prose:
            heading, explicitly_new = named_draft
            matches = [section for section in version["sections"] if section_name(section["heading"]) == section_name(heading)]
            if len(matches) > 1:
                raise MissingSectionTarget("More than one section matches the requested heading")
            target = matches[0] if matches else None
            if explicitly_new and target and target["blocks"]:
                raise MissingSectionTarget("A section with this heading already contains prose")
            operation = "revise_section"
            task = dict(task, section_id=target["id"] if target else None,
                        heading=target["heading"] if target else heading, instruction=prompt)
        change_requested = operation in ("set_title", "create_sections", "revise_section")
        if operation == "set_title":
            validate_title(task.get("title"))
            if task.get("section_id") is not None:
                raise ValueError("Title changes cannot target a section")
        if operation == "create_sections":
            headings = task.get("headings")
            if (task.get("section_id") is not None or not isinstance(headings, list)
                    or not 1 <= len(headings) <= 24 or any(
                        not isinstance(heading, str) or not re.fullmatch(r"[^#\s][^\r\n]{0,119}", heading.strip())
                        or not section_name(heading) for heading in headings)):
                raise ValueError("Provide an ordered list of short section headings")
        new_section = task.get("section_id") is None and operation == "revise_section"
        if task.get("section_id") is not None and task["section_id"] not in ids:
            raise ValueError("Planner selected an unknown section")
        if new_section and (not isinstance(task.get("heading"), str) or not task["heading"].strip()):
            raise MissingSectionTarget("A new section needs a heading")
        placement, anchor_id = requested_placement(prompt, version["sections"]) if new_section else (None, None)
        if selection and change_requested and (operation != "revise_section" or task.get("section_id") != selection["section_id"]):
            raise ValueError("Revision must target the selected passage")
        deps = task.get("depends_on", [])
        if not isinstance(deps, list) or any(type(d) is not int or d < 0 or d >= index for d in deps):
            raise ValueError("Planner returned invalid dependencies")
        result.append({"id": uid(), "section_id": uid() if new_section else task.get("section_id"),
                       "operation": operation, "title": task.get("title"), "base_title": version["title"],
                       "new_section": new_section, "heading": task.get("heading", ""), "instruction": task["instruction"],
                       "placement": placement, "anchor_id": anchor_id,
                       "depends_on": deps, "change_requested": change_requested,
                       "status": "created"})
        if operation == "create_sections":
            result[-1]["headings"] = [heading.strip() for heading in headings]
        if requires_prose:
            result[-1]["requires_prose"] = True
    return result


def section_template(task, current):
    existing = {section_name(section["heading"]) for section in current["sections"]}
    notes = {section_name(heading): note for heading, note in STARTER_SECTIONS.items()}
    sections = []
    for heading in task["headings"]:
        name = section_name(heading)
        if name not in existing:
            sections.append({"heading": heading, "text": notes.get(name, "")})
            existing.add(name)
    return {
        "operation": "create_sections",
        "sections": sections,
        "text": "\n\n".join(f"## {section['heading']}\n\n{section['text']}".rstrip() for section in sections),
    }


def commit_sections(task, job):
    with LOCK, connect() as db:
        require_consensus(task, job)
        current = paper()
        proposal = section_template(task, current)
        if proposal != task["proposal"]:
            raise ValueError("The section template changed. Request a fresh review.")
        sections = []
        for item in proposal["sections"]:
            blocks = [{"id": uid(), "type": "paragraph", "text": item["text"], "claims": []}] if item["text"] else []
            sections.append({"id": uid(), "heading": item["heading"], "blocks": blocks})
        if sections:
            current = dict(current, id=uid(), number=current["number"] + 1, parent=current["id"],
                           at=time.time(), prompt=job["prompt"], sections=current["sections"] + sections)
            put("version", current, db)
            put("meta", {"id": "current", "version": current["id"]}, db)
        task.update(status="committed", version=current["id"], changed=bool(sections))
        put("job", job, db)
    return True


def validate_title(title):
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 200 or "\n" in title or "\r" in title:
        raise ValueError("Provide a single-line title of 1–200 characters")


def commit_title(task, job):
    validate_title(task["title"])
    with LOCK, connect() as db:
        require_consensus(task, job)
        current = paper()
        name = task["title"].strip()
        heading = task.get("operation") == "rename_section"
        target = next((s for s in current["sections"] if s["id"] == task.get("section_id")), None) if heading else current
        field = "heading" if heading else "title"
        original = (task.get("base_section") or {}).get("heading") if heading else task["base_title"]
        if not target or target[field] not in (original, name):
            task.update(status="blocked", reason="The title or heading changed. Request a fresh revision.")
            put("job", job, db)
            return False
        if target[field] == name:
            task.update(status="committed", version=current["id"], changed=False)
        else:
            target[field] = name
            updated = dict(current, id=uid(), number=current["number"] + 1, parent=current["id"],
                           at=time.time(), prompt=job["prompt"])
            put("version", updated, db)
            put("meta", {"id": "current", "version": updated["id"]}, db)
            task.update(status="committed", version=updated["id"], changed=True)
        put("job", job, db)
    events(job["id"], "system", "Heading updated" if heading else "Document title decision saved", task_id=task["id"])
    return True


def finish_job(job):
    statuses = [task["status"] for task in job["tasks"]]
    changes = sum(task["status"] == "committed" and task.get("changed", True) for task in job["tasks"])
    pending = sum(status in ("awaiting_approval", "disputed", "waiting", "blocked", "needs_input") for status in statuses)
    job["status"] = "needs_attention" if pending else "complete"
    job["summary"] = (f"{changes} document change(s) saved." if changes else "No document changes saved.")
    if pending:
        job["summary"] += f" {pending} task(s) need your attention."
    elif statuses and all(s == "inquiry" for s in statuses):
        job["summary"] = "Inquiry answered; document unchanged."
    put("job", job)


def validate_proposal(proposal, section, require_prose=False):
    """Validate edit structure. Source support is optional and never a save gate."""
    if not isinstance(proposal, dict) or proposal.get("section_id") != section["id"]:
        return "Proposal targets a different section"
    if proposal.get("operation") not in ("append", "replace_block", "replace_section"):
        return "Unsupported operation"
    if proposal["operation"] == "replace_block" and proposal.get("block_id") not in {b["id"] for b in section["blocks"]}:
        return "Unknown block"
    if not isinstance(proposal.get("text"), str) or not proposal["text"].strip():
        return "Empty proposed text"
    if require_prose:
        lines = [line.strip() for line in proposal["text"].splitlines() if line.strip()]
        if all(re.match(r"^#{1,6}(?:\s|$)", line) for line in lines) or (
                len(lines) == 1 and section_name(lines[0]) == section_name(section["heading"])):
            return "Include the requested section prose in text, with the title in the section heading"
    claims = proposal.get("claims", [])
    if not isinstance(claims, list):
        return "Invalid claims"
    for claim in claims:
        if not isinstance(claim, dict) or not isinstance(claim.get("text"), str) or not claim["text"].strip():
            return "Invalid claim"
        if "kind" in claim and not isinstance(claim["kind"], str):
            return "Invalid claim kind"
        cites = claim.get("citations", [])
        if not isinstance(cites, list) or any(not isinstance(cite, dict) or any(
                key in cite and cite[key] is not None and not isinstance(cite[key], str)
                for key in ("source_id", "passage_id", "quote")) for cite in cites):
            return "Invalid citations"
    return None


def citation_issue(proposal, sources):
    """Optional citation diagnostics for reasoning memory; never used to block edits."""
    source_by_id = {source["id"]: source for source in sources}
    for claim in proposal.get("claims", []):
        cites = claim.get("citations", [])
        if not isinstance(cites, list):
            return "Invalid citations"
        if not cites:
            return "No source citation supplied"
        for cite in cites:
            if not isinstance(cite, dict) or cite.get("source_id") not in source_by_id:
                return "Citation points to an unknown source"
            quote = cite.get("quote", "")
            if not evidence.quote_matches(quote, source_by_id[cite["source_id"]]["text"]):
                return "Citation quote was not found in the uploaded source"
    return None


def present_job(job):
    """Release old source-check holds without auto-saving or rewriting historical versions."""
    job = copy.deepcopy(job)
    for task in job.get("tasks", []):
        if task.get("status") != "evidence_required":
            continue
        task["retired_evidence_check"] = {"status": task["status"], "reason": task.get("reason", "")}
        review = task.get("review") or {}
        objections = review.get("objections", [])
        task["status"] = "awaiting_approval" if job.get("schema") == 2 and not objections else "disputed"
        task["reason"] = "; ".join(map(str, objections)) if isinstance(objections, list) else "Review this proposal before saving."
    return job


def apply_proposal(version, proposal, prompt):
    next_version = copy.deepcopy(version)
    section = next(s for s in next_version["sections"] if s["id"] == proposal["section_id"])
    block = {"id": uid(), "type": "paragraph", "text": proposal["text"], "claims": proposal.get("claims", [])}
    if proposal["operation"] == "append":
        section["blocks"].append(block)
    elif proposal["operation"] == "replace_section":
        section["blocks"] = [block]
    else:
        old = next(b for b in section["blocks"] if b["id"] == proposal["block_id"])
        block["id"] = old["id"]
        section["blocks"][section["blocks"].index(old)] = block
    next_version.update(id=uid(), number=version["number"] + 1, parent=version["id"], at=time.time(), prompt=prompt)
    return next_version


def proposal_fingerprint(task, job):
    candidate = {key: task.get(key) for key in (
        "proposal", "reviewed_version", "instruction", "operation", "section_id",
        "heading", "new_section", "placement", "anchor_id", "title")}
    if task.get("routing"):
        candidate["routing"] = task["routing"]
        candidate["feedback"] = task.get("feedback")
    candidate.update(panel=job.get("panel"), objective=job.get("objective"), selection=job.get("selection"),
                     protocol_version=task.get("protocol_version"), evidence_snapshot=task.get("evidence_snapshot"))
    return hashlib.sha256(json.dumps(candidate, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def unanimous(task, job):
    consensus = task.get("consensus") or {}
    panel = job.get("panel", [])
    votes = consensus.get("votes", [])
    ids = {p["id"] for p in panel}
    return (task.get("protocol_version") == 1
            and task.get("evidence_snapshot") == evidence.snapshot(source_context())
            and isinstance(task.get("audit"), dict) and not task["audit"].get("unsupported_claims")
            and not task["audit"].get("objections") and not task["audit"].get("diagnostics")
            and len(ids) >= 2 and len(votes) == len(ids)
            and {v.get("participant") for v in votes} == ids
            and consensus.get("fingerprint") == proposal_fingerprint(task, job)
            and all(v.get("approve") is True and v.get("objections") == []
                    and isinstance(v.get("rationale"), str) and v["rationale"].strip() for v in votes))


def ready(task, job, override=False):
    if job.get("policy", "legacy") != "legacy":
        import adaptive
        return adaptive.eligible(task, job, override)
    return researcher_override_eligible(task, job) if override else unanimous(task, job)


def researcher_override_eligible(task, job):
    """Allow a scholar to resolve peer disagreement only after a complete, clean review."""
    if task.get("status") != "disputed" or task.get("operation") != "revise_section":
        return False
    proposal = task.get("proposal") or {}
    if proposal.get("operation") not in ("append", "replace_block", "replace_section"):
        return False
    text = proposal.get("text", "")
    body = re.sub(r"(?m)^\s{0,3}#{1,6}\s+.*$", "", text).strip() if isinstance(text, str) else ""
    audit = task.get("audit") or {}
    consensus = task.get("consensus") or {}
    votes = consensus.get("votes", [])
    panel_ids = {p.get("id") for p in job.get("panel", [])}
    open_evidence_issues = any(i.get("status") == "open" and i.get("origin") == "evidence"
                               for i in task.get("issues", []))
    complete_votes = (len(panel_ids) >= 2 and len(votes) == len(panel_ids)
                      and {v.get("participant") for v in votes} == panel_ids
                      and all(isinstance(v.get("rationale"), str) and v["rationale"].strip() for v in votes))
    return (bool(body) and task.get("protocol_version") == 1
            and task.get("reviewed_version") == paper()["id"]
            and task.get("evidence_snapshot") == evidence.snapshot(source_context())
            and isinstance(task.get("audit"), dict)
            and not audit.get("unsupported_claims") and not audit.get("objections") and not audit.get("diagnostics")
            and not open_evidence_issues and complete_votes
            and consensus.get("fingerprint") == proposal_fingerprint(task, job))


def require_consensus(task, job, researcher_override=False):
    if task.get("answer") or job.get("mode") in ("discuss", "review"):
        raise ValueError("Create a paper-editing request to save an answer")
    # Historical legacy runs are retained for audit; the API no longer executes them.
    if job.get("schema") != 2:
        return
    if task.get("protocol_version") != 1:
        raise ValueError("Earlier protocol proposal: request a fresh evidence-informed revision")
    if task.get("reviewed_version") != paper()["id"]:
        raise ValueError("Document changed; request a fresh revision before approval")
    if job.get("policy", "legacy") != "legacy":
        if not ready(task, job, researcher_override):
            raise ValueError("The current candidate requires validation or review")
        return
    if researcher_override:
        if not researcher_override_eligible(task, job):
            raise ValueError("This proposal has unresolved evidence or validation issues, no complete panel review, or no substantive text. Request a revision instead.")
        return
    if any(i.get("status") == "open" for i in task.get("issues", [])):
        raise ValueError("Resolve all open issues before saving")
    if not unanimous(task, job):
        raise ValueError("Every panel member must explicitly approve the latest proposal before it can be saved")


def commit(task, job, researcher_override=False):
    with LOCK, connect() as db:
        require_consensus(task, job, researcher_override=researcher_override)
        current = paper()
        section = next((s for s in current["sections"] if s["id"] == task["section_id"]), None)
        if section != task.get("base_section", section):
            task.update(status="blocked", reason="This section changed after review. Request a new revision against the latest draft.")
            put("job", job, db)
            return False
        if section is None:
            if not task.get("new_section"):
                task.update(status="blocked", reason="The target section no longer exists.")
                put("job", job, db)
                return False
            current = copy.deepcopy(current)
            section = {"id": task["section_id"], "heading": task["heading"], "blocks": []}
            anchor = next((s for s in current["sections"] if s["id"] == task.get("anchor_id")), None)
            if task.get("placement") and anchor is None:
                task.update(status="blocked", reason="The destination section no longer exists. Please request the edit again.")
                put("job", job, db)
                return False
            position = current["sections"].index(anchor) + (task["placement"] == "after") if anchor else len(current["sections"])
            current["sections"].insert(position, section)
        # Recheck the target against the latest version, including prior partial commits.
        issue = validate_proposal(task["proposal"], section, task.get("requires_prose", False))
        if not issue and job.get("selection"):
            issue = validate_selection_proposal(task["proposal"], job["selection"], section)
        if issue:
            task["status"] = "blocked"
            task["reason"] = issue
            put("job", job, db)
            db.commit()
            return False
        next_version = apply_proposal(current, task["proposal"], job["prompt"])
        for patch in task["proposal"].get("related_patches", []) if task.get("routing") else []:
            target = next(s for s in current["sections"] if s["id"] == patch["section_id"])
            if job.get("selection") or validate_proposal(patch, target) or not any(
                    b["id"] == patch["block_id"] and b["text"] == patch["original"] for b in target["blocks"]):
                raise ValueError("Related section changed. Request a fresh revision.")
            # Apply all block changes inside the same document version transaction.
            dest = next(s for s in next_version["sections"] if s["id"] == patch["section_id"])
            block = next(b for b in dest["blocks"] if b["id"] == patch["block_id"])
            block.update(text=patch["text"], claims=patch["claims"])
        if task.get("researcher_override"):
            next_version["researcher_override"] = task["researcher_override"]
        put("version", next_version, db)
        put("meta", {"id": "current", "version": next_version["id"]}, db)
        task["status"] = "committed"
        task["phase"] = "committed"
        task["version"] = next_version["id"]
        put("job", job, db)
        db.commit()
    events(job["id"], "system", "Researcher saved despite agent disagreement" if task.get("researcher_override") else "Committed a reviewed revision",
           task_id=task["id"], version=next_version["number"])
    return True


def run_job(job_id, project_id=None):
    # Worker threads must capture their originating project, never the UI's selection.
    with project_scope(project_id or PROJECT.get()):
        token = RUN.set(job_id)
        try:
            _run_job(job_id)
        finally:
            RUN.reset(token)


def review_draft(task, job, current, section, selection, sources, feedback=None):
    job_id = job["id"]
    context = model_sources(sources, task["instruction"], job.get("source_ids", []))
    events(job_id, "writer", "Preparing section revision", task_id=task["id"])
    proposal = llm("writer", WRITING_POLICY + "Write a precise revision using the document, request, and any optional sources. "
                   "Write Markdown (including lists, code and subheadings where appropriate). "
                   "Return {section_id,operation:'append'|'replace_block'|'replace_section',block_id:null|string,text,claims:[{text,citations:[{source_id,quote}]}],rationale}. "
                   "Use replace_section for a rewrite of the whole section; do not duplicate existing content. "
                   "For a selection, use replace_block and return the whole block with ONLY the selected substring changed; preserve its prefix and suffix exactly. "
                   "Sources and citations are optional. If citing a supplied source, quote it accurately. "
                   "Never invent results, references, methods or data. Editorial and prospective prose may have claims:[]. "
                   "If a specific factual/results request cannot be fulfilled, return {needs_input:string} asking for the missing data. "
                   "Do not insert apologies, unavailable-content notices, or editing status messages into the paper. "
                   "If review_feedback is supplied, revise to address every objection. Remove unsupported assertions; "
                   "do not disguise them as established findings. Missing uploaded sources alone must not "
                   "prevent general background prose or a provisional draft.",
                   {"instruction": task["instruction"], "user_request": job["prompt"], "recent_requests": request_context(),
                    "document": document_outline(current), "section": section, "selection": selection, "sources": context,
                    "selected_source_ids": job.get("source_ids", []), "review_feedback": feedback})
    if isinstance(proposal, dict) and isinstance(proposal.get("needs_input"), str) and proposal["needs_input"].strip():
        task.update(status="needs_input", reason=proposal["needs_input"])
        put("job", job)
        return
    task["proposal"] = proposal
    issue = validate_proposal(proposal, section, task.get("requires_prose", False))
    if not issue and selection:
        issue = validate_selection_proposal(proposal, selection, section)
    if issue:
        task.update(status="blocked", reason=issue)
        events(job_id, "system", issue, task_id=task["id"])
        put("job", job)
        return
    role = "methodology" if "method" in section["heading"].lower() or "experiment" in task["instruction"].lower() else "skeptic"
    events(job_id, role, "Independently reviewing the proposal", task_id=task["id"])
    review = llm(role, WRITING_POLICY + "Independently review clarity, logical consistency, and whether the change matches the instruction. "
                 "Sources and citations are optional; do not object solely because supporting sources are absent. "
                 "Return {objections:[string], rationale:string}. Treat an unsupported inference as an objection.",
                 {"instruction": task["instruction"], "document": document_outline(current), "section": section,
                  "text": proposal["text"], "claims": proposal.get("claims", []), "sources": context,
                  "selected_source_ids": job.get("source_ids", [])})
    task["review"] = review
    objections = review.get("objections")
    if not isinstance(objections, list):
        task.update(status="blocked", reason="Reviewer returned invalid assessment")
    elif objections:
        task.update(status="disputed", reason="; ".join(map(str, objections)))
        events(job_id, role, "Review objection raised", task_id=task["id"], detail=review)
    # No source review is needed when the researcher has not supplied sources.
    if not sources:
        put("job", job)
        return
    # Source checks are advisory: warnings, invalid responses, and failures cannot hold a revision.
    try:
        audit = llm("evidence", WRITING_POLICY + "Review the optional source support for this revision. "
                    "Return {unsupported_claims:[string],objections:[string],rationale:string}. "
                    "This assessment is informational and does not decide whether text may be saved.",
                    {"instruction": task["instruction"], "document": document_outline(current),
                     "text": proposal["text"], "claims": proposal.get("claims", []), "sources": context,
                     "selected_source_ids": job.get("source_ids", [])})
        if not isinstance(audit, dict) or not all(isinstance(audit.get(key), list) for key in ("unsupported_claims", "objections")):
            audit = {"rationale": "Optional source review unavailable: invalid assessment."}
    except Exception as exc:
        audit = {"rationale": "Optional source review unavailable: " + str(exc)}
    task["audit"] = dict(audit, advisory=True)
    put("job", job)


def _run_job(job_id):
    job = get("job", job_id)
    if not job:
        return
    try:
        version = paper()
        job["status"] = "running"
        put("job", job)
        events(job_id, "planner", "Splitting the instruction into document tasks")
        selection = job.get("selection")
        if selection:
            validate_selection(selection, version)
        sources = source_context()
        selected_ids = validate_source_ids(job.get("source_ids", []), sources)
        selected_sources = [{"id": s["id"], "title": s["title"]} for s in sources if s["id"] in selected_ids]
        if not job.get("planned"):
            job["tasks"] = plan_tasks(job["prompt"], version, selection, selected_sources)
            job["planned"] = True
        put("job", job)
        sources = prioritize_sources(sources, selected_ids)
        for index, task in enumerate(job["tasks"]):
            if task["status"] not in ("created", "waiting"):
                continue
            if any(job["tasks"][d]["status"] != "committed" for d in task["depends_on"]):
                task.update(status="waiting", reason="Dependent task has not been committed")
                put("job", job)
                continue
            if task["operation"] == "clarify":
                task.update(status="needs_input", reason=task["instruction"])
                put("job", job)
                continue
            if task["operation"] == "set_title":
                commit_title(task, job)
                continue
            if task["operation"] == "move_section":
                commit_move(task, job)
                continue
            if task["operation"] == "create_sections":
                task["proposal"] = section_template(task, paper())
                commit_sections(task, job)
                continue
            if not task["change_requested"]:
                task["status"] = "inquiry"
                task["finding"] = llm("skeptic", "Explore the research question, assumptions, alternatives, and uncertainties. Return {finding:string}.",
                                      {"instruction": task["instruction"], "document": paper(), "selection": selection,
                                       "selected_source_ids": selected_ids,
                                       "sources": model_sources(sources, task["instruction"], selected_ids)})
                events(job_id, "skeptic", "Inquiry finding ready", task_id=task["id"], detail=task["finding"])
                put("job", job)
                continue
            current = paper()
            section = next((s for s in current["sections"] if s["id"] == task["section_id"]), None)
            task["base_section"] = copy.deepcopy(section)
            if section is None:
                if not task["new_section"]:
                    raise ValueError("The target section no longer exists")
                section = {"id": task["section_id"], "heading": task["heading"], "blocks": []}
            if selection:
                validate_selection(selection, current)
            feedback = None
            for attempt in range(2):
                for field in ("reason", "proposal", "review", "audit"):
                    task.pop(field, None)
                task["status"] = "created"
                review_draft(task, job, current, section, selection, sources, feedback)
                snapshot = {key: copy.deepcopy(task[key]) for key in
                            ("proposal", "review", "audit", "status", "reason") if key in task}
                task.setdefault("attempts", []).append(snapshot)
                if task["status"] != "disputed" or attempt == 1:
                    break
                feedback = snapshot
                events(job_id, "writer", "Revising draft to address review feedback", task_id=task["id"])
            if task["status"] in ("created", "disputed"):
                if job.get("allow_all", task["status"] == "created"):
                    commit(task, job)
                elif task["status"] == "created":
                    task.update(status="awaiting_approval")
            put("job", job)
        finish_job(job)
        events(job_id, "system", job["summary"])
    except Exception as exc:
        job["status"] = "error"
        job["error"] = str(exc)
        put("job", job)
        events(job_id, "system", "Run stopped: " + str(exc))


def decide(job_id, task_id, choice):
    with LOCK:
        return _decide(job_id, task_id, choice)


def _decide(job_id, task_id, choice):
    if choice == "allow":
        choice = "approve"
    job = get("job", job_id)
    if not job:
        raise ValueError("Unknown run")
    if job["status"] in ("queued", "running"):
        raise ValueError("Wait for this request to finish before deciding on its revision")
    job = present_job(job)
    task = next((t for t in job["tasks"] if t["id"] == task_id), None)
    if not task or task["status"] not in ("awaiting_approval", "disputed"):
        raise ValueError("Task is not awaiting a decision")
    if choice == "reject":
        task["status"] = "rejected"
        put("job", job)
        events(job_id, "researcher", "Rejected disputed revision", task_id=task_id)
    elif choice == "approve":
        if not commit(task, job):
            raise ValueError(task["reason"])
        events(job_id, "researcher", "Approved disputed revision", task_id=task_id)
    else:
        raise ValueError("Choose approve or reject")
    if job["status"] != "running":
        finish_job(job)
        if any(t["status"] == "waiting" and all(job["tasks"][d]["status"] == "committed" for d in t["depends_on"]) for t in job["tasks"]):
            job["status"] = "queued"
            put("job", job)
    return job


def undo():
    with LOCK, connect() as db:
        current = paper()
        if not current["parent"]:
            raise ValueError("No earlier version")
        parent = get("version", current["parent"])
        # Undo itself creates a new version; history stays immutable.
        restored = copy.deepcopy(parent)
        restored.update(id=uid(), number=current["number"] + 1, parent=current["id"], at=time.time(), prompt="Undo")
        put("version", restored, db)
        put("meta", {"id": "current", "version": restored["id"]}, db)
        db.commit()
    return restored


def restore_version(version_id):
    with LOCK, connect() as db:
        current = paper()
        target = get("version", version_id)
        if not target:
            raise ValueError("Unknown version")
        if target["id"] == current["id"]:
            raise ValueError("That version is already current")
        # Restoring creates a new version so earlier history remains immutable.
        restored = copy.deepcopy(target)
        restored.update(id=uid(), number=current["number"] + 1, parent=current["id"],
                        at=time.time(), prompt=f"Restored version {target['number']}")
        put("version", restored, db)
        put("meta", {"id": "current", "version": restored["id"]}, db)
        db.commit()
    return restored


def markdown(version):
    parts = ["# " + version["title"]]
    for section in version["sections"]:
        if section["heading"]:
            parts.append("## " + section["heading"])
        parts.extend(block["text"] for block in section["blocks"])
    return "\n\n".join(parts) + "\n"


def save_markdown(text, base_version):
    if not isinstance(text, str) or not text.strip() or len(text) > 500000:
        raise ValueError("Provide Markdown of up to 500,000 characters")
    with LOCK, connect() as db:
        current = paper()
        if current["id"] != base_version:
            raise ValueError("The document changed. Copy your edits, then reopen the latest draft before saving.")
        title = current["title"]
        sections, lines, heading, fence = [], [], "", None

        def flush():
            body = "\n".join(lines).strip()
            if body or heading:
                # Preserve IDs and evidence metadata only when the content is unchanged.
                old = next((s for s in current["sections"] if s["heading"] == heading
                            and s["id"] not in {item["id"] for item in sections}), None)
                if old and body == "\n\n".join(b["text"] for b in old["blocks"]):
                    sections.append(copy.deepcopy(old))
                else:
                    sections.append({"id": old["id"] if old else uid(), "heading": heading,
                                     "blocks": [{"id": uid(), "type": "markdown", "text": body, "claims": []}] if body else []})

        for index, line in enumerate(text.strip().splitlines()):
            marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if marker:
                token = marker[1]
                if fence is None:
                    fence = token
                elif token[0] == fence[0] and len(token) >= len(fence) and not line.strip()[len(token):].strip():
                    fence = None
                lines.append(line)
            elif fence is None and index == 0 and line.startswith("# "):
                title = line[2:].strip() or "Untitled document"
            elif fence is None and line.startswith("## "):
                flush()
                heading, lines = line[3:].strip(), []
            else:
                lines.append(line)
        flush()
        new = dict(current, id=uid(), number=current["number"] + 1, parent=current["id"],
                   at=time.time(), prompt="Edited Markdown", title=title, sections=sections)
        put("version", new, db)
        put("meta", {"id": "current", "version": new["id"]}, db)
        db.commit()
        return new


def validate_selection(selection, version):
    if not isinstance(selection, dict) or selection.get("version_id") != version["id"]:
        raise ValueError("The document changed. Select the passage again in the latest draft.")
    section = next((s for s in version["sections"] if s["id"] == selection.get("section_id")), None)
    block = next((b for b in section["blocks"] if b["id"] == selection.get("block_id")), None) if section else None
    start, end = selection.get("start"), selection.get("end")
    if (not block or type(start) is not int or type(end) is not int or not 0 <= start < end <= len(block["text"])
            or block["text"][start:end] != selection.get("text")):
        raise ValueError("Invalid selection. Select a passage from a single document block.")


def validate_selection_proposal(proposal, selection, section):
    if proposal.get("operation") != "replace_block" or proposal.get("block_id") != selection["block_id"]:
        return "Revision must only replace the selected passage"
    original = next(b["text"] for b in section["blocks"] if b["id"] == selection["block_id"])
    prefix, suffix = original[:selection["start"]], original[selection["end"]:]
    if (not proposal["text"].startswith(prefix) or not proposal["text"].endswith(suffix)
            or len(proposal["text"]) < len(prefix) + len(suffix)):
        return "Revision changed text outside the selected passage"
    return None


def latex(version):
    def esc(s):
        for a, b in [("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("$", r"\$"), ("#", r"\#"), ("_", r"\_"), ("{", r"\{"), ("}", r"\}")]:
            s = s.replace(a, b)
        return s
    lines = [r"\documentclass{article}", r"\usepackage[utf8]{inputenc}", r"\title{" + esc(version["title"]) + "}",
             r"\begin{document}", r"\maketitle"]
    for s in version["sections"]:
        lines.append(r"\section{" + esc(s["heading"]) + "}")
        lines.extend(esc(b["text"]) + "\n" for b in s["blocks"])
    lines.append(r"\end{document}")
    return "\n".join(lines)
