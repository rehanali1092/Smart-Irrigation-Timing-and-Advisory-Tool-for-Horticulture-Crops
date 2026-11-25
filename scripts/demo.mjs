import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { existsSync } from 'node:fs'
import { createServer } from 'node:net'
import { delimiter, join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../', import.meta.url))
const frontend = join(root, 'frontend')
const windows = process.platform === 'win32'
const python = join(root, '.venv', windows ? 'Scripts/python.exe' : 'bin/python')
const vite = join(frontend, 'node_modules/vite/bin/vite.js')
const host = '127.0.0.1'
const env = { ...process.env }
const children = new Set()
const shutdown = new AbortController()
let stopping = false

function launch(command, args, overrides = {}) {
  const child = spawn(command, args, { cwd: root, env, stdio: 'inherit', ...overrides })
  children.add(child)
  const done = new Promise(resolve => {
    child.once('error', error => {
      children.delete(child)
      resolve({ error })
    })
    child.once('exit', (code, signal) => {
      children.delete(child)
      resolve({ code, signal })
    })
  })
  return { child, done }
}

async function run(command, args, overrides) {
  const { done } = launch(command, args, overrides)
  const result = await done
  if (!stopping && (result.error || result.code !== 0)) {
    throw result.error ?? new Error(`${command} exited with ${result.code ?? result.signal}.`)
  }
}

function stop() {
  if (stopping) return
  stopping = true
  shutdown.abort()
  for (const child of children) child.kill('SIGTERM')
}
process.once('SIGINT', stop)
process.once('SIGTERM', stop)

function availablePort(preferred) {
  return new Promise((resolve, reject) => {
    const probe = createServer()
    probe.once('error', error => {
      if (preferred && error.code === 'EADDRINUSE') resolve(availablePort(0))
      else reject(error)
    })
    probe.listen(preferred, host, () => {
      const { port } = probe.address()
      probe.close(error => error ? reject(error) : resolve(port))
    })
  })
}

async function waitForHealth(url, processDone) {
  await Promise.race([
    (async () => {
      for (let attempt = 0; attempt < 120; attempt++) {
        if (shutdown.signal.aborted) return
        try {
          const response = await fetch(url, {
            signal: AbortSignal.any([shutdown.signal, AbortSignal.timeout(1000)]),
          })
          if (response.ok && (await response.json()).status === 'ok') return
        } catch {
          // Uvicorn may still be loading dependencies or creating tables.
        }
        await delay(250, undefined, { signal: shutdown.signal })
      }
      throw new Error('The backend did not become ready.')
    })(),
    processDone.then(result => {
      if (!stopping) throw result.error ?? new Error('The backend stopped before it was ready.')
    }),
  ])
}

async function setup() {
  if (!existsSync(python)) {
    await run(env.PYTHON || (windows ? 'python' : 'python3'), ['-m', 'venv', '.venv'])
  }
  if (stopping) return
  await run(python, ['-m', 'pip', 'install', '-r', 'backend/requirements.txt'])
  if (stopping) return
  await run(process.execPath, [env.npm_execpath, '--prefix', 'frontend', 'ci'])
  if (stopping) return
  await run(python, ['ml/train.py'], {
    env: { ...env, PYTHONPATH: [join(root, 'backend'), env.PYTHONPATH].filter(Boolean).join(delimiter) },
  })
}

async function dev() {
  if (!existsSync(python) || !existsSync(vite)) {
    throw new Error('Run npm run setup once on this computer, then npm run dev.')
  }
  env.JWT_SECRET ||= randomBytes(32).toString('base64url')
  await run(python, ['backend/seed_demo.py'])
  if (stopping) return
  const [backendPort, frontendPort] = await Promise.all([availablePort(8000), availablePort(5173)])
  if (stopping) return
  const api = `http://${host}:${backendPort}`
  const backend = launch(python, [
    '-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend', '--host', host,
    '--port', String(backendPort),
  ])
  await waitForHealth(`${api}/health`, backend.done)
  if (stopping) return
  const ui = launch(process.execPath, [
    vite, frontend, '--host', host, '--port', String(frontendPort),
  ], { env: { ...env, IRRIGATION_API_URL: api } })
  const result = await Promise.race([backend.done, ui.done])
  if (!stopping) throw result.error ?? new Error(`A service stopped (${result.code ?? result.signal}).`)
}

try {
  await (process.argv[2] === 'setup' ? setup() : dev())
} catch (error) {
  if (!stopping) {
    console.error(error.message)
    process.exitCode = 1
  }
} finally {
  stop()
}
