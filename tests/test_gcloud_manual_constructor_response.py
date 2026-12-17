from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
import unittest

from test_packet_field_tables import _packet_function


APP_JS = Path(__file__).resolve().parents[1] / "tcpv_mitm_emitter" / "app.js"


class GCloudManualConstructorResponseTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is required")
    def test_constructor_evidence_requires_verified_inbound_supported_report(self) -> None:
        source = APP_JS.read_text(encoding="utf-8")
        function = _packet_function(source, "gcloudManualConstructorEvidence")
        script = r'''
const assert = require('node:assert/strict');
function gcloudProducerTransport(ev) { return ev?.analysis?.transport || {}; }
function normalizeGcloudDirection(ev, transport) {
  return String(transport?.direction || (Number(ev?.dir) === 1 ? 'inbound' : 'outbound'));
}
''' + function + r'''
const response = {
  dir: 1,
  summary: 'constructor_role=manual_injection constructor_profile=gcloud_v_ic constructor_report=0x010a0057 constructor_resource=mrpcs_i_v_ic.data constructor_request=abcdef123456 backend_roundtrip_verified=1',
  analysis: {transport: {direction: 'inbound'}},
};
const evidence = gcloudManualConstructorEvidence(response, response.summary);
assert.equal(evidence.text, '构造响应↓ 0x010a0057 · v_ic');
assert.equal(evidence.reportCode, '0x010a0057');
assert.match(evidence.title, /服务端→客户端真实注入，不是客户端请求/);
const descriptor = {...response, summary:response.summary.replaceAll('0x010a0057','0x010a0035')};
const descriptorEvidence = gcloudManualConstructorEvidence(descriptor, descriptor.summary);
assert.equal(descriptorEvidence.text, '构造响应↓ 0x010a0035 · v_ic');
assert.equal(descriptorEvidence.reportCode, '0x010a0035');
for (const report of ['0x010a0057', '0x010a0035']) {
  const staleVv = {...response, summary:response.summary
    .replace('gcloud_v_ic', 'gcloud_vv')
    .replaceAll('0x010a0057', report)};
  assert.equal(gcloudManualConstructorEvidence(staleVv, staleVv.summary), null);
}
assert.equal(gcloudManualConstructorEvidence({dir:0, summary:'report=0x010a0009'}, 'report=0x010a0009'), null);
assert.equal(gcloudManualConstructorEvidence({...response, dir:0, analysis:{transport:{direction:'outbound'}}}, response.summary), null);
assert.equal(gcloudManualConstructorEvidence({...response, summary:response.summary.replace('0x010a0057','0x010a0009')}, response.summary.replace('0x010a0057','0x010a0009')), null);
'''
        result = subprocess.run(["node"], input=script, text=True, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_constructor_chip_is_promoted_in_compact_and_expanded_rows(self) -> None:
        source = APP_JS.read_text(encoding="utf-8")
        expanded = _packet_function(source, "buildGcloudSummaryInsights")
        compact = _packet_function(source, "buildCompactGcloudSummaryStrip")
        build = _packet_function(source, "buildSummaryInsightStrip")
        sync = _packet_function(source, "syncSummaryInsightStrip")
        self.assertIn("gcloudManualConstructorEvidence", expanded)
        self.assertIn("const out = constructor ? [constructor] : []", expanded)
        self.assertIn("summary-insight-constructor", compact)
        self.assertIn("gcloudManualConstructorEvidence", build)
        self.assertIn("gcloudManualConstructorEvidence", sync)
        self.assertIn(".summary-insight-constructor", source)

    @unittest.skipUnless(shutil.which("node"), "node is required")
    def test_successful_button_reveals_real_inbound_response(self) -> None:
        source = APP_JS.read_text(encoding="utf-8")
        start = source.index("function findGcloudManualConstructorReceipt(")
        end = source.index("async function submitAccountControl(", start)
        functions = source[start:end]
        script = r'''
const calls = {load:0, select:0, render:0, scroll:0};
const state = {flowId:'old', flows:[], events:[], replayReceiptEventId:''};
const GCLOUD_INITIAL_DRAIN_PAGES = 16;
const window = {setTimeout(resolve) { resolve(); }};
async function loadFlows() { calls.load += 1; state.flows=[{account:'target'}]; }
async function selectFlow(flowId) {
  calls.select += 1; state.flowId=flowId;
  state.events=[{id:'response-57', dir:1, summary:'constructor_role=manual_injection constructor_profile=gcloud_v_ic constructor_report=0x010a0057 constructor_request=abcdef123456 backend_roundtrip_verified=1'}];
}
async function syncLatestEvents() {}
function getEventId(event) { return event.id; }
function renderEvents() { calls.render += 1; }
const node = {scrollIntoView() { calls.scroll += 1; }};
function findEventNodeById(id) { return id === 'response-57' ? node : null; }
''' + functions + r'''
(async () => {
  const visible = await revealGcloudManualConstructorReceipt('target','abcdef1234567890');
  process.stdout.write(JSON.stringify({visible,calls,state}));
})().catch(error => { console.error(error); process.exit(9); });
'''
        result = subprocess.run(
            [shutil.which("node"), "-e", script], check=True, capture_output=True, text=True
        )
        payload = json.loads(result.stdout)
        self.assertTrue(payload["visible"])
        self.assertEqual(payload["calls"]["select"], 1)
        self.assertEqual(payload["calls"]["render"], 1)
        self.assertEqual(payload["calls"]["scroll"], 1)
        self.assertEqual(payload["state"]["replayReceiptEventId"], "response-57")

    def test_submit_path_uses_constructor_reveal_for_non_replay_gcloud_actions(self) -> None:
        source = APP_JS.read_text(encoding="utf-8")
        start = source.index("async function submitAccountControl(")
        end = source.index("async function tick()", start)
        function = source[start:end]
        self.assertIn("await revealGcloudManualConstructorReceipt(", function)
        self.assertIn('operation === "construct_0035" ? "0x010a0035" : "0x010a0057"', function)
        self.assertIn("已完成并定位到入站 ${constructorReport} 构造响应", function)


if __name__ == "__main__":
    unittest.main()
