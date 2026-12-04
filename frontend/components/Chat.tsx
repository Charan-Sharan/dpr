import { ProtocolStatus } from './ProtocolStatus'
import { useEffect, useRef } from 'react'
import { Button } from './ui/button'
import { Markdown } from './Markdown'
import { label, stamp } from '@/lib/api'
import type { Job, Turn } from '@/types'

function sessionSummary(job: Job) {
  if (job.answer_task?.routing) return job.summary || job.status
  switch (job.answer_task?.status) {
    case 'agreed':
      return job.answer_task.approval_ready
        ? 'The agents agreed on this answer. The paper has not been changed.'
        : 'An earlier agreement is stale after a document or evidence change.'
    case 'disputed':
      return 'The agents did not reach agreement. Review the details or continue in Paper.'
    case 'needs_input':
      return 'The agents need your input before they can finish.'
    default:
      return job.summary || job.status
  }
}

export function Chat({
  sessions,
  write,
  remove,
  invite,
  compose,
  showMap,
}: {
  sessions: Job[]
  write: (job: Job) => void
  remove: (id: string) => void
  invite: (job: Job, role: string) => void
  compose?: (job: Job, turn?: Turn, kind?: 'QUESTION' | 'CHALLENGE' | 'REQUEST_EVIDENCE') => void
  showMap?: (job: Job) => void
}) {
  const scroll = useRef<HTMLDivElement>(null)
  const follow = useRef(true)
  const count = sessions.reduce(
    (total, job) => total + job.turns.length + (job.checkpoint ? 2 : 1),
    0,
  )
  useEffect(() => {
    if (follow.current && scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight
  }, [count])
  return (
    <div
      className="chat-scroll"
      ref={scroll}
      onScroll={() => {
        const node = scroll.current!
        follow.current = node.scrollHeight - node.scrollTop - node.clientHeight < 100
      }}
      aria-label="Project conversation"
    >
      <div className="chat-intro">
        <h1>Think it through together</h1>
        <p>
          Brainstorm with the panel. Your conversations and working notes carry into Paper mode.
        </p>
      </div>
      {!sessions.length && (
        <p className="empty-state">Start with a topic, a question, or an idea for your paper.</p>
      )}
      {sessions.map((job, index) => (
        <section key={job.id} className="chat-session" aria-label={`Discussion ${index + 1}`}>
          <div className="chat-message chat-researcher">
            <strong>You</strong>
            <span className="stamp">{stamp(job.at)}</span>
            <Markdown text={job.prompt} />
            {job.selection && (
              <details>
                <summary>Selected manuscript passage</summary>
                <Markdown text={job.selection.text} />
              </details>
            )}
            {job.inquiry && compose && (
              <Button variant="ghost" size="sm" onClick={() => compose(job)}>
                Reply in discussion
              </Button>
            )}
            {job.reasoning && showMap && (
              <Button variant="ghost" size="sm" onClick={() => showMap(job)}>
                Reasoning map
              </Button>
            )}
          </div>
          {job.inquiry && job.turns.length > 0 && (
            <details className="chat-transcript" open={index === sessions.length - 1}>
              <summary>Discussion ({job.turns.length} turns)</summary>
              {job.turns.map((turn) => {
                const parent = job.turns.find((item) => item.id === turn.reply_to)
                return (
                  <div className="chat-message" key={turn.id} id={`chat-turn-${turn.id}`}>
                    <strong>{turn.role === 'researcher' ? 'You' : turn.role}</strong>
                    <span className="stamp">
                      {[turn.message_type || turn.stage, turn.position]
                        .filter((value): value is string => !!value)
                        .map(label)
                        .join(' · ')}
                    </span>
                    {parent && (
                      <a className="hint" href={`#chat-turn-${parent.id}`}>
                        Reply to {parent.role}
                      </a>
                    )}
                    <Markdown text={turn.text} />
                    <details>
                      <summary>Contribution details</summary>
                      {turn.model && (
                        <p>
                          {turn.provider || 'Recorded model'} / {turn.model}
                        </p>
                      )}
                      {turn.independent && <p>Independent opening position</p>}
                      {!!(turn.claim_ids?.length || turn.target_claim_ids?.length) && (
                        <p>
                          Claims ·{' '}
                          {[...(turn.claim_ids || []), ...(turn.target_claim_ids || [])].join(', ')}
                        </p>
                      )}
                      {!!turn.objection_ids?.length && (
                        <p>Objections · {turn.objection_ids.join(', ')}</p>
                      )}
                    </details>
                    {!!turn.evidence_refs?.length && (
                      <details>
                        <summary>Evidence passages</summary>
                        {turn.evidence_refs.map((ref, index) => (
                          <blockquote key={index}>
                            {ref.quote} <small>{ref.passage_id}</small>
                          </blockquote>
                        ))}
                      </details>
                    )}
                    {compose && turn.role !== 'researcher' && (
                      <div className="turn-actions">
                        <Button variant="ghost" size="sm" onClick={() => compose(job, turn)}>
                          Reply
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => compose(job, turn, 'CHALLENGE')}
                        >
                          Challenge
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => compose(job, turn, 'REQUEST_EVIDENCE')}
                        >
                          Request evidence
                        </Button>
                      </div>
                    )}
                  </div>
                )
              })}
            </details>
          )}
          {!job.inquiry &&
            job.turns
              .filter((turn) => turn.role === 'researcher' && !turn.ignored)
              .map((turn) => (
                <div key={turn.id} className="chat-message chat-researcher">
                  <strong>You</strong>
                  <span className="stamp">{stamp(turn.at)}</span>
                  <Markdown text={turn.text} />
                </div>
              ))}
          {!job.inquiry &&
            !!job.turns.filter((turn) => turn.role !== 'researcher' && !turn.ignored).length && (
              <details className="chat-transcript">
                <summary>
                  Full discussion (
                  {job.turns.filter((turn) => turn.role !== 'researcher' && !turn.ignored).length}{' '}
                  agent turns)
                </summary>
                {job.turns
                  .filter((turn) => turn.role !== 'researcher' && !turn.ignored)
                  .map((turn) => (
                    <div key={turn.id} className="chat-message">
                      <strong>{turn.role}</strong>
                      <span className="stamp">{stamp(turn.at)}</span>
                      <Markdown text={turn.text} />
                    </div>
                  ))}
              </details>
            )}
          {job.checkpoint?.summary && (
            <div className="chat-message chat-summary">
              <strong>
                {job.inquiry
                  ? job.inquiry.plan?.roles.length === 1 && job.turns.at(-1)?.stage !== 'synthesis'
                    ? 'Research answer'
                    : 'Discussion synthesis'
                  : job.answer_task?.routing
                    ? job.answer_task?.status === 'delivered'
                      ? 'Research answer'
                      : 'Researcher input needed'
                    : job.answer_task?.status === 'agreed' && job.answer_task.approval_ready
                      ? 'Agreed answer · researcher judgment required'
                      : job.answer_task?.status === 'agreed'
                        ? 'Earlier agreement · document or evidence changed'
                        : 'Discussion checkpoint · agreement pending'}
              </strong>
              <Markdown text={job.checkpoint.summary} />
              {!!job.inquiry?.agreements?.length && (
                <details>
                  <summary>Working agreements</summary>
                  {job.inquiry.agreements.map((text, i) => (
                    <p key={i}>{text}</p>
                  ))}
                </details>
              )}
              {!!(
                job.checkpoint.disagreements?.length ||
                job.checkpoint.missing_evidence?.length ||
                job.checkpoint.choices?.length
              ) && (
                <details>
                  <summary>Review concerns and next steps</summary>
                  {job.checkpoint.disagreements?.map((text, i) => (
                    <p key={`d-${i}`}>{text}</p>
                  ))}
                  {job.checkpoint.missing_evidence?.map((text, i) => (
                    <p key={`m-${i}`}>Needed: {text}</p>
                  ))}
                  {job.checkpoint.choices?.map((text, i) => (
                    <p key={`c-${i}`}>{text}</p>
                  ))}
                </details>
              )}
            </div>
          )}
          {job.answer_task && <ProtocolStatus task={job.answer_task} compact />}
          {job.answer_task?.consensus && (
            <p>
              {job.answer_task.consensus.votes.filter((v) => v.approve).length}/{job.panel.length}{' '}
              participants approved the final answer.
            </p>
          )}
          <p className="hint">{sessionSummary(job)}</p>
          {job.inquiry?.convergence && (
            <p className="hint">Outcome · {label(job.inquiry.convergence.outcome)}</p>
          )}
          {job.inquiry &&
            job.agents &&
            ['completed', 'paused', 'awaiting_input', 'running'].includes(job.status) && (
              <details>
                <summary>Invite a participant</summary>
                <div className="discussion-invitations">
                  {Object.values(job.agents)
                    .filter(
                      (agent) =>
                        agent.participation !== 'selected' &&
                        !['synthesis', 'documentation', 'planner'].includes(agent.id),
                    )
                    .map((agent) => (
                      <Button
                        key={agent.id}
                        variant="secondary"
                        size="sm"
                        onClick={() => invite(job, agent.id)}
                      >
                        {agent.name}
                      </Button>
                    ))}
                </div>
              </details>
            )}
          <Button variant="ghost" size="sm" onClick={() => remove(job.id)}>
            Delete chat
          </Button>
          {job.mode === 'discuss' && (
            <Button variant="secondary" size="sm" onClick={() => write(job)}>
              Use discussion in Paper
            </Button>
          )}
        </section>
      ))}
    </div>
  )
}
