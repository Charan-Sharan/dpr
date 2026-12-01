import { ProtocolStatus } from './ProtocolStatus'
import { useEffect, useRef } from 'react'
import { Button } from './ui/button'
import { Markdown } from './Markdown'
import { stamp } from '@/lib/api'
import type { Job } from '@/types'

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
}: {
  sessions: Job[]
  write: (job: Job) => void
  remove: (id: string) => void
}) {
  const scroll = useRef<HTMLDivElement>(null)
  const follow = useRef(true)
  const count = sessions.reduce((total, job) => total + job.turns.length + 1, 0)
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
      {sessions.map((job) => (
        <section key={job.id} className="chat-session">
          <div className="chat-message chat-researcher">
            <strong>You</strong>
            <span className="stamp">{stamp(job.at)}</span>
            <Markdown text={job.prompt} />
          </div>
          {job.turns.filter((turn) => turn.role === 'researcher' && !turn.ignored).map((turn) => (
              <div
                key={turn.id}
                className="chat-message chat-researcher"
              >
                <strong>You</strong>
                <span className="stamp">{stamp(turn.at)}</span>
                <Markdown text={turn.text} />
              </div>
            ))}
          {!!job.turns.filter((turn) => turn.role !== 'researcher' && !turn.ignored).length && (
            <details className="chat-transcript">
              <summary>
                Full discussion ({job.turns.filter((turn) => turn.role !== 'researcher' && !turn.ignored).length} agent turns)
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
                {job.answer_task?.routing ? (job.answer_task?.status === 'delivered' ? 'Research answer' : 'Researcher input needed') : job.answer_task?.status === 'agreed' && job.answer_task.approval_ready
                  ? 'Agreed answer · researcher judgment required'
                  : job.answer_task?.status === 'agreed'
                    ? 'Earlier agreement · document or evidence changed'
                    : 'Discussion checkpoint · agreement pending'}
              </strong>
              <Markdown text={job.checkpoint.summary} />
              {!!(
                job.checkpoint.disagreements?.length ||
                job.checkpoint.missing_evidence?.length ||
                job.checkpoint.choices?.length
              ) && (
                <details>
                  <summary>Review concerns and next steps</summary>
                  {job.checkpoint.disagreements?.map((text, i) => <p key={`d-${i}`}>{text}</p>)}
                  {job.checkpoint.missing_evidence?.map((text, i) => <p key={`m-${i}`}>Needed: {text}</p>)}
                  {job.checkpoint.choices?.map((text, i) => <p key={`c-${i}`}>{text}</p>)}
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
