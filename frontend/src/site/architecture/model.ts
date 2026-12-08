/**
 * One deploy, drawn as an isometric plan. Both renderers (static SVG and WebGL) read this model and
 * share the same true-isometric projection, so labels and hit areas line up in either mode.
 *
 * World space: y is up, the ground is the x/z plane. The deploy path runs along +x.
 */

export type NodeId = 'repo' | 'build' | 'release' | 'service' | 'edge' | 'env' | 'logs'

/** An axis-aligned box. x/z is the centre of its footprint, y is its bottom. */
export interface Box { x: number; y: number; z: number; w: number; h: number; d: number; role: 'base' | 'detail' | 'instance' }

export interface ArchNode {
  id: NodeId
  index: string
  title: string
  /** What the stage actually does on Rover. Mirrors claims made elsewhere on the site. */
  detail: string
  boxes: Box[]
  /** Where the label anchors (top of the tallest box). */
  anchor: [number, number, number]
}

export interface ArchEdge { id: string; from: NodeId; to: NodeId; points: [number, number][] }

function box(x: number, z: number, w: number, d: number, h: number, y = 0, role: Box['role'] = 'base'): Box {
  return { x, y, z, w, h, d, role }
}

export const NODES: ArchNode[] = [
  {
    id: 'repo', index: '01', title: 'Repository',
    detail: 'A push to the tracked branch, or a manual deploy, pins one commit to an immutable deploy record.',
    boxes: [box(-7, 0, 2.2, 2.2, 0.16), box(-7, 0, 2.2, 2.2, 0.16, 0.28), box(-7, 0, 2.2, 2.2, 0.16, 0.56, 'detail')],
    anchor: [-7, 0.72, 0],
  },
  {
    id: 'build', index: '02', title: 'Build',
    detail: 'Runs on an isolated BuildKit worker, never on the control plane. Node.js, Python, Go, Rust, Java or any Dockerfile.',
    boxes: [box(-3.5, 0, 2.4, 2.4, 0.32), box(-3.5, 0, 1.1, 1.1, 0.62, 0.32, 'detail')],
    anchor: [-3.5, 0.94, 0],
  },
  {
    id: 'release', index: '03', title: 'Release',
    detail: 'The image starts as a hardened container and must pass its health check before it takes traffic.',
    boxes: [box(0, 0, 2.2, 2.2, 0.32), box(0, 0, 0.9, 0.9, 0.9, 0.32, 'detail')],
    anchor: [0, 1.22, 0],
  },
  {
    id: 'service', index: '04', title: 'Web service',
    detail: 'The running container: fixed CPU and memory from your plan, read-only filesystem apart from /tmp.',
    boxes: [box(4, 0, 3.2, 3.2, 0.36), box(3.35, -0.65, 1, 1, 0.95, 0.36, 'instance'), box(4.65, 0.65, 1, 1, 0.95, 0.36, 'instance')],
    anchor: [4, 1.31, 0],
  },
  {
    id: 'edge', index: '05', title: 'HTTPS edge',
    detail: 'A generated hostname plus verified custom domains, with Let’s Encrypt certificates when HTTPS is on.',
    boxes: [box(4, -4.6, 1.5, 1.5, 1.7)],
    anchor: [4, 1.7, -4.6],
  },
  {
    id: 'env', index: '06', title: 'Env & secrets',
    detail: 'Encrypted at rest, write-only in the dashboard, masked in logs, injected when the container starts.',
    boxes: [box(0, 4.2, 1.9, 1.9, 0.28), box(0, 4.2, 0.6, 0.6, 0.5, 0.28, 'detail')],
    anchor: [0, 0.78, 4.2],
  },
  {
    id: 'logs', index: '07', title: 'Logs & metrics',
    detail: 'Build, deploy and runtime logs streamed live. CPU, memory and restarts sampled from the runtime.',
    boxes: [box(8.2, 0, 2.2, 2.2, 0.28), box(8.2, -0.55, 1.6, 0.26, 0.12, 0.28, 'detail'),
      box(8.0, 0, 1.2, 0.26, 0.12, 0.28, 'detail'), box(8.35, 0.55, 1.9 - 0.4, 0.26, 0.12, 0.28, 'detail')],
    anchor: [8.2, 0.4, 0],
  },
]

