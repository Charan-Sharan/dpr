import type { Task } from '@/types'
import { Markdown } from './Markdown'
import { label } from '@/lib/api'

export function ProtocolStatus({ task, compact = false }: { task: Task; compact?: boolean }) {
  const content = (
    <section
      aria-label={task.routing ? 'Evidence and research review' : 'Evidence and sequential review'}
    >
      {task.routing && (
        <details>
          <summary>
            Level {task.routing.level} · {label(task.outcome || task.phase || task.status)}
          </summary>
          <p>{task.routing.rationale}</p>
          {task.validation && <p>Validation {task.validation}</p>}
          {task.review_history?.map((h, i) => (
            <details key={i}>
              <summary>Earlier draft {i + 1}</summary>
              <Markdown text={h.proposal.text} />
              {h.problems.map((p) => (
                <p key={p}>{p}</p>
              ))}
            </details>
          ))}
          {task.diagnostics?.map((d, i) => (
            <p key={i}>
              {d.claim} — {d.text}
            </p>
          ))}
          {Object.entries(task.reviews || {}).map(([role, report]) => (
            <section key={role}>
              <strong>{label(role)}</strong>
              <p>{report.summary}</p>
              <small>
                {report.provider} / {report.model}
              </small>
              {report.findings.map((f) => (
                <p key={f.id}>
                  {f.severity} · {f.location} — {f.description} {f.remedy}
                </p>
              ))}
            </section>
          ))}
        </details>
      )}
      {task.phase && (
        <p>
          <strong>Stage:</strong> {label(task.phase)}
        </p>
      )}
      {task.preparation && (
        <details>
          <summary>Evidence preparation</summary>
          <p>{task.preparation.rationale}</p>
          {task.preparation.missing_evidence.map((text, i) => (
            <p key={i}>Needed: {text}</p>
          ))}
        </details>
      )}
      {!!task.evidence?.failures.length && (
        <details open>
          <summary>Sources that could not be retrieved</summary>
          {task.evidence.failures.map((failure, i) => (
            <p key={i}>
              {failure.url || failure.query}: {failure.reason}
            </p>
          ))}
          <p>Unavailable source text is not evidence. Upload the source or qualify the claim.</p>
        </details>
      )}
      {!!task.candidate_history?.length && (
        <details>
          <summary>
            {task.routing ? 'Drafts' : 'Agent turns'} ({task.candidate_history.length})
          </summary>
          {task.candidate_history.map((entry, i) => (
            <details key={i}>
              <summary>
                {i + 1}. {entry.perspective} · Round {entry.round}
              </summary>
              <p>{entry.proposal.rationale}</p>
              <Markdown text={entry.proposal.text} />
              {(entry.proposal.objections || []).map((text, j) => (
                <p key={j}>Challenge: {text}</p>
              ))}
            </details>
          ))}
        </details>
      )}
      {!!task.issues?.length && (
        <details open={task.issues.some((issue) => issue.status === 'open')}>
          <summary>Issues and resolutions</summary>
          {task.issues.map((issue) => (
            <div key={issue.id}>
              <strong>
                {label(issue.status)} · {issue.claim || 'Review concern'}
              </strong>
              <p>{issue.text}</p>
              {issue.status === 'resolved' && issue.resolution && <p>{issue.resolution}</p>}
            </div>
          ))}
        </details>
      )}
      {task.proposal?.claims?.map((claim, i) => (
        <details key={i}>
          <summary>
            {claim.kind || 'Claim'}: {claim.text}
          </summary>
          {(claim.citations || []).map((citation, j) => (
            <div key={j}>
              <blockquote>{citation.quote}</blockquote>
              <p>
                Source: {citation.source_id} · Passage: {citation.passage_id || 'Not recorded'}
              </p>
            </div>
          ))}
          {!claim.citations?.length && <p>No supporting passage attached.</p>}
        </details>
      ))}
      {task.audit && (
        <details open={!!task.audit.unsupported_claims?.length || !!task.audit.objections?.length}>
          <summary>Evidence assessment</summary>
          <p>{task.audit.rationale}</p>
          {task.audit.unsupported_claims?.map((text, i) => (
            <p key={i}>Unsupported claim: {text}</p>
          ))}
          {task.audit.objections?.map((text, i) => (
            <p key={i}>Evidence concern: {text}</p>
          ))}
          {task.audit.diagnostics?.map((item, i) => (
            <p key={i}>
              {item.claim}: {item.text}
            </p>
          ))}
          <p>Passage matching and model agreement do not certify correctness.</p>
        </details>
      )}
    </section>
  )
  if (!compact) return content
  const openIssues = task.issues?.filter((issue) => issue.status === 'open').length || 0
  return (
    <details className="protocol-status-compact">
      <summary>
        Evidence and review details{openIssues ? ` · ${openIssues} open concerns` : ''}
      </summary>
      {content}
    </details>
  )
}
