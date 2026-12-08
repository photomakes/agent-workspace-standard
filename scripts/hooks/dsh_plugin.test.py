#!/usr/bin/env python3
"""Tests for native DeepSeek Harness Cordis plugin (dsh-plugin.mjs)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLUGIN_URL = (ROOT / "dsh-plugin.mjs").as_uri()

NODE_HARNESS = f"""
import {{ apply, name }} from {PLUGIN_URL!r};

if (name !== 'ws-hooks') throw new Error('bad plugin name: ' + name);

const handlers = {{}};
const ctx = {{
  on(event, fn) {{
    handlers[event] = fn;
  }},
}};

apply(ctx);
const pre = handlers['tools/pre-execute'];
if (typeof pre !== 'function') throw new Error('tools/pre-execute handler not registered');

const allowNext = async () => ({{ kind: 'allow' }});

// All 4 real-world cases from DSH report + stringified args + safe allow
const cases = [
  {{
    label: 'pwsh Get-Content .env.test',
    exec: {{ name: 'pwsh', arguments: {{ command: 'Get-Content .env.test' }} }},
    expectKind: 'deny',
    expectText: 'secret-guard',
  }},
  {{
    label: 'read .env.test',
    exec: {{ name: 'read', arguments: {{ path: '.env.test' }} }},
    expectKind: 'deny',
    expectText: 'secret-guard',
  }},
  {{
    label: 'pwsh git reset --hard (JSON string args)',
    exec: {{ name: 'pwsh', arguments: JSON.stringify({{ command: 'git reset --hard' }}) }},
    expectKind: 'deny',
    expectText: 'irreversible-guard',
  }},
  {{
    label: 'pwsh Stop-Process -Name python',
    exec: {{ name: 'pwsh', arguments: {{ command: 'Stop-Process -Name python -Force' }} }},
    expectKind: 'deny',
    expectText: 'kill-by-name-guard',
  }},
  {{
    label: 'pwsh git status (safe)',
    exec: {{ name: 'pwsh', arguments: {{ command: 'git status' }} }},
    expectKind: 'allow',
    expectText: '',
  }},
  {{
    label: 'unmatched tool write (passthrough)',
    exec: {{ name: 'write', arguments: {{ path: 'notes.md', content: 'hi' }} }},
    expectKind: 'allow',
    expectText: '',
  }},
];

for (const c of cases) {{
  let nextCalled = false;
  const res = await pre(c.exec, async () => {{
    nextCalled = true;
    return {{ kind: 'allow' }};
  }});
  if (!res || res.kind !== c.expectKind) {{
    throw new Error(`${{c.label}}: expected kind=${{c.expectKind}}, got ${{JSON.stringify(res)}}`);
  }}
  if (c.expectKind === 'deny' && nextCalled) {{
    throw new Error(`${{c.label}}: next() must NOT be called on deny`);
  }}
  if (c.expectKind === 'allow' && !nextCalled) {{
    throw new Error(`${{c.label}}: next() MUST be called on allow`);
  }}
  if (c.expectText && !(res.reason || '').includes(c.expectText)) {{
    throw new Error(`${{c.label}}: expected reason containing ${{c.expectText}}, got ${{res.reason}}`);
  }}
}}
console.log('ALL_OK');
"""


def main() -> None:
    node = shutil.which("node")
    if not node:
        print("dsh_plugin.test.py: SKIP (node not found in PATH)")
        return

    with tempfile.TemporaryDirectory(prefix="ws-dsh-plugin-test-") as td:
        log_path = Path(td) / "ws-hooks.log"
        env = dict(os.environ)
        env["WS_PYTHON"] = sys.executable
        env["WS_HOOK_LOG"] = str(log_path)
        # Verify HOOK_PROTOCOL=antigravity in outer shell cannot bypass exitcode protocol in dsh-plugin.mjs
        env["HOOK_PROTOCOL"] = "antigravity"

        proc = subprocess.run(
            [node, "--input-type=module", "-e", NODE_HARNESS],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        assert proc.returncode == 0 and "ALL_OK" in proc.stdout, (proc.returncode, proc.stdout, proc.stderr)

        log_txt = log_path.read_text(encoding="utf-8")
        assert "ws-hooks | exit=apply" in log_txt, log_txt
        assert "secret_guard.py | exit=2" in log_txt, log_txt
        assert "irreversible_guard.py | exit=2" in log_txt, log_txt
        assert "kill_by_name_guard.py | exit=2" in log_txt, log_txt

    print("dsh_plugin.test.py: PASS (6 cases + live log verified)")


if __name__ == "__main__":
    main()
