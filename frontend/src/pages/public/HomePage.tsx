import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, ArrowUpRight } from 'lucide-react'
import { PlanCards } from '../../features/PlanCards'
import { usePageMeta } from '../../lib/usePageMeta'
import { ArchitectureDrawing } from '../../site/architecture/ArchitectureDrawing'
import { Reveal } from '../../site/motion'
import { AVAILABILITY_LABEL, DEVELOPERS, PLATFORM } from '../../site/nav'

/* ---- shared section scaffolding ------------------------------------------------------------- */
function Sheet({ index, label, title, lead, children, tone, id }: {
  index: string; label: string; title: ReactNode; lead?: ReactNode; children: ReactNode; tone?: 'paper' | 'surface' | 'ink'; id?: string
}) {
  const hid = useId()
  return (
    <section className={`sheet sheet--${tone ?? 'paper'}`} aria-labelledby={hid} id={id}>
      <div className="sheet__inner">
        <Reveal className="sheet__head">
          <p className="sheet__index"><span>{index}</span>{label}</p>
          <h2 id={hid}>{title}</h2>
          {lead ? <p className="sheet__lead">{lead}</p> : null}
        </Reveal>
        {children}
      </div>
    </section>
  )
}

/* ---- 01 Workflow: swimlane of who does what -------------------------------------------------- */
const LANES = [
  { step: 'Connect', you: 'Pick a repository: public Git URL or the GitHub App for private repos.', rover: 'Pins the branch and, with the App, listens for pushes.', artifact: 'github.com/acme/shop-api · main' },
  { step: 'Detect', you: 'Nothing, unless you want to override the build or start command.', rover: 'Reads the repo: Dockerfile, package.json or requirements.txt.', artifact: 'runtime: python · fastapi' },
  { step: 'Build', you: 'Wait, or watch the build log stream in.', rover: 'Builds on an isolated BuildKit worker. Secrets are passed as build secrets.', artifact: '#5 DONE 14.2s' },
  { step: 'Deploy', you: 'Nothing. Roll back later if you need to.', rover: 'Starts a hardened container and switches traffic only after the health check passes.', artifact: 'GET /healthz → 200' },
  { step: 'Monitor', you: 'Read logs and metrics, restart or roll back.', rover: 'Streams runtime logs and samples CPU, memory and restarts every 30 s.', artifact: 'cpu 4% · mem 112 MB' },
]

