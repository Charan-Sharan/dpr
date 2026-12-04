import { useState, type FormEvent } from 'react'
import { Button } from './ui/button'
import { Input } from './ui/input'
import { Markdown } from './Markdown'
import { byTime, label, stamp } from '@/lib/api'
import type { Activity, InquiryAgent, Job, Snapshot } from '@/types'

export const workspacePages = [
  ['projects', 'Projects'],
  ['overview', 'Overview'],
  ['inquiry', 'Inquiry'],
  ['documents', 'Documents'],
  ['sources', 'Sources'],
  ['agents', 'Agents'],
  ['map', 'Reasoning Map'],
  ['memory', 'Research Memory'],
  ['activity', 'Activity'],
  ['settings', 'Settings'],
] as const

export type WorkspacePage = (typeof workspacePages)[number][0]
export const activeRun = (job: Job) => ['queued', 'running'].includes(job.status)

function latestProviderEvents(state: Snapshot) {
  return byTime(state.scholarship.sessions.flatMap((job) => job.activity))
    .reverse()
    .filter((event) => event.kind === 'usage' || event.kind === 'provider_error')
}

export function ProviderHealth({ state }: { state: Snapshot }) {
  const events = latestProviderEvents(state)
  return (
    <ul className="workspace-list">
      {state.providers.map(({ id, configured }) => {
        const event = events.find((entry) => entry.provider === id)
        return (
          <li key={id}>
            <strong>{id === 'groq' ? 'Groq' : 'OpenRouter'}</strong>
            <span>
              {!configured
                ? 'Key missing'
                : event?.failure_category === 'authentication'
                  ? 'Authentication rejected · update the key in .env and restart'
                  : event?.kind === 'provider_error'
                    ? `Last attempt: ${label(event.failure_category || 'provider error')}`
                    : event?.kind === 'usage'
                      ? 'Last attempt succeeded'
                      : 'Key configured · no attempts recorded'}
            </span>
          </li>
        )
      })}
    </ul>
  )
}

export function Overview({
  state,
  open,
  select,
}: {
  state: Snapshot
  open: (page: WorkspacePage) => void
  select: (id: string) => void
}) {
  const jobs = byTime(state.scholarship.sessions).reverse()
  const inquiries = jobs.filter((job) => job.mode === 'discuss')
  const decisions = jobs.flatMap((job) => Object.values(job.reasoning?.decisions || {})).slice(0, 5)
  const critical = inquiries
    .flatMap((job) => Object.values(job.reasoning?.objections || {}))
    .filter((issue) => issue.severity === 'critical' && issue.status !== 'RESOLVED')
  const questions = state.scholarship.memory.filter(
    (item) => item.kind === 'open_question' && !['resolved', 'superseded'].includes(item.status),
  )
  const proposals = jobs
    .flatMap((job) => job.tasks)
    .filter((task) => ['awaiting_approval', 'disputed'].includes(task.status))
  const events = byTime(jobs.flatMap((job) => job.activity))
    .reverse()
    .slice(0, 5)
  return (
    <div className="workspace-page">
      <h1>{state.project.name}</h1>
      <div className="overview-grid">
        <section>
          <h2>Inquiry</h2>
          <p>
            {inquiries.filter(activeRun).length} active ·{' '}
            {inquiries.filter((job) => job.status === 'completed').length} completed
          </p>
          <ul className="workspace-list">
            {inquiries.slice(0, 5).map((job) => (
              <li key={job.id}>
                <Button variant="ghost" onClick={() => select(job.id)}>
                  {job.prompt}
                </Button>
                <span>{label(job.status)}</span>
              </li>
            ))}
          </ul>
          {!inquiries.length && <p>Start an inquiry to discuss a question with the agents.</p>}
        </section>
        <section>
          <h2>Manuscript</h2>
          <p>
            {state.paper.title} · Version {state.paper.number}
          </p>
          <p>{proposals.length} proposals awaiting review or resolution</p>
          <Button variant="secondary" onClick={() => open('documents')}>
            Open manuscript
          </Button>
        </section>
        <section>
          <h2>Research decisions</h2>
          {decisions.length ? (
            <ul>
              {decisions.map((item) => (
                <li key={item.id}>
                  {item.proposal} · {item.acceptance}
                </li>
              ))}
            </ul>
          ) : (
            <p>No decisions proposed yet.</p>
          )}
        </section>
        <section>
          <h2>Open questions and objections</h2>
          <ul>
            {questions.slice(-4).map((item) => (
              <li key={item.id}>{item.text}</li>
            ))}
            {critical.slice(0, 4).map((item) => (
              <li key={item.id}>Critical · {item.description}</li>
            ))}
          </ul>
          {!questions.length && !critical.length && (
            <p>No open research questions or critical objections recorded.</p>
          )}
        </section>
        <section>
          <h2>Sources</h2>
          <p>{state.sources.length} sources in this project</p>
          <Button variant="secondary" onClick={() => open('sources')}>
            Open sources
          </Button>
        </section>
        <section>
          <h2>Recent activity</h2>
          {events.length ? (
            <ul>
              {events.map((event) => (
                <li key={event.id}>
                  {event.message} · {stamp(event.at)}
                </li>
              ))}
            </ul>
          ) : (
            <p>No activity yet.</p>
          )}
        </section>
      </div>
    </div>
  )
}

