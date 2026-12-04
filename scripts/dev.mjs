import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';

const RESET = '\x1b[0m';
const BOLD = '\x1b[1m';
const DIM = '\x1b[2m';

const SERVICES = {
  web: {
    label: 'web',
    color: '\x1b[36m',
    command: 'npm',
    args: ['--prefix', 'apps/web', 'run', 'dev'],
    useShell: process.platform === 'win32',
    env: { FORCE_COLOR: '1' },
  },
  api: {
    label: 'api',
    color: '\x1b[32m',
    command: 'uv',
    args: [
      '--directory',
      'apps/api',
      'run',
      'uvicorn',
      'app.main:app',
      '--host',
      '0.0.0.0',
      '--port',
      '8000',
      '--ws',
      'wsproto',
      '--reload',
      '--reload-dir',
      'app',
      '--log-level',
      'info',
    ],
    useShell: false,
    env: { PYTHONUNBUFFERED: '1' },
  },
  voice: {
    label: 'voice',
    color: '\x1b[35m',
    command: 'uv',
    args: [
      '--directory',
      'apps/api',
      'run',
      'watchfiles',
      '--filter',
      'python',
      '--target-type',
      'command',
      '--sigint-timeout',
      '15',
      '--sigkill-timeout',
      '5',
      'uv run python -u -m app.services.voice.session.worker start',
      'app',
    ],
    useShell: false,
    env: { PYTHONUNBUFFERED: '1', ORT_DISABLE_TELEMETRY: '1' },
  },
};

function pipePrefixed(stream, target, prefix) {
  if (!stream) return;
  let buffer = '';
  stream.setEncoding('utf8');
  stream.on('data', (chunk) => {
    buffer += chunk;
    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop() ?? '';
    for (const line of lines) {
      target.write(`${prefix} ${line}\n`);
    }
  });
  stream.on('end', () => {
    if (buffer) {
      target.write(`${prefix} ${buffer}\n`);
      buffer = '';
    }
  });
}

function killProcessTree(child) {
  if (!child?.pid || child.killed) return;
  if (process.platform === 'win32') {
    const taskkillPath = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'taskkill.exe');
    if (existsSync(taskkillPath)) {
      const killer = spawn(taskkillPath, ['/PID', String(child.pid), '/T', '/F'], {
        stdio: 'ignore',
        windowsHide: true,
      });
      killer.on('error', () => {
        try {
          child.kill('SIGTERM');
        } catch {
        }
      });
      return;
    }
  }
  try {
    process.kill(-child.pid, 'SIGTERM');
  } catch {
    try {
      child.kill('SIGTERM');
    } catch {
    }
  }
}

const requested = process.argv.slice(2);
const targets = requested.length > 0 ? requested : ['api', 'voice'];
const invalid = targets.filter((name) => !(name in SERVICES));
if (invalid.length > 0) {
  console.error(`Unknown service target(s): ${invalid.join(', ')}. Valid: ${Object.keys(SERVICES).join(', ')}`);
  process.exit(1);
}

const width = Math.max(...targets.map((name) => SERVICES[name].label.length));
const children = [];
let shuttingDown = false;
let finalExitCode = 0;
let remaining = targets.length;

function shutdown(exitCode = 0) {
  if (shuttingDown) return;
  shuttingDown = true;
  finalExitCode = exitCode;
  for (const child of children) {
    killProcessTree(child);
  }
  setTimeout(() => process.exit(finalExitCode), 3500).unref();
}

process.on('SIGINT', () => shutdown(0));
process.on('SIGTERM', () => shutdown(0));

for (const name of targets) {
  const svc = SERVICES[name];
  const padded = svc.label.padEnd(width, ' ');
  const prefix = `${svc.color}${BOLD}[${padded}]${RESET}`;
  process.stdout.write(`${prefix} ${DIM}starting ${svc.command} ${svc.args.join(' ')}${RESET}\n`);

  const child = spawn(svc.command, svc.args, {
    cwd: process.cwd(),
    env: { ...process.env, ...svc.env },
    shell: svc.useShell,
    detached: process.platform !== 'win32',
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  children.push(child);

  pipePrefixed(child.stdout, process.stdout, prefix);
  pipePrefixed(child.stderr, process.stderr, prefix);

  child.on('error', (err) => {
    process.stderr.write(`${prefix} failed to start: ${err.message}\n`);
    shutdown(1);
  });

  child.on('exit', (code, signal) => {
    remaining -= 1;
    if (!shuttingDown && code && code !== 0) {
      process.stderr.write(`${prefix} exited unexpectedly (code=${code}, signal=${signal ?? 'none'})\n`);
      shutdown(code);
      return;
    }
    if (remaining <= 0) {
      process.exit(finalExitCode);
    }
  });
}
