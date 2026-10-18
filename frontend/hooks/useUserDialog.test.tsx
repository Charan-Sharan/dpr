import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useUserDialog } from './useUserDialog'

afterEach(cleanup)
function Harness({
  result,
  scope = 'project',
}: {
  result: (value: string | null) => void
  scope?: string
}) {
  const { requestInput, dialog } = useUserDialog(scope)
  return (
    <>
      <button
        onClick={async () =>
          result(
            await requestInput({
              title: 'Edit title',
              description: 'Rename your paper.',
              label: 'Title',
              defaultValue: 'Original',
              maxLength: 200,
              confirmLabel: 'Save',
            }),
          )
        }
      >
        Edit
      </button>
      <button
        onClick={async () =>
          result(
            await requestInput({
              title: 'Reply',
              description: 'Share your reasoning.',
              label: 'Reply text',
              multiline: true,
              confirmLabel: 'Send',
            }),
          )
        }
      >
        Reply
      </button>
      {dialog}
    </>
  )
}
it('prefills titles, prevents blank submissions, and returns the edited value', async () => {
  const result = vi.fn()
  render(<Harness result={result} />)
  fireEvent.click(screen.getByText('Edit'))
  const field = screen.getByLabelText('Title') as HTMLInputElement
  expect(field.value).toBe('Original')
  expect(document.activeElement).toBe(field)
  fireEvent.change(field, { target: { value: '   ' } })
  expect((screen.getByText('Save') as HTMLButtonElement).disabled).toBe(true)
  fireEvent.submit(field.closest('form')!)
  expect(result).not.toHaveBeenCalled()
  fireEvent.change(field, { target: { value: 'Updated title' } })
  fireEvent.click(screen.getByText('Save'))
  await waitFor(() => expect(result).toHaveBeenCalledWith('Updated title'))
  expect(screen.queryByRole('dialog')).toBeNull()
})
it('cancels without submitting text and cancels pending inputs when switching projects', async () => {
  const result = vi.fn()
  const { rerender } = render(<Harness result={result} />)
  fireEvent.click(screen.getByText('Edit'))
  fireEvent.click(screen.getByText('Cancel'))
  await waitFor(() => expect(result).toHaveBeenLastCalledWith(null))
  result.mockClear()
  fireEvent.click(screen.getByText('Edit'))
  rerender(<Harness result={result} scope="other" />)
  await waitFor(() => expect(result).toHaveBeenCalledWith(null))
  expect(screen.queryByRole('dialog')).toBeNull()
})
it('supports multiline replies and Ctrl+Enter submission', async () => {
  const result = vi.fn()
  render(<Harness result={result} />)
  fireEvent.click(screen.getByText('Reply'))
  const field = screen.getByLabelText('Reply text')
  fireEvent.change(field, { target: { value: 'First point\nSecond point' } })
  fireEvent.keyDown(field, { key: 'Enter', ctrlKey: true })
  await waitFor(() => expect(result).toHaveBeenCalledWith('First point\nSecond point'))
})
