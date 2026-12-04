import { useEffect, useState } from 'react'
import { api, label } from '@/lib/api'
import { Button } from './ui/button'
import { Markdown } from './Markdown'
import type { Job, Source, Turn } from '@/types'

type Graph = NonNullable<Job['reasoning']>
type Link = NonNullable<Graph['edges']>[number]
interface Node {
  id: string
  category: string
  text: string
  author?: string
  status?: string
  origin?: Turn
  details?: string[]
}

export function buildReasoningMap(graph: Graph, turns: Turn[], sources: Source[]) {
  const messages = new Map(turns.map((turn) => [turn.id, turn]))
  const nodes = new Map<string, Node>()
  const links = [...(graph.edges || [])]
  const add = (
    id: string,
    category: string,
    text: string,
    messageId: string,
    author?: string,
    status?: string,
    details?: string[],
  ) => {
    nodes.set(id, { id, category, text, author, status, origin: messages.get(messageId), details })
  }
  const attachEvidence = (target: string, refs: Turn['evidence_refs']) => {
    for (const ref of refs || []) {
      const id = `passage:${ref.source_id}:${ref.passage_id}`
      if (!nodes.has(id))
        add(
          id,
          'Supporting evidence',
          ref.quote,
          '',
          sources.find((s) => s.id === ref.source_id)?.title,
          ref.passage_id,
        )
      links.push({ source: id, relationship: 'supports', target })
    }
  }
  for (const turn of turns) {
    add(
      turn.id,
      label(turn.message_type || (turn.role === 'researcher' ? 'scholar' : 'contribution')),
      turn.text,
      turn.id,
      turn.role,
    )
    attachEvidence(turn.id, turn.evidence_refs)
  }
  for (const claim of Object.values(graph.claims)) {
    add(claim.id, 'Claim', claim.content, claim.message_id, claim.author, claim.status)
    attachEvidence(claim.id, claim.evidence_refs)
  }
  for (const issue of Object.values(graph.objections)) {
    add(issue.id, 'Objection', issue.description, issue.message_id, issue.author, issue.status, [
      issue.required_resolution,
      ...issue.reviews.map((review) => review.justification),
    ])
    for (const response of issue.responses || [])
      links.push({ source: response, target: issue.id, relationship: 'responds_to' })
  }
  for (const item of Object.values(graph.alternatives)) {
    const id = `alternative:${item.message_id}`
    add(id, 'Alternative', item.content, item.message_id, item.author, undefined, [
      ...item.advantages,
      ...item.limitations,
    ])
    links.push({ source: id, target: item.message_id, relationship: 'recorded_in' })
  }
  for (const item of Object.values(graph.decisions)) {
    add(item.id, 'Decision', item.proposal, '', undefined, item.acceptance, item.uncertainty)
  }
  return { nodes, links: links.filter((link) => nodes.has(link.source) && nodes.has(link.target)) }
}

const filters = ['All', 'Open objections', 'Claims', 'Alternatives', 'Resolved issues'] as const
type Filter = (typeof filters)[number]

function visible(node: Node, filter: Filter) {
  if (filter === 'Open objections')
    return node.category === 'Objection' && node.status !== 'RESOLVED'
  if (filter === 'Claims') return node.category === 'Claim'
  if (filter === 'Alternatives') return node.category === 'Alternative'
  if (filter === 'Resolved issues')
    return node.status === 'RESOLVED' || node.category.toLowerCase() === 'resolve'
  return true
}

