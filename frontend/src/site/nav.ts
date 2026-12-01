import {
  Activity, BookOpen, Building2, Clock, Code2, Database, FileCode2, Globe, History, Layers, LifeBuoy, Mail,
  Network, Newspaper, Rocket, Rows3, Server, Shield, Sparkles, Users, Workflow, Zap, type LucideIcon,
} from 'lucide-react'

/** Single source of truth for public navigation, the footer and the sitemap. */
export type Availability = 'available' | 'partial' | 'planned'

export interface NavLink { title: string; href: string; description: string; icon: LucideIcon; availability?: Availability }
export interface NavGroup { label: string; links: NavLink[] }

export const PLATFORM: NavLink[] = [
  { title: 'Platform overview', href: '/platform', description: 'How Rover builds and runs your code', icon: Layers },
  { title: 'Web services', href: '/platform/web-services', description: 'APIs and backends from Git', icon: Server, availability: 'available' },
  { title: 'Static sites', href: '/platform/static-sites', description: 'Frontends built and served for you', icon: FileCode2, availability: 'available' },
  { title: 'Deployments', href: '/platform/deployments', description: 'Auto-deploys, history and rollbacks', icon: Rocket, availability: 'available' },
  { title: 'Observability', href: '/platform/observability', description: 'Logs, metrics and health', icon: Activity, availability: 'available' },
  { title: 'Domains & HTTPS', href: '/platform/domains', description: 'Generated URLs and custom domains', icon: Globe, availability: 'available' },
  { title: 'Private networking', href: '/platform/private-networking', description: 'Isolated networks per service', icon: Network, availability: 'partial' },
  { title: 'Background workers', href: '/platform/background-workers', description: 'Long-running processes', icon: Workflow, availability: 'planned' },
  { title: 'Scheduled jobs', href: '/platform/cron-jobs', description: 'Commands on a cron schedule', icon: Clock, availability: 'planned' },
  { title: 'Databases', href: '/platform/databases', description: 'Managed PostgreSQL', icon: Database, availability: 'planned' },
]

export const SOLUTIONS: NavLink[] = [
  { title: 'Startups', href: '/solutions/startups', description: 'Ship the first version without an ops team', icon: Zap },
  { title: 'Individual developers', href: '/solutions/developers', description: 'Side projects and portfolios', icon: Code2 },
  { title: 'Engineering teams', href: '/solutions/teams', description: 'Shared workspaces and audit trails', icon: Users },
  { title: 'Production applications', href: '/solutions/production', description: 'What to configure before launch', icon: Shield },
]

export const DEVELOPERS: NavLink[] = [
  { title: 'Documentation', href: '/docs', description: 'Guides and reference', icon: BookOpen },
  { title: 'Quickstarts', href: '/quickstarts', description: 'Deploy a framework in minutes', icon: Sparkles },
  { title: 'Templates', href: '/templates', description: 'Starting points with setup steps', icon: Rows3 },
  { title: 'API reference', href: '/api/docs', description: 'OpenAPI for the Rover API', icon: FileCode2 },
  { title: 'Changelog', href: '/changelog', description: 'What changed and when', icon: History },
]

export const RESOURCES: NavLink[] = [
  { title: 'Blog', href: '/blog', description: 'Engineering notes and announcements', icon: Newspaper },
  { title: 'Customer stories', href: '/customers', description: 'Example architectures', icon: Users },
  { title: 'Security', href: '/security', description: 'How Rover isolates and protects workloads', icon: Shield },
  { title: 'About Rover', href: '/about', description: 'Mission and product direction', icon: Building2 },
  { title: 'Contact', href: '/contact', description: 'Questions, sales and support', icon: Mail },
  { title: 'System status', href: '/status', description: 'Live health checks', icon: LifeBuoy },
]

export const NAV: NavGroup[] = [
  { label: 'Platform', links: PLATFORM },
  { label: 'Solutions', links: SOLUTIONS },
  { label: 'Developers', links: DEVELOPERS },
  { label: 'Resources', links: RESOURCES },
]

export const AVAILABILITY_LABEL: Record<Availability, string> = {
  available: 'Available', partial: 'Partially available', planned: 'Planned',
}
