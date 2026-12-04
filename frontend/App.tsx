import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { FileText, Plus, Undo2, Download, ArrowUpRight } from 'lucide-react'
import { Button } from './components/ui/button'
import { Textarea } from './components/ui/input'
import { Document } from './components/Document'
import { Chat } from './components/Chat'
import { LegacyActivity } from './components/Activity'
import { Scholarship } from './components/Scholarship'
import {
  AgentsPage,
  Overview,
  RunInspector,
  SettingsPage,
  activeRun,
  workspacePages,
  type WorkspacePage,
} from './components/WorkspacePanels'
import { ReasoningMap } from './components/ReasoningMap'
import { Forms, type Modal } from './components/Forms'
import { useWorkspace } from './hooks/useWorkspace'
import { useUserDialog } from './hooks/useUserDialog'
import { api } from './lib/api'
import { markdownSelection } from './lib/selection'
import type { Job, Selection, Snapshot, Source, Turn } from './types'

export function App() {
  const [view, setView] = useState<'chat' | 'paper'>(() => {
    try {
      return localStorage.getItem('dpr-interface') === 'paper' ? 'paper' : 'chat'
    } catch {
      return 'chat'
    }
  })
  const viewRef = useRef(view)
  viewRef.current = view
  const [contextSession, setContextSession] = useState<string | null>(null)
  const [project, setProject] = useState(
    () => new URLSearchParams(location.search).get('project') || 'default',
  )
  const { requestInput, confirm, dialog } = useUserDialog(project)
  const promptRef = useRef<HTMLTextAreaElement>(null)
  const modeRef = useRef<HTMLSelectElement>(null)
  const drafts = useRef(new Map<string, string>())
  const references = useRef(new Map<string, Map<string, string>>())
  const [busy, setBusy] = useState(false)
  const [approvalPreferences, setApprovalPreferences] = useState<Record<string, boolean>>(() => {
    try {
      return JSON.parse(localStorage.getItem('dpr-allow-all') || '{}')
    } catch {
      return {}
    }
  })
  const allowAll = approvalPreferences[project] === true
  const busyRef = useRef(false)
  const [selection, setSelection] = useState<Selection | null>(null)
  const selectionRef = useRef(selection)
  selectionRef.current = selection
  const [modal, setModal] = useState<Modal | null>(null)
  const [wide, setWide] = useState(false)
  const [outlineOpen, setOutlineOpen] = useState(false)
  const [showPaper, setShowPaper] = useState(true)
  const [page, setPage] = useState<WorkspacePage>(() =>
    view === 'paper' ? 'documents' : 'inquiry',
  )
  const [split, setSplit] = useState(52)
  const [focusMode, setFocusMode] = useState<'inquiry' | 'documents' | null>(null)
  const mainRef = useRef<HTMLElement>(null)
  const [discussionId, setDiscussionId] = useState<string>()
  const [composeTarget, setComposeTarget] = useState<{
    jobId: string
    turnId?: string
    recipient?: string
    kind?: 'QUESTION' | 'CHALLENGE' | 'REQUEST_EVIDENCE'
  }>()
  const switchProject = useCallback(
    (id: string) => {
      if (busyRef.current) return
      if (promptRef.current) {
        drafts.current.set(`${project}:${viewRef.current}`, promptRef.current.value)
        promptRef.current.value = drafts.current.get(`${id}:${viewRef.current}`) || ''
      }
      setSelection(null)
      setContextSession(null)
      setDiscussionId(undefined)
      setComposeTarget(undefined)
      setModal(null)
      setProject(id)
      history.replaceState(null, '', '?project=' + encodeURIComponent(id))
    },
    [project],
  )
  const fallback = useCallback(() => {
    void api<{ id: string }[]>('/api/projects', project)
      .then((projects) => {
        if (activeProject.current === project && projects[0]) switchProject(projects[0].id)
      })
      .catch(() => {})
  }, [project, switchProject])
  const { state, refresh, notice, message, connection } = useWorkspace(project, fallback)
  const stateRef = useRef<Snapshot | null>(state)
  stateRef.current = state
  const activeProject = useRef(project)
  activeProject.current = project
  const capture = useCallback(() => {
    const selected = window.getSelection(),
      current = stateRef.current
    if (!selected?.rangeCount || selected.isCollapsed || !current) return
    const range = selected.getRangeAt(0)
    const blockOf = (node: Node) =>
      (node.nodeType === Node.ELEMENT_NODE
        ? (node as Element)
        : node.parentElement
      )?.closest<HTMLElement>('.markdown-block')
    const startBlock = blockOf(range.startContainer),
      endBlock = blockOf(range.endContainer)
    if (!startBlock || startBlock !== endBlock) {
      setSelection(null)
      notice(
        'Select text within one document block. For a broader change, describe the section in your request.',
      )
      return
    }
    const section = current.paper.sections.find(
      (section) => section.id === startBlock.dataset.sectionId,
    )
    const block = section?.blocks.find((block) => block.id === startBlock.dataset.blockId)
    if (!section || !block) return
    const passage = markdownSelection(startBlock, range, block.text)
    if (!passage) {
      setSelection(null)
      notice(
        'Could not locate that passage in the draft. Select the text again or describe the passage in your request.',
      )
      return
    }
    setSelection({
      version_id: current.paper.id,
      section_id: section.id,
      block_id: block.id,
      ...passage,
    })
  }, [notice])
  useLayoutEffect(() => {
    if (selectionRef.current && state && selectionRef.current.version_id !== state.paper.id) {
      setSelection(null)
      notice('The document changed. Select the passage again to revise it.')
    }
  }, [state?.paper.id, notice, state])
  useEffect(() => {
    document.body.classList.toggle('discussion-wide', wide)
    return () => document.body.classList.remove('discussion-wide')
  }, [wide])
  async function mutate(path: string, body: unknown) {
    try {
      const result = await api(path, project, body)
      if (activeProject.current === project) await refresh()
      return result
    } catch (error) {
      if (activeProject.current === project) notice(error)
    }
  }
  async function deleteChat(id: string) {
    if (
      busyRef.current ||
      !(await confirm({
        title: 'Delete this chat?',
        description:
          'Permanently delete this request, its discussion, decisions, activity, and working memory. Saved document edits and text copied into other chats will remain. Pause or stop active requests first.',
        confirmLabel: 'Delete chat',
      }))
    )
      return
    busyRef.current = true
    setBusy(true)
    try {
      await api(`/api/sessions/${id}/delete`, project, {})
      if (contextSession === id) setContextSession(null)
      await refresh()
    } catch (error) {
      notice(error)
    } finally {
      busyRef.current = false
      setBusy(false)
    }
  }
  async function deleteProject() {
    if (
      !state ||
      busyRef.current ||
      !(await confirm({
        title: `Delete project “${state.project.name}”?`,
        description:
          'Permanently delete this project and all its chats, sources, documents, versions, and working memory. This cannot be undone. Pause or stop active requests first.',
        confirmLabel: 'Delete project',
      }))
    )
      return
    busyRef.current = true
    setBusy(true)
    try {
      const result = await api<{ next_project: string }>('/api/projects/delete', project, {})
      busyRef.current = false
      if (promptRef.current) promptRef.current.value = ''
      switchProject(result.next_project)
      for (const key of [...drafts.current.keys()])
        if (key.startsWith(`${project}:`)) drafts.current.delete(key)
      for (const key of [...references.current.keys()])
        if (key.startsWith(`${project}:`)) references.current.delete(key)
      setApprovalPreferences((previous) => {
        const next = { ...previous }
        delete next[project]
        try {
          localStorage.setItem('dpr-allow-all', JSON.stringify(next))
        } catch {
          /* Storage unavailable. */
        }
        return next
      })
    } catch (error) {
      notice(error)
    } finally {
      busyRef.current = false
      setBusy(false)
    }
  }
  async function inspect(id: string, prefix = '') {
    try {
      const source = await api<Source>('/api/source/' + id, project)
      if (activeProject.current === project)
        setModal({
          kind: 'detail',
          text: `${source.title}\n${source.url || 'Uploaded source'}\n${source.doi ? `DOI: ${source.doi}\n` : ''}${source.access_level || 'uploaded_text'}\n\n${prefix}${source.text}`,
        })
    } catch (error) {
      if (activeProject.current === project) notice(error)
    }
  }
  function addReference(source: Source) {
    const prompt = promptRef.current!
    const marker = `Source: “${source.title}”`
    const draftKey = `${project}:${view}`
    if (!references.current.has(draftKey)) references.current.set(draftKey, new Map())
    references.current.get(draftKey)!.set(source.id, marker)
    if (!prompt.value.includes(marker)) {
      const before = prompt.value.slice(0, prompt.selectionStart),
        after = prompt.value.slice(prompt.selectionEnd)
      prompt.setRangeText(
        (before && !/\s$/.test(before) ? ' ' : '') +
          marker +
          (after && !/^\s/.test(after) ? ' ' : ' '),
        prompt.selectionStart,
        prompt.selectionEnd,
        'end',
      )
    }
    prompt.focus()
  }
  const readyEdits = (state?.scholarship.sessions || []).flatMap((job) =>
    job.tasks
      .filter((task) => task.status === 'awaiting_approval' && task.approval_ready)
      .map((task) => ({ job, task })),
  )
  async function saveReadyEdit({ job, task }: (typeof readyEdits)[number]) {
    await api('/api/sessions/' + job.id + '/decide', project, {
      task_id: task.id,
      choice: 'allow',
      fingerprint: task.candidate_id || task.consensus?.fingerprint,
    })
    await refresh()
    notice('Approved edit saved to the paper.')
  }
  async function run() {
    const prompt = promptRef.current?.value.trim()
    if (
      !prompt ||
      busyRef.current ||
      !state ||
      state.jobs.some(
        (job) => activeRun(job) && job.id !== (view === 'chat' ? composeTarget?.jobId : undefined),
      )
    )
      return
    busyRef.current = true
    setBusy(true)
    try {
      const saveCommand =
        /^(?:ok[, ]+)?(?:please )?(?:(?:save|apply|make) (?:the |this |that )?(?:approved |agreed |proposed )?(?:edit|change|update|proposal)s?(?: (?:to|in) (?:the |my )?paper)?|(?:update|edit) (?:(?:it |this )?in )?(?:the |my )?paper)[.!]?$/i
      if (view === 'chat' && composeTarget) {
        await api(`/api/sessions/${composeTarget.jobId}/turn`, project, {
          text: prompt,
          reply_to: composeTarget.turnId,
          recipient_agent_id: composeTarget.recipient,
          message_type: composeTarget.kind,
        })
      } else if (
        view === 'paper' &&
        modeRef.current?.value === 'revise' &&
        !selection &&
        !contextSession &&
        saveCommand.test(prompt)
      ) {
        if (readyEdits.length !== 1) {
          notice(
            readyEdits.length
              ? 'Choose the approved edit to save above the paper.'
              : 'No approved edit is ready to save. Check Decisions for outstanding reviews.',
          )
          return
        }
        await saveReadyEdit(readyEdits[0])
      } else {
        const created = await api<{ id: string }>('/api/run', project, {
          prompt,
          allow_all: allowAll,
          interface: view,
          context_session_id: contextSession,
          selection,
          source_ids: [
            ...(references.current.get(`${project}:${view}`) || new Map<string, string>()),
          ]
            .filter(([, marker]) => prompt.includes(marker))
            .map(([id]) => id),
          mode: view === 'chat' ? 'discuss' : modeRef.current?.value || 'revise',
        })
        if (view === 'chat') setDiscussionId(created.id)
      }
      promptRef.current!.value = ''
      references.current.delete(`${project}:${view}`)
      setContextSession(null)
      setComposeTarget(undefined)
      setSelection(null)
      await refresh()
    } catch (error) {
      notice(error)
    } finally {
      busyRef.current = false
      setBusy(false)
    }
  }
  function switchView(next: 'chat' | 'paper') {
    setPage(next === 'chat' ? 'inquiry' : 'documents')
    setFocusMode(null)
    if (document.fullscreenElement === mainRef.current)
      void document.exitFullscreen().catch(() => {})
    if (next === view) return
    if (promptRef.current) {
      drafts.current.set(`${project}:${view}`, promptRef.current.value)
      promptRef.current.value = drafts.current.get(`${project}:${next}`) || ''
    }
    setSelection(null)
    setComposeTarget(undefined)
    setView(next)
    try {
      localStorage.setItem('dpr-interface', next)
    } catch {
      /* Retain for this visit. */
    }
  }
  function toggleFocus() {
    if (focusMode) {
      setFocusMode(null)
      if (document.fullscreenElement === mainRef.current)
        void document.exitFullscreen().catch(() => {})
      return
    }
    setFocusMode(view === 'chat' ? 'inquiry' : 'documents')
    if (view === 'chat' && document.fullscreenEnabled && mainRef.current) {
      void mainRef.current.requestFullscreen().catch(() => {})
    }
  }
  useEffect(() => {
    const changed = () => {
      if (!document.fullscreenElement) setFocusMode(null)
    }
    document.addEventListener('fullscreenchange', changed)
    return () => document.removeEventListener('fullscreenchange', changed)
  }, [])
  function navigate(next: WorkspacePage) {
    setOutlineOpen(false)
    if (next === 'inquiry' || next === 'documents')
      switchView(next === 'inquiry' ? 'chat' : 'paper')
    else {
      setPage(next)
      setFocusMode(null)
    }
  }
  function selectDiscussion(id: string) {
    setDiscussionId(id)
    setComposeTarget(undefined)
    switchView('chat')
  }
  function compose(job: Job, turn?: Turn, kind?: 'QUESTION' | 'CHALLENGE' | 'REQUEST_EVIDENCE') {
    selectDiscussion(job.id)
    setSelection(null)
    setComposeTarget({
      jobId: job.id,
      turnId: turn?.id,
      kind,
      recipient:
        turn?.agent_id &&
        job.agents?.[turn.agent_id]?.participation !== 'excluded' &&
        !['synthesis', 'documentation', 'planner'].includes(turn.agent_id)
          ? turn.agent_id
          : undefined,
    })
    requestAnimationFrame(() => promptRef.current?.focus())
  }
  const inquiries = state?.scholarship.sessions.filter((job) => job.mode === 'discuss') || []
  const currentInquiry = inquiries.find((job) => job.id === discussionId) || inquiries.at(-1)
  const composeJob = inquiries.find((job) => job.id === composeTarget?.jobId)
  const activeOther = state?.jobs.some((job) => activeRun(job) && job.id !== composeJob?.id)
  const workbench = page === 'inquiry' || page === 'documents'
  const inspectPage = page === 'memory' || page === 'activity'
  const enabled = true
  const active = state?.jobs.some((job) => ['queued', 'running'].includes(job.status))
  const exportQuery = '?project=' + encodeURIComponent(project)
  return (
    <>
      {dialog}
      <header>
        <div className="brand">
          <span className="mark">D</span>
          <div>
            <strong>DPR Workspace</strong>
          </div>
        </div>
        <div className="toolbar">
          <span id="version">{state ? 'Version ' + state.paper.number : 'Loading…'}</span>
          <Button
            id="undo"
            variant="secondary"
            size="sm"
            disabled={!state?.paper.parent || busy}
            onClick={() => void mutate('/api/undo', {})}
          >
            <Undo2 />
            Undo
          </Button>
          <Button asChild variant="ghost" size="sm">
            <a id="exportMarkdown" href={'/api/markdown' + exportQuery} download="document.md">
              <Download />
              Export Markdown
            </a>
          </Button>
        </div>
      </header>
      <div className="project-bar">
        <div>
          <label htmlFor="projectSelect">Project</label>
          <select
            id="projectSelect"
            value={project}
            disabled={busy}
            onChange={(event) => switchProject(event.target.value)}
            aria-label="Current project"
          >
            {state ? (
              state.projects.map((item) => (
                <option value={item.id} key={item.id}>
                  {item.name}
                </option>
              ))
            ) : (
              <option value={project}>Loading…</option>
            )}
          </select>
          <Button
            id="newProject"
            variant="secondary"
            size="sm"
            disabled={busy || !state}
            onClick={() => setModal({ kind: 'project' })}
          >
            <Plus />
            New project
          </Button>
          <Button
            id="deleteProject"
            variant="ghost"
            size="sm"
            disabled={busy || !state}
            onClick={() => void deleteProject()}
          >
            Delete project
          </Button>
        </div>
        <span id="providerStatus" role="status">
          {state
            ? state.providers
                .map(
                  (provider) =>
                    (provider.id === 'groq' ? 'Groq' : 'OpenRouter') +
                    ': ' +
                    (provider.configured ? 'key configured' : 'key missing'),
                )
                .join(' · ')
            : 'Checking provider configuration…'}
        </span>
        <div className="interface-switch" role="group" aria-label="Workspace interface">
          <Button
            variant={view === 'chat' ? 'default' : 'secondary'}
            aria-pressed={view === 'chat'}
            disabled={busy}
            onClick={() => switchView('chat')}
          >
            Chat
          </Button>
          <Button
            variant={view === 'paper' ? 'default' : 'secondary'}
            aria-pressed={view === 'paper'}
            disabled={busy}
            onClick={() => switchView('paper')}
          >
            Paper
          </Button>
        </div>
      </div>
      <main
        ref={mainRef}
        className="research-workspace"
        data-page={page}
        data-focus={focusMode || undefined}
      >
        <aside className={`outline ${outlineOpen ? 'mobile-open' : ''}`}>
          <nav className="workspace-navigation" aria-label="Workspace navigation">
            {workspacePages.map(([key, name]) => (
              <button
                key={key}
                type="button"
                aria-current={page === key ? 'page' : undefined}
                onClick={() => navigate(key)}
              >
                {name}
              </button>
            ))}
          </nav>
          <div hidden={!workbench}>
            {workbench && <h2>Manuscript outline</h2>}
            <nav id="outline" aria-label="Manuscript outline" hidden={!workbench}>
              {state?.paper.sections
                .filter((section) => section.heading)
                .map((section) => (
                  <a
                    href={'#' + section.id}
                    key={section.id}
                    onClick={() => {
                      if (view === 'chat' && !showPaper) {
                        setShowPaper(true)
                        requestAnimationFrame(() =>
                          document.getElementById(section.id)?.scrollIntoView(),
                        )
                      }
                    }}
                  >
                    {section.heading}
                  </a>
                ))}
            </nav>
            <hr />
            <h2>Evidence</h2>
            <div id="sources">
              {state?.sources.map((source) => (
                <div className="source-item" key={source.id}>
                  <Button
                    variant="ghost"
                    className="source-open"
                    title={'View ' + source.title}
                    onClick={() => void inspect(source.id)}
                  >
                    <FileText />
                    <span>{source.title}</span>
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    className="source-reference"
                    aria-label={'Add ' + source.title + ' to prompt'}
                    onClick={() => addReference(source)}
                  >
                    Add reference
                  </Button>
                </div>
              ))}
            </div>
            <Button
              id="addSource"
              variant="secondary"
              disabled={!state}
              onClick={() => setModal({ kind: 'source' })}
            >
              <Plus />
              Add source
            </Button>
            <p className="hint">
              Sources are stored locally. Relevant excerpts are sent to configured AI providers when
              you make a request.
            </p>
          </div>
        </aside>
        <section className="center" hidden={!workbench}>
          <Button
            className="mobile-outline"
            variant="secondary"
            size="sm"
            aria-expanded={outlineOpen}
            onClick={() => setOutlineOpen(!outlineOpen)}
          >
            {outlineOpen ? 'Hide navigation' : 'Show navigation'}
          </Button>
          <div className="workbench-tools">
            <Button variant="ghost" size="sm" onClick={toggleFocus}>
              {focusMode
                ? 'Exit focus mode'
                : view === 'chat'
                  ? 'Focus inquiry'
                  : 'Focus manuscript'}
            </Button>
            {view === 'chat' && focusMode !== 'inquiry' && (
              <Button
                className="paper-preview-toggle"
                variant="secondary"
                size="sm"
                aria-controls="workspacePaper"
                aria-expanded={showPaper}
                onClick={() => setShowPaper((visible) => !visible)}
              >
                {showPaper ? 'Hide paper preview' : 'Show paper beside chat'}
              </Button>
            )}
            {view === 'chat' && showPaper && focusMode !== 'inquiry' && (
              <label className="split-control">
                Inquiry pane width
                <input
                  type="range"
                  min="30"
                  max="70"
                  value={split}
                  onChange={(event) => setSplit(Number(event.target.value))}
                />
              </label>
            )}
            {view === 'chat' && inquiries.length > 1 && (
              <label className="workspace-select">
                Discussion
                <select
                  value={currentInquiry?.id || ''}
                  onChange={(event) => selectDiscussion(event.target.value)}
                >
                  {inquiries.map((job) => (
                    <option key={job.id} value={job.id}>
                      {job.prompt.slice(0, 90)}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
          <div
            className={`workspace-panes${view === 'chat' && showPaper && focusMode !== 'inquiry' ? ' workspace-panes-split' : ''}`}
            style={{ '--inquiry-width': `${split}%` } as React.CSSProperties}
          >
            {view === 'chat' && state && (
              <Chat
                remove={(id) => void deleteChat(id)}
                invite={(job, role) =>
                  void mutate(`/api/sessions/${job.id}/invite`, { text: role })
                }
                key={`${project}:${currentInquiry?.id || ''}`}
                sessions={currentInquiry ? [currentInquiry] : []}
                compose={compose}
                showMap={(job) => {
                  setDiscussionId(job.id)
                  navigate('map')
                }}
                write={(job) => {
                  switchView('paper')
                  if (modeRef.current) modeRef.current.value = 'revise'
                  setContextSession(job.id)
                  if (promptRef.current) {
                    const existing = promptRef.current.value.trim()
                    promptRef.current.value = `${existing ? existing + '\n\n' : ''}Using our discussion about “${job.prompt.slice(0, 1000)}”, draft a paper section. Preserve unresolved questions and do not invent findings.`
                    promptRef.current.focus()
                  }
                }}
              />
            )}
            {view === 'chat' && !state && (
              <p className="empty-state">Loading your conversations…</p>
            )}
            <div
              id="workspacePaper"
              className="paper-scroll"
              hidden={view !== 'paper' && (!showPaper || focusMode === 'inquiry')}
            >
              <div className="paper-head">
                <span id="documentStatus">
                  {state
                    ? 'LATEST SAVED DOCUMENT · ' +
                      new Date(state.paper.at * 1000).toLocaleTimeString()
                    : 'LOADING PROJECT'}
                </span>
                <div hidden={view !== 'paper'}>
                  <Button
                    variant="ghost"
                    size="sm"
                    id="editMarkdown"
                    disabled={!state}
                    onClick={() => state && setModal({ kind: 'markdown', paper: state.paper })}
                  >
                    Edit Markdown
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    id="editTitle"
                    disabled={!state}
                    onClick={async () => {
                      const title = await requestInput({
                        title: 'Edit paper title',
                        description: 'Update the title of your document.',
                        label: 'Paper title',
                        defaultValue: state?.paper.title,
                        maxLength: 200,
                        confirmLabel: 'Save title',
                      })
                      if (title !== null) await mutate('/api/title', { title })
                    }}
                  >
                    Edit title
                  </Button>
                </div>
              </div>
              {view === 'paper' &&
                readyEdits.map((edit) => (
                  <div className="card" key={edit.task.id}>
                    <strong>
                      {edit.task.base_section?.heading ||
                        edit.task.heading ||
                        edit.task.instruction}
                    </strong>
                    <p>This edit is ready for your approval.</p>
                    <details>
                      <summary>Preview approved edit</summary>
                      <pre>
                        {edit.task.diff || edit.task.proposal?.text || edit.task.instruction}
                      </pre>
                    </details>
                    <Button
                      disabled={busy || active}
                      onClick={async () => {
                        if (busyRef.current) return
                        busyRef.current = true
                        setBusy(true)
                        try {
                          await saveReadyEdit(edit)
                        } catch (error) {
                          notice(error)
                        } finally {
                          busyRef.current = false
                          setBusy(false)
                        }
                      }}
                    >
                      Save to paper
                    </Button>
                  </div>
                ))}
              {state ? (
                <Document
                  key={project}
                  paper={state.paper}
                  sources={state.sources}
                  capture={capture}
                />
              ) : (
                <article id="paper" aria-busy="true">
                  <p className="empty-state">Loading your document…</p>
                </article>
              )}
            </div>
          </div>
          <div className="composer">
            {composeJob && (
              <div className="composer-target">
                <strong>
                  {composeTarget?.kind === 'CHALLENGE'
                    ? 'Challenge selected contribution'
                    : composeTarget?.kind === 'REQUEST_EVIDENCE'
                      ? 'Request evidence'
                      : 'Reply in discussion'}
                </strong>
                <label>
                  Address
                  <select
                    value={composeTarget?.recipient || ''}
                    onChange={(event) =>
                      setComposeTarget(
                        (current) =>
                          current && { ...current, recipient: event.target.value || undefined },
                      )
                    }
                  >
                    <option value="">Entire discussion</option>
                    {Object.values(composeJob.agents || {})
                      .filter(
                        (agent) =>
                          agent.participation !== 'excluded' &&
                          !['planner', 'documentation', 'synthesis'].includes(agent.id),
                      )
                      .map((agent) => (
                        <option key={agent.id} value={agent.id}>
                          {agent.name}
                        </option>
                      ))}
                  </select>
                </label>
                <Button variant="ghost" size="sm" onClick={() => setComposeTarget(undefined)}>
                  New inquiry instead
                </Button>
              </div>
            )}
            {contextSession && (
              <p className="hint">
                Selected discussion will be prioritized.{' '}
                <Button variant="ghost" size="sm" onClick={() => setContextSession(null)}>
                  Clear discussion reference
                </Button>
              </p>
            )}
            <label className="request-mode" hidden={view !== 'paper'}>
              Paper action{' '}
              <select id="requestMode" ref={modeRef} defaultValue="revise">
                <option value="revise">Revise</option>
                <option value="review">Review whole paper</option>
              </select>
            </label>
            <div id="selectionContext" hidden={!selection}>
              <span id="selectionText">{selection ? `Selected: “${selection.text}”` : ''}</span>
              <Button
                id="clearSelection"
                variant="secondary"
                size="sm"
                onClick={() => setSelection(null)}
              >
                Clear selection
              </Button>
            </div>
            <label htmlFor="prompt">
              {view === 'chat' ? 'Brainstorm with the agents' : 'Describe what to write or revise'}
            </label>
            <Textarea
              id="prompt"
              ref={promptRef}
              rows={3}
              placeholder={
                view === 'chat'
                  ? 'Explore a research idea, compare approaches, or ask a follow-up…'
                  : 'Use our discussion to draft a section, or select a passage to revise…'
              }
              onKeyDown={(event) => {
                if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
                  event.preventDefault()
                  void run()
                }
              }}
            />
            <div className="compose-foot">
              <span>
                {view === 'chat'
                  ? 'Discussion is saved here; writing happens in Paper mode.'
                  : allowAll
                    ? 'Saves automatically only after every agent approves.'
                    : 'Review the proposed change before saving.'}
              </span>
              <Button id="run" disabled={!state || activeOther || busy} onClick={() => void run()}>
                {activeOther ? (
                  'Reviewing your request…'
                ) : busy ? (
                  'Sending…'
                ) : (
                  <>
                    {composeJob ? 'Send contribution' : 'Send request'} <ArrowUpRight />
                  </>
                )}
              </Button>
            </div>
          </div>
        </section>
        {!workbench && !inspectPage && (
          <section className="workspace-secondary">
            <Button
              className="mobile-outline"
              variant="secondary"
              size="sm"
              aria-expanded={outlineOpen}
              onClick={() => setOutlineOpen(!outlineOpen)}
            >
              Workspace navigation
            </Button>
            {!state ? (
              <p role={message ? 'alert' : 'status'}>{message || 'Loading project…'}</p>
            ) : (
              <>
                {page === 'projects' && (
                  <div className="workspace-page">
                    <h1>Projects</h1>
                    <Button onClick={() => setModal({ kind: 'project' })}>New project</Button>
                    <ul className="workspace-list">
                      {state.projects.map((item) => (
                        <li key={item.id}>
                          <Button
                            variant="ghost"
                            aria-current={item.id === project ? 'true' : undefined}
                            onClick={() => switchProject(item.id)}
                          >
                            {item.name}
                          </Button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {page === 'overview' && (
                  <Overview state={state} open={navigate} select={selectDiscussion} />
                )}
                {page === 'sources' && (
                  <div className="workspace-page">
                    <h1>Sources</h1>
                    <Button onClick={() => setModal({ kind: 'source' })}>Add source</Button>
                    {!state.sources.length && (
                      <p>Add a PDF or text source to bring evidence into an inquiry.</p>
                    )}
                    <ul className="workspace-list">
                      {state.sources.map((source) => (
                        <li key={source.id}>
                          <Button variant="ghost" onClick={() => void inspect(source.id)}>
                            {source.title}
                          </Button>
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => {
                              addReference(source)
                              navigate(view === 'chat' ? 'inquiry' : 'documents')
                            }}
                          >
                            Add reference to request
                          </Button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {page === 'agents' && (
                  <AgentsPage
                    key={project}
                    state={state}
                    save={(data) => mutate('/api/workspace_settings', data)}
                  />
                )}
                {page === 'settings' && (
                  <SettingsPage
                    key={project}
                    state={state}
                    save={(data) => mutate('/api/workspace_settings', data)}
                  />
                )}
                {page === 'map' && (
                  <ReasoningMap
                    key={project}
                    job={currentInquiry}
                    jobs={inquiries}
                    project={project}
                    sources={state.sources}
                    select={setDiscussionId}
                    openTurn={(id) => {
                      switchView('chat')
                      requestAnimationFrame(() => {
                        const node = document.getElementById(`chat-turn-${id}`)
                        const details = node?.closest('details')
                        if (details) details.open = true
                        node?.scrollIntoView({ block: 'center' })
                      })
                    }}
                  />
                )}
              </>
            )}
            {message && state && (
              <p className="workspace-feedback" role="status">
                {message}
              </p>
            )}
          </section>
        )}
        <aside className="activity" hidden={!workbench && !inspectPage}>
          <div className="panel-title">
            <h2 id="activityTitle">
              {page === 'memory'
                ? 'Research Memory'
                : page === 'activity'
                  ? 'Activity'
                  : 'Research inspector'}
            </h2>
            <Button
              id="expandDiscussion"
              variant="secondary"
              size="sm"
              hidden={!enabled || inspectPage}
              aria-expanded={wide}
              onClick={() => setWide(!wide)}
            >
              {wide ? 'Collapse' : 'Expand'}
            </Button>
            <span className="live">
              {connection === 'interrupted'
                ? 'Updates interrupted'
                : state
                  ? active
                    ? 'Run active'
                    : 'Workspace synced'
                  : 'Loading workspace'}
            </span>
          </div>
          {inspectPage && (
            <Button
              className="mobile-outline"
              variant="secondary"
              size="sm"
              aria-expanded={outlineOpen}
              onClick={() => setOutlineOpen(!outlineOpen)}
            >
              Workspace navigation
            </Button>
          )}
          {page === 'inquiry' && state && (
            <RunInspector
              job={currentInquiry}
              action={(job, action) => void mutate(`/api/sessions/${job.id}/${action}`, {})}
            />
          )}
          <label className="approval-preference" hidden={inspectPage}>
            <input
              id="allowAll"
              type="checkbox"
              checked={allowAll}
              onChange={(event) => {
                const next = { ...approvalPreferences, [project]: event.target.checked }
                setApprovalPreferences(next)
                try {
                  localStorage.setItem('dpr-allow-all', JSON.stringify(next))
                } catch {
                  /* Keep the preference for this visit. */
                }
              }}
            />
            <span>
              Auto-save reviewed proposals <small> · new requests</small>
            </span>
          </label>
          <div id="notice" role="status">
            {message}
          </div>
          {enabled && state && (
            <>
              <Scholarship
                remove={(id) => void deleteChat(id)}
                key={project}
                state={state}
                mutate={mutate}
                inspect={inspect}
                openPanel={(job) => setModal({ kind: 'panel', job })}
                tabOverride={inspectPage ? page : undefined}
              />
              <a
                id="exportAudit"
                href={'/api/audit' + exportQuery}
                download="scholarship-audit.json"
              >
                Export reasoning audit
              </a>
            </>
          )}
          <div id="events" hidden={enabled}>
            {state && !enabled && (
              <LegacyActivity
                jobs={state.jobs.filter((job) => job.schema !== 2)}
                events={state.events}
                mutate={mutate}
              />
            )}
          </div>
          <hr />
          <h2>Versions</h2>
          <div id="versions">
            {state &&
              [...state.versions]
                .sort((a, b) => b.number - a.number)
                .slice(0, 20)
                .map((version) => {
                  const isCurrent = version.id === state.paper.id
                  return (
                    <div className="version-row" key={version.id}>
                      <Button
                        variant="ghost"
                        className="version-item"
                        aria-current={isCurrent ? 'true' : undefined}
                        onClick={async () => {
                          try {
                            const item = await api<Snapshot['paper']>(
                              '/api/version/' + version.id,
                              project,
                            )
                            if (activeProject.current === project)
                              setModal({
                                kind: 'detail',
                                version: { id: item.id, number: item.number },
                                text:
                                  'Version ' +
                                  item.number +
                                  '\n' +
                                  item.title +
                                  '\n\n' +
                                  item.sections
                                    .map(
                                      (section) =>
                                        section.heading +
                                        '\n' +
                                        section.blocks.map((block) => block.text).join('\n'),
                                    )
                                    .join('\n\n'),
                              })
                          } catch (error) {
                            if (activeProject.current === project) notice(error)
                          }
                        }}
                      >
                        v{version.number}
                        {isCurrent ? ' · Current' : ''} · {version.prompt}
                      </Button>
                    </div>
                  )
                })}
          </div>
        </aside>
      </main>
      {modal && (
        <Forms
          key={project + modal.kind}
          modal={modal}
          currentVersionId={state?.paper.id}
          restoreDisabled={busy}
          project={project}
          close={() => setModal(null)}
          refresh={refresh}
          switchProject={switchProject}
        />
      )}
    </>
  )
}
