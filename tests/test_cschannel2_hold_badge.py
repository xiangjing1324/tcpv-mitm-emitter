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
            "cs2RelayLabel",
            "cs2VvFollowupText",
            "cs2RelayVisualConfirmed",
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
      cs2_followup_plaintext_lengths: [43, 279, 55],
    },
  },
});
assert.equal(structuredRelay.failClosedHold, true);
assert.equal(structuredRelay.cs2FollowupSucceeded, true);
assert.equal(cs2RelayVisualConfirmed(structuredRelay), true);
assert.equal(cs2VvFollowupText(structuredRelay), '43B→279B→55B 已发送');

const compactSuccessRelay = cs2RelayEvidence({
  summary: 'protocol=cschannel2 relay_role=source_stall relay_route=8092-local relay_status=vv_0022_three_template_hold relay_delivery_mode=fail_closed_hold cs2_followup=vv_0022_three_templates cs2_followup_status=cs2_vv_reply_three_templates_injected cs2_followup_lengths=43,279,55',
});
assert.deepEqual(compactSuccessRelay.cs2FollowupLengths, [43, 279, 55]);
assert.equal(compactSuccessRelay.cs2FollowupSucceeded, true);
assert.equal(cs2VvFollowupText(compactSuccessRelay), '43B→279B→55B 已发送');

const failedRelay = cs2RelayEvidence({
  summary: 'protocol=cschannel2 relay_role=source_stall relay_route=8092-local relay_status=vv_0022_three_template_hold relay_delivery_mode=fail_closed_hold cs2_followup=vv_0022_three_templates cs2_followup_status=cs2_vv_reply_failed:ValueError',
});
assert.equal(failedRelay.failClosedHold, true);
assert.equal(failedRelay.cs2FollowupSucceeded, false);
assert.equal(cs2RelayVisualConfirmed({...failedRelay, confirmed: true}), false);
assert.equal(
  cs2VvFollowupText(failedRelay),
  '三模板发送失败（cs2_vv_reply_failed:ValueError）',
);

const unknownRelay = cs2RelayEvidence({
  summary: 'protocol=cschannel2 relay_role=source_stall relay_route=8092-local relay_status=vv_0022_three_template_hold relay_delivery_mode=fail_closed_hold cs2_followup=vv_0022_three_templates cs2_followup_status=cs2_vv_reply_send_unknown:RuntimeError',
});
assert.equal(unknownRelay.cs2FollowupSucceeded, false);
assert.equal(cs2RelayVisualConfirmed(unknownRelay), false);
assert.equal(
  cs2VvFollowupText(unknownRelay),
  '三模板发送结果未知（cs2_vv_reply_send_unknown:RuntimeError）',
);

const duplicateRelay = cs2RelayEvidence({
  summary: 'protocol=cschannel2 relay_role=source_stall relay_route=8092-local relay_status=vv_0022_three_template_hold relay_delivery_mode=fail_closed_hold cs2_followup=vv_0022_three_templates cs2_followup_status=cs2_vv_reply_duplicate_committed gcloud_followup=vv gcloud_followup_status=delivered',
});
assert.equal(duplicateRelay.cs2FollowupSucceeded, false);
assert.equal(duplicateRelay.gcloudFollowupProfile, '');
assert.equal(cs2RelayLabel(duplicateRelay), '原响应已滞空');
assert.equal(
  cs2VvFollowupText(duplicateRelay),
  '三模板已去重，未重复发送（cs2_vv_reply_duplicate_committed）',
);

for (const profile of ['v_tl', 'i_j', 'v_ic']) {
  const nonVvDelivered = cs2RelayEvidence({
    summary: `protocol=cschannel2 relay_role=source_stall relay_route=8092-local relay_status=local_stall_no_8091 relay_delivery_mode=fail_closed_hold gcloud_followup=${profile} gcloud_followup_status=delivered`,
  });
  assert.equal(nonVvDelivered.gcloudFollowupProfile, profile);
  assert.equal(cs2RelayVisualConfirmed(nonVvDelivered), true);
}

const coreQueued = cs2RelayEvidence({
  summary: 'protocol=cschannel2 relay_role=source_stall relay_route=8092-local relay_status=fail_closed_hold relay_delivery_mode=fail_closed_hold gcloud_followup=i_j gcloud_followup_status=gcloud_8092_followup_owned_by_core gcloud_core_8091_status=gcloud_core_8091_trigger_queued',
});
assert.equal(coreQueued.gcloudCoreFollowupReason, 'gcloud_core_8091_trigger_queued');
assert.equal(coreQueued.gcloudCoreFollowupAccepted, true);
assert.equal(cs2RelayLabel(coreQueued), '原响应已滞空 · Core 8091 GCloud 已触发 i_j');
assert.equal(cs2RelayVisualConfirmed(coreQueued), true);

