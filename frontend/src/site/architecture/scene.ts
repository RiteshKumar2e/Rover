import {
  AmbientLight, BoxGeometry, BufferGeometry, Color, DirectionalLight, EdgesGeometry, Group, HemisphereLight, Line,
  LineBasicMaterial, LineDashedMaterial, LineSegments, Mesh, MeshStandardMaterial, OrthographicCamera, PCFShadowMap,
  PlaneGeometry, Raycaster, Scene, ShadowMaterial, Vector2, Vector3, WebGLRenderer,
} from 'three'
import {
  EDGES, NETWORK, NODES, NODE_BY_ID, PHASES, VIEW, connectedTo, litEdges, nodeState, type NodeId, type Phase,
} from './model'

export interface Palette { paper: string; surface: string; ink: string; line: string; muted: string; accent: string; live: string }
export interface SceneState { phase: Phase; selected: NodeId | null; hovered: NodeId | null }
export interface ArchScene {
  update(state: SceneState): void
  setPalette(p: Palette): void
  pointer(nx: number | null, ny: number | null): void
  pick(nx: number, ny: number): NodeId | null
  resize(width: number, height: number): void
  dispose(): void
}

const ease = (t: number) => 1 - Math.pow(1 - t, 3)
const lerp = (a: number, b: number, t: number) => a + (b - a) * t

/**
 * Builds the isometric deploy drawing in WebGL. Renders on demand: the loop runs only while
 * something is moving (packet, camera ease) and stops when the scene settles.
 */
