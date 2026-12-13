import { useCallback, useEffect, useRef, type CompositionEvent, type KeyboardEvent, type RefObject } from "react"

export const AUTO_ADVANCE_MS = 1000
const nonEmpty = (text: string) => !!text.trim()

/** Shared delayed focus behavior for valid single-line fields. */
export function useAutoAdvance(
  value: string,
  current: RefObject<HTMLInputElement | null>,
  next: RefObject<HTMLInputElement | HTMLTextAreaElement | null>,
  valid: (value: string) => boolean = nonEmpty,
) {
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const composing = useRef(false)
  const cancel = useCallback(() => { if (timer.current) clearTimeout(timer.current); timer.current = null }, [])
  const advance = useCallback(() => {
    cancel()
    if (!composing.current && valid(value)) { next.current?.focus(); next.current?.select() }
  }, [cancel, next, valid, value])

  useEffect(() => {
    cancel()
    if (valid(value) && !composing.current && document.activeElement === current.current) {
      timer.current = setTimeout(advance, AUTO_ADVANCE_MS)
    }
    return cancel
  }, [advance, cancel, current, valid, value])

  return {
    onBlur: cancel,
    onCompositionStart: () => { composing.current = true; cancel() },
    onCompositionEnd: (event: CompositionEvent<HTMLInputElement>) => {
      composing.current = false
      cancel()
      if (valid(event.currentTarget.value)) timer.current = setTimeout(advance, AUTO_ADVANCE_MS)
    },
    onKeyDown: (event: KeyboardEvent<HTMLInputElement>) => {
      if (event.key === "Enter" && !event.nativeEvent.isComposing) { event.preventDefault(); advance() }
    },
  }
}
