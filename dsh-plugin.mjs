/**
 * Native zero-dependency DeepSeek Harness (Cordis) plugin for Agent Workspace Standard.
 *
 * Subscribes directly to `tools/pre-execute` and runs the Python safety guards defined
 * in `scripts/hooks/hooks-manifest.json` asynchronously without blocking the event loop.
 */
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { appendHookLog, findPython3 } from './scripts/hooks/run-hook.mjs';

const PLUGIN_ROOT = path.dirname(fileURLToPath(import.meta.url));
const HOOKS_DIR = path.join(PLUGIN_ROOT, 'scripts', 'hooks');
const SAFE_SCRIPT_RE = /^[A-Za-z0-9_.-]+\.py$/;

export const name = 'ws-hooks';

function loadPreToolRules() {
  const manifestPath = path.join(HOOKS_DIR, 'hooks-manifest.json');
  const raw = fs.readFileSync(manifestPath, 'utf8').replace(/^\uFEFF/, '');
  const manifest = JSON.parse(raw);
  const defaultTimeout = Number(manifest.default_timeout || 15);
  const rules = [];

  for (const item of manifest.hooks || []) {
    if (item.event !== 'PreToolUse') continue;
    const matcher = item.matchers && item.matchers.dsh;
    const script = String(item.script || '');
    if (!matcher || !SAFE_SCRIPT_RE.test(script)) continue;
    const scriptPath = path.join(HOOKS_DIR, script);
    if (!fs.existsSync(scriptPath)) continue;
    rules.push({
      id: String(item.id || script),
      script,
      scriptPath,
      tools: new Set(String(matcher).split('|').map((t) => t.trim().toLowerCase()).filter(Boolean)),
      timeoutMs: Math.max(1, Number(item.timeout || defaultTimeout)) * 1000,
    });
  }
  return rules;
}

function parseToolArgs(rawArgs) {
  if (rawArgs && typeof rawArgs === 'object' && !Array.isArray(rawArgs)) {
    return rawArgs;
  }
  if (typeof rawArgs === 'string' && rawArgs.trim()) {
    try {
      const parsed = JSON.parse(rawArgs);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        return parsed;
      }
    } catch {
      return { command: rawArgs };
    }
  }
  return {};
}

function runGuardAsync(py, scriptPath, payload, timeoutMs) {
  return new Promise((resolve) => {
    let stderr = '';
    let settled = false;
    let timer = null;

    const finish = (result) => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      resolve(result);
    };

    let child;
    try {
      child = spawn(py.bin, [...py.prefixArgs, '-X', 'utf8', scriptPath], {
        env: { ...process.env, HOOK_PROTOCOL: 'exitcode' },
        stdio: ['pipe', 'ignore', 'pipe'],
        windowsHide: true,
      });
    } catch (err) {
      finish({ code: null, stderr: '', errorCode: (err && err.code) || 'SPAWN_THROW' });
      return;
    }

    timer = setTimeout(() => {
      try {
        child.kill();
      } catch {
        // ignore kill error
      }
      finish({ code: null, stderr, errorCode: 'ETIMEDOUT' });
    }, timeoutMs);

    child.stderr.setEncoding('utf8');
    child.stderr.on('data', (chunk) => {
      if (stderr.length < 8192) stderr += chunk;
    });

    child.on('error', (err) => {
      finish({ code: null, stderr, errorCode: (err && err.code) || 'SPAWN_ERR' });
    });

    child.on('close', (code) => {
      finish({ code: code === null ? 1 : code, stderr, errorCode: null });
    });

    child.stdin.on('error', () => {
      // Ignore EPIPE if Python exits before reading full stdin
    });
    child.stdin.end(payload, 'utf8');
  });
}

export function apply(ctx) {
  let rules = [];
  try {
    rules = loadPreToolRules();
  } catch (err) {
    appendHookLog('ws-hooks', 'load-error', String(err && err.message ? err.message : err));
    return;
  }

  let cachedPython = findPython3();
  appendHookLog(
    'ws-hooks',
    'apply',
    `rules=${rules.length} python=${cachedPython ? cachedPython.resolvedPath : 'NOT_FOUND'}`
  );

  ctx.on('tools/pre-execute', async (exec, next) => {
    const toolName = String((exec && exec.name) || '');
    const toolKey = toolName.toLowerCase();
    const matched = rules.filter((r) => r.tools.has('*') || r.tools.has(toolKey));
    if (matched.length === 0) {
      return next();
    }

    if (!cachedPython) {
      cachedPython = findPython3();
    }
    if (!cachedPython) {
      appendHookLog('ws-hooks', 'no-python', `tool=${toolName}`);
      return next();
    }

    const payload = JSON.stringify({
      hook_event_name: 'PreToolUse',
      tool_name: toolName,
      tool_input: parseToolArgs(exec && exec.arguments),
      cwd: (exec && exec.cwd) || process.cwd(),
    });

    for (const rule of matched) {
      const res = await runGuardAsync(cachedPython, rule.scriptPath, payload, rule.timeoutMs);
      if (res.errorCode) {
        appendHookLog(rule.script, 'spawn-error', `tool=${toolName} err=${res.errorCode}`);
        if (res.errorCode === 'ENOENT') {
          cachedPython = null;
        }
        continue;
      }
      appendHookLog(rule.script, res.code, `tool=${toolName}`);
      if (res.code === 2) {
        const reason = res.stderr.trim() || `Blocked by ${rule.id}`;
        return { kind: 'deny', reason };
      }
    }

    return next();
  });
}
