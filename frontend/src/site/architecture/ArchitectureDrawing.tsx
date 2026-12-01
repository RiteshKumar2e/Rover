import { useCallback, useEffect, useRef, useState, type CSSProperties } from 'react'
import { useThemeMode } from '../../app/themeMode'
import {
  EDGES, NETWORK, NODES, NODE_BY_ID, PHASES, VIEW, connectedTo, litEdges, nodeState, project, toPercent,
  type Box, type NodeId, type Phase,
} from './model'
import type { ArchScene, Palette } from './scene'

const HOLD = [1500, 2100, 1900, 5200] as const // ms spent on each phase while playing
const SHAS = ['a41c9e2', '7be03fd', 'c19d4a8']
const STATE_WORD = { idle: 'waiting', active: 'in progress', done: 'done', live: 'live' } as const

/* ---- static SVG rendering (first paint, reduced motion, no WebGL) ------------------------------ */
const pt = (x: number, y: number, z: number) => project(x, y, z).join(',')

function Prism({ b }: { b: Box }) {
  const x0 = b.x - b.w / 2
  const x1 = b.x + b.w / 2
  const z0 = b.z - b.d / 2
  const z1 = b.z + b.d / 2
  const y0 = b.y
  const y1 = b.y + b.h
  return (
    <g className={`arch-box arch-box--${b.role}`}>
      <polygon className="arch-face-x" points={[pt(x1, y0, z0), pt(x1, y1, z0), pt(x1, y1, z1), pt(x1, y0, z1)].join(' ')} />
      <polygon className="arch-face-z" points={[pt(x0, y0, z1), pt(x1, y0, z1), pt(x1, y1, z1), pt(x0, y1, z1)].join(' ')} />
      <polygon className="arch-face-top" points={[pt(x0, y1, z0), pt(x1, y1, z0), pt(x1, y1, z1), pt(x0, y1, z1)].join(' ')} />
    </g>
  )
}

const GRID = (() => {
  const lines: string[] = []
  for (let x = -9; x <= 11; x++) lines.push(`M${pt(x, 0, -6.5)}L${pt(x, 0, 6.5)}`)
  for (let z = -6; z <= 6; z++) lines.push(`M${pt(-9.5, 0, z)}L${pt(11.5, 0, z)}`)
  return lines.join('')
})()

function SvgDrawing({ phase, selected, hovered, onHover, onSelect }: {
  phase: Phase; selected: NodeId | null; hovered: NodeId | null
  onHover: (id: NodeId | null) => void; onSelect: (id: NodeId) => void
}) {
  const lit = litEdges(phase)
  const focus = selected ? connectedTo(selected) : null
  const anchor = NODE_BY_ID[PHASES[phase].node].anchor
  const [px, py] = project(anchor[0], anchor[1] + 0.6, anchor[2])
  const { x0, x1, z0, z1 } = NETWORK
  return (
    <svg className="arch-svg" viewBox={`${VIEW.minX} ${VIEW.minY} ${VIEW.width} ${VIEW.height}`} aria-hidden="true"
      preserveAspectRatio="xMidYMid meet">
      <defs>
        <clipPath id="arch-grid-clip">
          <polygon points={[pt(-9.5, 0, -6.5), pt(11.5, 0, -6.5), pt(11.5, 0, 6.5), pt(-9.5, 0, 6.5)].join(' ')} />
        </clipPath>
      </defs>
      <path className="arch-grid" d={GRID} clipPath="url(#arch-grid-clip)" />
      <polygon className={`arch-network${focus && !focus.nodes.has('service') ? ' is-dim' : ''}`}
        points={[pt(x0, 0, z0), pt(x1, 0, z0), pt(x1, 0, z1), pt(x0, 0, z1)].join(' ')} />
      {EDGES.map((e) => (
        <polyline key={e.id} points={e.points.map(([x, z]) => pt(x, 0, z)).join(' ')}
          className={`arch-edge${lit.has(e.id) || focus?.edges.has(e.id) ? ' is-lit' : ''}${focus && !focus.edges.has(e.id) ? ' is-dim' : ''}`} />
      ))}
      {[...NODES].sort((a, b) => (a.boxes[0].x + a.boxes[0].z) - (b.boxes[0].x + b.boxes[0].z)).map((n) => (
        <g key={n.id} data-state={nodeState(n.id, phase)}
          className={`arch-node${focus && !focus.nodes.has(n.id) ? ' is-dim' : ''}${hovered === n.id || selected === n.id ? ' is-hot' : ''}`}
          onMouseEnter={() => onHover(n.id)} onMouseLeave={() => onHover(null)} onClick={() => onSelect(n.id)}>
          {n.boxes.map((b, i) => <Prism key={i} b={b} />)}
        </g>
      ))}
      <g className="arch-packet" style={{ transform: `translate(${px}px, ${py}px)` }}>
        <Prism b={{ x: 0, y: 0, z: 0, w: 0.42, h: 0.42, d: 0.42, role: 'detail' }} />
      </g>
    </svg>
  )
}

/* ---- capability checks -------------------------------------------------------------------------- */
function prefersReducedMotion() {
  return typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
}