export const EDGES: ArchEdge[] = [
  { id: 'repo-build', from: 'repo', to: 'build', points: [[-7, 0], [-3.5, 0]] },
  { id: 'build-release', from: 'build', to: 'release', points: [[-3.5, 0], [0, 0]] },
  { id: 'release-service', from: 'release', to: 'service', points: [[0, 0], [4, 0]] },
  { id: 'env-service', from: 'env', to: 'service', points: [[0, 4.2], [2.9, 4.2], [2.9, 0]] },
  { id: 'service-edge', from: 'service', to: 'edge', points: [[4, 0], [4, -4.6]] },
  { id: 'service-logs', from: 'service', to: 'logs', points: [[4, 0], [8.2, 0]] },
]

/** Dashed ground boundary: the service's private network. The edge sits outside it. */
export const NETWORK = { x0: 1.9, x1: 9.8, z0: -2.2, z1: 2.6, label: 'private network' }

/** Deploy pipeline phases. The packet visits PATH[phase]. */
export const PHASES = [
  { key: 'commit', label: 'Commit', node: 'repo', status: 'Commit received', line: '==> Fetching a41c9e2 from main' },
  { key: 'build', label: 'Build', node: 'build', status: 'Building image', line: '#5 RUN npm ci --omit=dev  ·  isolated worker' },
  { key: 'release', label: 'Health check', node: 'release', status: 'Checking health', line: '==> GET /healthz → 200 in 380 ms' },
  { key: 'live', label: 'Live', node: 'service', status: 'Live', line: '==> Traffic switched · previous instance drained' },
] as const satisfies readonly { key: string; label: string; node: NodeId; status: string; line: string }[]

export type Phase = 0 | 1 | 2 | 3

/** Edges lit at each phase (the work done so far, plus what a live service connects to). */
export function litEdges(phase: Phase): Set<string> {
  const lit = new Set<string>()
  if (phase >= 1) lit.add('repo-build')
  if (phase >= 2) lit.add('build-release')
  if (phase >= 3) ['release-service', 'env-service', 'service-edge', 'service-logs'].forEach((e) => lit.add(e))
  return lit
}

export function nodeState(id: NodeId, phase: Phase): 'done' | 'active' | 'live' | 'idle' {
  const order: NodeId[] = ['repo', 'build', 'release', 'service']
  const i = order.indexOf(id)
  if (phase === 3) return id === 'service' ? 'live' : i >= 0 || id === 'edge' || id === 'logs' || id === 'env' ? 'done' : 'idle'
  if (i < 0) return 'idle'
  return i < phase ? 'done' : i === phase ? 'active' : 'idle'
}

export function connectedTo(id: NodeId): { nodes: Set<NodeId>; edges: Set<string> } {
  const nodes = new Set<NodeId>([id])
  const edges = new Set<string>()
  for (const e of EDGES) {
    if (e.from === id || e.to === id) {
      edges.add(e.id)
      nodes.add(e.from)
      nodes.add(e.to)
    }
  }
  return { nodes, edges }
}

/* ---- true isometric projection (camera on the (1,1,1) diagonal) --------------------------- */
const R2 = Math.SQRT2
const R6 = Math.sqrt(6)

/** World → screen (y grows downward, as in SVG). Units stay in world scale. */
export function project(x: number, y: number, z: number): [number, number] {
  return [(x - z) / R2, (x + z - 2 * y) / R6]
}

/** Screen-space bounds of the drawing, padded. Shared by the SVG viewBox and the WebGL frustum. */
export const VIEW = (() => {
  const pts: [number, number][] = []
  for (const n of NODES) for (const b of n.boxes) {
    for (const dx of [-b.w / 2, b.w / 2]) for (const dz of [-b.d / 2, b.d / 2]) for (const y of [b.y, b.y + b.h]) {
      pts.push(project(b.x + dx, y, b.z + dz))
    }
  }
  for (const [x, z] of [[NETWORK.x0, NETWORK.z0], [NETWORK.x1, NETWORK.z1], [NETWORK.x0, NETWORK.z1], [NETWORK.x1, NETWORK.z0]]) {
    pts.push(project(x, 0, z))
  }
  const pad = 0.9
  const minX = Math.min(...pts.map((p) => p[0])) - pad
  const maxX = Math.max(...pts.map((p) => p[0])) + pad
  const minY = Math.min(...pts.map((p) => p[1])) - pad * 1.6
  const maxY = Math.max(...pts.map((p) => p[1])) + pad
  return { minX, minY, width: maxX - minX, height: maxY - minY }
})()

/** World point → percentage position inside the drawing frame. */
export function toPercent(x: number, y: number, z: number): [number, number] {
  const [sx, sy] = project(x, y, z)
  return [((sx - VIEW.minX) / VIEW.width) * 100, ((sy - VIEW.minY) / VIEW.height) * 100]
}

export const NODE_BY_ID = Object.fromEntries(NODES.map((n) => [n.id, n])) as Record<NodeId, ArchNode>
