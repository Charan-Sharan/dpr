export interface Citation {
  source_id: string
  quote: string
  passage_id?: string
}
export interface Claim {
  kind?: string
  text: string
  citations?: Citation[]
}
export interface Block {
  id: string
  text: string
  claims?: Claim[]
}
export interface Section {
  id: string
  heading: string
  blocks: Block[]
}
export interface Paper {
  id: string
  number: number
  at: number
  title: string
  parent?: string
  sections: Section[]
}
export interface Source {
  id: string
  title: string
  text?: string
  url?: string
  doi?: string
  access_level?: string
  content_hash?: string
}
export interface Project {
  id: string
  name: string
  dpr_enabled?: boolean
}
export interface Task {
  routing?: { level: number; rationale: string; roles: string[] }
  outcome?: string
  validation?: string
  override_ready?: boolean
  review_history?: { candidate_id: string; problems: string[]; proposal: { text: string } }[]
  diagnostics?: { claim: string; text: string }[]
  candidate_id?: string
  reviews?: Record<
    string,
    {
      summary: string
      model: string
      provider: string
      findings: {
        id: string
        severity: string
        location: string
        description: string
        remedy: string
      }[]
    }
  >

  base_section?: { heading: string } | null
  heading?: string | null
  operation?: string
  id: string
  status: string
  instruction: string
  reason?: string
  before?: string
  diff?: string
  finding?: { finding: string }
  proposal?: {
    text: string
    claims?: Claim[]
    related_patches?: { heading: string; block_id: string; text: string; claims?: Claim[] }[]
  }
  review?: { rationale: string }
  audit?: {
    rationale: string
    unsupported_claims?: string[]
    objections?: string[]
    diagnostics?: { claim: string; text: string }[]
  }
  phase?: string
  preparation?: { rationale: string; missing_evidence: string[] }
  evidence?: { queries: string[]; failures: { url?: string; query?: string; reason: string }[] }
  issues?: {
    id: string
    text: string
    claim: string
    origin?: string
    status: string
    resolution?: string
  }[]
  researcher_override?: {
    rationale: string
    at: number
    consensus_round?: number
    dissent?: string[]
  }
  candidate_history?: {
    perspective: string
    round: number
    proposal: { text: string; rationale: string; objections?: string[] }
  }[]
  approval_ready?: boolean
  consensus?: {
    fingerprint: string
    round: number
    unanimous: boolean
    votes: {
      participant: string
      perspective: string
      approve: boolean
      objections: string[]
      rationale: string
    }[]
  }
}
export interface Activity {
  id: string
  job_id: string
  at: number
  role: string
  message: string
  detail?: unknown
  seq: number
  kind: string
  agent_id?: string
  provider?: string
  model?: string
  execution_revision?: number
  attempt_id?: string
  failure_category?: string
}
export interface Participant {
  id?: string
  perspective: string
  provider: string
  model: string
}
export interface Turn {
  id: string
  role: string
  text: string
  at: number
  ignored?: boolean
  model?: string
  independent?: boolean
  reply_to?: string
  agent_id?: string
  stage?: 'initial' | 'challenge' | 'response' | 'reassess' | 'synthesis'
  inquiry_round?: number
  provider?: string
  position?: string
  message_type?: string
  recipient_agent_id?: string | null
  evidence_refs?: { source_id: string; passage_id: string; quote: string }[]
  claim_ids?: string[]
  target_claim_ids?: string[]
  objection_ids?: string[]
}
export interface InquiryAgent {
  id: string
  name: string
  participation: 'available' | 'selected' | 'excluded'
  responsibilities: string[]
  provider: string
  model: string
  enabled?: boolean
  instructions?: string
  tools?: string[]
}
export interface WorkspaceSettings {
  agents?: Record<string, InquiryAgent>
  limits?: Record<string, { value: number; min: number; max: number }>
  error?: string
}
export interface Job {
  call_limit?: number
  policy?: string
  id: string
  at: number
  status: string
  prompt: string
  summary?: string
  error?: string
  schema?: number
  tasks: Task[]
  mode: string
  round: number
  calls: number
  revision?: number
  contribution_limit?: number
  selection?: Selection | null
  contributions: number
  panel: Participant[]
  actual_models?: Record<string, string>
  actual_providers?: Record<string, string>
  phase?: string
  current_speaker?: string
  answer_task?: Task
  turns: Turn[]
  agents?: Record<string, InquiryAgent>
  inquiry?: {
    plan?: { route: string; roles: string[]; max_attempts: number }
    agreements?: string[]
    failures?: Record<string, string>
    source_only?: boolean
    stage?: string
    round_number?: number
    convergence?: {
      outcome: string
      unresolved: string[]
      addressed: string[]
      remaining_assumptions: string[]
      missing_evidence: string[]
      remaining_attempts?: number
    }
  }
  reasoning?: {
    claims: Record<
      string,
      {
        id: string
        message_id: string
        content: string
        category: string
        status: string
        author?: string
        evidence_refs?: NonNullable<Turn['evidence_refs']>
      }
    >
    objections: Record<
      string,
      {
        id: string
        message_id: string
        description: string
        severity: string
        status: string
        required_resolution: string
        author?: string
        responses?: string[]
        reviews: { message_id: string; method: string; justification: string }[]
      }
    >
    alternatives: Record<
      string,
      {
        message_id: string
        content: string
        advantages: string[]
        limitations: string[]
        author?: string
      }
    >
    edges?: { source: string; target: string; relationship: string }[]
    decisions: Record<
      string,
      {
        id: string
        proposal: string
        acceptance: 'pending' | 'accepted' | 'declined'
        uncertainty: string[]
        supporting_message_ids: string[]
      }
    >
  }
  activity: Activity[]
  coverage?: string[]
  review_version?: string
  synthesis_complete?: boolean
  checkpoint?: {
    summary?: string
    disagreements?: string[]
    missing_evidence?: string[]
    choices?: string[]
  }
}
export interface Memory {
  id: string
  kind: string
  status: string
  text: string
  authority: string
  stale?: boolean
  turn_id?: string
  evidence_status?: string
  citations?: Citation[]
  history: { action: string; text: string }[]
}
export interface Snapshot {
  project: Project
  projects: Project[]
  paper: Paper
  sources: Source[]
  jobs: Job[]
  events: Activity[]
  providers: { id: string; configured: boolean }[]
  workspace_settings?: WorkspaceSettings
  scholarship: { sessions: Job[]; memory: Memory[] }
  versions: { id: string; number: number; prompt: string; at: number }[]
}
export interface Selection {
  version_id: string
  section_id: string
  block_id: string
  text: string
  start: number
  end: number
}
