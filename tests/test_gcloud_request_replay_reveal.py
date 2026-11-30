from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
import unittest


APP_JS = Path(__file__).resolve().parents[1] / "tcpv_mitm_emitter" / "app.js"


class GCloudRequestReplayRevealTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is required")
    def test_completed_next_light_replace_selects_target_flow_and_reveals_receipt(self) -> None:
        source = APP_JS.read_text()
        start = source.index("function findGcloudRequestReplayReceipt(")
        end = source.index("async function submitAccountControl(", start)
        functions = source[start:end]
        script = r'''
const calls = {load: 0, select: [], render: 0, expand: 0, scroll: 0};
const state = {
  flowId: "old-flow", flows: [], events: [], replayReceiptEventId: "", expandedIds: new Set(),
};
const GCLOUD_INITIAL_DRAIN_PAGES = 16;
const window = {setTimeout(resolve) { resolve(); }};
async function loadFlows() {
  calls.load += 1;
  state.flows = [{account: "target-flow"}];
}
async function selectFlow(flowId) {
  calls.select.push(flowId);
  state.flowId = flowId;
  state.events = [{
    id: "event-42",
    summary: "constructor_role=next_light_replace request_replace_request=abcdef123456 backend_roundtrip_verified=1",
  }];
}
async function syncLatestEvents() {}
function getEventId(event) { return event.id; }
function renderEvents() { calls.render += 1; }
const eventNode = {
  open: false,
  querySelector(selector) {
    if (selector !== "summary") return null;
    return {click() { calls.expand += 1; eventNode.open = true; }};
  },
  scrollIntoView() { calls.scroll += 1; },
};
function findEventNodeById(eventId) {
  if (eventId !== "event-42") return null;
  return eventNode;
}
'''+functions+r'''
(async () => {
  const visible = await revealGcloudRequestReplayReceipt("target-flow", "abcdef1234567890");
  process.stdout.write(JSON.stringify({visible, calls, state}));
})().catch(error => { console.error(error); process.exit(9); });
'''
        result = subprocess.run(
            [shutil.which("node"), "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(result.stdout)
        self.assertTrue(payload["visible"])
        self.assertEqual(payload["calls"]["select"], ["target-flow"])
        self.assertEqual(payload["calls"]["render"], 1)
        self.assertEqual(payload["calls"]["expand"], 1)
        self.assertEqual(payload["calls"]["scroll"], 1)
        self.assertEqual(payload["state"]["replayReceiptEventId"], "event-42")

    def test_replay_receipt_bypasses_existing_packet_filters(self) -> None:
        source = APP_JS.read_text()
        start = source.index("function eventMatchesFilters(")
        end = source.index("function findEventNodeById(", start)
        function = source[start:end]
        self.assertIn("state.replayReceiptEventId", function)
        self.assertIn("getEventId(ev) === state.replayReceiptEventId", function)
        self.assertIn('wrap.classList.add("event-replay-receipt-current")', source)

    def test_success_message_reports_waiting_for_next_light(self) -> None:
        source = APP_JS.read_text()
        start = source.index("async function submitAccountControl(")
        end = source.index("async function tick()", start)
        function = source[start:end]
        self.assertIn("await revealGcloudRequestReplayReceipt(", function)
        self.assertIn("已复制最近请求并等待下一条轻量上报", function)
        self.assertIn("已完成并展开对应 Preview", function)


if __name__ == "__main__":
    unittest.main()
