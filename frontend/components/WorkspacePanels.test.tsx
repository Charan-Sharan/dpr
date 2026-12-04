import { expect, it } from 'vitest'
import { pendingProviderCalls } from './WorkspacePanels'
import type { Activity, Job } from '@/types'

it('shows only actual in-flight calls in the active execution revision', () => {
  const event = (id: string, kind: string, fields: Partial<Activity> = {}) =>
    ({ id, kind, ...fields }) as Activity
  const job = {
    status: 'running',
    revision: 3,
    activity: [
      event('older', 'provider', { execution_revision: 2 }),
      event('finished', 'provider', { execution_revision: 3 }),
      event('response', 'usage', { attempt_id: 'finished' }),
      event('active', 'provider', { execution_revision: 3 }),
      event('queued', 'inquiry_schedule', { execution_revision: 3 }),
    ],
  } as Job
  expect(pendingProviderCalls(job).map((item) => item.id)).toEqual(['active'])
  expect(pendingProviderCalls({ ...job, status: 'paused' })).toEqual([])
})
