import { useEffect, useRef, type ReactNode } from 'react'

/**
 * Motion system. Durations and easings live in CSS (--motion-*). This helper adds the single
 * scroll reveal used on section headings; it is a no-op under prefers-reduced-motion.
 */
export function Reveal({ children, className = '' }: { children: ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    if (typeof IntersectionObserver === 'undefined' || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      el.dataset.revealed = 'true'
      return
    }
    // Content already on screen at load is shown immediately, never animated in.
    if (el.getBoundingClientRect().top < window.innerHeight) { el.dataset.revealed = 'true'; return }
    el.dataset.revealed = 'false'
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting) { el.dataset.revealed = 'true'; io.disconnect() }
    }, { rootMargin: '0px 0px -10% 0px' })
    io.observe(el)
    return () => io.disconnect()
  }, [])
  return <div ref={ref} className={`reveal ${className}`}>{children}</div>
}