function canUseWebGL(): boolean {
  if (typeof window === 'undefined' || prefersReducedMotion()) return false
  const conn = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection
  if (conn?.saveData) return false
  if (window.innerWidth < 720) return false
  try {
    const c = document.createElement('canvas')
    return !!(c.getContext('webgl2') || c.getContext('webgl'))
  } catch {
    return false
  }
}

/** Resolve the drawing tokens to concrete colours (custom properties may hold light-dark()). */
function readPalette(el: HTMLElement): Palette {
  const probe = document.createElement('span')
  probe.style.display = 'none'
  el.appendChild(probe)
  const read = (token: string, fallback: string) => {
    probe.style.color = fallback
    probe.style.color = `var(${token}, ${fallback})`
    return getComputedStyle(probe).color || fallback
  }
  const palette = {
    paper: read('--arch-paper', '#F5F3EE'), surface: read('--arch-surface', '#FFFFFF'), ink: read('--arch-ink', '#15161A'),
    line: read('--arch-line', '#DAD5CA'), muted: read('--arch-muted', '#8D8A83'), accent: read('--arch-accent', '#2E44D6'),
    live: read('--arch-live', '#11804B'),
  }
  probe.remove()
  return palette
}

/* ---- the drawing ------------------------------------------------------------------------------- */
export function ArchitectureDrawing() {
  const [reduced] = useState(prefersReducedMotion)
  const [phase, setPhase] = useState<Phase>(reduced ? 3 : 0)
  const [playing, setPlaying] = useState(!reduced)
  const [run, setRun] = useState(0)
  const [selected, setSelected] = useState<NodeId | null>(null)
  const [hovered, setHovered] = useState<NodeId | null>(null)
  const [inView, setInView] = useState(true)
  const [gl, setGl] = useState<'off' | 'loading' | 'on'>('off')
  const frame = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const sceneRef = useRef<ArchScene | null>(null)
  const labels = useRef<Partial<Record<NodeId | 'network', HTMLElement | null>>>({})
  const { mode } = useThemeMode()

  // Autoplay through the pipeline; pauses off-screen and when the visitor pauses it.
  useEffect(() => {
    if (!playing || !inView) return
    const t = window.setTimeout(() => {
      if (phase === 3) {
        setRun((r) => r + 1)
        setPhase(0)
      } else setPhase((phase + 1) as Phase)
    }, HOLD[phase])
    return () => window.clearTimeout(t)
  }, [phase, playing, inView])

  useEffect(() => {
    const el = frame.current
    if (!el || typeof IntersectionObserver === 'undefined') return
    const io = new IntersectionObserver(([e]) => setInView(e.isIntersecting), { threshold: 0.15 })
    io.observe(el)
    return () => io.disconnect()
  }, [])

  // Progressive enhancement: fetch the WebGL renderer only after first paint, when it can help.
  useEffect(() => {
    if (!canUseWebGL()) return
    let cancelled = false
    const idle = (window as Window & { requestIdleCallback?: (cb: () => void, o?: object) => number }).requestIdleCallback
    const start = () => {
      if (cancelled) return
      setGl('loading')
      import('./scene').then(({ createArchScene }) => {
        if (cancelled || !canvas.current || !frame.current) return
        try {
          const lowPower = (navigator.hardwareConcurrency ?? 8) <= 4
          sceneRef.current = createArchScene(canvas.current, readPalette(frame.current), (pos) => {
            for (const id of Object.keys(pos) as (NodeId | 'network')[]) {
              const b = labels.current[id]
              if (b) { b.style.left = `${pos[id][0]}%`; b.style.top = `${pos[id][1]}%` }
            }
          }, lowPower)
          const r = frame.current.getBoundingClientRect()
          sceneRef.current.resize(r.width, r.height)
          setGl('on')
        } catch {
          setGl('off')
        }
      }).catch(() => setGl('off'))
    }
    const handle = idle ? idle(start, { timeout: 1200 }) : window.setTimeout(start, 400)
    return () => {
      cancelled = true
      if (!idle) window.clearTimeout(handle)
      sceneRef.current?.dispose()
      sceneRef.current = null
    }
  }, [])

  useEffect(() => {
    const el = frame.current
    if (!el || gl !== 'on' || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(([e]) => sceneRef.current?.resize(e.contentRect.width, e.contentRect.height))
    ro.observe(el)
    const onLost = (ev: Event) => { ev.preventDefault(); setGl('off') }
    const c = canvas.current
    c?.addEventListener('webglcontextlost', onLost)
    return () => { ro.disconnect(); c?.removeEventListener('webglcontextlost', onLost) }
  }, [gl])

  useEffect(() => { sceneRef.current?.update({ phase, selected, hovered }) }, [phase, selected, hovered, gl])
  useEffect(() => {
    if (gl === 'on' && frame.current) {
      // Wait a frame so the theme's colour-scheme has applied before reading tokens.
      const id = requestAnimationFrame(() => frame.current && sceneRef.current?.setPalette(readPalette(frame.current)))
      return () => cancelAnimationFrame(id)
    }
  }, [mode, gl])

  const select = useCallback((id: NodeId) => setSelected((s) => (s === id ? null : id)), [])

  // Canvas pointer: parallax, hover and click picking.
  const ndc = (e: React.PointerEvent | React.MouseEvent) => {
    const r = frame.current!.getBoundingClientRect()
    return [((e.clientX - r.left) / r.width) * 2 - 1, -(((e.clientY - r.top) / r.height) * 2 - 1)] as const
  }
  const onPointerMove = (e: React.PointerEvent) => {
    if (gl !== 'on' || !sceneRef.current) return
    const [x, y] = ndc(e)
    if (!reduced) sceneRef.current.pointer(x, y)
    const hit = sceneRef.current.pick(x, y)
    if (hit !== hovered) setHovered(hit)
  }
  const onCanvasClick = (e: React.MouseEvent) => {
    if (!sceneRef.current) return
    const [x, y] = ndc(e)
    const hit = sceneRef.current.pick(x, y)
    if (hit) select(hit)
    else setSelected(null)
  }

  const info = hovered ?? selected
  const current = PHASES[phase]
  const sha = SHAS[run % SHAS.length]
  const jump = (p: Phase) => { setPlaying(false); setPhase(p) }

  return (
    <figure className="arch" data-gl={gl} aria-labelledby="arch-caption"
      onKeyDown={(e) => { if (e.key === 'Escape' && selected) { setSelected(null); e.stopPropagation() } }}>
      <figcaption id="arch-caption" className="visually-hidden">
        Illustrative drawing of one Rover deploy: a commit moves from the repository through an isolated build and a health-checked
        release to a running web service, which connects to the HTTPS edge, encrypted environment variables and live logs.
        Use the numbered buttons to inspect each part.
      </figcaption>
      <div className="arch-frame" ref={frame} onPointerMove={onPointerMove}
        onPointerLeave={() => { sceneRef.current?.pointer(null, null); setHovered(null) }}
        style={{ aspectRatio: `${VIEW.width} / ${VIEW.height}` } as CSSProperties}>
        <SvgDrawing phase={phase} selected={selected} hovered={hovered} onHover={setHovered} onSelect={select} />
        <canvas ref={canvas} className="arch-canvas" onClick={onCanvasClick} aria-hidden="true" />
        {NODES.map((n) => {
          const [lx, ly] = toPercent(...n.anchor)
          return (
            <button key={n.id} type="button" ref={(el) => { labels.current[n.id] = el }}
              className={`arch-label${selected === n.id ? ' is-selected' : ''}`} data-state={nodeState(n.id, phase)}
              style={gl === 'on' ? undefined : { left: `${lx}%`, top: `${ly}%` }} aria-pressed={selected === n.id}
              aria-describedby="arch-titleblock"
              onMouseEnter={() => setHovered(n.id)} onMouseLeave={() => setHovered(null)}
              onFocus={() => setHovered(n.id)} onBlur={() => setHovered(null)} onClick={() => select(n.id)}>
              <span className="arch-label__index">{n.index}</span>
              <span className="arch-label__title">{n.title}</span>
            </button>
          )
        })}
        <span className="arch-network-label" ref={(el) => { labels.current.network = el }} style={gl === 'on' ? undefined : (() => {
          const [x, y] = toPercent(NETWORK.x1 - 0.2, 0, NETWORK.z1)
          return { left: `${x}%`, top: `${y}%` }
        })()} aria-hidden="true">{NETWORK.label}</span>
      </div>

      <div className="arch-titleblock" id="arch-titleblock" aria-live="polite">
        {info ? (
          <>
            <span className="arch-titleblock__k">{NODE_BY_ID[info].index} · {STATE_WORD[nodeState(info, phase)]}</span>
            <strong>{NODE_BY_ID[info].title}</strong>
            <span>{NODE_BY_ID[info].detail}</span>
          </>
        ) : (
          <>
            <span className="arch-titleblock__k">DWG 01 · shop-api · {sha} · illustrative</span>
            <strong>{current.status}</strong>
            <span className="mono">{current.line.replace('a41c9e2', sha)}</span>
          </>
        )}
      </div>

      <div className="arch-pipeline">
        <ol className="arch-steps" aria-label="Deploy stages">
          {PHASES.map((p, i) => (
            <li key={p.key}>
              <button type="button" className="arch-step" aria-current={i === phase ? 'step' : undefined}
                data-state={i < phase ? 'done' : i === phase ? (phase === 3 ? 'live' : 'active') : 'idle'}
                onClick={() => jump(i as Phase)}>
                <span className="arch-step__bar" aria-hidden="true" />
                <span className="arch-step__label">{p.label}</span>
              </button>
            </li>
          ))}
        </ol>
        <button type="button" className="arch-control" onClick={() => {
          if (playing) setPlaying(false)
          else { if (phase === 3) { setRun((r) => r + 1); setPhase(0) } setPlaying(true) }
        }}>
          {playing ? 'Pause' : phase === 3 ? 'Replay' : 'Play'}
        </button>
      </div>
    </figure>
  )
}
