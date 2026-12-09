import '@testing-library/jest-dom/vitest'
import { afterEach, vi } from 'vitest'
import { cleanup, configure } from '@testing-library/react'

// Lazy route chunks are transformed on first use; allow for that cold start.
configure({ asyncUtilTimeout: 8000 })

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

// jsdom gaps used by the design system.
if (!window.matchMedia) {
  window.matchMedia = (query: string) => ({
    matches: false, media: query, onchange: null,
    addListener: () => {}, removeListener: () => {}, addEventListener: () => {}, removeEventListener: () => {},
    dispatchEvent: () => false,
  }) as MediaQueryList
}
class RO { observe() {} unobserve() {} disconnect() {} }
globalThis.ResizeObserver ??= RO as unknown as typeof ResizeObserver
class IO {
  root = null
  rootMargin = ''
  thresholds = []
  observe() {}
  unobserve() {}
  disconnect() {}
  takeRecords() { return [] }
}
globalThis.IntersectionObserver ??= IO as unknown as typeof IntersectionObserver
Element.prototype.scrollIntoView ??= () => {}
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.open = true }
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.open = false }
HTMLDialogElement.prototype.show ??= function (this: HTMLDialogElement) { this.open = true }
// jsdom has no popover API; a non-modal Drawer opens its <dialog> with showPopover().
HTMLElement.prototype.showPopover ??= function (this: HTMLElement) { if (this instanceof HTMLDialogElement) this.open = true }
HTMLElement.prototype.hidePopover ??= function (this: HTMLElement) { if (this instanceof HTMLDialogElement) this.open = false }
