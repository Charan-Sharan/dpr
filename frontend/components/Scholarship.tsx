import { ProtocolStatus } from './ProtocolStatus'
import { useState } from 'react'
import { useUserDialog } from '@/hooks/useUserDialog'
import { Tabs, TabsList, TabsTrigger, TabsContent } from './ui/tabs'
import { Action, Proposal, type Mutate } from './Activity'
import { Markdown } from './Markdown'
import { byTime, label, stamp } from '@/lib/api'
import type { Job, Snapshot } from '@/types'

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

export function Scholarship({
  state,
  mutate,
  inspect,
  openPanel,
  remove,
  tabOverride,
}: {
  state: Snapshot
  remove: (id: string) => void
  mutate: Mutate
  inspect: (id: string, prefix?: string) => Promise<void>
  openPanel: (job: Job) => void
  tabOverride?: 'memory' | 'activity'
}) {
  const [selectedTab, setTab] = useState('discussion')
  const tab = tabOverride || selectedTab
  const { requestInput, dialog } = useUserDialog(state.project.id)
  const { sessions, memory } = state.scholarship
  const sessionAction = (job: Job, action: string, text = '', extra = {}) =>
    mutate(`/api/sessions/${job.id}/${action}`, { text, ...extra })
  const contribute = async (
    job: Job,
    action: string,
    reply_to?: string,
    recipient_agent_id?: string,
    message_type?: string,
  ) => {
    const nextRound = ['continue', 'redirect'].includes(action)
    const title =
      action === 'redirect'
        ? 'Redirect discussion'
        : action === 'continue'
          ? 'Continue request'
          : action === 'inject'
            ? 'Inject context'
            : reply_to
              ? 'Challenge / reply'
              : 'Reply'
    const studyRecord = action === 'study_record'
    const text = await requestInput({
      title: studyRecord
        ? 'Add a study record'
        : recipient_agent_id
          ? `${message_type === 'REQUEST_EVIDENCE' ? 'Request evidence from' : 'Address'} ${job.agents?.[recipient_agent_id]?.name}`
          : title,
      description: studyRecord
        ? 'Save your observation as project evidence and review the request again.'
        : nextRound
          ? 'Set the objective for the next round.'
          : action === 'inject'
            ? 'Add information the participants should consider.'
            : 'Share your contribution or respond to an argument.',
      label: studyRecord
        ? 'Observation and provenance'
        : nextRound
          ? 'Next objective'
          : action === 'inject'
            ? 'Context'
            : 'Your reply',
      multiline: true,
      maxLength: 12000,
      confirmLabel: studyRecord
        ? 'Save record and review'
        : action === 'redirect'
          ? 'Redirect'
          : action === 'continue'
            ? 'Continue'
            : action === 'inject'
              ? 'Add context'
              : 'Send reply',
    })
    if (text !== null)
      return sessionAction(job, action, text, { reply_to, recipient_agent_id, message_type })
  }
  return (
    <Tabs value={tab} onValueChange={setTab} id="scholarshipPanel">
      {dialog}
      <TabsList className="session-tabs" aria-label="Scholarship views" hidden={!!tabOverride}>
        {['discussion', 'decisions', 'memory', 'activity'].map((value) => (
          <TabsTrigger key={value} value={value} data-tab={value}>
            {value[0].toUpperCase() + value.slice(1)}
          </TabsTrigger>
        ))}
      </TabsList>
      <TabsContent value={tab} id="scholarshipContent" key={tab}>
        {tab === 'memory' ? (
          <>
            {[...memory].reverse().map((item) => (
              <div className="card" key={item.id}>
                <strong>
                  {label(item.kind)} · {item.status}
                </strong>
                <p>{item.text}</p>
                <p className="hint">
                  {item.authority} ·{' '}
                  {item.stale ? 'Document changed; recheck' : 'Recorded against current document'}
                </p>
                {item.turn_id && (
                  <Action
                    onAction={() => {
                      setTab('discussion')
                      requestAnimationFrame(() =>
                        document
                          .querySelector(`[data-turn-id="${CSS.escape(item.turn_id!)}"]`)
                          ?.scrollIntoView({ block: 'center' }),
                      )
                    }}
                  >
                    View originating discussion
                  </Action>
                )}
                {item.evidence_status && (
                  <p className="hint">Evidence: {label(item.evidence_status)}</p>
                )}
                {(item.citations || []).map((citation, i) => (
                  <Action
                    key={i}
                    onAction={() =>
                      inspect(citation.source_id, `${citation.quote}\n\nFull source:\n`)
                    }
                  >
                    Inspect quotation
                  </Action>
                ))}
                <Action
                  onAction={async () => {
                    const text = await requestInput({
                      title: 'Correct memory entry',
                      description:
                        'Update this working note. Its correction history will be retained.',
                      label: 'Memory entry',
                      defaultValue: item.text,
                      multiline: true,
                      maxLength: 12000,
                      confirmLabel: 'Save correction',
                    })
                    if (text !== null)
                      return mutate('/api/memory', { id: item.id, action: 'correct', text })
                  }}
                >
                  Correct
                </Action>
                <Action
                  onAction={() =>
                    mutate('/api/memory', {
                      id: item.id,
                      action: item.status === 'resolved' ? 'reopen' : 'resolve',
                      text: '',
                    })
                  }
                >
                  {item.status === 'resolved' ? 'Reopen' : 'Resolve'}
                </Action>
                {!!item.history.length && (
                  <details>
                    <summary>Correction history</summary>
                    {item.history.map((entry, i) => (
                      <p key={i}>
                        {entry.action}: {entry.text}
                      </p>
                    ))}
                  </details>
                )}
              </div>
            ))}
            {!memory.length && (
              <p>Assumptions, alternatives, questions, and your decisions will appear here.</p>
            )}
          </>
        ) : (
          <>
            {byTime(sessions)
              .reverse()
              .map((job) => (
                <section className="activity-run" data-session-id={job.id} key={job.id}>
                  <div className="card">
                    <strong>{job.prompt}</strong>
                    <Action onAction={() => remove(job.id)}>Delete chat</Action>
                    <span className="stamp">{stamp(job.at)}</span>
                    <p>
                      {label(job.status)} · Round {job.round}
                    </p>
                    {job.status === 'running' && job.policy && job.policy !== 'legacy' ? (
                      <p>{label(job.phase || 'preparing request')}</p>
                    ) : job.status === 'running' && job.current_speaker ? (
                      <p>
                        {job.current_speaker}{' '}
                        {job.phase === 'final_approval'
                          ? 'is checking the final wording.'
                          : job.phase === 'reviewing_passages'
                            ? 'is reviewing a passage of the paper.'
                            : 'is working on the shared draft.'}
                      </p>
                    ) : (
                      <p>{sessionSummary(job)}</p>
                    )}
                    <details>
                      <summary>Run details</summary>
                      {job.phase && <p>{label(job.phase)}</p>}
                      {job.mode === 'revise' &&
                        job.tasks.some((t) => t.operation !== 'inquiry') && (
                          <p>
                            {
                              job.tasks.filter((t) =>
                                ['committed', 'rejected', 'superseded'].includes(t.status),
                              ).length
                            }
                            /{job.tasks.filter((t) => t.operation !== 'inquiry').length} editing
                            tasks resolved
                          </p>
                        )}
                      {job.mode === 'review' && (
                        <p>{job.coverage?.length || 0} sections reviewed</p>
                      )}
                      <p>
                        {job.contributions} contributions · {job.calls}/{job.call_limit || 40}{' '}
                        provider attempts
                      </p>
                    </details>
                    {tab === 'discussion' && (
                      <>
                        {['queued', 'running'].includes(job.status) && (
                          <>
                            <Action onAction={() => sessionAction(job, 'pause')}>Pause</Action>
                            <Action onAction={() => sessionAction(job, 'hand')}>Take a turn</Action>
                            <Action onAction={() => sessionAction(job, 'stop')}>Stop</Action>
                          </>
                        )}
                        {['paused', 'interrupted', 'failed', 'awaiting_input'].includes(
                          job.status,
                        ) && (
                          <Action onAction={() => sessionAction(job, 'continue_pending')}>
                            Continue pending work
                          </Action>
                        )}
                        {job.status === 'paused' && job.calls < (job.call_limit || 40) && (
                          <Action onAction={() => sessionAction(job, 'resume')}>Resume</Action>
                        )}
                        <details>
                          <summary>Discussion controls</summary>
                          {(job.status !== 'completed' || job.inquiry) && (
                            <>
                              <Action onAction={() => contribute(job, 'turn')}>Reply</Action>
                              {job.policy && job.policy !== 'legacy' && (
                                <Action onAction={() => contribute(job, 'study_record')}>
                                  Add study record
                                </Action>
                              )}
                              <Action onAction={() => contribute(job, 'inject')}>
                                Add context
                              </Action>
                            </>
                          )}
                          <Action onAction={() => contribute(job, 'redirect')}>Redirect</Action>
                          {job.inquiry && (
                            <>
                              {job.status !== 'completed' && (
                                <Action onAction={() => sessionAction(job, 'conclude')}>
                                  Conclude and summarize
                                </Action>
                              )}
                              <details>
                                <summary>Address or remove a participant</summary>
                                {Object.values(job.agents || {})
                                  .filter(
                                    (agent) =>
                                      agent.participation !== 'excluded' &&
                                      !['planner', 'synthesis', 'documentation'].includes(agent.id),
                                  )
                                  .map((agent) => (
                                    <div key={agent.id}>
                                      <Action
                                        onAction={() =>
                                          contribute(job, 'turn', undefined, agent.id, 'QUESTION')
                                        }
                                      >
                                        Ask {agent.name}
                                      </Action>
                                      {agent.participation === 'selected' && (
                                        <Action
                                          onAction={() =>
                                            sessionAction(job, 'remove_agent', agent.id)
                                          }
                                        >
                                          Remove {agent.name}
                                        </Action>
                                      )}
                                    </div>
                                  ))}
                              </details>
                            </>
                          )}
                          <Action onAction={() => contribute(job, 'continue')}>
                            {job.status === 'completed'
                              ? 'Start follow-up'
                              : job.mode === 'revise'
                                ? 'Continue request'
                                : 'Continue round'}
                          </Action>
                        </details>
                        {job.tasks.some((t) =>
                          [
                            'awaiting_approval',
                            'disputed',
                            'needs_input',
                            'waiting',
                            'blocked',
                          ].includes(t.status),
                        ) && (
                          <>
                            {job.tasks
                              .filter((t) =>
                                [
                                  'awaiting_approval',
                                  'disputed',
                                  'needs_input',
                                  'waiting',
                                  'blocked',
                                ].includes(t.status),
                              )
                              .map((task) => (
                                <p key={task.id}>
                                  {task.instruction}: {task.reason || label(task.status)}
                                </p>
                              ))}
                            <Action onAction={() => setTab('decisions')}>
                              View decisions / required input
                            </Action>
                          </>
                        )}
                        {job.status === 'paused' && !job.inquiry && (
                          <>
                            <Action onAction={() => openPanel(job)}>Edit panel</Action>
                            <Action onAction={() => sessionAction(job, 'recommend_panel')}>
                              Recommend panel
                            </Action>
                          </>
                        )}
                        {job.checkpoint &&
                          !['queued', 'running', 'completed'].includes(job.status) && (
                            <Action onAction={() => sessionAction(job, 'finalize')}>
                              Mark reviewed
                            </Action>
                          )}
                        {job.inquiry ? (
                          <details>
                            <summary>Roles and models</summary>
                            <p>{label(job.inquiry.plan?.route || 'Planning')}</p>
                            {Object.values(job.agents || {})
                              .filter((agent) => agent.participation === 'selected')
                              .map((agent) => (
                                <div key={agent.id}>
                                  <strong>{agent.name}</strong>
                                  <p>{agent.responsibilities.join(' · ')}</p>
                                  {agent.id !== 'planner' && (
                                    <p>
                                      {job.actual_providers?.[agent.id] || agent.provider} /{' '}
                                      {job.actual_models?.[agent.id] || agent.model}
                                    </p>
                                  )}
                                </div>
                              ))}
                            {job.turns.some((turn) => turn.agent_id && turn.model) && (
                              <p className="hint">
                                {
                                  new Set(
                                    job.turns.flatMap((turn) =>
                                      turn.agent_id && turn.model
                                        ? [turn.model.replace(/:free$/, '')]
                                        : [],
                                    ),
                                  ).size
                                }{' '}
                                distinct model IDs used. Working agreement does not certify
                                scientific correctness.
                              </p>
                            )}
                            {Object.entries(job.inquiry.failures || {}).map(([stage, failure]) => (
                              <p key={stage}>
                                {label(stage)} · {failure}
                              </p>
                            ))}
                          </details>
                        ) : (
                          <details>
                            <summary>Participants and model diversity</summary>
                            {job.panel.map((member, i) => (
                              <p key={member.id || i}>
                                {member.perspective} ·{' '}
                                {job.actual_providers?.[member.id || ''] || member.provider} /{' '}
                                {job.actual_models?.[member.id || ''] || member.model}
                              </p>
                            ))}
                            <p className="hint">
                              {new Set(
                                job.panel.map((member) =>
                                  (job.actual_models?.[member.id || ''] || member.model).replace(
                                    /:free$/,
                                    '',
                                  ),
                                ),
                              ).size < job.panel.length
                                ? 'Reduced model diversity: participants share a model.'
                                : 'Different models can still share biases and errors.'}
                            </p>
                          </details>
                        )}
                      </>
                    )}
                  </div>
                  {tab === 'discussion' ? (
                    <>
                      {!!job.turns.length && (
                        <details>
                          <summary>Full discussion ({job.turns.length} turns)</summary>
                          {job.turns.map((turn) => (
                            <div className="card contribution" data-turn-id={turn.id} key={turn.id}>
                              <strong>
                                {turn.role}
                                {turn.ignored ? ' · repeated contribution' : ''}
                              </strong>
                              <span className="stamp">{stamp(turn.at)}</span>
                              <Markdown text={turn.text} />
                              {turn.model && (
                                <p className="hint">
                                  {turn.model}
                                  {turn.independent ? ' · independent initial assessment' : ''}
                                </p>
                              )}
                              {turn.reply_to && (
                                <p className="hint">
                                  In reply to{' '}
                                  {job.turns.find((other) => other.id === turn.reply_to)?.role ||
                                    turn.reply_to}
                                </p>
                              )}
                              <Action onAction={() => contribute(job, 'turn', turn.id)}>
                                {job.inquiry ? 'Reply' : 'Challenge / reply'}
                              </Action>
                              {job.inquiry && turn.role !== 'researcher' && (
                                <>
                                  <Action
                                    onAction={() =>
                                      contribute(job, 'turn', turn.id, undefined, 'CHALLENGE')
                                    }
                                  >
                                    Challenge this contribution
                                  </Action>
                                  <Action
                                    onAction={() =>
                                      contribute(
                                        job,
                                        'turn',
                                        turn.id,
                                        undefined,
                                        'REQUEST_EVIDENCE',
                                      )
                                    }
                                  >
                                    Request evidence
                                  </Action>
                                </>
                              )}
                            </div>
                          ))}
                        </details>
                      )}
                      {job.answer_task && <ProtocolStatus task={job.answer_task} compact />}
                      {job.reasoning && (
                        <details>
                          <summary>Reasoning record</summary>
                          {job.inquiry?.source_only && <p>Source-only analysis</p>}
                          {job.inquiry?.convergence && (
                            <>
                              <p>{label(job.inquiry.convergence.outcome)}</p>
                              <p>
                                {job.inquiry.convergence.unresolved.length} open ·{' '}
                                {job.inquiry.convergence.addressed.length} resolved objections
                              </p>
                              {job.inquiry.convergence.remaining_assumptions.map(
                                (assumption, index) => (
                                  <p key={index}>Assumption · {assumption}</p>
                                ),
                              )}
                            </>
                          )}
                          {Object.values(job.reasoning.claims).map((claim) => (
                            <p key={claim.id}>
                              <a href={`#chat-turn-${claim.message_id}`}>{label(claim.category)}</a>{' '}
                              · {claim.status} · {claim.content}
                            </p>
                          ))}
                          {Object.values(job.reasoning.objections).map((issue) => (
                            <div key={issue.id}>
                              <p>
                                <strong>{label(issue.status)}</strong> · {issue.severity} ·{' '}
                                {issue.description}
                              </p>
                              <p>Required resolution · {issue.required_resolution}</p>
                              {issue.reviews.map((review) => (
                                <p key={review.message_id}>
                                  {label(review.method)} · {review.justification}
                                </p>
                              ))}
                            </div>
                          ))}
                          {Object.values(job.reasoning.alternatives).map((item) => (
                            <div key={item.message_id}>
                              <p>Alternative · {item.content}</p>
                              {[...item.advantages, ...item.limitations].map((text, index) => (
                                <p key={index}>{text}</p>
                              ))}
                            </div>
                          ))}
                          {Object.values(job.reasoning.decisions).map((decision) => (
                            <div key={decision.id}>
                              <p>
                                Proposed decision · {decision.proposal} · {decision.acceptance}
                              </p>
                              {decision.uncertainty.map((text, index) => (
                                <p key={index}>{text}</p>
                              ))}
                              {!['running', 'queued'].includes(job.status) &&
                                decision.acceptance === 'pending' && (
                                  <>
                                    <Action
                                      onAction={() =>
                                        sessionAction(job, 'accept_decision', decision.id)
                                      }
                                    >
                                      Accept decision
                                    </Action>
                                    <Action
                                      onAction={() =>
                                        sessionAction(job, 'decline_decision', decision.id)
                                      }
                                    >
                                      Decline decision
                                    </Action>
                                  </>
                                )}
                            </div>
                          ))}
                        </details>
                      )}
                      {job.checkpoint && (
                        <div className="card checkpoint">
                          <strong>
                            {job.inquiry ? 'Discussion outcome' : 'Researcher checkpoint'}
                          </strong>
                          <Markdown text={job.checkpoint.summary || 'Review the discussion.'} />
                          {(['disagreements', 'missing_evidence', 'choices'] as const).some(
                            (key) => job.checkpoint?.[key]?.length,
                          ) && (
                            <details>
                              <summary>Review concerns and next steps</summary>
                              {(['disagreements', 'missing_evidence', 'choices'] as const).map(
                                (key) =>
                                  job.checkpoint?.[key]?.map((text, i) => (
                                    <p key={`${key}-${i}`}>
                                      {key === 'missing_evidence' ? 'Needed: ' : ''}
                                      {text}
                                    </p>
                                  )),
                              )}
                            </details>
                          )}
                        </div>
                      )}
                      {job.mode === 'review' && (
                        <p className="hint">
                          Reviewed sections: {(job.coverage || []).length}.{' '}
                          {job.review_version !== state.paper.id
                            ? 'Document changed; review is stale.'
                            : (job.coverage || []).length === state.paper.sections.length &&
                                job.synthesis_complete
                              ? 'All current sections covered, with cross-section synthesis.'
                              : 'Partial review: section coverage or cross-section synthesis remains unfinished.'}
                        </p>
                      )}
                    </>
                  ) : tab === 'decisions' ? (
                    job.tasks.map((task) => (
                      <Proposal
                        key={task.id}
                        job={job}
                        task={task}
                        mutate={mutate}
                        inspect={inspect}
                      />
                    ))
                  ) : (
                    [...job.activity]
                      .sort((a, b) => a.seq - b.seq)
                      .map((event) => (
                        <div className="card activity-event" key={event.id}>
                          <strong>
                            {event.seq} · {event.kind}
                          </strong>
                          <span className="stamp">{stamp(event.at)}</span>
                          <p>{event.message}</p>
                          <details>
                            <summary>Details</summary>
                            <pre>{JSON.stringify(event, null, 2)}</pre>
                          </details>
                        </div>
                      ))
                  )}
                </section>
              ))}
            {!sessions.length && (
              <p>
                Ask a research question, request a revision, or review your paper. Review proposed
                edits in Decisions.
              </p>
            )}
            {tab === 'activity' && state.jobs.some((job) => job.schema !== 2) && (
              <details>
                <summary>Legacy request history (read-only)</summary>
                {byTime(state.jobs.filter((job) => job.schema !== 2))
                  .reverse()
                  .map((job) => (
                    <p key={job.id}>
                      {job.prompt} · {job.status}
                    </p>
                  ))}
              </details>
            )}
          </>
        )}
      </TabsContent>
    </Tabs>
  )
}