export function ReasoningMap({
  job,
  project,
  sources,
  openTurn,
  jobs,
  select,
}: {
  job?: Job
  project: string
  sources: Source[]
  openTurn: (id: string) => void
  jobs: Job[]
  select: (id: string) => void
}) {
  const [loaded, setLoaded] = useState<{ id: string; graph: Graph | null; turns: Turn[] }>()
  const [error, setError] = useState('')
  const [filter, setFilter] = useState<Filter>('All')
  const [selected, setSelected] = useState<string>()
  const id = job?.id
  const lastEvent = job?.activity.at(-1)?.seq
  useEffect(() => {
    if (!id) return
    const controller = new AbortController()
    setError('')
    api<{ reasoning: Graph | null; turns: Turn[] }>(
      `/api/sessions/${id}/reasoning`,
      project,
      undefined,
      controller.signal,
    )
      .then((data) => {
        if (!controller.signal.aborted) setLoaded({ id, graph: data.reasoning, turns: data.turns })
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(String(failure.message || failure))
      })
    return () => controller.abort()
  }, [id, project, lastEvent])
  const snapshot = loaded?.id === id ? loaded : undefined
  const map = snapshot?.graph
    ? buildReasoningMap(snapshot.graph, snapshot.turns, sources)
    : undefined
  const visibleNodes = map ? [...map.nodes.values()].filter((node) => visible(node, filter)) : []
  const selectedNode = visibleNodes.find((node) => node.id === selected) || visibleNodes[0]
  const related = selectedNode
    ? map?.links.filter(
        (link) => link.source === selectedNode.id || link.target === selectedNode.id,
      ) || []
    : []

  return (
    <div className="workspace-page">
      <h1>Reasoning Map</h1>
      {!!jobs.length && (
        <label className="workspace-select">
          Discussion
          <select
            value={id || ''}
            onChange={(event) => {
              setSelected(undefined)
              select(event.target.value)
            }}
          >
            {!id && <option value="">Choose a discussion</option>}
            {jobs.map((item) => (
              <option key={item.id} value={item.id}>
                {item.prompt.slice(0, 100)}
              </option>
            ))}
          </select>
        </label>
      )}
      {error && <p role="alert">{error}</p>}
      {!id ? (
        <p>Start an inquiry to examine how its claims and replies connect.</p>
      ) : !snapshot && !error ? (
        <p role="status">Loading persisted reasoning…</p>
      ) : snapshot && !snapshot.graph ? (
        <p>This discussion has no structured reasoning record.</p>
      ) : null}
      {map && (
        <>
          <label className="workspace-select">
            Show
            <select value={filter} onChange={(event) => setFilter(event.target.value as Filter)}>
              {filters.map((option) => (
                <option key={option}>{option}</option>
              ))}
            </select>
          </label>
          {!visibleNodes.length && <p>No matching entries in this discussion.</p>}
          {selectedNode && (
            <div className="reasoning-map">
              <ol className="reasoning-nodes" aria-label="Reasoning nodes">
                {visibleNodes.map((node) => (
                  <li key={node.id}>
                    <Button
                      variant="ghost"
                      aria-pressed={selectedNode.id === node.id}
                      onClick={() => setSelected(node.id)}
                    >
                      <span className="hint">
                        {node.category}
                        {node.status ? ` · ${label(node.status)}` : ''}
                      </span>
                      <span>
                        {node.text.slice(0, 115)}
                        {node.text.length > 115 ? '…' : ''}
                      </span>
                    </Button>
                  </li>
                ))}
              </ol>
              <section className="reasoning-node-detail" aria-label="Selected reasoning node">
                <h2>{selectedNode.category}</h2>
                <p>
                  {[
                    selectedNode.author && label(selectedNode.author),
                    selectedNode.status && label(selectedNode.status),
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </p>
                <Markdown text={selectedNode.text} />
                {selectedNode.details?.map((detail, index) => (
                  <p key={index}>{detail}</p>
                ))}
                {selectedNode.origin && (
                  <details>
                    <summary>Original contribution</summary>
                    <Markdown text={selectedNode.origin.text} />
                    <Button variant="ghost" onClick={() => openTurn(selectedNode.origin!.id)}>
                      Open in discussion
                    </Button>
                  </details>
                )}
                {!!related.length && (
                  <>
                    <h3>Related reasoning</h3>
                    <ul className="workspace-list">
                      {related.map((link: Link, index) => {
                        const incoming = link.target === selectedNode.id
                        const node = map.nodes.get(incoming ? link.source : link.target)!
                        return (
                          <li key={index}>
                            <Button
                              variant="ghost"
                              onClick={() => {
                                setFilter('All')
                                setSelected(node.id)
                              }}
                            >
                              {node.category} · {label(link.relationship)}{' '}
                              {incoming ? 'this node' : node.text.slice(0, 60)}
                            </Button>
                          </li>
                        )
                      })}
                    </ul>
                  </>
                )}
              </section>
            </div>
          )}
        </>
      )}
    </div>
  )
}
