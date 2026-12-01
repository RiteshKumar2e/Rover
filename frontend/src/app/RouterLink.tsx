import { forwardRef, type AnchorHTMLAttributes } from 'react'
import { Link } from 'react-router-dom'

/** Lets every Astryx link/button-with-href navigate client-side for in-app paths. */
export const RouterLink = forwardRef<HTMLAnchorElement, AnchorHTMLAttributes<HTMLAnchorElement>>(
  function RouterLink({ href = '', ...rest }, ref) {
    const external = /^(https?:|mailto:)/.test(href) || href.startsWith('/api/') || rest.download !== undefined
    if (external) return <a ref={ref} href={href} {...rest} />
    return <Link ref={ref} to={href} {...rest} />
  },
)
