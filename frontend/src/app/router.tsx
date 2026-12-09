import { createBrowserRouter, type RouteObject } from 'react-router-dom'
import { PublicLayout } from '../layouts/PublicLayout'
import { RouteError } from '../pages/public/RouteError'
import { Center } from '@astryxdesign/core/Center'
import { Spinner } from '@astryxdesign/core/Spinner'

// Pages are split into separate chunks and loaded on navigation.
const auth = () => import('../pages/auth/AuthPages')
const org = () => import('../pages/dashboard/OrgPages')
const projects = () => import('../pages/dashboard/ProjectsPages')
const info = () => import('../pages/public/InfoPages')
const site = () => import('../pages/public/SitePages')
const content = () => import('../pages/public/ContentPages')
const docs = () => import('../pages/public/DocsPages')

const pages: RouteObject[] = [
  {
    element: <PublicLayout />,
    children: [
      { path: '/', lazy: async () => ({ Component: (await import('../pages/public/HomePage')).HomePage }) },
      { path: '/pricing', lazy: async () => ({ Component: (await info()).PricingPage }) },
      { path: '/docs', lazy: async () => ({ Component: (await docs()).DocsIndexPage }) },
      { path: '/docs/:slug', lazy: async () => ({ Component: (await docs()).DocPageView }) },
      { path: '/platform', lazy: async () => ({ Component: (await site()).PlatformPage }) },
      { path: '/platform/:slug', lazy: async () => ({ Component: (await site()).ProductPage }) },
      { path: '/solutions', lazy: async () => ({ Component: (await site()).SolutionsIndexPage }) },
      { path: '/solutions/:slug', lazy: async () => ({ Component: (await site()).SolutionPage }) },
      { path: '/customers', lazy: async () => ({ Component: (await site()).CustomersPage }) },
      { path: '/security', lazy: async () => ({ Component: (await site()).SecurityPage }) },
      { path: '/about', lazy: async () => ({ Component: (await site()).AboutPage }) },
      { path: '/contact', lazy: async () => ({ Component: (await content()).ContactPage }) },
      { path: '/blog', lazy: async () => ({ Component: (await content()).BlogPage }) },
      { path: '/blog/:slug', lazy: async () => ({ Component: (await content()).BlogPostPage }) },
      { path: '/changelog', lazy: async () => ({ Component: (await content()).ChangelogPage }) },
      { path: '/changelog/:slug', lazy: async () => ({ Component: (await content()).ChangelogEntryPage }) },
      { path: '/quickstarts', lazy: async () => ({ Component: (await content()).QuickstartsPage }) },
      { path: '/templates', lazy: async () => ({ Component: (await content()).TemplatesPage }) },
      { path: '/templates/:slug', lazy: async () => ({ Component: (await content()).TemplatePage }) },
      { path: '/status', lazy: async () => ({ Component: (await info()).StatusPage }) },
      { path: '/legal/:doc', lazy: async () => ({ Component: (await info()).LegalPage }) },
      { path: '*', lazy: async () => ({ Component: (await import('../pages/public/NotFoundPage')).NotFoundPage }) },
    ],
  },
  { path: '/login', lazy: async () => ({ Component: (await auth()).LoginPage }) },
  { path: '/register', lazy: async () => ({ Component: (await auth()).RegisterPage }) },
  { path: '/verify-email', lazy: async () => ({ Component: (await auth()).VerifyEmailPage }) },
  { path: '/forgot-password', lazy: async () => ({ Component: (await auth()).ForgotPasswordPage }) },
  { path: '/reset-password', lazy: async () => ({ Component: (await auth()).ResetPasswordPage }) },
  {
    path: '/dashboard',
    lazy: async () => ({ Component: (await import('../layouts/DashboardLayout')).DashboardLayout }),
    children: [
      { index: true, lazy: async () => ({ Component: (await import('../pages/dashboard/OverviewPage')).OverviewPage }) },
      { path: 'projects', lazy: async () => ({ Component: (await projects()).ProjectsPage }) },
      { path: 'projects/:projectId', lazy: async () => ({ Component: (await projects()).ProjectDetailPage }) },
      { path: 'services', lazy: async () => ({ Component: (await org()).ServicesPage }) },
      { path: 'services/new', lazy: async () => ({ Component: (await import('../pages/dashboard/NewServicePage')).NewServicePage }) },
      { path: 'services/:serviceId',
        lazy: async () => ({ Component: (await import('../pages/dashboard/ServiceDetailPage')).ServiceDetailPage }) },
      { path: 'deployments', lazy: async () => ({ Component: (await org()).DeploymentsPage }) },
      { path: 'databases', lazy: async () => {
        const { NotAvailablePage } = await org()
        return { Component: () => <NotAvailablePage kind="databases" /> }
      } },
      { path: 'workers', lazy: async () => {
        const { NotAvailablePage } = await org()
        return { Component: () => <NotAvailablePage kind="workers" /> }
      } },
      { path: 'cron', lazy: async () => {
        const { NotAvailablePage } = await org()
        return { Component: () => <NotAvailablePage kind="cron" /> }
      } },
      { path: 'domains', lazy: async () => ({ Component: (await org()).DomainsPage }) },
      { path: 'usage', lazy: async () => ({ Component: (await org()).UsagePage }) },
      { path: 'settings', lazy: async () => ({ Component: (await org()).SettingsPage }) },
      { path: 'integrations', lazy: async () => ({ Component: (await org()).IntegrationsPage }) },
      { path: 'infrastructure', lazy: async () => ({ Component: (await import('../pages/dashboard/InfrastructurePage')).InfrastructurePage }) },
      { path: 'notifications', lazy: async () => ({ Component: (await org()).NotificationsPage }) },
      { path: 'assistant', lazy: async () => ({ Component: (await import('../pages/dashboard/AssistantPage')).AssistantPage }) },
      { path: 'admin/users', lazy: async () => ({ Component: (await import('../pages/dashboard/AdminUsersPage')).AdminUsersPage }) },
      { path: 'admin/users/:userId', lazy: async () => ({ Component: (await import('../pages/dashboard/AdminUserDetailPage')).AdminUserDetailPage }) },
      { path: 'admin/messages', lazy: async () => ({ Component: (await import('../pages/dashboard/AdminMessagesPage')).AdminMessagesPage }) },
      { path: 'admin/audit', lazy: async () => ({ Component: (await import('../pages/dashboard/AdminAuditPage')).AdminAuditPage }) },
      { path: 'admin/regions', lazy: async () => ({ Component: (await import('../pages/dashboard/AdminRegionsPage')).AdminRegionsPage }) },
    ],
  },
]

// Shown while the first lazy page chunk loads (React Router's HydrateFallback).
const loading = <Center minHeight="100dvh"><Spinner size="lg" label="Loading" /></Center>

export const routes: RouteObject[] = [{ errorElement: <RouteError />, hydrateFallbackElement: loading, children: pages }]

export const createRouter = () => createBrowserRouter(routes)
