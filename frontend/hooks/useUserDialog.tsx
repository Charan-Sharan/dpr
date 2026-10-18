import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Input, Textarea } from '@/components/ui/input'

type Options = {
  title: string
  description: string
  confirmLabel: string
}
type InputOptions = Options & {
  label: string
  defaultValue?: string
  multiline?: boolean
  maxLength?: number
}
type Request = (InputOptions & { kind: 'input' }) | (Options & { kind: 'confirm' })

function UserDialog({
  request,
  finish,
}: {
  request: Request
  finish: (value: string | null) => void
}) {
  const id = useId()
  const [value, setValue] = useState(request.kind === 'input' ? request.defaultValue || '' : '')
  const field = useRef<HTMLInputElement | HTMLTextAreaElement | null>(null)
  const origin = useRef(document.activeElement as HTMLElement | null)
  const valid =
    request.kind === 'confirm' ||
    (!!value.trim() && (!request.maxLength || value.length <= request.maxLength))
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) finish(null)
      }}
    >
      <DialogContent
        onOpenAutoFocus={(event) => {
          if (request.kind === 'input' && field.current) {
            event.preventDefault()
            field.current.focus()
            if (!request.multiline) field.current.select()
          }
        }}
        onCloseAutoFocus={(event) => {
          if (origin.current?.isConnected) {
            event.preventDefault()
            origin.current.focus()
          }
        }}
      >
        <DialogTitle>{request.title}</DialogTitle>
        <DialogDescription>{request.description}</DialogDescription>
        <form
          noValidate
          onSubmit={(event) => {
            event.preventDefault()
            if (valid) finish(request.kind === 'confirm' ? 'confirmed' : value)
          }}
        >
          {request.kind === 'input' && (
            <div className="form-fields">
              <label htmlFor={id}>{request.label}</label>
              {request.multiline ? (
                <Textarea
                  id={id}
                  ref={(element) => {
                    field.current = element
                  }}
                  rows={6}
                  value={value}
                  maxLength={request.maxLength}
                  onChange={(event) => setValue(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && valid) {
                      event.preventDefault()
                      finish(value)
                    }
                  }}
                />
              ) : (
                <Input
                  id={id}
                  ref={(element) => {
                    field.current = element
                  }}
                  value={value}
                  maxLength={request.maxLength}
                  onChange={(event) => setValue(event.target.value)}
                />
              )}
            </div>
          )}
          <div className="dialog-actions">
            <Button type="button" variant="secondary" onClick={() => finish(null)}>
              Cancel
            </Button>
            <Button type="submit" disabled={!valid}>
              {request.confirmLabel}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}

// Resolve dismissal as cancellation, including when a project/tab is replaced.
export function useUserDialog(scope?: string) {
  const [request, setRequest] = useState<Request | null>(null)
  const resolver = useRef<((value: string | null) => void) | null>(null)
  const finish = useCallback((value: string | null) => {
    const resolve = resolver.current
    resolver.current = null
    setRequest(null)
    resolve?.(value)
  }, [])
  useEffect(() => {
    setRequest(null)
    return () => {
      resolver.current?.(null)
      resolver.current = null
    }
  }, [scope])
  const open = useCallback((options: Request) => {
    if (resolver.current) return Promise.resolve(null)
    return new Promise<string | null>((resolve) => {
      resolver.current = resolve
      setRequest(options)
    })
  }, [])
  const requestInput = useCallback(
    (options: InputOptions) => open({ ...options, kind: 'input' }),
    [open],
  )
  const confirm = useCallback(
    async (options: Options) => (await open({ ...options, kind: 'confirm' })) !== null,
    [open],
  )
  return {
    requestInput,
    confirm,
    dialog: request ? <UserDialog request={request} finish={finish} /> : null,
  }
}
