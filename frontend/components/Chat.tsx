import { useEffect, useRef } from 'react'
import { Button } from './ui/button'
import { Markdown } from './Markdown'
import { stamp } from '@/lib/api'
import type { Job } from '@/types'

export function Chat({ sessions, write }: { sessions: Job[]; write: (job: Job) => void }) {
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
          {job.turns
            .filter((turn) => !turn.ignored)
            .map((turn) => (
              <div
                key={turn.id}
                className={`chat-message ${turn.role === 'researcher' ? 'chat-researcher' : ''}`}
              >
                <strong>{turn.role === 'researcher' ? 'You' : turn.role}</strong>
                <span className="stamp">{stamp(turn.at)}</span>
                <Markdown text={turn.text} />
              </div>
            ))}
          {job.checkpoint?.summary && (
            <div className="chat-message chat-summary">
              <strong>Discussion summary</strong>
              <Markdown text={job.checkpoint.summary} />
              {!!job.checkpoint.disagreements?.length && (
                <p>Open disagreements: {job.checkpoint.disagreements.join('; ')}</p>
              )}
            </div>
          )}
          <p className="hint">{job.summary || job.status}</p>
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
