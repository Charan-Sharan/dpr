import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { FileText, Plus, Undo2, Download, ArrowUpRight } from 'lucide-react'
import { Button } from './components/ui/button'
import { Textarea } from './components/ui/input'
import { Document } from './components/Document'
import { Chat } from './components/Chat'
import { LegacyActivity } from './components/Activity'
import { Scholarship } from './components/Scholarship'
import { Forms, type Modal } from './components/Forms'
import { useWorkspace } from './hooks/useWorkspace'
import { useUserDialog } from './hooks/useUserDialog'
import { api } from './lib/api'
import { markdownSelection } from './lib/selection'
import type { Selection, Snapshot, Source } from './types'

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
  const switchProject = useCallback(
    (id: string) => {
      if (busyRef.current) return
      if (promptRef.current) {
        drafts.current.set(`${project}:${viewRef.current}`, promptRef.current.value)
        promptRef.current.value = drafts.current.get(`${id}:${viewRef.current}`) || ''
      }
      setSelection(null)
      setContextSession(null)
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
  const { state, refresh, notice, message } = useWorkspace(project, fallback)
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
      fingerprint: task.consensus?.fingerprint,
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
      state.jobs.some((job) => ['queued', 'running'].includes(job.status))
    )
      return
    busyRef.current = true
    setBusy(true)
    try {
      const saveCommand =
        /^(?:ok[, ]+)?(?:please )?(?:(?:save|apply|make) (?:the |this |that )?(?:approved |agreed |proposed )?(?:edit|change|update|proposal)s?(?: (?:to|in) (?:the |my )?paper)?|(?:update|edit) (?:(?:it |this )?in )?(?:the |my )?paper)[.!]?$/i
      if (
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
        await api('/api/run', project, {
          prompt,
          allow_all: allowAll,
          interface: view,
          context_session_id: contextSession,
          selection: view === 'paper' ? selection : null,
          source_ids: [
            ...(references.current.get(`${project}:${view}`) || new Map<string, string>()),
          ]
            .filter(([, marker]) => prompt.includes(marker))
            .map(([id]) => id),
          mode: view === 'chat' ? 'discuss' : modeRef.current?.value || 'revise',
        })
      }
      promptRef.current!.value = ''
      references.current.delete(`${project}:${view}`)
      setContextSession(null)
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
    if (next === view) return
    if (promptRef.current) {
      drafts.current.set(`${project}:${view}`, promptRef.current.value)
      promptRef.current.value = drafts.current.get(`${project}:${next}`) || ''
    }
    setSelection(null)
    setView(next)
    try {
      localStorage.setItem('dpr-interface', next)
    } catch {
      /* Retain for this visit. */
    }
  }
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
            <small>Inquiry · scrutiny · documentation</small>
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
      <main>
        <aside className={`outline ${outlineOpen ? 'mobile-open' : ''}`}>
          <h2>Paper outline</h2>
          <nav id="outline">
            {state?.paper.sections
              .filter((section) => section.heading)
              .map((section) => (
                <a href={'#' + section.id} key={section.id}>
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
          <p className="hint">
            Chat and Paper share this project's conversations, sources, and working memory. Every
            agent must approve generated changes before they can be saved.
          </p>
        </aside>
        <section className="center">
          <Button
            className="mobile-outline"
            variant="secondary"
            size="sm"
            aria-expanded={outlineOpen}
            onClick={() => setOutlineOpen(!outlineOpen)}
          >
            {outlineOpen ? 'Hide' : 'Show'} outline & sources
          </Button>
          {view === 'chat' && state && (
            <Chat
              remove={(id) => void deleteChat(id)}
              key={project}
              sessions={state.scholarship.sessions}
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
          {view === 'chat' && !state && <p className="empty-state">Loading your conversations…</p>}
          <div className="paper-scroll" hidden={view !== 'paper'}>
            <div className="paper-head">
              <span id="documentStatus">
                {state
                  ? 'LATEST SAVED DOCUMENT · ' +
                    new Date(state.paper.at * 1000).toLocaleTimeString()
                  : 'LOADING PROJECT'}
              </span>
              <div>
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
            {readyEdits.map((edit) => (
              <div className="card" key={edit.task.id}>
                <strong>
                  {edit.task.base_section?.heading || edit.task.heading || edit.task.instruction}
                </strong>
                <p>All reviewers approved this edit. Ready to save.</p>
                <details>
                  <summary>Preview approved edit</summary>
                  <pre>{edit.task.diff || edit.task.proposal?.text || edit.task.instruction}</pre>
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
          <div className="composer">
            <p className="hint shared-context">
              Shared project context · {state?.scholarship.sessions.length || 0} sessions ·{' '}
              {state?.scholarship.memory.length || 0} working notes. Recent discussion is included
              automatically.
            </p>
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
                    : 'Every agent must agree, then you can Allow the change.'}
              </span>
              <Button id="run" disabled={!state || active || busy} onClick={() => void run()}>
                {active ? (
                  'Reviewing your request…'
                ) : busy ? (
                  'Sending…'
                ) : (
                  <>
                    Send request <ArrowUpRight />
                  </>
                )}
              </Button>
            </div>
          </div>
        </section>
        <aside className="activity">
          <div className="panel-title">
            <h2 id="activityTitle">{enabled ? 'Inquiry workspace' : 'Agent activity'}</h2>
            <Button
              id="expandDiscussion"
              variant="secondary"
              size="sm"
              hidden={!enabled}
              aria-expanded={wide}
              onClick={() => setWide(!wide)}
            >
              {wide ? 'Collapse' : 'Expand'}
            </Button>
            <span className="live">● Live</span>
          </div>
          <label
            className="approval-preference"
            style={{ display: 'flex', gap: 8, padding: '12px 16px', alignItems: 'center' }}
          >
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
              Auto-save agreed proposals <small> · new requests</small>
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
                        v{version.number}{isCurrent ? ' · Current' : ''} · {version.prompt}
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