export function createArchScene(canvas: HTMLCanvasElement, palette: Palette,
  onLabels: (pos: Record<NodeId | 'network', [number, number]>) => void, lowPower: boolean): ArchScene {
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'low-power' })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, lowPower ? 1.5 : 2))
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = PCFShadowMap

  const scene = new Scene()
  const camera = new OrthographicCamera(-1, 1, 1, -1, 0.1, 200)
  const world = new Group()
  scene.add(world)

  // Light: top faces brightest, +x faces mid, +z faces darkest (reads like a shaded technical drawing).
  const hemi = new HemisphereLight(0xffffff, 0xb9b2a4, 0.9)
  const ambient = new AmbientLight(0xffffff, 0.25)
  const sun = new DirectionalLight(0xffffff, 2.1)
  sun.position.set(5, 12, 1.5)
  sun.castShadow = true
  sun.shadow.mapSize.set(lowPower ? 512 : 1024, lowPower ? 512 : 1024)
  Object.assign(sun.shadow.camera, { left: -14, right: 14, top: 10, bottom: -10, near: 1, far: 40 })
  sun.shadow.radius = 4
  scene.add(hemi, ambient, sun)

  // Ground: catches soft shadows only; the paper colour comes from the page behind the canvas.
  const ground = new Mesh(new PlaneGeometry(40, 30), new ShadowMaterial({ opacity: 0.07 }))
  ground.rotation.x = -Math.PI / 2
  ground.receiveShadow = true
  world.add(ground)

  // Drafting grid limited to the drawing area.
  const gridMat = new LineBasicMaterial({ transparent: true, opacity: 0.5 })
  const gridPts: Vector3[] = []
  for (let x = -9; x <= 11; x++) gridPts.push(new Vector3(x, 0, -6.5), new Vector3(x, 0, 6.5))
  for (let z = -6; z <= 6; z++) gridPts.push(new Vector3(-9.5, 0, z), new Vector3(11.5, 0, z))
  const grid = new LineSegments(new BufferGeometry().setFromPoints(gridPts), gridMat)
  world.add(grid)

  // Private-network boundary.
  const netMat = new LineDashedMaterial({ dashSize: 0.22, gapSize: 0.16 })
  const { x0, x1, z0, z1 } = NETWORK
  const net = new Line(new BufferGeometry().setFromPoints([
    new Vector3(x0, 0.01, z0), new Vector3(x1, 0.01, z0), new Vector3(x1, 0.01, z1), new Vector3(x0, 0.01, z1), new Vector3(x0, 0.01, z0),
  ]), netMat)
  net.computeLineDistances()
  world.add(net)

  // Routes: flat strips on the ground, one material per edge so they can light independently.
  const edgeMats = new Map<string, MeshStandardMaterial>()
  for (const e of EDGES) {
    const mat = new MeshStandardMaterial({ roughness: 0.9 })
    edgeMats.set(e.id, mat)
    for (let i = 0; i < e.points.length - 1; i++) {
      const [ax, az] = e.points[i]
      const [bx, bz] = e.points[i + 1]
      const len = Math.hypot(bx - ax, bz - az)
      const strip = new Mesh(new BoxGeometry(ax === bx ? 0.08 : len + 0.08, 0.02, ax === bx ? len + 0.08 : 0.08), mat)
      strip.position.set((ax + bx) / 2, 0.01, (az + bz) / 2)
      world.add(strip)
    }
  }

  // Nodes: machined slabs with ink outlines.
  const geoCache = new Map<string, BoxGeometry>()
  const getGeo = (w: number, h: number, d: number) => {
    const k = `${w}|${h}|${d}`
    if (!geoCache.has(k)) geoCache.set(k, new BoxGeometry(w, h, d))
    return geoCache.get(k)!
  }
  const outlineMat = new LineBasicMaterial({ transparent: true })
  const nodeParts = new Map<NodeId, { mesh: Mesh; mat: MeshStandardMaterial; role: string; outline: LineSegments }[]>()
  const pickables: Mesh[] = []
  for (const n of NODES) {
    const parts: { mesh: Mesh; mat: MeshStandardMaterial; role: string; outline: LineSegments }[] = []
    for (const b of n.boxes) {
      const geo = getGeo(b.w, b.h, b.d)
      const mat = new MeshStandardMaterial({ roughness: 0.82, metalness: 0, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 })
      const mesh = new Mesh(geo, mat)
      mesh.position.set(b.x, b.y + b.h / 2, b.z)
      mesh.castShadow = true
      mesh.receiveShadow = true
      mesh.userData.node = n.id
      const outline = new LineSegments(new EdgesGeometry(geo), outlineMat.clone())
      outline.position.copy(mesh.position)
      world.add(mesh, outline)
      pickables.push(mesh)
      parts.push({ mesh, mat, role: b.role, outline })
    }
    nodeParts.set(n.id, parts)
  }

  // The build artifact that travels along the deploy path.
  const packetMat = new MeshStandardMaterial({ roughness: 0.6, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 })
  const packet = new Mesh(getGeo(0.42, 0.42, 0.42), packetMat)
  packet.castShadow = true
  const packetOutline = new LineSegments(new EdgesGeometry(getGeo(0.42, 0.42, 0.42)), new LineBasicMaterial())
  packet.add(packetOutline)
  world.add(packet)

  /* ---- state ------------------------------------------------------------------------------ */
  let pal = palette
  let state: SceneState = { phase: 0, selected: null, hovered: null }
  const anchorOf = (id: NodeId) => {
    const a = NODE_BY_ID[id].anchor
    return new Vector3(a[0], a[1] + 0.38, a[2])
  }
  const packetFrom = anchorOf('repo')
  const packetTo = anchorOf('repo')
  packet.position.copy(packetTo)
  let packetT = 1
  let packetStart = 0

  // Camera: starts slightly raised and turned, eases to true isometric; pointer adds gentle parallax.
  const cam = { az: 0.2, el: 0.12, zoom: 0.9, fx: 0, fz: 0 }
  const camTarget = { az: 0, el: 0, zoom: 1, fx: 0, fz: 0 }
  const ISO_AZ = Math.PI / 4
  const ISO_EL = Math.atan(1 / Math.SQRT2)

  function placeCamera() {
    const az = ISO_AZ + cam.az
    const el = ISO_EL + cam.el
    const r = 40
    const target = new Vector3(cam.fx, 0, cam.fz)
    camera.position.set(target.x + r * Math.cos(el) * Math.sin(az), r * Math.sin(el), target.z + r * Math.cos(el) * Math.cos(az))
    camera.lookAt(target)
    camera.zoom = cam.zoom
    camera.updateProjectionMatrix()
  }

  function setFrustum(width: number, height: number) {
    // Fit VIEW into the canvas, centred, keeping the isometric scale shared with the SVG.
    const aspect = width / Math.max(1, height)
    let w = VIEW.width
    let h = VIEW.height
    if (aspect > w / h) w = h * aspect
    else h = w / aspect
    const cx = VIEW.minX + VIEW.width / 2
    const cy = -(VIEW.minY + VIEW.height / 2)
    camera.left = cx - w / 2
    camera.right = cx + w / 2
    camera.top = cy + h / 2
    camera.bottom = cy - h / 2
  }

  function applyPalette() {
    const c = (v: string) => new Color(v)
    gridMat.color = c(pal.line)
    gridMat.opacity = 0.55
    netMat.color = c(pal.muted)
    packetMat.color = c(pal.accent)
    ;(packetOutline.material as LineBasicMaterial).color = c(pal.ink)
    applyState()
  }

  function applyState() {
    const lit = litEdges(state.phase)
    const focus = state.selected ? connectedTo(state.selected) : null
    for (const e of EDGES) {
      const mat = edgeMats.get(e.id)!
      const isLit = lit.has(e.id)
      const dim = focus && !focus.edges.has(e.id)
      mat.color = new Color(focus?.edges.has(e.id) ? pal.accent : isLit ? pal.accent : pal.line)
      mat.transparent = true
      mat.opacity = dim ? 0.25 : 1
    }
    for (const n of NODES) {
      const s = nodeState(n.id, state.phase)
      const dim = focus && !focus.nodes.has(n.id)
      const hot = state.hovered === n.id || state.selected === n.id
      for (const p of nodeParts.get(n.id)!) {
        let col = pal.surface
        if (p.role === 'instance' && s === 'live') col = pal.live
        else if (p.role !== 'base' && s === 'active') col = pal.accent
        p.mat.color = new Color(col)
        p.mat.transparent = true
        p.mat.opacity = dim ? 0.35 : 1
        const om = p.outline.material as LineBasicMaterial
        om.color = new Color(hot || s === 'active' ? pal.accent : pal.ink)
        om.opacity = dim ? 0.2 : s === 'idle' && !hot ? 0.45 : 0.9
      }
    }
    netMat.opacity = focus && !focus.nodes.has('service') ? 0.2 : 0.8
    netMat.transparent = true
  }

  /* ---- render loop (on demand) -------------------------------------------------------------- */
  let raf = 0
  let width = 1
  let height = 1
  const tmp = new Vector3()

  function emitLabels() {
    const out = {} as Record<NodeId | 'network', [number, number]>
    for (const n of NODES) {
      tmp.set(...n.anchor).project(camera)
      out[n.id] = [(tmp.x + 1) * 50, (1 - tmp.y) * 50]
    }
    tmp.set(NETWORK.x1 - 0.2, 0, NETWORK.z1).project(camera)
    out.network = [(tmp.x + 1) * 50, (1 - tmp.y) * 50]
    onLabels(out)
  }

  function frame(now: number) {
    raf = 0
    let moving = false
    for (const k of ['az', 'el', 'zoom', 'fx', 'fz'] as const) {
      const next = lerp(cam[k], camTarget[k], 0.08)
      if (Math.abs(next - camTarget[k]) > 0.0004) moving = true
      cam[k] = Math.abs(next - camTarget[k]) > 0.0004 ? next : camTarget[k]
    }
    if (packetT < 1) {
      packetT = Math.min(1, (now - packetStart) / 900)
      const t = ease(packetT)
      packet.position.lerpVectors(packetFrom, packetTo, t)
      packet.position.y += Math.sin(Math.PI * t) * 1.1
      packet.rotation.y = t * Math.PI / 2
      moving = true
    }
    placeCamera()
    renderer.render(scene, camera)
    emitLabels()
    if (moving) raf = requestAnimationFrame(frame)
  }
  const kick = () => { if (!raf) raf = requestAnimationFrame(frame) }

  applyPalette()

  return {
    update(next) {
      if (next.phase !== state.phase) {
        packetFrom.copy(packet.position)
        packetTo.copy(anchorOf(PHASES[next.phase].node))
        // A fresh deploy restarts at the repository without travelling backwards across the drawing.
        if (next.phase === 0) { packetFrom.copy(packetTo); packetFrom.y += 1.4 }
        packetT = 0
        packetStart = performance.now()
      }
      if (next.selected !== state.selected) {
        const a = next.selected ? NODE_BY_ID[next.selected].anchor : null
        camTarget.zoom = a ? 1.1 : 1
        camTarget.fx = a ? a[0] * 0.3 : 0
        camTarget.fz = a ? a[2] * 0.3 : 0
      }
      state = next
      applyState()
      kick()
    },
    setPalette(p) { pal = p; applyPalette(); kick() },
    pointer(nx, ny) {
      camTarget.az = nx === null ? 0 : nx * 0.05
      camTarget.el = ny === null ? 0 : -ny * 0.03
      kick()
    },
    pick(nx, ny) {
      const ray = new Raycaster()
      ray.setFromCamera(new Vector2(nx, ny), camera)
      const hit = ray.intersectObjects(pickables, false)[0]
      return (hit?.object.userData.node as NodeId | undefined) ?? null
    },
    resize(w, h) {
      width = w
      height = h
      renderer.setSize(width, height, false)
      setFrustum(width, height)
      kick()
    },
    dispose() {
      cancelAnimationFrame(raf)
      scene.traverse((o) => {
        const m = o as Mesh
        m.geometry?.dispose?.()
        const mat = m.material as MeshStandardMaterial | MeshStandardMaterial[] | undefined
        if (Array.isArray(mat)) mat.forEach((x) => x.dispose())
        else mat?.dispose?.()
      })
      renderer.dispose()
    },
  }
}
