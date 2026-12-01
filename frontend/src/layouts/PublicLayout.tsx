import { Outlet, useLocation } from 'react-router-dom'
import { AppShell } from '@astryxdesign/core/AppShell'
import { Button } from '@astryxdesign/core/Button'
import { Divider } from '@astryxdesign/core/Divider'
import { Grid } from '@astryxdesign/core/Grid'
import { HStack } from '@astryxdesign/core/HStack'
import { Link } from '@astryxdesign/core/Link'
import { Section } from '@astryxdesign/core/Section'
import { Text } from '@astryxdesign/core/Text'
import { TopNav, TopNavHeading, TopNavItem, TopNavMegaMenu, TopNavMegaMenuItem } from '@astryxdesign/core/TopNav'
import { Icon } from '@astryxdesign/core/Icon'
import { VStack } from '@astryxdesign/core/VStack'
import { useSession } from '../app/session'
import { ConsentBanner } from '../features/consent'
import { NAV, type NavGroup } from '../site/nav'
import { RoverLogo, RoverMark } from '../components/RoverLogo'

const GITHUB_URL = import.meta.env.VITE_GITHUB_URL as string | undefined
const CONTACT_EMAIL = import.meta.env.VITE_CONTACT_EMAIL as string | undefined

function FooterColumn({ title, links }: { title: string; links: { label: string; href: string }[] }) {
  return (
    <VStack gap={2}>
      <Text type="label" weight="semibold">{title}</Text>
      {links.map((l) => (
        <Link key={l.label} href={l.href} color="secondary" isExternalLink={l.href.startsWith('http')}>
          {l.label}
        </Link>
      ))}
    </VStack>
  )
}

function NavMenu({ group }: { group: NavGroup }) {
  return (
    <TopNavMegaMenu label={group.label} items={
      <>
        {group.links.map((l) => (
          <TopNavMegaMenuItem key={l.href} title={l.availability === 'planned' ? `${l.title} (planned)` : l.title}
            description={l.description} href={l.href} icon={<Icon icon={l.icon} size="sm" />} />
        ))}
      </>
    } />
  )
}

function PublicNav() {
  const { me } = useSession()
  const { pathname } = useLocation()
  return (
    <TopNav
      label="Main"
      heading={<TopNavHeading logo={<RoverMark />} heading="Rover" headingHref="/" />}
      startContent={
        <>
          {NAV.slice(0, 3).map((g) => <NavMenu key={g.label} group={g} />)}
          <TopNavItem label="Pricing" href="/pricing" isSelected={pathname === '/pricing'} />
          <NavMenu group={NAV[3]} />
        </>
      }
      endContent={
        me ? (
          <Button label="Open dashboard" variant="primary" size="sm" href="/dashboard" />
        ) : (
          <HStack gap={2}>
            <Button label="Sign in" variant="ghost" size="sm" href="/login" />
            <Button label="Get started" variant="primary" size="sm" href="/register" />
          </HStack>
        )
      }
    />
  )
}

function Footer() {
  const columns = [
    ...NAV.map((g) => ({ title: g.label, links: g.links.map((l) => ({ label: l.title, href: l.href })) })),
    { title: 'Company', links: [
      { label: 'Pricing', href: '/pricing' },
      ...(GITHUB_URL ? [{ label: 'GitHub', href: GITHUB_URL }] : []),
      ...(CONTACT_EMAIL ? [{ label: CONTACT_EMAIL, href: `mailto:${CONTACT_EMAIL}` }] : []),
      { label: 'Terms', href: '/legal/terms' },
      { label: 'Privacy', href: '/legal/privacy' },
    ] },
  ]
  return (
    <Section variant="muted" dividers={['top']} paddingBlock={10} paddingInline={6}>
      <VStack gap={8} maxWidth={1120}>
        <Grid columns={{ minWidth: 165 }} gap={8}>
          <VStack gap={3}>
            <RoverLogo />
            <Text type="supporting" color="secondary">
              Build, deploy, and run web services and static sites from Git.
            </Text>
          </VStack>
          {columns.map((c) => <FooterColumn key={c.title} title={c.title} links={c.links} />)}
        </Grid>
        <Divider />
        <HStack gap={4} hAlign="between" vAlign="center" wrap="wrap">
          <Text type="supporting" color="secondary">
            Rover is in early development. Plans and quotas shown are proposals and may change.
          </Text>
          <HStack gap={4}>
            <Link href="/status" color="secondary">System status</Link>
            <Link href="/security" color="secondary">Security</Link>
          </HStack>
        </HStack>
      </VStack>
    </Section>
  )
}

export function PublicLayout() {
  return (
    <AppShell topNav={<PublicNav />} banner={<ConsentBanner />} height="auto" variant="section">
      <Outlet />
      <Footer />
    </AppShell>
  )
}