function Swimlane() {
  const [col, setCol] = useState<number | null>(null)
  return (
    <div className="lanes" role="table" aria-label="Who does what during a deploy" onMouseLeave={() => setCol(null)}>
      <div role="rowgroup">
        <div className="lanes__row lanes__row--head" role="row">
          <span role="columnheader" className="lanes__corner">Stage</span>
          {LANES.map((l, i) => (
            <span key={l.step} role="columnheader" className={col === i ? 'is-hot' : undefined} onMouseEnter={() => setCol(i)}>
              <em>{String(i + 1).padStart(2, '0')}</em>{l.step}
            </span>
          ))}
        </div>
      </div>
      <div role="rowgroup">
        {(['you', 'rover'] as const).map((lane) => (
          <div key={lane} className={`lanes__row lanes__row--${lane}`} role="row">
            <span role="rowheader" className="lanes__lane">{lane === 'you' ? 'You' : 'Rover'}</span>
            {LANES.map((l, i) => (
              <span key={l.step} role="cell" className={col === i ? 'is-hot' : undefined} onMouseEnter={() => setCol(i)}>
                <span className="lanes__mobile-step">{l.step}</span>
                {l[lane]}
                {lane === 'rover' ? <code>{l.artifact}</code> : null}
              </span>
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}

/* ---- 02 Workloads ------------------------------------------------------------------------------ */
const WORKLOAD_NOTES: Record<string, string> = {
  '/platform/web-services': 'Node.js, Python, Go, Rust, Java, any Dockerfile',
  '/platform/frontend-apps': 'React, Vite and Next.js on Node.js',
  '/platform/background-workers': 'Long-running, no public port',
  '/platform/cron-jobs': 'Five-field cron, UTC',
  '/platform/databases': 'Managed PostgreSQL',
}

function Workloads() {
  const rows = PLATFORM.filter((p) => p.href in WORKLOAD_NOTES)
  return (
    <ol className="workloads">
      {rows.map((w) => (
        <li key={w.href} data-availability={w.availability}>
          <Link to={w.href} className="workloads__row">
            <span className="workloads__name">{w.title}</span>
            <span className="workloads__desc">{w.description}</span>
            <span className="workloads__note">{WORKLOAD_NOTES[w.href]}</span>
            <span className={`tag tag--${w.availability}`}>{AVAILABILITY_LABEL[w.availability ?? 'available']}</span>
            <ArrowRight className="workloads__arrow" size={18} aria-hidden="true" />
          </Link>
        </li>
      ))}
    </ol>
  )
}

/* ---- 03 Console: a constructed (illustrative) view of a real service page ---------------------- */
const CONSOLE_TABS = ['Deploys', 'Logs', 'Environment'] as const
type ConsoleTab = (typeof CONSOLE_TABS)[number]

function useTabs<T extends string>(tabs: readonly T[], initial: T) {
  const [tab, setTab] = useState<T>(initial)
  const refs = useRef<Partial<Record<T, HTMLButtonElement | null>>>({})
  const onKeyDown = (e: KeyboardEvent) => {
    const i = tabs.indexOf(tab)
    const next = e.key === 'ArrowRight' ? tabs[(i + 1) % tabs.length] : e.key === 'ArrowLeft' ? tabs[(i + tabs.length - 1) % tabs.length]
      : e.key === 'Home' ? tabs[0] : e.key === 'End' ? tabs[tabs.length - 1] : null
    if (!next) return
    e.preventDefault()
    setTab(next)
    refs.current[next]?.focus()
  }
  return { tab, setTab, refs, onKeyDown }
}

const DEPLOYS = [
  { sha: 'a41c9e2', msg: 'Add order export', who: 'push · main', status: 'live', time: '2 min ago', dur: '1m 12s' },
  { sha: '7be03fd', msg: 'Bump fastapi to 0.115', who: 'push · main', status: 'superseded', time: '3 h ago', dur: '58s' },
  { sha: 'c19d4a8', msg: 'Health check on /healthz', who: 'manual', status: 'failed', time: '3 h ago', dur: '41s' },
  { sha: '5e2a1b0', msg: 'Initial service', who: 'manual', status: 'superseded', time: 'yesterday', dur: '1m 31s' },
]
const LOGS = [
  ['12:04:31', 'info', 'GET /orders 200 18ms'],
  ['12:04:33', 'info', 'GET /orders/8812 200 9ms'],
  ['12:04:35', 'warn', 'slow query: 812ms (orders_by_customer)'],
  ['12:04:36', 'error', 'payment provider timeout after 5000ms'],
  ['12:04:36', 'info', 'retry 1/3 scheduled'],
  ['12:04:38', 'info', 'POST /payments 201 233ms'],
]

function ConsoleDemo() {
  const t = useTabs(CONSOLE_TABS, 'Deploys' as ConsoleTab)
  const [level, setLevel] = useState<'all' | 'warn' | 'error'>('all')
  const id = useId()
  return (
    <div className="console">
      <div className="console__chrome">
        <span className="console__crumbs"><span>acme</span>/<span>storefront</span>/<strong>shop-api</strong></span>
        <span className="tag tag--neutral">Illustrative · sample data</span>
      </div>
      <div className="console__meta">
        <span className="state state--live">Live</span>
        <code>shop-api.your-domain.example</code>
        <span className="muted">Web service · Python · 0.5 CPU · 512 MB</span>
      </div>
      <div className="console__tabs" role="tablist" aria-label="Service views" onKeyDown={t.onKeyDown}>
        {CONSOLE_TABS.map((name) => (
          <button key={name} type="button" role="tab" id={`${id}-${name}`} aria-controls={`${id}-${name}-panel`}
            aria-selected={t.tab === name} tabIndex={t.tab === name ? 0 : -1}
            ref={(el) => { t.refs.current[name] = el }} onClick={() => t.setTab(name)}>{name}</button>
        ))}
      </div>
      <div className="console__panel" role="tabpanel" id={`${id}-${t.tab}-panel`} aria-labelledby={`${id}-${t.tab}`} tabIndex={0}>
        {t.tab === 'Deploys' ? (
          <table className="dtable">
            <thead><tr><th scope="col">Commit</th><th scope="col">Trigger</th><th scope="col">Status</th><th scope="col">Duration</th><th scope="col">When</th></tr></thead>
            <tbody>
              {DEPLOYS.map((d) => (
                <tr key={d.sha}>
                  <td><code>{d.sha}</code> <span className="dtable__msg">{d.msg}</span></td>
                  <td className="muted">{d.who}</td>
                  <td><span className={`state state--${d.status}`}>{d.status}</span></td>
                  <td className="num">{d.dur}</td>
                  <td className="muted">{d.time}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : t.tab === 'Logs' ? (
          <div className="logs">
            <div className="logs__bar" role="group" aria-label="Filter by level">
              {(['all', 'warn', 'error'] as const).map((l) => (
                <button key={l} type="button" aria-pressed={level === l} onClick={() => setLevel(l)}>{l === 'all' ? 'All levels' : `${l}+`}</button>
              ))}
              <span className="logs__tail"><span className="dot" aria-hidden="true" />tailing</span>
            </div>
            <ol className="logs__lines">
              {LOGS.filter(([, lv]) => level === 'all' || (level === 'warn' ? lv !== 'info' : lv === 'error')).map(([ts, lv, msg], i) => (
                <li key={i} data-level={lv}><time>{ts}</time><span className="logs__lv">{lv}</span><span>{msg}</span></li>
              ))}
            </ol>
          </div>
        ) : (
          <dl className="envlist">
            {[['DATABASE_URL', 'secret', '••••••••••••'], ['PAYMENTS_KEY', 'secret', '••••••••••••'], ['LOG_LEVEL', 'plain', 'info'], ['PORT', 'set by Rover', '10000']].map(([k, kind, v]) => (
              <div key={k}><dt><code>{k}</code></dt><dd><span className="muted">{kind}</span><code>{v}</code></dd></div>
            ))}
            <p className="envlist__note">Secret values are write-only: after saving, the dashboard shows that a value exists, never the value.</p>
          </dl>
        )}
      </div>
    </div>
  )
}

/* ---- 04 Network plan: how services connect (and don't) -------------------------------------- */
type PlanPart = 'edge' | 'nets' | 'egress' | 'control'
const PLAN_LEGEND: { id: PlanPart; title: string; text: string }[] = [
  { id: 'edge', title: 'HTTPS edge', text: 'All public traffic enters through the edge: a generated hostname, plus custom domains once verified by a DNS TXT record.' },
  { id: 'nets', title: 'One network per service', text: 'Each service runs on its own network. Services can’t reach each other, so a compromised app stays contained.' },
  { id: 'egress', title: 'Your data, outside', text: 'Persistent data lives in a database you connect with an encrypted DATABASE_URL. Managed PostgreSQL is planned.' },
  { id: 'control', title: 'Control plane, never attached', text: 'The part of Rover that stores accounts and secrets never joins a service network and never builds or runs your code.' },
]

function NetworkPlan() {
  const [part, setPart] = useState<PlanPart | null>(null)
  const on = (p: PlanPart) => (part === null || part === p ? '' : ' is-dim')
  return (
    <div className="netplan">
      <svg viewBox="0 0 660 360" className="netplan__svg" role="img" aria-label="Plan of how a Rover service connects: internet traffic passes through the HTTPS edge into isolated per-service networks; services reach an external database; the control plane is separate.">
        <defs>
          <marker id="np-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 8 4 0 8z" className="np-arrowhead" />
          </marker>
        </defs>
        <g className={`np-g${on('edge')}`}>
          <rect x="16" y="150" width="92" height="56" className="np-box np-box--ghost" />
          <text x="62" y="182" className="np-t" textAnchor="middle">Internet</text>
          <line x1="108" y1="178" x2="160" y2="178" className="np-line np-line--lit" markerEnd="url(#np-arrow)" />
          <rect x="162" y="118" width="104" height="120" className="np-box np-box--accent" />
          <text x="214" y="170" className="np-t np-t--b" textAnchor="middle">HTTPS edge</text>
          <text x="214" y="188" className="np-s" textAnchor="middle">TLS · domains</text>
          <path d="M266 160 H300 V100 H336" className="np-line np-line--lit" markerEnd="url(#np-arrow)" />
          <path d="M266 196 H300 V262 H336" className="np-line np-line--lit" markerEnd="url(#np-arrow)" />
        </g>
        <g className={`np-g${on('nets')}`}>
          <rect x="320" y="40" width="168" height="120" className="np-net" />
          <text x="330" y="58" className="np-s">net · shop-api</text>
          <rect x="338" y="72" width="132" height="58" className="np-box" />
          <text x="404" y="98" className="np-t np-t--b" textAnchor="middle">shop-api</text>
          <text x="404" y="116" className="np-s" textAnchor="middle">web service</text>
          <rect x="320" y="202" width="168" height="120" className="np-net" />
          <text x="330" y="220" className="np-s">net · docs-site</text>
          <rect x="338" y="234" width="132" height="58" className="np-box" />
          <text x="404" y="260" className="np-t np-t--b" textAnchor="middle">docs-site</text>
          <text x="404" y="278" className="np-s" textAnchor="middle">web service</text>
          <line x1="404" y1="160" x2="404" y2="202" className="np-line np-line--blocked" />
          <g className="np-x" transform="translate(404 181)"><path d="M-6 -6 6 6 M6 -6 -6 6" /></g>
          <text x="414" y="185" className="np-s">no route</text>
        </g>
        <g className={`np-g${on('egress')}`}>
          <path d="M470 101 H516 V286 H540" className="np-line np-line--dash" markerEnd="url(#np-arrow)" />
          <text x="522" y="196" className="np-s" transform="rotate(-90 522 196)" textAnchor="middle">DATABASE_URL</text>
          <rect x="542" y="256" width="104" height="60" className="np-box np-box--ghost" />
          <text x="594" y="282" className="np-t" textAnchor="middle">Your database</text>
          <text x="594" y="299" className="np-s" textAnchor="middle">external</text>
        </g>
        <g className={`np-g${on('control')}`}>
          <rect x="542" y="40" width="104" height="72" className="np-box np-box--ink" />
          <text x="594" y="70" className="np-t np-t--inv" textAnchor="middle">Control plane</text>
          <text x="594" y="88" className="np-s np-s--inv" textAnchor="middle">holds secrets</text>
          <rect x="542" y="140" width="104" height="56" className="np-box" />
          <text x="594" y="166" className="np-t" textAnchor="middle">Build workers</text>
          <text x="594" y="183" className="np-s" textAnchor="middle">BuildKit</text>
          <line x1="594" y1="112" x2="594" y2="138" className="np-line np-line--dash" markerEnd="url(#np-arrow)" />
        </g>
      </svg>
      <ul className="netplan__legend">
        {PLAN_LEGEND.map((l, i) => (
          <li key={l.id}>
            <button type="button" aria-pressed={part === l.id} onMouseEnter={() => setPart(l.id)} onMouseLeave={() => setPart(null)}
              onFocus={() => setPart(l.id)} onBlur={() => setPart(null)} onClick={() => setPart((p) => (p === l.id ? null : l.id))}>
              <span className="netplan__n">{String.fromCharCode(65 + i)}</span>
              <span><strong>{l.title}</strong>{l.text}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

/* ---- page ---------------------------------------------------------------------------------------- */
export function HomePage() {
  usePageMeta(null)
  return (
    <>
      <section className="hero" aria-labelledby="hero-title">
        <div className="hero__inner">
          <div className="hero__copy">
            <p className="hero__eyebrow"><span className="dot" aria-hidden="true" />Developer cloud · early access</p>
            <h1 id="hero-title">Ship from Git. <span>See exactly what runs.</span></h1>
            <p className="hero__lead">
              Rover builds your repository on an isolated worker, health-checks the release, and runs it as a managed web
              service. Every deploy, log line and setting stays a record you can read.
            </p>
            <div className="hero__actions">
              <Link className="btn btn--primary btn--lg" to="/register">Start building</Link>
              <Link className="btn btn--secondary btn--lg" to="/docs/getting-started">Read the quickstart</Link>
            </div>
            <dl className="hero__facts">
              <div><dt>Runtimes</dt><dd>Node.js · Next.js · Python · Django · Go · Rust · Java · Dockerfile</dd></div>
              <div><dt>Sources</dt><dd>Public Git or GitHub App</dd></div>
              <div><dt>Plan</dt><dd>Free tier, no card</dd></div>
            </dl>
          </div>
          <div className="hero__drawing">
            <ArchitectureDrawing />
          </div>
        </div>
      </section>

      <Sheet index="01" label="Workflow" title={<>From a push to a live URL, <em>and who does each part.</em></>}
        lead="Five stages, the same every time. A failed build or a failed health check never replaces the version that is already serving traffic.">
        <Swimlane />
      </Sheet>

      <Sheet index="02" label="Workloads" tone="surface" title="What you can run today, and what is still on the drawing board."
        lead="Availability is stated, not implied. Planned workloads link to pages that explain what to use in the meantime.">
        <Workloads />
      </Sheet>

      <Sheet index="03" label="Console" title="A service page that answers the next question."
        lead="Overview, events, deploys, logs, metrics, environment, domains and settings: one service, one page, with breadcrumbs back to its project.">
        <div className="split split--wide">
          <ConsoleDemo />
          <ul className="notes">
            <li><strong>Deploys are records.</strong> Commit, trigger, settings, logs and outcome are fixed when the deploy runs.</li>
            <li><strong>Roll back in one action.</strong> Rolling back reuses the image that was already built, so nothing is rebuilt.</li>
            <li><strong>Honest gaps.</strong> If a metric isn’t measured on your installation, the console says “not measured” instead of drawing zero.</li>
          </ul>
        </div>
      </Sheet>

      <Sheet index="04" label="Architecture" tone="surface" title="Isolation you can point at."
        lead="Services are separated by default. Hover or focus a part of the plan to see what it does.">
        <NetworkPlan />
      </Sheet>

      <Sheet index="05" label="Observability" title="Logs and metrics from the runtime, not estimates.">
        <div className="split">
          <div className="terminal" role="img" aria-label="Sample runtime log output">
            <p className="terminal__head"><span>runtime · shop-api</span><span>illustrative</span></p>
            <pre>{`12:04:31  INFO   GET /orders 200 18ms
12:04:35  WARN   slow query: 812ms
12:04:36  ERROR  payment provider timeout
12:04:36  INFO   retry 1/3 scheduled
12:04:38  INFO   POST /payments 201 233ms`}</pre>
          </div>
          <dl className="specs">
            <div><dt>Logs</dt><dd>Build, deploy and runtime, streamed live. Search, filter by severity and time, pause, copy or download.</dd></div>
            <div><dt>Metrics</dt><dd>CPU, memory, network, restarts and health, sampled every 30 seconds.</dd></div>
            <div><dt>Events</dt><dd>Deploy, service, environment and domain changes on one timeline, with who made them.</dd></div>
            <div><dt>Controls</dt><dd>Restart, stop, start and roll back from the service page.</dd></div>
          </dl>
        </div>
      </Sheet>

      <Sheet index="06" label="Security" tone="ink" title="Built on the assumption that code is untrusted."
        lead="Rover runs other people’s code, so the system is split into three planes that never share a machine.">
        <div className="planes">
          {[
            ['Control plane', 'Accounts, sessions, encrypted secrets, the audit log. Never builds or runs customer code.'],
            ['Build plane', 'Isolated BuildKit workers. Secrets arrive as build secrets and are masked in logs.'],
            ['Runtime plane', 'Containers drop all Linux capabilities, run as non-root on a read-only filesystem, with CPU, memory and process limits.'],
          ].map(([t, d], i) => (
            <div key={t} className="planes__col">
              <span className="planes__n">P{i + 1}</span>
              <h3>{t}</h3>
              <p>{d}</p>
            </div>
          ))}
        </div>
        <p className="planes__note">
          Rover holds no SOC 2, ISO 27001 or HIPAA certification and makes no compliance claims.{' '}
          <Link to="/security">Read the full security model, including what’s still planned <ArrowRight size={14} aria-hidden="true" /></Link>
        </p>
      </Sheet>

      <Sheet index="07" label="Pricing" title="Start free. Limits you can read."
        lead="Plans and quotas below are read from this installation’s live plan configuration. Hitting a limit blocks new deploys; running services keep running.">
        <PlanCards />
        <p className="more"><Link to="/pricing">Compare plans in detail <ArrowRight size={14} aria-hidden="true" /></Link></p>
      </Sheet>

      <Sheet index="08" label="Developers" tone="surface" title="The contract is small.">
        <div className="split split--docs">
          <div className="codecard">
            <p className="codecard__head"><span>main.py</span><span>the whole requirement</span></p>
            <pre><code>{`from fastapi import FastAPI

app = FastAPI()

@app.get("/healthz")          # 1. answer a health check
def health():
    return {"ok": True}

# 2. listen on $PORT
# 3. keep state outside the container
# start: uvicorn main:app --host 0.0.0.0 --port $PORT`}</code></pre>
          </div>
          <ul className="doclinks">
            {DEVELOPERS.map((d) => {
              const external = d.href.startsWith('/api/')
              const body = <><span className="doclinks__t">{d.title}</span><span className="doclinks__d">{d.description}</span>
                <ArrowUpRight size={16} aria-hidden="true" /></>
              return <li key={d.href}>{external ? <a href={d.href}>{body}</a> : <Link to={d.href}>{body}</Link>}</li>
            })}
          </ul>
        </div>
      </Sheet>

      <Sheet index="09" label="Questions" title="Before you push.">
        <dl className="faq">
          {[
            ['What can I deploy?', 'Web services in Node.js, Python (including Django), Go, Rust or Java, anything with a Dockerfile, and front-end apps (React, Vite, Next.js) served by Node.js.'],
            ['Are free services always on?', 'No. Free services may sleep after inactivity. They are meant for development and hobby projects.'],
            ['Do I need to connect GitHub?', 'Not for public repositories. The GitHub App adds private repositories, commit selection and auto-deploy.'],
            ['What happens at a limit?', 'New deploys are blocked until the next period; running services keep running. There are no surprise charges.'],
            ['How is my code isolated?', 'Builds run on dedicated workers; each service runs in its own hardened container and network. Production installations should add a sandboxed runtime such as gVisor.'],
            ['Is Rover production-ready?', 'Rover is in early development. The production guide lists what to configure before launch and what isn’t available yet.'],
          ].map(([q, a]) => <div key={q}><dt>{q}</dt><dd>{a}</dd></div>)}
        </dl>
      </Sheet>

      <section className="closer" aria-labelledby="closer-title">
        <div className="closer__inner">
          <span className="crop crop--tl" aria-hidden="true" /><span className="crop crop--tr" aria-hidden="true" />
          <span className="crop crop--bl" aria-hidden="true" /><span className="crop crop--br" aria-hidden="true" />
          <h2 id="closer-title">Push something.<br /><span>We’ll draw you the rest.</span></h2>
          <div className="closer__actions">
            <Link className="btn btn--primary btn--lg" to="/register">Start building</Link>
            <Link className="btn btn--ghost btn--lg" to="/docs/getting-started">Getting started guide <ArrowRight size={16} aria-hidden="true" /></Link>
          </div>
        </div>
      </section>
    </>
  )
}
