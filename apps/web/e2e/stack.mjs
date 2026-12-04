import { execFileSync, spawn, spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

const webDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const repoDir = path.resolve(webDir, '..', '..');
const apiDir = path.join(repoDir, 'apps', 'api');
const API_PORT = Number(process.env.E2E_API_PORT || 8100);
const WEB_PORT = Number(process.env.E2E_WEB_PORT || 3100);
const apiUrl = `http://127.0.0.1:${API_PORT}`;
const webUrl = `http://127.0.0.1:${WEB_PORT}`;
const mode = process.argv[2] || 'test';
const isWindows = process.platform === 'win32';

function supabaseEnv() {
  const output = execFileSync(isWindows ? 'npx.cmd' : 'npx', ['--yes', 'supabase@3.4.0', 'status', '-o', 'env'], {
    cwd: repoDir,
    encoding: 'utf8',
    shell: isWindows,
  });
  const values = Object.fromEntries(
    output
      .split(/\r?\n/)
      .map(line => line.match(/^([A-Z_]+)="?(.*?)"?$/))
      .filter(Boolean)
      .map(match => [match[1], match[2]]),
  );
  for (const key of ['API_URL', 'DB_URL', 'ANON_KEY', 'SERVICE_ROLE_KEY']) {
    if (!values[key]) throw new Error(`Local Supabase is not running (missing ${key}). Run: npx supabase start`);
  }
  return values;
}

function python() {
  if (process.env.E2E_PYTHON) return process.env.E2E_PYTHON;
  const venv = path.join(repoDir, '.venv', isWindows ? 'Scripts/python.exe' : 'bin/python');
  return existsSync(venv) ? venv : isWindows ? 'python' : 'python3';
}

async function waitFor(url, label, child) {
  const deadline = Date.now() + 120_000;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`${label} exited before it was ready`);
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(2_000) });
      await response.body?.cancel();
      if (response.ok) return;
    } catch {}
    await delay(500);
  }
  throw new Error(`${label} was not ready within 120 seconds`);
}

const supabase = supabaseEnv();
const shared = {
  E2E_API_URL: apiUrl,
  E2E_BASE_URL: webUrl,
  E2E_SUPABASE_URL: supabase.API_URL,
  E2E_SUPABASE_ANON_KEY: supabase.ANON_KEY,
  E2E_SUPABASE_SERVICE_ROLE_KEY: supabase.SERVICE_ROLE_KEY,
};

const apiEnv = {
  ...process.env,
  ENVIRONMENT: 'test',
  DATABASE_URL: supabase.DB_URL,
  SUPABASE_URL: supabase.API_URL,
  SUPABASE_SERVICE_ROLE_KEY: supabase.SERVICE_ROLE_KEY,
  NEXT_PUBLIC_SUPABASE_URL: supabase.API_URL,
  NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: supabase.ANON_KEY,
  REDIS_URL: process.env.E2E_REDIS_URL || '',
  ALLOWED_ORIGINS: `${webUrl},http://localhost:${WEB_PORT}`,
  RUN_VOICE_WORKER_IN_API: 'false',
};

const webEnv = {
  ...process.env,
  NEXT_DIST_DIR: '.next-e2e',
  NEXT_TELEMETRY_DISABLED: '1',
  NEXT_PUBLIC_SUPABASE_URL: supabase.API_URL,
  NEXT_PUBLIC_SUPABASE_ANON_KEY: supabase.ANON_KEY,
  NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: supabase.ANON_KEY,
  NEXT_PUBLIC_API_BASE_URL: apiUrl,
  NEXT_PUBLIC_APP_ENV: 'e2e',
};

const nextBin = path.join(webDir, 'node_modules', 'next', 'dist', 'bin', 'next');
if (process.env.E2E_SKIP_BUILD !== '1') {
  const build = spawnSync(process.execPath, [nextBin, 'build'], { cwd: webDir, env: webEnv, stdio: 'inherit' });
  if (build.status !== 0) process.exit(build.status ?? 1);
}

const children = [];
const start = (command, args, options) => {
  const child = spawn(command, args, { stdio: 'inherit', ...options });
  children.push(child);
  return child;
};
const stopAll = () => {
  for (const child of children) if (child.exitCode === null) child.kill();
};
process.once('SIGINT', () => {
  stopAll();
  process.exit(130);
});
process.once('SIGTERM', () => {
  stopAll();
  process.exit(143);
});

let exitCode = 1;
try {
  const api = start(python(), ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(API_PORT)], {
    cwd: apiDir,
    env: apiEnv,
  });
  const web = start(process.execPath, [nextBin, 'start', '--hostname', '127.0.0.1', '--port', String(WEB_PORT)], {
    cwd: webDir,
    env: webEnv,
  });
  await waitFor(`${apiUrl}/health`, 'API', api);
  await waitFor(`${webUrl}/login`, 'Web app', web);

  if (mode === 'serve') {
    console.log(`\nE2E stack ready: web ${webUrl}  api ${apiUrl}  (Ctrl+C to stop)`);
    await new Promise(() => {});
  }

  const playwright = path.join(webDir, 'node_modules', 'playwright', 'cli.js');
  const run = spawnSync(process.execPath, [playwright, 'test', ...process.argv.slice(3)], {
    cwd: webDir,
    env: { ...process.env, ...shared },
    stdio: 'inherit',
  });
  exitCode = run.status ?? 1;
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
} finally {
  stopAll();
}
process.exit(exitCode);
