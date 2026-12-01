import { ProtocolStatus } from './ProtocolStatus'
import { useState, type ReactNode } from 'react'
import { useUserDialog } from '@/hooks/useUserDialog'
import { Button } from './ui/button'
import { Markdown } from './Markdown'
import { byTime, label, stamp } from '@/lib/api'
import type { Activity, Job, Task } from '@/types'

export type Mutate = (path: string, body: unknown) => Promise<unknown>
export function Action({
  children,
  onAction,
  disabled = false,
}: {
  children: ReactNode
  onAction: () => unknown | Promise<unknown>
  disabled?: boolean
}) {
  const [pending, setPending] = useState(false)
  return (
    <Button
      size="sm"
      variant="secondary"
      disabled={disabled || pending}
      onClick={async () => {
        setPending(true)
        try {
          await onAction()
        } finally {
          setPending(false)
        }
      }}
    >
      {children}
    </Button>
  )
}
export function DecisionSection({
  title,
  text,
  kind,
  markdown = false,
}: {
  title: string
  text?: string
  kind: string
  markdown?: boolean
}) {
  return (
    <section className={`decision-section decision-${kind}`}>
      <h3 className="decision-label">{title}</h3>
      <div className="decision-body">{markdown ? <Markdown text={text || ''} /> : text}</div>
    </section>
  )
}
export function LegacyDecision({ job, task, mutate }: { job: Job; task: Task; mutate: Mutate }) {
  if (
    !['awaiting_approval', 'disputed', 'waiting', 'blocked', 'needs_input', 'inquiry'].includes(
      task.status,
    )
  )
    return null
  const reason = task.reason || task.finding?.finding
  return (
    <div className={`card ${task.status === 'disputed' ? 'warning' : ''}`}>
      <strong>
        {label(task.status).toUpperCase()} · {task.instruction}
      </strong>
      {reason && (
        <DecisionSection
          title={task.status === 'inquiry' ? 'Finding' : 'Review concerns'}
          text={reason}
          kind="review"
        />
      )}
      {task.proposal && (
        <>
          <DecisionSection title="Proposed text" text={task.proposal.text} kind="proposed" />
          {task.review && (
            <DecisionSection title="Review" text={task.review.rationale} kind="review" />
          )}
        </>
      )}
      {task.audit && (
        <DecisionSection title="Source review" text={task.audit.rationale} kind="audit" />
      )}
      {task.proposal && ['awaiting_approval', 'disputed'].includes(task.status) && (
        <div className="decision-actions">
          {['allow', 'reject'].map((choice) => (
            <Action
              key={choice}
              disabled={['queued', 'running'].includes(job.status)}
              onAction={() => mutate('/api/decide', { job_id: job.id, task_id: task.id, choice })}
            >
              {choice === 'allow' ? 'Allow' : 'Reject'}
            </Action>
          ))}
        </div>
      )}
    </div>
  )
}
export function LegacyActivity({
  jobs,
  events,
  mutate,
}: {
  jobs: Job[]
  events: Activity[]
  mutate: Mutate
}) {
  return (
    <>
      {byTime(jobs)
        .reverse()
        .map((job) => (
          <section className="activity-run" data-job-id={job.id} key={job.id}>
            <div className="card">
              <strong>Your request · {label(job.status)}</strong>
              <span className="stamp">{stamp(job.at)}</span>
              <p>{job.prompt}</p>
              {job.summary && <p>{job.summary}</p>}
            </div>
            {job.status === 'error' && (
              <div className="card error">
                <strong>Run failed</strong>
                <p>{job.error}</p>
              </div>
            )}
            {(job.tasks || []).map((task) => (
              <LegacyDecision key={task.id} job={job} task={task} mutate={mutate} />
            ))}
            {byTime(events.filter((event) => event.job_id === job.id)).map((event) => (
              <div className="card activity-event" data-event-id={event.id} key={event.id}>
                <strong>
                  {event.role} · {event.message}
                </strong>
                <span className="stamp">{stamp(event.at)}</span>
                {!!event.detail && <p>{JSON.stringify(event.detail)}</p>}
              </div>
            ))}
          </section>
        ))}
    </>
  )
}
export function Proposal({
  job,
  task,
  mutate,
  inspect,
}: {
  job: Job
  task: Task
  mutate: Mutate
  inspect: (source: string, prefix?: string) => Promise<void>
}) {
  const { requestInput, dialog } = useUserDialog(job.id)
  const overrideEligible = () => {
    if (task.status !== 'disputed') return false
    if (task.routing) return task.override_ready
    const text = task.proposal?.text || ''
    const body = text.replace(/^\s{0,3}#{1,6}\s+.*$/gm, '').trim()
    const votes = task.consensus?.votes || []
    const panelIds = (job.panel || []).map((member) => member.id).filter(Boolean)
    return (
      task.status === 'disputed' &&
      ['append', 'replace_block', 'replace_section'].includes(task.operation || '') &&
      !!body &&
      !!task.consensus?.fingerprint &&
      !!task.audit &&
      votes.length === panelIds.length &&
      new Set(votes.map((vote) => vote.participant)).size === panelIds.length &&
      !task.issues?.some((issue) => issue.status === 'open' && issue.origin !== 'participant') &&
      !task.audit?.unsupported_claims?.length &&
      !task.audit?.objections?.length &&
      !task.audit?.diagnostics?.length
    )
  }
  async function decide(choice: string) {
    let rationale = ''
    if (choice === 'revise') {
      rationale =
        (await requestInput({
          title: 'Request revision',
          description: 'Tell the writer what should change in this proposal.',
          label: 'Revision instructions',
          multiline: true,
          maxLength: 12000,
          confirmLabel: 'Request revision',
        })) || ''
      if (!rationale.trim()) return
    }
    if (choice === 'override') {
      rationale =
        (await requestInput({
          title: 'Proceed despite disagreement?',
          description:
            'Your reason and the outstanding objections will be recorded with the saved version.',
          label: 'Your reason',
          multiline: true,
          maxLength: 2000,
          confirmLabel: 'Proceed with edit',
        })) || ''
      if (!rationale.trim()) return
    }
    await mutate(`/api/sessions/${job.id}/decide`, {
      task_id: task.id,
      choice,
      rationale,
      ...(task.candidate_id || choice === 'override'
        ? { fingerprint: task.candidate_id || task.consensus?.fingerprint }
        : {}),
    })
  }
  const disabled = ['queued', 'running'].includes(job.status)
  return (
    <div className="card" data-task-id={task.id}>
      {dialog}
      {(task.base_section?.heading || task.heading) && (
        <p>Target section: {task.base_section?.heading || task.heading}</p>
      )}
      <strong>{task.instruction}</strong>
      <p>{label(task.status)}</p>
      <ProtocolStatus task={task} />
      {task.proposal && !task.routing && !task.consensus && task.status === 'awaiting_approval' && (
        <p>This proposal needs a fresh unanimous review. Choose Request revision.</p>
      )}
      {task.consensus && (
        <section className="consensus-status" aria-label="Agent agreement">
          <strong>
            {task.consensus.votes.filter((vote) => vote.approve).length}/{job.panel.length} agents
            approve · Draft round {task.consensus.round}
          </strong>
          <p>
            {task.status === 'committed'
              ? 'Saved with unanimous approval.'
              : task.approval_ready
                ? 'Everyone agrees. Ready to save.'
                : 'Awaiting agreement on the current version. The paper has not changed.'}
          </p>
          {job.panel.map((participant) => {
            const vote = task.consensus!.votes.find((item) => item.participant === participant.id)
            return (
              <details key={participant.id}>
                <summary>
                  {participant.perspective}:{' '}
                  {vote ? (vote.approve ? 'Approved' : 'Changes requested') : 'Awaiting vote'}
                </summary>
                {vote && (
                  <>
                    <p>{vote.rationale}</p>
                    {vote.objections.map((text, i) => (
                      <p key={i}>{text}</p>
                    ))}
                  </>
                )}
              </details>
            )
          })}
        </section>
      )}
      {task.reason && (
        <DecisionSection
          title={task.status === 'committed' ? 'Original review concerns' : 'Review concerns'}
          text={task.reason}
          kind="review"
        />
      )}
      {task.researcher_override && (
        <div className="card warning" role="status">
          <strong>Saved by your decision despite agent disagreement</strong>
          <p>{task.researcher_override.rationale}</p>
        </div>
      )}
      {task.proposal && (
        <>
          <details>
            <summary>Before</summary>
            <pre className="diff-before">{task.before || '(empty section)'}</pre>
          </details>
          <DecisionSection
            title={task.status === 'committed' ? 'Approved text' : 'Proposed text — not saved'}
            text={task.proposal.text}
            kind="proposed"
            markdown
          />
          {task.proposal.related_patches?.map((patch) => (
            <DecisionSection
              key={patch.block_id}
              title={patch.heading}
              text={patch.text}
              kind="proposed"
              markdown
            />
          ))}
          {task.diff && (
            <details>
              <summary>Line-by-line diff</summary>
              <pre>{task.diff}</pre>
            </details>
          )}
          {task.review && (
            <DecisionSection title="Review" text={task.review.rationale} kind="review" />
          )}
          {task.audit && (
            <DecisionSection title="Source review" text={task.audit.rationale} kind="audit" />
          )}
          {[task.proposal, ...(task.proposal.related_patches || [])]
            .flatMap((p) => (Array.isArray(p.claims) ? p.claims : []))
            .flatMap((claim, i) =>
              (Array.isArray(claim?.citations) ? claim.citations : [])
                .filter((c) => c && typeof c.source_id === 'string')
                .map((citation, j) => (
                  <Action
                    key={`${i}-${j}`}
                    disabled={disabled}
                    onAction={() =>
                      inspect(
                        citation.source_id,
                        `Claim: ${claim.text}\n\nQuoted passage: ${citation.quote}\n\nFull source:\n`,
                      )
                    }
                  >
                    Inspect source passage
                  </Action>
                )),
            )}
        </>
      )}
      {['awaiting_approval', 'disputed', 'blocked', 'needs_input'].includes(task.status) && (
        <div className="decision-actions">
          {task.approval_ready && task.status === 'awaiting_approval' && (
            <Action disabled={disabled} onAction={() => decide('allow')}>
              Allow
            </Action>
          )}
          <Action disabled={disabled} onAction={() => decide('revise')}>
            Request revision
          </Action>
          {overrideEligible() && (
            <Action disabled={disabled} onAction={() => decide('override')}>
              Proceed despite disagreement
            </Action>
          )}
          <Action disabled={disabled} onAction={() => decide('reject')}>
            Reject
          </Action>
        </div>
      )}
    </div>
  )
}