function AgentEditor({
  agent,
  state,
  save,
}: {
  agent: InquiryAgent
  state: Snapshot
  save: (body: unknown) => Promise<unknown>
}) {
  const [provider, setProvider] = useState(agent.provider)
  const [model, setModel] = useState(agent.model)
  const [enabled, setEnabled] = useState(agent.enabled !== false)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  const options = [
    ...new Set(
      Object.values(state.workspace_settings?.agents ?? {})
        .filter((item) => item.provider === provider)
        .map((item) => item.model),
    ),
  ]
  async function submit(event: FormEvent) {
    event.preventDefault()
    setSaving(true)
    setSaved(false)
    try {
      setSaved(
        Boolean(await save({ agents: { [agent.id]: { provider, model: model.trim(), enabled } } })),
      )
    } finally {
      setSaving(false)
    }
  }
  return (
    <section className="workspace-section">
      <h2>{agent.name}</h2>
      <ul>
        {agent.responsibilities.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      <p>Allowed tools · {agent.tools?.map(label).join(', ') || 'None'}</p>
      {agent.id === 'planner' ? (
        <p>Runs as a deterministic scheduler.</p>
      ) : (
        <form className="workspace-form" onSubmit={submit} onChange={() => setSaved(false)}>
          <label>
            Provider
            <select
              value={provider}
              onChange={(event) => {
                setProvider(event.target.value)
                setModel(event.target.value === agent.provider ? agent.model : '')
              }}
            >
              {state.providers.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.id === 'groq' ? 'Groq' : 'OpenRouter'}
                </option>
              ))}
            </select>
          </label>
          <label>
            Configured model ID
            <Input
              value={model}
              onChange={(event) => setModel(event.target.value)}
              required
              maxLength={150}
              list={`model-options-${agent.id}`}
            />
            <datalist id={`model-options-${agent.id}`}>
              {options.map((item) => (
                <option key={item} value={item} />
              ))}
            </datalist>
          </label>
          {!['synthesis', 'documentation'].includes(agent.id) && (
            <label className="check-line">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(event) => setEnabled(event.target.checked)}
              />
              Available in new discussions
            </label>
          )}
          <div>
            <Button size="sm" type="submit" disabled={saving}>
              {saving ? 'Saving…' : 'Save agent'}
            </Button>
            {saved && (
              <span className="hint" role="status">
                {' '}
                Saved for new discussions
              </span>
            )}
          </div>
        </form>
      )}
    </section>
  )
}

export function AgentsPage({
  state,
  save,
}: {
  state: Snapshot
  save: (data: unknown) => Promise<unknown>
}) {
  return (
    <div className="workspace-page">
      <h1>Agents</h1>
      <p>
        Choose a provider and enter an available model ID. Saved settings apply to new requests.
      </p>
      <ProviderHealth state={state} />
      {state.workspace_settings?.error && <p role="alert">{state.workspace_settings.error}</p>}
      {Object.values(state.workspace_settings?.agents || {}).map((agent) => (
        <AgentEditor
          key={`${agent.id}:${agent.provider}:${agent.model}:${agent.enabled}`}
          agent={agent}
          state={state}
          save={save}
        />
      ))}
    </div>
  )
}

const limitLabels: Record<string, string> = {
  call_limit: 'Provider attempts',
  contribution_limit: 'Agent contributions',
  timeout_seconds: 'Duration in seconds',
  retry_limit: 'Attempts per provider route',
  repeat_limit: 'Repeated exchanges',
  context_limit: 'Context size in characters',
}

export function SettingsPage({
  state,
  save,
}: {
  state: Snapshot
  save: (data: unknown) => Promise<unknown>
}) {
  const limits = state.workspace_settings?.limits
  const [status, setStatus] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    setStatus('Saving…')
    const result = await save({
      limits: Object.fromEntries(
        Object.keys(limits || {}).map((key) => [key, Number(fields.get(key))]),
      ),
    })
    setStatus(result ? 'Saved for new discussions.' : 'Settings could not be saved.')
  }
  return (
    <div className="workspace-page">
      <h1>Settings</h1>
      <ProviderHealth state={state} />
      <h2>Discussion limits</h2>
      {state.workspace_settings?.error && <p role="alert">{state.workspace_settings.error}</p>}
      {limits && (
        <form className="workspace-form" onSubmit={submit}>
          {Object.entries(limits).map(([key, item]) => (
            <label key={key}>
              {limitLabels[key] || label(key)}
              <Input
                name={key}
                type="number"
                defaultValue={item.value}
                min={item.min}
                max={item.max}
                required
              />
            </label>
          ))}
          <div>
            <Button type="submit">Save limits</Button> <span role="status">{status}</span>
          </div>
        </form>
      )}
    </div>
  )
}

