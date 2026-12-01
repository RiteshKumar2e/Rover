/**
 * Terms of Service and Privacy Policy text. Statements here describe what the code actually
 * does (data collected, cookies, encryption, retention). The operator's legal name and contact
 * address come from VITE_LEGAL_ENTITY and VITE_CONTACT_EMAIL. Have counsel review before launch.
 */
export const LEGAL_ENTITY = (import.meta.env.VITE_LEGAL_ENTITY as string | undefined) || 'the operator of this Rover service'
export const CONTACT_EMAIL = import.meta.env.VITE_CONTACT_EMAIL as string | undefined
export const LAST_UPDATED = '2026-11-30'

export interface LegalSection { heading: string; paragraphs: string[] }

export const TERMS: LegalSection[] = [
  { heading: 'Agreement', paragraphs: [
    `These Terms govern your use of Rover, a platform for building and running applications, provided by ${LEGAL_ENTITY} ("we", "us"). By creating an account or using Rover you agree to these Terms. If you use Rover on behalf of an organization, you confirm you are authorized to accept them for it.`,
  ] },
  { heading: 'Your account', paragraphs: [
    'You must provide a valid email address and keep your password secure. You are responsible for all activity under your account and workspaces, including actions by members you invite.',
    'You must be old enough to form a binding contract in your jurisdiction.',
  ] },
  { heading: 'Your code and content', paragraphs: [
    'You keep all rights to the code, data and content you deploy. You grant us the limited permission needed to fetch, build, store, run and serve it on your behalf.',
    'You are responsible for your applications, their dependencies and the secrets you configure, and for complying with the licenses of software you deploy.',
  ] },
  { heading: 'Acceptable use', paragraphs: [
    'You may not use Rover to: distribute malware or phishing pages; attack, scan or disrupt other systems; mine cryptocurrency; send spam; host content that is illegal or infringes others’ rights; attempt to escape the isolation of the platform or access other customers’ data; or deliberately exhaust shared resources.',
    'We may suspend services or accounts that violate these rules or put the platform or other customers at risk, where possible after notice.',
  ] },
  { heading: 'Plans, limits and the free plan', paragraphs: [
    'Each plan has limits that are shown in the dashboard and enforced by the platform. When a limit is reached, new deploys may be blocked until the next billing period.',
    'Free services may be put to sleep after a period of inactivity and are not guaranteed to be always available. The free plan is intended for development and hobby projects. Plans that are marked as proposed are not offered for sale.',
  ] },
  { heading: 'Availability and changes', paragraphs: [
    'Rover is provided on an "as is" and "as available" basis, without a service level agreement unless one is agreed in writing. We may change or discontinue features, and will give reasonable notice of changes that materially reduce what your plan includes.',
  ] },
  { heading: 'Liability', paragraphs: [
    'To the extent permitted by law, we are not liable for indirect or consequential losses, or for loss of data, profits or revenue. Keep your own backups of code and data. Nothing in these Terms limits liability that cannot be limited by law.',
  ] },
  { heading: 'Ending your use', paragraphs: [
    'You can stop using Rover at any time by deleting your services. We may terminate accounts that breach these Terms. On termination we stop running your services and delete associated data as described in the Privacy Policy.',
  ] },
  { heading: 'Changes to these Terms', paragraphs: [
    'We may update these Terms. We will show the date of the latest version on this page and notify account holders of material changes by email.',
  ] },
]

export const PRIVACY: LegalSection[] = [
  { heading: 'Who we are', paragraphs: [
    `Rover is operated by ${LEGAL_ENTITY}, which is responsible for the personal data described here.`,
  ] },
  { heading: 'What we collect', paragraphs: [
    'Account data: your email address, optional name, and a password hash (Argon2). We never store your password in plain text.',
    'Security data: for each sign-in session, the IP address and browser user agent; an audit log of actions in your workspace (for example deployments, settings changes and sign-ins) with the IP address that made them.',
    'Service data: repository names, branches and commit details for deployments; build, deploy and runtime logs your applications produce; resource metrics (CPU, memory, network, restarts); and usage records used to enforce plan limits.',
    'Environment variables you configure are encrypted at rest. Values marked secret are never shown again in the dashboard or API and are masked in build logs.',
  ] },
  { heading: 'How we use it', paragraphs: [
    'To provide and secure the service: signing you in, building and running your applications, enforcing plan limits, preventing abuse, and sending transactional emails (email verification, password reset and deploy notifications). We do not sell personal data or use it for advertising.',
  ] },
  { heading: 'Cookies and local storage', paragraphs: [
    'Rover sets one strictly necessary cookie, rover_session, which keeps you signed in. It is HttpOnly, cannot be read by scripts, and expires after 14 days or when you sign out.',
    'Your browser’s local storage keeps your theme, selected workspace and your cookie choice. If the operator enables analytics, a privacy-friendly analytics script is loaded only after you accept it in the cookie banner.',
  ] },
  { heading: 'Who we share it with', paragraphs: [
    'Only the processors needed to run the service: our hosting and email providers; GitHub, if you connect a repository through the Rover GitHub App; Let’s Encrypt, which receives domain names to issue HTTPS certificates; and an analytics provider, only if you consent. We disclose data to authorities only where legally required.',
  ] },
  { heading: 'Retention', paragraphs: [
    'Account data is kept while your account exists. Build workspaces containing your source code are deleted after each build. Deploy history, logs, metrics and audit records are kept to operate and secure the service and are deleted when your account is closed, except where we must keep them longer by law.',
  ] },
  { heading: 'Your rights', paragraphs: [
    'You can access and update your account details in Settings. You may request a copy of your data, its correction or deletion, or object to processing, by contacting us. You may also complain to your local data protection authority.',
  ] },
  { heading: 'Security', paragraphs: [
    'We protect data with encryption at rest for secrets, hashed passwords and session tokens, HTTPS in production, isolated build and runtime environments, and access controls between workspaces. No system is perfectly secure; tell us promptly if you discover a vulnerability.',
  ] },
  { heading: 'Changes', paragraphs: [
    'We will post updates on this page with a new date and notify account holders of material changes by email.',
  ] },
]
