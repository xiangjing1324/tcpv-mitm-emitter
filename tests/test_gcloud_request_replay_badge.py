from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
import unittest


APP_JS = Path(__file__).resolve().parents[1] / "tcpv_mitm_emitter" / "app.js"


class GCloudRequestReplayBadgeTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is required")
    def test_verified_manual_replay_is_labeled_immediately_before_preview(self) -> None:
        source = APP_JS.read_text()
        start = source.index("function gcloudRequestReplayEvidence(")
        end = source.index("function ensureCS2RelayStyles(", start)
        functions = source[start:end]
        script = r'''
const document = {createElement() { return {
  className: "", textContent: "", title: "", attrs: {},
  setAttribute(key, value) { this.attrs[key] = value; }, remove() { this.removed = true; },
}; }};
'''+functions+r'''
function render(summary) {
  const preview = {className: "summary-preview"};
  const nodes = [preview];
  const root = {
    querySelector(selector) {
      if (selector === ".summary-preview") return preview;
      if (selector === ".summary-request-replay-badge") {
        return nodes.find(node => String(node.className || "").includes("summary-request-replay-badge")) || null;
      }
      return null;
    },
    insertBefore(node, anchor) { nodes.splice(nodes.indexOf(anchor), 0, node); },
    appendChild(node) { nodes.push(node); },
  };
  syncGcloudRequestReplayBadge(root, {summary}, summary);
  return {nodes, badge: nodes[0]};
}
const exact = render("constructor_role=request_replay request_replay_mode=exact request_replay_source_sequence=0x00000029 request_replay_sequence=0x00000029 backend_roundtrip_verified=1");
if (exact.nodes[1].className !== "summary-preview") process.exit(2);
if (exact.badge.textContent !== "手动追加 · 原序号重发 · 0x00000029 → 0x00000029") process.exit(3);
const increment = render("constructor_role=request_replay request_replay_mode=increment request_replay_source_sequence=0x00000029 request_replay_sequence=0x0000002a backend_roundtrip_verified=1");
if (!increment.badge.className.includes("summary-request-replay-increment")) process.exit(4);
if (increment.badge.textContent !== "手动追加 · 序号+1 · 0x00000029 → 0x0000002a") process.exit(5);
const unverified = render("constructor_role=request_replay request_replay_mode=increment request_replay_source_sequence=0x00000029 request_replay_sequence=0x0000002a");
if (unverified.nodes.length !== 1) process.exit(6);
'''
        subprocess.run(
            [shutil.which("node"), "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )

    def test_event_render_refreshes_replay_badge_after_payload_hydration(self) -> None:
        source = APP_JS.read_text()
        self.assertGreaterEqual(source.count("syncGcloudRequestReplayBadge("), 3)
        self.assertIn('summaryNode.querySelector(".summary-preview")', source)
        self.assertIn("backend_roundtrip_verified=1", source)


if __name__ == "__main__":
    unittest.main()
