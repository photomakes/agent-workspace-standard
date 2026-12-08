#!/usr/bin/env node
/**
 * Cross-platform Python 3.10+ launcher for Agent Workspace Standard hooks.
 *
 * Solves Windows Microsoft Store `python3` alias stub (exit 9009) by probing
 * for a real Python 3.10+ interpreter before invoking the target hook script.
 *
 * Usage:
 *   node scripts/hooks/run-hook.mjs secret_guard.py
 *   node scripts/hooks/run-hook.mjs --check-python
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PROBE_CODE = 'import sys; print(sys.executable); raise SystemExit(0 if sys.version_info >= (3, 10) else 1)';

function buildCandidates() {
  // Explicit WS_PYTHON is authoritative: fail loudly if it is invalid instead of silently falling back.
  if (process.env.WS_PYTHON && process.env.WS_PYTHON.trim()) {
    return [[process.env.WS_PYTHON.trim(), []]];
  }
  const candidates = [];
  if (process.env.PYTHON && process.env.PYTHON.trim()) {
    candidates.push([process.env.PYTHON.trim(), []]);
  }
  if (process.platform === 'win32') {
    candidates.push(['python', []], ['py', ['-3']], ['python3', []]);
  } else {
    candidates.push(['python3', []], ['python', []]);
  }
  return candidates;
}

function findPython3() {
  for (const [bin, prefixArgs] of buildCandidates()) {
    const res = spawnSync(bin, [...prefixArgs, '-c', PROBE_CODE], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
      windowsHide: true,
    });
    if (!res.error && res.status === 0) {
      const resolvedPath = (res.stdout || '').trim().split(/\r?\n/)[0] || bin;
      return { bin, prefixArgs, resolvedPath };
    }
  }
  return null;
}

function main() {
  const arg = process.argv[2];
  if (!arg) {
    process.stderr.write('[agent-workspace-standard] run-hook.mjs: missing hook script argument.\n');
    process.exit(1);
  }

  const py = findPython3();
  if (!py) {
    process.stderr.write(
      '[agent-workspace-standard] ERROR: Python 3.10+ interpreter not found (Windows Store python3 stub is skipped).\n' +
      'Safety hooks are NOT running. Install Python 3.10+ or set WS_PYTHON to your python.exe path,\n' +
      'and on Windows disable the python3.exe stub in Settings -> Apps -> Advanced app settings -> App execution aliases.\n'
    );
    process.exit(1);
  }

  if (arg === '--check-python') {
    process.stdout.write(`${py.resolvedPath}\n`);
    process.exit(0);
  }

  if (arg.includes('/') || arg.includes('\\') || !arg.endsWith('.py')) {
    process.stderr.write(`[agent-workspace-standard] run-hook.mjs: invalid hook script name: ${arg}\n`);
    process.exit(1);
  }

  const scriptPath = path.join(HERE, arg);
  if (!fs.existsSync(scriptPath)) {
    process.stderr.write(`[agent-workspace-standard] run-hook.mjs: hook script not found: ${scriptPath}\n`);
    process.exit(1);
  }

  const res = spawnSync(py.bin, [...py.prefixArgs, '-X', 'utf8', scriptPath], {
    stdio: 'inherit',
    windowsHide: true,
  });

  if (res.error) {
    process.stderr.write(`[agent-workspace-standard] run-hook.mjs: failed to launch ${scriptPath}: ${res.error.message}\n`);
    process.exit(1);
  }
  process.exit(res.status === null ? 1 : res.status);
}

main();