const structuredCoreQueued = cs2RelayEvidence({
  summary: 'protocol=cschannel2',
  analysis: {schema: 'tcpv.cschannel2.analysis.v1', port_relay: {
    role: 'source_stall', route: '8092-local', status: 'fail_closed_hold',
    delivery_mode: 'fail_closed_hold', source_forwarded_to_client: false,
    gcloud_followup_profile: 'i_j', gcloud_followup_reason: 'delivered',
    gcloud_core_8091_followup_reason: 'gcloud_core_8091_trigger_queued',
    gcloud_core_8091_followup_accepted: true,
  }},
});
assert.equal(cs2RelayLabel(structuredCoreQueued), '原响应已滞空 · Core 8091 GCloud 已触发 i_j');

const coreRejected = cs2RelayEvidence({
  summary: 'protocol=cschannel2 relay_role=source_stall relay_route=8092-local relay_status=fail_closed_hold relay_delivery_mode=fail_closed_hold gcloud_followup=i_j gcloud_followup_status=gcloud_8092_followup_owned_by_core gcloud_core_8091_status=gcloud_core_8091_target_offline',
});
assert.equal(coreRejected.gcloudCoreFollowupAccepted, false);
assert.equal(cs2RelayLabel(coreRejected), '原响应已滞空 · Core 8091 GCloud 未受理');
assert.equal(cs2RelayVisualConfirmed(coreRejected), false);

const coreRejectedWithLegacyDelivered = cs2RelayEvidence({
  summary: 'protocol=cschannel2 relay_role=source_stall relay_route=8092-local relay_status=fail_closed_hold relay_delivery_mode=fail_closed_hold gcloud_followup=v_tl gcloud_followup_status=delivered gcloud_core_8091_status=gcloud_core_8091_target_offline',
});
assert.equal(coreRejectedWithLegacyDelivered.gcloudCoreFollowupAccepted, false);
assert.equal(cs2RelayLabel(coreRejectedWithLegacyDelivered), '原响应已滞空 · Core 8091 GCloud 未受理');
assert.equal(cs2RelayVisualConfirmed(coreRejectedWithLegacyDelivered), false);

const coreDelivered = cs2RelayEvidence({
  summary: 'protocol=cschannel2 relay_role=source_stall relay_route=8092-local relay_status=fail_closed_hold relay_delivery_mode=fail_closed_hold gcloud_followup=i_j gcloud_followup_status=gcloud_8092_followup_owned_by_core gcloud_core_8091_status=delivered',
});
assert.equal(coreDelivered.gcloudCoreFollowupAccepted, true);
assert.equal(cs2RelayLabel(coreDelivered), '原响应已滞空 · Core 8091 GCloud 已构造 i_j');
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
    assert "cs2_followup_lengths" in app_js
    assert 'join("→")' in app_js
    assert "三模板发送失败" in app_js
    assert "三模板发送结果未知" in app_js
    assert "三模板已去重，未重复发送" in app_js
    assert "cs2RelayVisualConfirmed(relay)" in app_js
    assert "relay.failClosedHold" in app_js
    assert 'relay.cs2FollowupKind === "vv_0022_three_templates"' in app_js
    assert "return relay.cs2FollowupSucceeded === true" in app_js
    assert '["delivered", "delivered_after_claim"]' in app_js
    assert 'relay.confirmed || relay.failClosedHold' not in app_js
    assert 'else if (constructor?.profile === "v_ic") subject = "v_ic"' in app_js


def test_cs2_file_fallback_and_pinned_core_facts_are_visible() -> None:
    app_js = APP_JS.read_text(encoding="utf-8")

    assert "0035 已原包通过 · CS2 文件兜底已建立" in app_js
    assert "0022 全分片已滞空" in app_js
    assert 'deliveryState: "passthrough"' in app_js
    assert 'label: "原包通过"' in app_js
    assert "acquisitionRequestId" in app_js
    assert "acquisitionTargetToken" in app_js
    assert "acquisitionTargetFlowId" in app_js
    assert "acquisitionManifestGeneration" in app_js
    assert "archiveSha256" in app_js
    assert "completionTicketToken" in app_js
    assert "round ${relay.acquisitionRoundGeneration}" in app_js
    assert "ticket ${relay.completionTicketToken}" in app_js
    assert "gcloudCoreFollowupReason" in app_js
    assert "gcloudCoreFollowupAccepted" in app_js
    assert "Core 8091 GCloud 已触发" in app_js
    assert "Core 8091 GCloud 未受理" in app_js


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
            test_cs2_file_fallback_and_pinned_core_facts_are_visible,
        )
    )


if __name__ == "__main__":
    unittest.main()
