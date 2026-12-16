from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import unittest


APP_JS = Path(__file__).resolve().parents[1] / "tcpv_mitm_emitter" / "app.js"


class FlowToolbarActionTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is required")
    def test_action_button_shows_pending_success_and_restores(self) -> None:
        source = APP_JS.read_text(encoding="utf-8")
        start = source.index("function flowToolbarActionPending(")
        end = source.index("function renderFlowList(", start)
        runtime = source[start:end]
        script = r'''
const button = {textContent: "保存归档", title: "保存到服务器", disabled: false, dataset: {}};
const el = {saveFlow: button, exportFlow: {}, deleteFlow: {}};
const state = {flowId: "flow-1"};
const timers = [];
const setTimeout = callback => { timers.push(callback); return timers.length; };
''' + runtime + r'''
(async () => {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const running = runFlowToolbarAction(
    button, "保存中…", result => `已保存 ${result.events} 包`,
    async () => { await gate; return {events: 32}; },
  );
  if (button.textContent !== "保存中…" || !button.disabled) process.exit(2);
  release();
  const result = await running;
  if (result.events !== 32 || button.textContent !== "已保存 32 包" || !button.disabled) process.exit(3);
  timers.shift()();
  if (button.textContent !== "保存归档" || button.disabled || button.title !== "保存到服务器") process.exit(4);
  process.stdout.write(JSON.stringify({pending: "保存中…", success: "已保存 32 包", idle: button.textContent}));
})().catch(() => process.exit(5));
'''
        result = subprocess.run(
            [shutil.which("node"), "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            json.loads(result.stdout),
            {"pending": "保存中…", "success": "已保存 32 包", "idle": "保存归档"},
        )

    def test_all_five_toolbar_actions_have_visible_feedback(self) -> None:
        source = APP_JS.read_text(encoding="utf-8")
        for marker in (
            '"刷新中…", "已刷新"',
            '"导入中…"',
            '`已导入 ${result?.events || 0} 包`',
            '"保存中…"',
            '`已保存 ${result?.events || 0} 包`',
            '"导出中…"',
            '"已导出"',
            '"删除中…"',
            '"已删除"',
        ):
            self.assertIn(marker, source)
        self.assertIn('el.saveFlow.textContent = "保存归档"', source)
        self.assertIn('需要下载到本机请使用“导出”', source)