export function pendingProviderCalls(job: Job): Activity[] {
  if (job.status !== 'running') return []
  const settled = new Set(
    job.activity.flatMap((event) => (event.attempt_id ? [event.attempt_id] : [])),
  )
  return job.activity.filter(
    (event) =>
      event.kind === 'provider' &&
      event.execution_revision === job.revision &&
      event.execution_revision !== undefined &&
      !settled.has(event.id),
  )
}

export function RunInspector({
  job,
  action,
}: {
  job?: Job
  action: (job: Job, name: string) => void
}) {
  if (!job)
    return <p className="panel-empty">Start an inquiry to see its participants and progress.</p>
  const convergence = job.inquiry?.convergence
  const objections = Object.values(job.reasoning?.objections || {})
  const open = objections.filter((issue) => issue.status !== 'RESOLVED')
  const critical = open.filter((issue) => issue.severity === 'critical')
  const failed = Object.keys(job.inquiry?.failures || {})
  const inFlight = pendingProviderCalls(job)
  const agents = Object.values(job.agents || {}).filter(
    (agent) => agent.participation !== 'available',
  )
  const evidence = convergence?.missing_evidence || job.checkpoint?.missing_evidence || []
  const round = job.inquiry?.round_number
  const contributionCount =
    round === undefined
      ? job.contributions
      : job.turns.filter((turn) => turn.inquiry_round === round && turn.role !== 'researcher')
          .length
  return (
    <section className="run-inspector">
      <h2>Discussion progress</h2>
      <p>
        {label(job.status)}
        {activeRun(job) && job.phase ? ` · ${label(job.phase)}` : ''}
      </p>
      <div className="run-controls">
        {activeRun(job) && (
          <>
            <Button variant="secondary" size="sm" onClick={() => action(job, 'pause')}>
              Pause
            </Button>
            <Button variant="ghost" size="sm" onClick={() => action(job, 'stop')}>
              Stop
            </Button>
          </>
        )}
        {['paused', 'interrupted', 'awaiting_input', 'failed'].includes(job.status) && (
          <Button variant="secondary" size="sm" onClick={() => action(job, 'continue_pending')}>
            Resume
          </Button>
        )}
        {job.inquiry && !['completed', 'stopped'].includes(job.status) && (
          <Button variant="ghost" size="sm" onClick={() => action(job, 'conclude')}>
            Synthesize
          </Button>
        )}
      </div>
      <p className="hint" role="status">
        {job.summary}
      </p>
      <dl>
        <dt>Provider attempts</dt>
        <dd>
          {job.calls} / {job.call_limit || 40}
        </dd>
        <dt>Agent contributions</dt>
        <dd>
          {contributionCount}
          {job.contribution_limit ? ` / ${job.contribution_limit} per round` : ''}
        </dd>
        <dt>Objections</dt>
        <dd>
          {open.length} open · {objections.length - open.length} addressed
        </dd>
        {convergence && (
          <>
            <dt>Outcome</dt>
            <dd>{label(convergence.outcome)}</dd>
          </>
        )}
      </dl>
      {critical.map((issue) => (
        <p key={issue.id}>
          <strong>Critical · </strong>
          {issue.description}
        </p>
      ))}
      {!!evidence.length && (
        <details>
          <summary>Remaining evidence requirements</summary>
          <ul>
            {evidence.map((gap, index) => (
              <li key={index}>{gap}</li>
            ))}
          </ul>
        </details>
      )}
      {!!agents.length && (
        <details open>
          <summary>Participants</summary>
          <ul className="workspace-list">
            {agents.map((agent) => {
              const last = [...job.turns].reverse().find((turn) => turn.agent_id === agent.id)
              const call = inFlight.find((event) => event.agent_id === agent.id)
              const status =
                agent.participation === 'excluded'
                  ? 'Excluded'
                  : call
                    ? 'Calling provider'
                    : failed.some((key) => key.startsWith(agent.id + ':'))
                      ? 'Turn unavailable'
                      : activeRun(job)
                        ? 'Waiting'
                        : 'Inactive'
              return (
                <li key={agent.id}>
                  <strong>{agent.name}</strong>
                  <span>{status}</span>
                  {agent.id !== 'planner' && (
                    <span>
                      {call?.provider || last?.provider || agent.provider} /{' '}
                      {call?.model || last?.model || agent.model}
                    </span>
                  )}
                  {last && (
                    <a href={`#chat-turn-${last.id}`}>Last contribution · {stamp(last.at)}</a>
                  )}
                </li>
              )
            })}
          </ul>
        </details>
      )}
      {job.selection && (
        <details>
          <summary>Manuscript passage for this discussion</summary>
          <Markdown text={job.selection.text} />
        </details>
      )}
    </section>
  )
}
