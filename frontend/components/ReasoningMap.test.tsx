import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { ReasoningMap } from './ReasoningMap'
import { api } from '@/lib/api'
import type { Job } from '@/types'

vi.mock('@/lib/api', async (load) => ({
  ...(await load<typeof import('@/lib/api')>()),
  api: vi.fn(),
}))

it('links an open objection to the originating turn and its persisted claim', async () => {
  const job = { id: 'study', prompt: 'How do we compare?', activity: [] } as unknown as Job
  vi.mocked(api).mockResolvedValue({
    turns: [
      {
        id: 'question',
        role: 'Skeptic',
        message_type: 'CHALLENGE',
        text: 'How would you separate class effects from study effects?',
      },
      {
        id: 'opening',
        role: 'Domain Expert',
        message_type: 'PROPOSE',
        text: 'Compare the two classrooms.',
      },
    ],
    reasoning: {
      claims: {
        claim: {
          id: 'claim',
          message_id: 'opening',
          content: 'Compare final scores.',
          category: 'methodology',
          status: 'active',
        },
      },
      objections: {
        concern: {
          id: 'concern',
          message_id: 'question',
          description: 'Class effects are confounded.',
          severity: 'critical',
          status: 'OPEN',
          required_resolution: 'Vary the intervention within classes.',
          reviews: [],
        },
      },
      alternatives: {},
      decisions: {},
      edges: [{ source: 'concern', target: 'claim', relationship: 'challenges' }],
    },
  })
  const openTurn = vi.fn()
  render(
    <ReasoningMap
      job={job}
      jobs={[job]}
      project="default"
      sources={[]}
      openTurn={openTurn}
      select={vi.fn()}
    />,
  )
  await screen.findByLabelText('Show')
  fireEvent.change(screen.getByLabelText('Show'), { target: { value: 'Open objections' } })
  expect(screen.getByRole('button', { name: /class effects are confounded/i })).toBeTruthy()
  expect(screen.getByText('Vary the intervention within classes.')).toBeTruthy()
  fireEvent.click(screen.getByText('Original contribution'))
  fireEvent.click(screen.getByRole('button', { name: 'Open in discussion' }))
  expect(openTurn).toHaveBeenCalledWith('question')
  fireEvent.click(screen.getByRole('button', { name: /challenges compare final scores/i }))
  expect(screen.getByRole('heading', { name: 'Claim' })).toBeTruthy()
  expect(api).toHaveBeenCalledWith(
    '/api/sessions/study/reasoning',
    'default',
    undefined,
    expect.anything(),
  )
})
