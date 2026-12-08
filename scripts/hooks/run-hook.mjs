#!/usr/bin/env node
/**
 * Cross-platform Python 3.10+ launcher for Agent Workspace Standard hooks.
 *
 * Solves Windows Microsoft Store `python3` alias stub (exit 9009) by probing
 * for a real Python 3.10+ interpreter (including DeepSeek Harness bundled Python)
 * before invoking the target hook script. Optionally writes a lightweight live
 * invocation log (`WS_HOOK_LOG` or `~/.dsh/ws-hooks.log` when `~/.dsh` exists).
 *
 * Usage:
 *   node scripts/hooks/run-hook.mjs secret_guard.py
 *   node scripts/hooks/run-hook.mjs --check-python
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PROBE_CODE = 'import sys; print(sys.executable); raise SystemExit(0 if sys.version_info >= (3, 10) else 1)';
const MAX_LOG_BYTES = 256 * 1024;

export function getDshHome() {
  const envHome = process.env.DSH_HOME && process.env.DSH_HOME.trim();
  if (envHome) return envHome;
  try {
    return path.join(os.homedir(), '.dsh');
  } catch {
    return '';
  }
}

export function findDshBundledPythons() {
  const found = [];
  const dshHome = getDshHome();
  if (!dshHome) return found;
  const runtimesDir = path.join(dshHome, 'dsh-runtimes');
  try {
    if (!fs.existsSync(runtimesDir)) return found;
    const entries = fs.readdirSync(runtimesDir, { withFileTypes: true })
      .filter((d) => d.isDirectory() || d.isSymbolicLink())
      .map((d) => d.name)
      .sort((a, b) => b.localeCompare(a, undefined, { numeric: true }));
    for (const ver of entries) {
      const pyCandidates = process.platform === 'win32'
        ? [path.join(runtimesDir, ver, 'dependencies', 'python', 'python.exe')]
        : [
            path.join(runtimesDir, ver, 'dependencies', 'python', 'bin', 'python3'),
            path.join(runtimesDir, ver, 'dependencies', 'python', 'python3'),
          ];
      for (const p of pyCandidates) {
        if (fs.existsSync(p)) {
          found.push([p, []]);
        }
      }
    }
  } catch {
    // Ignore unreadable runtime directory
  }
  return found;
}

function buildCandidates() {
  // Explicit WS_PYTHON is authoritative: fail loudly if it is invalid instead of silently falling back.
  if (process.env.WS_PYTHON && process.env.WS_PYTHON.trim()) {
    return [[process.env.WS_PYTHON.trim(), []]];
  }
  const candidates = [];
  if (process.env.PYTHON && process.env.PYTHON.trim()) {
    candidates.push([process.env.PYTHON.trim(), []]);
  }
  // Prefer DSH bundled Python when present so DSH works out of the box without system Python.
  candidates.push(...findDshBundledPythons());
  if (process.platform === 'win32') {
    candidates.push(['python', []], ['py', ['-3']], ['python3', []]);
  } else {
    candidates.push(['python3', []], ['python', []]);
  }
  return candidates;
}

export function findPython3() {
  for (const [bin, prefixArgs] of buildCandidates()) {
    const res = spawnSync(bin, [...prefixArgs, '-c', PROBE_CODE], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
      timeout: 5000,
      windowsHide: true,
    });
    if (!res.error && res.status === 0) {
      const resolvedPath = (res.stdout || '').trim().split(/\r?\n/)[0] || bin;
      return { bin, prefixArgs, resolvedPath };
    }
  }
  return null;
}

export function resolveLogPath() {
  const envLog = process.env.WS_HOOK_LOG;
  if (envLog !== undefined) {
    const trimmed = envLog.trim();
    if (!trimmed || /^(0|off|false|none)$/i.test(trimmed)) return null;
    return trimmed;
  }
  const dshHome = getDshHome();
  if (!dshHome) return null;
  try {
    if (fs.existsSync(dshHome) && fs.statSync(dshHome).isDirectory()) {
      return path.join(dshHome, 'ws-hooks.log');
    }
  } catch {
    return null;
  }
  return null;
}

export function appendHookLog(scriptName, exitCode, extra = '') {
  const logPath = resolveLogPath();
  if (!logPath) return;
  try {
    if (fs.existsSync(logPath) && fs.statSync(logPath).size > MAX_LOG_BYTES) {
      const buf = fs.readFileSync(logPath, 'utf8');
      const tail = buf.slice(-32768);
      const nl = tail.indexOf('\n');
      fs.writeFileSync(logPath, nl >= 0 ? tail.slice(nl + 1) : tail, 'utf8');
    }
    const suffix = extra ? ` | ${extra}` : '';
    const line = `${new Date().toISOString()} | ${scriptName} | exit=${exitCode}${suffix}\n`;
    fs.appendFileSync(logPath, line, 'utf8');
  } catch {
    // Logging must never break hook execution
  }
}

function isDirectRun() {
  if (!process.argv[1]) return false;
  try {
    const selfPath = fs.realpathSync(fileURLToPath(import.meta.url));
    const entryPath = fs.realpathSync(process.argv[1]);
    return process.platform === 'win32'
      ? selfPath.toLowerCase() === entryPath.toLowerCase()
      : selfPath === entryPath;
  } catch {
    return path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
  }
}

function main() {
  const arg = process.argv[2];
  if (!arg) {
    process.stderr.write('[agent-workspace-standard] run-hook.mjs: missing hook script argument.\n');
    process.exit(1);
  }

  if (arg !== '--check-python' && !/^[A-Za-z0-9_.-]+\.py$/.test(arg)) {
    process.stderr.write(`[agent-workspace-standard] run-hook.mjs: invalid hook script name: ${arg}\n`);
    process.exit(1);
  }

  const py = findPython3();
  if (!py) {
    appendHookLog(arg, 'no-python');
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
    appendHookLog(arg, 'spawn-error');
    process.stderr.write(`[agent-workspace-standard] run-hook.mjs: failed to launch ${scriptPath}: ${res.error.message}\n`);
    process.exit(1);
  }
  const code = res.status === null ? 1 : res.status;
  appendHookLog(arg, code);
  process.exit(code);
}

if (isDirectRun()) {
  main();
}
