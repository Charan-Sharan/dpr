import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { Chat } from './Chat'
import type { Job } from '@/types'

it('displays real linked turns and lets the scholar invite an unused role', () => {
  const invite = vi.fn()
  const job: Job = {
    id: 'inquiry',
    at: 1,
    status: 'completed',
    prompt: 'Can the approaches be combined?',
    mode: 'discuss',
    round: 1,
    calls: 3,
    contributions: 3,
    tasks: [],
    panel: [],
    activity: [],
    inquiry: {
      plan: { route: 'exploration', roles: ['domain_expert', 'skeptic'], max_attempts: 40 },
      agreements: ['Compare against a baseline.'],
      convergence: {
        outcome: 'reasoned_disagreement',
        unresolved: ['objection'],
        addressed: [],
        remaining_assumptions: [],
        missing_evidence: [],
      },
    },
    agents: {
      evidence: {
        id: 'evidence',
        name: 'Evidence Specialist',
        participation: 'available',
        responsibilities: [],
        provider: 'groq',
        model: 'fixture-model',
      },
    },
    turns: [
      {
        id: 'initial',
        at: 1,
        role: 'Domain Expert',
        stage: 'initial',
        text: 'Combine the approaches.',
      },
      {
        id: 'challenge',
        at: 2,
        role: 'Skeptic',
        stage: 'challenge',
        message_type: 'REQUEST_EVIDENCE',
        reply_to: 'initial',
        text: 'Why combine them?',
        evidence_refs: [
          { source_id: 'study', passage_id: 'passage', quote: 'The sample was limited.' },
        ],
      },
    ],
    checkpoint: {
      summary: 'Test the approaches on the same data.',
      disagreements: ['The outcome is uncertain.'],
    },
  }

  render(<Chat sessions={[job]} invite={invite} remove={vi.fn()} write={vi.fn()} />)
  expect(screen.getByText('Discussion synthesis')).toBeTruthy()
  expect(screen.getByText(/reasoned disagreement/i)).toBeTruthy()
  expect(screen.getByText(/request evidence/i)).toBeTruthy()
  expect(screen.getByText(/the sample was limited/i)).toBeTruthy()
  expect(screen.getByText('Reply to Domain Expert').getAttribute('href')).toBe('#chat-turn-initial')
  fireEvent.click(screen.getByText('Invite a participant'))
  fireEvent.click(screen.getByRole('button', { name: 'Evidence Specialist' }))
  expect(invite).toHaveBeenCalledWith(job, 'evidence')
})
