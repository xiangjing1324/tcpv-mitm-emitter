from __future__ import annotations

import subprocess
import unittest

from test_packet_field_tables import _packet_function
from test_uagame_display_recovery import APP_JS


def test_fail_closed_8092_hold_uses_held_badge_instead_of_unchanged() -> None:
    source = APP_JS.read_text(encoding="utf-8")
    functions = "\n".join(
        _packet_function(source, name)
        for name in (
            "isCSChannel2Event",
            "cs2IsModificationRow",
            "cs2FailClosedHoldEvidence",
            "cs2ModificationEvidence",
            "eventModificationEvidence",
            "syncEventModificationIndicator",
            "cs2RelayEvidence",
            "cs2VvFollowupText",
        )
    )
    script = r"""
const assert = require('node:assert/strict');
const packetUsesSpecializedView = () => false;
const document = {createElement() { return {
  className: '', textContent: '', title: '', attrs: {},
  setAttribute(key, value) { this.attrs[key] = value; },
  remove() { this.removed = true; },
}; }};
""" + functions + r"""
function renderEvent(ev) {
  const classes = new Set();
  const wrap = {
    classList: {
      toggle(name, enabled) { if (enabled) classes.add(name); else classes.delete(name); },
      remove(name) { classes.delete(name); },
    },
    dataset: {},
  };
  const preview = {className: 'summary-preview'};
  const nodes = [preview];
  const summary = {
    querySelector(selector) {
      if (selector === '.summary-preview') return preview;
      if (selector === '.summary-modification-badge') {
        return nodes.find(node => String(node.className || '').includes('summary-modification-badge')) || null;
      }
      return null;
    },
    insertBefore(node, anchor) { nodes.splice(nodes.indexOf(anchor), 0, node); },
    appendChild(node) { nodes.push(node); },
  };
  syncEventModificationIndicator(wrap, summary, ev, ev.summary);
  return {badge: nodes[0], classes, dataset: wrap.dataset};
}

function fixture(sourceForwarded) {
  return renderEvent({
    seq: 22,
    dir: 0,
    summary: 'protocol=cschannel2',
    analysis: {
      schema: 'tcpv.cschannel2.analysis.v1',
      mutation: {modified: false, wire_mutated: false},
      port_relay: {
        delivery_mode: 'fail_closed_hold',
        role: 'source_stall',
        route: '8092-local',
        source_forwarded_to_client: sourceForwarded,
      },
    },
  });
}

const held = fixture(false);
assert.equal(held.badge.textContent, '已滞空');
assert.match(held.badge.className, /summary-modification-held/);
assert.match(held.badge.title, /源字节未改写/);
assert.match(held.badge.title, /未向客户端下发/);
assert.equal(held.dataset.modified, '0');
assert.equal(held.dataset.deliveryState, 'held');
assert.equal(held.classes.has('event-held'), true);
assert.equal(held.classes.has('event-unchanged'), false);

const forwarded = fixture(true);
assert.equal(forwarded.badge.textContent, '未修改');
assert.match(forwarded.badge.className, /summary-modification-unchanged/);
assert.equal(forwarded.dataset.deliveryState, 'unchanged');
assert.equal(forwarded.classes.has('event-held'), false);
assert.equal(forwarded.classes.has('event-unchanged'), true);

const compact = renderEvent({
  seq: 23,
  dir: 0,
  summary: 'protocol=cschannel2 relay_role=source_stall relay_route=8092-local relay_status=vv_0022_three_template_hold relay_delivery_mode=fail_closed_hold',
});
assert.equal(compact.badge.textContent, '已滞空');
assert.equal(compact.dataset.deliveryState, 'held');
assert.equal(compact.classes.has('event-held'), true);

const structuredRelay = cs2RelayEvidence({
  summary: 'protocol=cschannel2',
  analysis: {
    schema: 'tcpv.cschannel2.analysis.v1',
    port_relay: {
      role: 'source_stall', route: '8092-local',
      status: 'vv_0022_three_template_hold', delivery_mode: 'fail_closed_hold',
      source_forwarded_to_client: false,
      cs2_followup_kind: 'vv_0022_three_templates',
      cs2_followup_reason: 'cs2_vv_reply_three_templates_injected',
    },
  },
});
assert.equal(structuredRelay.failClosedHold, true);
assert.equal(cs2VvFollowupText(structuredRelay), '43B→276B→55B 已发送');

const failedRelay = cs2RelayEvidence({
  summary: 'protocol=cschannel2 relay_role=source_stall relay_route=8092-local relay_status=vv_0022_three_template_hold relay_delivery_mode=fail_closed_hold cs2_followup=vv_0022_three_templates cs2_followup_status=cs2_vv_reply_failed:ValueError',
});
assert.equal(failedRelay.failClosedHold, true);
assert.equal(
  cs2VvFollowupText(failedRelay),
  '三模板发送失败（cs2_vv_reply_failed:ValueError）',
);
"""
    result = subprocess.run(
        ["node"], input=script, text=True, capture_output=True, timeout=5
    )
    assert result.returncode == 0, result.stderr


def test_hold_badge_has_prominent_web_style_and_details_keep_delivery_boundary() -> None:
    root = APP_JS.parent
    app_js = APP_JS.read_text(encoding="utf-8")
    web_py = (root / "web.py").read_text(encoding="utf-8")

    assert ".summary-modification-held" in web_py
    assert "details.event-held > summary" in web_py
    assert "background: color-mix(in srgb, var(--resp) 16%, var(--panel))" in web_py
    assert 'relay.role === "source_stall" ? "源字节未改写"' in app_js
    assert '"8092 原响应滞空 · 未进入 8091"' in app_js
    assert 'return "43B→276B→55B 已发送"' in app_js
    assert "三模板发送失败" in app_js


def load_tests(
    _loader: unittest.TestLoader,
    _tests: unittest.TestSuite,
    _pattern: str | None,
) -> unittest.TestSuite:
    return unittest.TestSuite(
        unittest.FunctionTestCase(test)
        for test in (
            test_fail_closed_8092_hold_uses_held_badge_instead_of_unchanged,
            test_hold_badge_has_prominent_web_style_and_details_keep_delivery_boundary,
        )
    )


if __name__ == "__main__":
    unittest.main()
