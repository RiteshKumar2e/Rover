/**
 * Deployment guides. No public repositories exist for these yet, so none are linked:
 * each guide contains the files and settings to create one yourself.
 */
export interface Template {
  slug: string; name: string; description: string; runtime: string; category: 'API' | 'Frontend' | 'Full-stack' | 'Worker' | 'Container'
  available: boolean; settings: [string, string][]; env: [string, string][]; files: { path: string; lang: string; code: string }[]
  steps: string[]; docs: string
}

const health = 'Health check path: /healthz'

export const TEMPLATES: Template[] = [
  { slug: 'node-express-api', name: 'Node.js API (Express)', category: 'API', runtime: 'Node.js', available: true,
    description: 'A minimal JSON API with a health endpoint, ready for Rover’s port and health check contract.',
    settings: [['Runtime', 'Auto-detect (Node.js)'], ['Build command', 'npm ci'], ['Start command', 'npm start'], ['Health check', '/healthz']],
    env: [['NODE_ENV', 'production (set by Rover’s Node image)']],
    files: [
      { path: 'package.json', lang: 'json', code: '{\n  "type": "module",\n  "scripts": { "start": "node server.js" },\n  "dependencies": { "express": "^4.21.0" }\n}' },
      { path: 'server.js', lang: 'javascript', code: "import express from 'express'\n\nconst app = express()\napp.get('/healthz', (_req, res) => res.json({ ok: true }))\napp.get('/', (_req, res) => res.json({ hello: 'rover' }))\n\nconst port = process.env.PORT || 10000\napp.listen(port, '0.0.0.0', () => console.log(`listening on ${port}`))" },
    ],
    steps: ['Push these files to a repository.', 'New service → paste the repository URL → Auto-detect.', `Set ${health} in Configure.`, 'Create and deploy.'], docs: '/docs/nodejs' },
  { slug: 'react-vite', name: 'React + Vite', category: 'Frontend', runtime: 'Node.js', available: true,
    description: 'A single-page app built with Vite and served by Rover’s Node.js server with client-side routing.',
    settings: [['Runtime', 'Auto-detect (Node.js · Vite)'], ['Build command', 'npm ci && npm run build'], ['Start command', 'node .rover/spa-server.mjs dist']],
    env: [['VITE_API_URL', 'Public URL of your API (embedded in the bundle, not secret)']],
    files: [{ path: 'terminal', lang: 'bash', code: 'npm create vite@latest my-app -- --template react-ts\ncd my-app && git init && git add . && git commit -m "init"' }],
    steps: ['Create the app with the command above and push it.', 'New service → paste the repository URL → Auto-detect.', 'Check the build and start commands match the list.', 'Create and deploy.'], docs: '/docs/react-vite' },
  { slug: 'nextjs', name: 'Next.js', category: 'Frontend', runtime: 'Node.js', available: true,
    description: 'A Next.js app with server rendering, run with next start as a Node.js web service.',
    settings: [['Runtime', 'Auto-detect (Node.js · Next.js)'], ['Build command', 'npm ci && npm run build'], ['Start command', 'npm start']],
    env: [],
    files: [{ path: 'terminal', lang: 'bash', code: 'npx create-next-app@latest my-app\ncd my-app && git init && git add . && git commit -m "init"' }],
    steps: ['Create the app with the command above and push it.', 'New service → paste the repository URL → Auto-detect.', 'Create and deploy.'], docs: '/docs/nextjs' },
  { slug: 'fastapi', name: 'FastAPI', category: 'API', runtime: 'Python', available: true,
    description: 'An async Python API served by uvicorn.',
    settings: [['Runtime', 'Auto-detect (Python · FastAPI)'], ['Build command', 'pip install -r requirements.txt'], ['Start command', 'uvicorn main:app --host 0.0.0.0 --port $PORT'], ['Health check', '/healthz']],
    env: [['DATABASE_URL', 'Optional: your PostgreSQL connection string (secret)']],
    files: [
      { path: 'requirements.txt', lang: 'text', code: 'fastapi==0.115.12\nuvicorn[standard]==0.34.2' },
      { path: 'main.py', lang: 'python', code: 'from fastapi import FastAPI\n\napp = FastAPI()\n\n\n@app.get("/healthz")\ndef health():\n    return {"ok": True}\n\n\n@app.get("/")\ndef root():\n    return {"hello": "rover"}' },
    ],
    steps: ['Push both files.', 'New service → Auto-detect fills the commands.', `Set ${health}.`, 'Create and deploy.'], docs: '/docs/fastapi' },
  { slug: 'django', name: 'Django', category: 'Full-stack', runtime: 'Python', available: true,
    description: 'A Django project served with gunicorn and WhiteNoise for static files.',
    settings: [['Runtime', 'Auto-detect (Python · Django)'], ['Build command', 'pip install -r requirements.txt && python manage.py collectstatic --noinput'], ['Start command', 'python manage.py migrate --noinput && gunicorn mysite.wsgi:application --bind 0.0.0.0:$PORT']],
    env: [['DJANGO_SECRET_KEY', 'Random string (secret)'], ['DATABASE_URL', 'PostgreSQL connection string (secret)'], ['ALLOWED_HOSTS', 'Your Rover hostname and custom domains']],
    files: [{ path: 'requirements.txt', lang: 'text', code: 'Django==5.1.4\ngunicorn==23.0.0\nwhitenoise==6.8.2\ndj-database-url==2.3.0\npsycopg[binary]==3.2.3' }],
    steps: ['Read SECRET_KEY, ALLOWED_HOSTS and DATABASE_URL from the environment in settings.py.', 'Add whitenoise.middleware.WhiteNoiseMiddleware after SecurityMiddleware.', 'Create the service with the commands above.', 'Run migrations: prepend python manage.py migrate && to the start command.'], docs: '/docs/django' },
  { slug: 'flask', name: 'Flask', category: 'API', runtime: 'Python', available: true,
    description: 'A small Flask app served with gunicorn.',
    settings: [['Runtime', 'Auto-detect (Python · Flask)'], ['Start command', 'gunicorn app:app --bind 0.0.0.0:$PORT']],
    env: [['SECRET_KEY', 'Random string (secret)']],
    files: [{ path: 'app.py', lang: 'python', code: 'from flask import Flask\n\napp = Flask(__name__)\n\n\n@app.get("/healthz")\ndef health():\n    return {"ok": True}' },
      { path: 'requirements.txt', lang: 'text', code: 'Flask==3.1.0\ngunicorn==23.0.0' }],
    steps: ['Push the files.', 'New service → Auto-detect.', 'Create and deploy.'], docs: '/docs/flask' },
  { slug: 'go-api', name: 'Go API', category: 'API', runtime: 'Docker', available: true,
    description: 'A net/http service built into a distroless image.',
    settings: [['Runtime', 'Docker (auto-detected from Dockerfile)'], ['Port', '10000']],
    env: [],
    files: [
      { path: 'main.go', lang: 'go', code: 'package main\n\nimport (\n\t"net/http"\n\t"os"\n)\n\nfunc main() {\n\tport := os.Getenv("PORT")\n\tif port == "" {\n\t\tport = "10000"\n\t}\n\thttp.HandleFunc("/healthz", func(w http.ResponseWriter, _ *http.Request) { w.Write([]byte("ok")) })\n\thttp.ListenAndServe("0.0.0.0:"+port, nil)\n}' },
      { path: 'Dockerfile', lang: 'dockerfile', code: 'FROM golang:1.23 AS build\nWORKDIR /src\nCOPY . .\nRUN CGO_ENABLED=0 go build -o /app .\n\nFROM gcr.io/distroless/static\nCOPY --from=build /app /app\nUSER 10001\nEXPOSE 10000\nCMD ["/app"]' },
    ],
    steps: ['Add go.mod (go mod init example.com/api), main.go and the Dockerfile.', 'New service → Auto-detect finds the Dockerfile.', 'Create and deploy.'], docs: '/docs/go' },
  { slug: 'docker-app', name: 'Any Docker application', category: 'Container', runtime: 'Docker', available: true,
    description: 'Bring your own Dockerfile. Rover builds it with BuildKit and runs it hardened.',
    settings: [['Runtime', 'Docker'], ['Dockerfile path', 'Dockerfile'], ['Port', 'EXPOSE value or 10000']],
    env: [],
    files: [{ path: 'Dockerfile checklist', lang: 'text', code: '- Run as a non-root user (USER 10001)\n- Write only to /tmp at runtime\n- Listen on 0.0.0.0:$PORT\n- No privileged ports, capabilities or host access' }],
    steps: ['Check the Dockerfile against the list.', 'New service → Runtime: Docker.', 'Create and deploy.'], docs: '/docs/docker' },
  { slug: 'full-stack', name: 'Full-stack: FastAPI + React', category: 'Full-stack', runtime: 'Python + Node.js', available: true,
    description: 'Two services in one project: an API and a React frontend that calls it.',
    settings: [['API service', 'FastAPI guide, root directory api'], ['Frontend service', 'React + Vite guide, root directory web']],
    env: [['VITE_API_URL (frontend)', 'The API service’s URL'], ['CORS origins (API)', 'The frontend service’s URL']],
    files: [{ path: 'repository layout', lang: 'text', code: 'api/   main.py, requirements.txt\nweb/   package.json, vite.config.ts, src/' }],
    steps: ['Create a project.', 'Add the API service with Root directory: api.', 'Add the frontend with Root directory: web and VITE_API_URL set.', 'Allow the frontend URL in the API’s CORS settings and redeploy.'], docs: '/docs/build-and-start' },
  { slug: 'background-worker', name: 'Background worker', category: 'Worker', runtime: 'Planned', available: false,
    description: 'Queue consumer without a public URL. Background workers are planned; this guide shows today’s workaround.',
    settings: [['Today', 'Run the consumer in a web service with a health endpoint']],
    env: [['REDIS_URL', 'Your queue (secret)']],
    files: [{ path: 'worker.py', lang: 'python', code: 'import threading\nfrom fastapi import FastAPI\n\napp = FastAPI()\n\n\ndef consume():\n    ...  # poll your queue here\n\n\nthreading.Thread(target=consume, daemon=True).start()\n\n\n@app.get("/healthz")\ndef health():\n    return {"ok": True}' }],
    steps: ['Deploy as a FastAPI web service.', 'Move to a dedicated worker service when workers ship.'], docs: '/docs/background-workers' },
]

export const templateBySlug = (slug: string) => TEMPLATES.find((t) => t.slug === slug)
