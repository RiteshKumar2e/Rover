import { useEffect, useState } from 'react'
import { ArrowUp } from 'lucide-react'

/** Round "back to top" button. Appears after the visitor scrolls a little way down the page. */
export function ScrollToTop({ threshold = 400 }: { threshold?: number }) {
  const [shown, setShown] = useState(false)
  useEffect(() => {
    const onScroll = () => setShown(window.scrollY > threshold)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [threshold])
  const toTop = () => {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' })
  }
  return (
    <button type="button" className={`to-top${shown ? ' is-shown' : ''}`} onClick={toTop}
      aria-label="Scroll to top" tabIndex={shown ? 0 : -1} aria-hidden={!shown}>
      <ArrowUp size={20} strokeWidth={2.4} aria-hidden="true" />
    </button>
  )
}
