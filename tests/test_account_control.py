from __future__ import annotations

import os
import json
import shutil
import subprocess
from pathlib import Path
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from tcpv_mitm_emitter.api import create_app
from tcpv_mitm_emitter.runtime import TcpvRuntime


APP_JS = Path(__file__).resolve().parents[1] / "tcpv_mitm_emitter" / "app.js"


class _ControlRuntime:
    enabled = True
    instance_id = "account-control-test"

    def __init__(self, *, provider: bool = True) -> None:
        self.provider = provider
        self.submissions: list[dict[str, object]] = []

    def get_accounts(self):
        return []

    def get_config(self):
        return {}

    def has_control_provider(self) -> bool:
        return self.provider

    def control_snapshot(self):
        return {
            "schema": "tcpv.account-control.v1",
            "accounts": [{"identity": "alice", "cs2": {}, "gcloud": {}}],
        }

    def control_submit(self, payload):
        self.submissions.append(dict(payload))
        return {"success": True, "status": "queued", "request_id": "req-1"}

    def control_status(self, channel, identity, request_id):
        return {
            "success": True,
            "status": "delivered",
            "channel": channel,
            "identity": identity,
            "request_id": request_id,
        }


class AccountControlTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is needed for the button rendering test")
    def test_summary_shows_gcloud_resource_gates_and_cs2_template_copy_mode(self) -> None:
        source = APP_JS.read_text()
        start = source.index("function accountControlChannelNode(")
        end = source.index("function renderAccountControlPanel(", start)
        script = r'''
const document = {createElement(tag) { return {
  tag, children: [], append(...items) { this.children.push(...items); },
  appendChild(item) { this.children.push(item); }, addEventListener() {},
  setAttribute() {}, checkValidity() { return true; },
}; }};
const state = {accountControl: {busy: new Set(), vvAuxRanges: new Map()}};
const accountControlReason = reason => ({
  resource_archive_unavailable: "等待完整资源归档",
  resource_metadata_incomplete: "等待资源元数据",
}[reason] || String(reason));
const submitAccountControl = () => {};
'''+source[start:end]+r'''
const profiles = ["v_tl", "cp", "ds", "qs"].map(key => ({key, resource_name: `mrpcs_${key}.data`}));
const gcloud = accountControlChannelNode("alice", "gcloud", {
  online: true, ready: true, reason: "partial_ready",
  profile_states: {
    v_tl: {ready: true, reason: "ready"},
    cp: {ready: false, reason: "resource_archive_unavailable"},
    ds: {ready: false, reason: "resource_metadata_incomplete"},
    qs: {ready: false, reason: "resource_archive_unavailable"},
  },
}, profiles);
const gcloudReason = gcloud.children[0].children[1].textContent;
if (!gcloudReason.includes("可用 v_tl") || !gcloudReason.includes("cp 等待完整资源归档")
  || !gcloudReason.includes("ds 等待资源元数据")) process.exit(2);
if (gcloud.children[1].children[0].disabled || !gcloud.children[1].children[1].disabled) process.exit(3);
const cs2 = accountControlChannelNode("alice", "cs2", {
  online: true, ready: true, reason: "ready",
  profile_states: {cp: {ready: true, reason: "ready"}},
}, [{key: "cp", resource_name: "mrpcs_cp.data", report_code: "0x010a0035"}]);
const cp = cs2.children[1].children[0];
if (cp.disabled || !cp.title.includes("仅替换AccountID") || !cp.title.includes("不依赖归档")) process.exit(4);
process.stdout.write(JSON.stringify({gcloudReason, cpTitle: cp.title}));
'''
        result = subprocess.run(
            [shutil.which("node"), "-e", script], check=True, capture_output=True, text=True,
        )
        rendered = json.loads(result.stdout)
        self.assertIn("cp 等待完整资源归档", rendered["gcloudReason"])
        self.assertIn("仅替换AccountID", rendered["cpTitle"])

    @unittest.skipUnless(shutil.which("node"), "node is needed for the button rendering test")
    def test_gcloud_next_light_button_shows_verified_request_sequence(self) -> None:
        source = APP_JS.read_text()
        start = source.index("function accountControlChannelNode(")
        end = source.index("function renderAccountControlPanel(", start)
        script = r'''
const document = {createElement(tag) { return {
  tag, children: [], append(...items) { this.children.push(...items); },
  appendChild(item) { this.children.push(item); }, addEventListener() {},
}; }};
const state = {accountControl: {busy: new Set()}};
const accountControlReason = reason => String(reason);
const submitAccountControl = () => {};
'''+source[start:end]+r'''
const buttons = accountControlChannelNode("test", "gcloud", {
  ready: true, online: true, reason: "ready", profile_states: {},
  request_replay: {ready: true, reason: "ready", replace_next_light_ready: true,
    source_sequence: 41, plaintext_bytes: 23},
}, [], [
  {key: "replace_next_light", label: "替换下个轻量上报", description: "next"},
]).children[1].children;
if (buttons.length !== 1) process.exit(2);
if (buttons[0].textContent !== "替换下个轻量上报") process.exit(3);
if (buttons.some(button => button.disabled)) process.exit(4);
if (!buttons[0].title.includes("0x00000029") || !buttons[0].title.includes("明文=23B")) process.exit(5);
process.stdout.write(JSON.stringify(buttons.map(button => ({text: button.textContent, title: button.title}))));
'''
        result = subprocess.run(
            [shutil.which("node"), "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )
        buttons = json.loads(result.stdout)
        self.assertEqual([button["text"] for button in buttons], ["替换下个轻量上报"])
        self.assertIn("0x00000029", buttons[0]["title"])

    @unittest.skipUnless(shutil.which("node"), "node is needed for the button rendering test")
    def test_gcloud_descriptor_0035_group_is_independent_from_0057_aux(self) -> None:
        source = APP_JS.read_text()
        start = source.index("function accountControlChannelNode(")
        end = source.index("function renderAccountControlPanel(", start)
        script = r'''
const document = {createElement(tag) { return {
  tag, children: [], listeners: {},
  append(...items) { this.children.push(...items); },
  appendChild(item) { this.children.push(item); },
  addEventListener(type, callback) { this.listeners[type] = callback; },
  setAttribute() {}, checkValidity() { return true; },
}; }};
const state = {accountControl: {busy: new Set(), vvAuxRanges: new Map()}};
const accountControlReason = reason => String(reason);
const calls = [];
const submitAccountControl = (...args) => calls.push(args);
'''+source[start:end]+r'''
const descriptorActions = ["v_tl", "vv", "i_j", "v_ic"].map(key => ({
  key, operation: "construct_0035", resource_name: `mrpcs_${key}.data`,
  report_code: "0x010a0035", description: "只用 CRC，不用 aux",
}));
const channel = {
  ready: true, online: true, reason: "partial_ready", profile_states: {},
  request_replay: {ready: false, reason: "gcloud_request_missing"},
  descriptor_0035_profile_states: {
    v_tl: {ready: true, reason: "ready", archive_crc32: "0x79f81d31", crc_source: "static_control_table"},
    vv: {ready: false, reason: "account_context_missing", archive_crc32: "0x1d37ef64"},
    i_j: {ready: true, reason: "ready", archive_crc32: "0xbddd9b93"},
    v_ic: {ready: true, reason: "ready", archive_crc32: "0x45211e09"},
  },
};
const group = accountControlChannelNode(
  "alice", "gcloud", channel, [], [], descriptorActions,
).children[1].children[0];
const [label, vtl, vv, ij, vic] = group.children;
if (label.textContent !== "0035（不使用 aux）") process.exit(2);
if ([vtl.textContent, vv.textContent, ij.textContent, vic.textContent].join(",") !== "v_tl,vv,i_j,v_ic") process.exit(3);
if (vtl.disabled || !vv.disabled || ij.disabled || vic.disabled) process.exit(4);
if (!vtl.title.includes("CRC=0x79f81d31") || !vtl.title.includes("不用 aux")) process.exit(5);
vtl.listeners.click();
if (calls.length !== 1 || calls[0][2] !== "v_tl" || calls[0][4] !== "construct_0035") process.exit(6);
process.stdout.write(JSON.stringify({label: label.textContent, title: vtl.title, call: calls[0].slice(0, 5)}));
'''
        result = subprocess.run(
            [shutil.which("node"), "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )
        rendered = json.loads(result.stdout)
        self.assertEqual(rendered["label"], "0035（不使用 aux）")
        self.assertIn("AccountID 只取当前 GCloud 登录上下文", rendered["title"])
        self.assertEqual(rendered["call"][4], "construct_0035")

    @unittest.skipUnless(shutil.which("node"), "node is needed for the button rendering test")
    def test_any_8091_vv_aux_probe_button_does_not_require_request_replay(self) -> None:
        source = APP_JS.read_text()
        start = source.index("function accountControlChannelNode(")
        end = source.index("function renderAccountControlPanel(", start)
        script = r'''
const document = {createElement(tag) { return {
  tag, children: [], append(...items) { this.children.push(...items); },
  appendChild(item) { this.children.push(item); }, addEventListener() {},
  setAttribute() {}, checkValidity() { return true; },
}; }};
const state = {accountControl: {busy: new Set(), vvAuxRanges: new Map()}};
const accountControlReason = reason => String(reason);
const submitAccountControl = () => {};
'''+source[start:end]+r'''
const actions = [{
  key: "probe_vv_aux", label: "vv aux 遍历", description: "命中 005f 后自动停止",
  default_start_aux: "0x0680", default_end_aux: "0x0600",
}];
const firstGroup = accountControlChannelNode("xlf", "gcloud", {
  ready: true, online: true, reason: "partial_ready", profile_states: {},
  vv_aux_probe_ready: true, vv_aux_probe_reason: "ready",
  request_replay: {ready: false, reason: "gcloud_request_missing"},
}, [], actions).children[1].children[0];
const nonGroup = accountControlChannelNode("Core", "gcloud", {
  ready: true, online: true, reason: "ready", profile_states: {},
  vv_aux_probe_ready: false, vv_aux_probe_reason: "gcloud_vv_aux_probe_unavailable",
  request_replay: {ready: true, reason: "ready"},
}, [], actions).children[1].children[0];
const [firstStartField, firstEndField, first8091] = firstGroup.children;
const [firstStartLabel, firstStart] = firstStartField.children;
const [firstEndLabel, firstEnd] = firstEndField.children;
const non8091 = nonGroup.children[2];
if (first8091.textContent !== "vv aux 遍历" || first8091.disabled) process.exit(2);
if (!first8091.title.includes("命中 005f 后自动停止")) process.exit(3);
if (!non8091.disabled) process.exit(4);
if (firstStart.value !== "0x0680" || firstEnd.value !== "0x0600") process.exit(5);
if (firstStartLabel.textContent !== "起点" || firstEndLabel.textContent !== "终点") process.exit(6);
process.stdout.write(JSON.stringify({
  first8091: first8091.title, non8091: non8091.title,
  start: firstStart.value, end: firstEnd.value,
  startLabel: firstStartLabel.textContent, endLabel: firstEndLabel.textContent,
}));
'''
        result = subprocess.run(
            [shutil.which("node"), "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )
        rendered = json.loads(result.stdout)
        self.assertIn("命中 005f 后自动停止", rendered["first8091"])
        self.assertIn("默认 0x0680→0x0600", rendered["first8091"])
        self.assertIn("每 2 秒一次", rendered["first8091"])
        self.assertIn("探测流保留到手动清理重启", rendered["first8091"])
        self.assertIn("gcloud_vv_aux_probe_unavailable", rendered["non8091"])
        self.assertEqual(rendered["start"], "0x0680")
        self.assertEqual(rendered["end"], "0x0600")
        self.assertEqual(rendered["startLabel"], "起点")
        self.assertEqual(rendered["endLabel"], "终点")

    def test_vv_aux_probe_waits_for_long_running_status_and_shows_match(self) -> None:
        source = APP_JS.read_text()
        self.assertIn("channel, identity, requestId, maxAttempts = 48, onProgress = null", source)
        self.assertIn("isVvAuxProbe ? 1600 : 48", source)
        self.assertIn('["delivered", "cancelled", "failed", "unknown"]', source)
        self.assertIn("progress?.candidate_index", source)
        self.assertIn("progress?.candidate_aux", source)
        self.assertIn('result?.matched_aux ? `aux=${String(result.matched_aux)}`', source)
        self.assertIn("result?.observed_archive_length", source)
        self.assertIn('operation === "probe_vv_aux"', source)

    @unittest.skipUnless(shutil.which("node"), "node is needed for the button rendering test")
    def test_vv_aux_inputs_default_to_hex_and_cancel_stays_clickable_while_probe_runs(self) -> None:
        source = APP_JS.read_text()
        start = source.index("function accountControlChannelNode(")
        end = source.index("function renderAccountControlPanel(", start)
        script = r'''
const document = {createElement(tag) { return {
  tag, children: [], append(...items) { this.children.push(...items); },
  appendChild(item) { this.children.push(item); }, addEventListener() {},
  setAttribute() {}, checkValidity() { return true; },
}; }};
const state = {accountControl: {
  busy: new Set(["Core|gcloud"]), vvAuxRanges: new Map(),
}};
const accountControlReason = reason => String(reason);
const submitAccountControl = () => {};
'''+source[start:end]+r'''
const actions = [
  {key: "probe_vv_aux", label: "vv aux 遍历", default_start_aux: "0x0680", default_end_aux: "0x0600"},
  {key: "cancel_vv_aux_probe", label: "停止遍历", description: "不重启，不清记录"},
];
const rendered = accountControlChannelNode("Core", "gcloud", {
  ready: false, online: true, reason: "gcloud_constructor_busy", profile_states: {},
  vv_aux_probe_ready: false, vv_aux_probe_reason: "gcloud_vv_aux_probe_unavailable",
  vv_aux_probe_running: true, vv_aux_probe_cancel_ready: true,
  request_replay: {ready: false, reason: "gcloud_constructor_busy"},
}, [], actions).children[1].children;
const probeGroup = rendered[0];
const probeButton = probeGroup.children[2];
const startInput = probeGroup.children[0].children[1];
const cancelButton = rendered[1];
if (!probeButton.disabled) process.exit(2);
if (cancelButton.disabled || cancelButton.textContent !== "停止遍历") process.exit(3);
if (startInput.pattern !== "(?:0[xX])?[0-9a-fA-F]{1,8}") process.exit(4);
if (!startInput.title.includes("0x 可省略")) process.exit(5);
process.stdout.write(JSON.stringify({pattern: startInput.pattern, title: startInput.title, cancel: cancelButton.title}));
'''
        result = subprocess.run(
            [shutil.which("node"), "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )
        rendered = json.loads(result.stdout)
        self.assertEqual(rendered["pattern"], "(?:0[xX])?[0-9a-fA-F]{1,8}")
        self.assertIn("0x 可省略", rendered["title"])
        self.assertIn("不重启连接，不清理记录", rendered["cancel"])

    @unittest.skipUnless(shutil.which("node"), "node is needed for the button rendering test")
    def test_live_metadata_changes_the_actual_button_tooltip(self) -> None:
        source = APP_JS.read_text()
        start = source.index("function accountControlChannelNode(")
        end = source.index("function renderAccountControlPanel(", start)
        script = r'''
const document = {createElement(tag) { return {
  tag, children: [], append(...items) { this.children.push(...items); },
  appendChild(item) { this.children.push(item); }, addEventListener() {},
}; }};
const state = {accountControl: {busy: new Set()}};
const accountControlReason = reason => String(reason);
const submitAccountControl = () => {};
'''+source[start:end]+r'''
const render = (crc, size, generation) => accountControlChannelNode("test", "gcloud", {
  ready: true, online: true, reason: "ready",
}, [{key: "v_tl", resource_name: "mrpcs_i_v_tl.data", report_code: "0x010a0057", resources: [{
  resource_name: "mrpcs_i_v_tl.data", archive_crc32: crc, archive_length: size,
  generation, file_verified: true, archive_sha256: "f".repeat(64),
  opaque_b: "0x00000689", opaque_b_source: "natural_0057",
}]}]).children[1].children[0];
const first = render("0x11111111", 100, 1);
const second = render("0x22222222", 200, 2);
if (first.textContent !== "v_tl" || second.disabled || !second.title.includes("真实0057")) process.exit(2);
process.stdout.write(JSON.stringify({first: first.title, second: second.title}));
'''
        result = subprocess.run([shutil.which("node"), "-e", script], check=True, capture_output=True, text=True)
        titles = json.loads(result.stdout)
        self.assertIn("CRC=0x11111111", titles["first"])
        self.assertIn("100B", titles["first"])
        self.assertIn("CRC=0x22222222", titles["second"])
        self.assertIn("200B", titles["second"])
        self.assertIn("更新代次=2", titles["second"])

    def test_button_tooltip_uses_live_resource_metadata(self) -> None:
        source = APP_JS.read_text()
        start = source.index("function accountControlChannelNode(")
        end = source.index("function renderAccountControlPanel(", start)
        channel = source[start:end]
        for field in ("profile.resources", "resource.archive_crc32", "resource.archive_length",
                      "resource.opaque_b_source", "resource.generation", "resource.archive_sha256"):
            self.assertIn(field, channel)
        self.assertIn("尚无完整文件缓存", channel)

    @unittest.skipUnless(shutil.which("node"), "node is needed for the receipt test")
    def test_manual_constructor_receipt_matches_dynamic_0035_report(self) -> None:
        source = APP_JS.read_text()
        start = source.index("function findGcloudManualConstructorReceipt(")
        end = source.index("async function revealGcloudManualConstructorReceipt(", start)
        script = r'''
const state = {events: [{
  dir: 1,
  summary: "constructor_role=manual_injection constructor_report=0x010a0035 backend_roundtrip_verified=1 constructor_request=abcdef123456",
}]};
'''+source[start:end]+r'''
const hit = findGcloudManualConstructorReceipt("abcdef1234567890", "0x010A0035");
const miss = findGcloudManualConstructorReceipt("abcdef1234567890", "0x010a0057");
if (!hit || miss) process.exit(2);
process.stdout.write(JSON.stringify({summary: hit.summary}));
'''
        result = subprocess.run(
            [shutil.which("node"), "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertIn("constructor_report=0x010a0035", json.loads(result.stdout)["summary"])

    def test_runtime_forwards_only_to_injected_provider(self) -> None:
        provider = mock.Mock()
        provider.snapshot.return_value = {"accounts": []}
        provider.submit.return_value = {"success": True}
        provider.status.return_value = {"status": "delivered"}
        runtime = TcpvRuntime()
        runtime._control_provider = provider

        self.assertTrue(runtime.has_control_provider())
        self.assertEqual(runtime.control_snapshot(), {"accounts": []})
        self.assertEqual(runtime.control_submit({"profile": "vv"}), {"success": True})
        self.assertEqual(
            runtime.control_status("cs2", "alice", "req-1"),
            {"status": "delivered"},
        )
        provider.submit.assert_called_once_with({"profile": "vv"})
        provider.status.assert_called_once_with("cs2", "alice", "req-1")

    def test_authenticated_control_routes_and_stale_context_payload(self) -> None:
        runtime = _ControlRuntime()
        with mock.patch.dict(os.environ, {"TCPV_AUTH_PASSWORD": "secret"}, clear=True):
            client = TestClient(create_app(runtime))

        denied = client.get(
            "/api/control/v1/accounts",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(denied.status_code, 401)
        login = client.post(
            "/login",
            content="password=secret&next=%2F",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            follow_redirects=False,
        )
        self.assertEqual(login.status_code, 303)

        snapshot = client.get("/api/control/v1/accounts")
        self.assertEqual(snapshot.status_code, 200)
        self.assertEqual(snapshot.json()["accounts"][0]["identity"], "alice")
        submitted = client.post(
            "/api/control/v1/commands",
            json={
                "channel": "cs2",
                "identity": "alice",
                "profile": "vv",
                "target_token": "token-a",
                "target_account": "1001",
            },
        )
        self.assertEqual(submitted.status_code, 202)
        self.assertEqual(runtime.submissions[0]["target_token"], "token-a")
        replayed = client.post(
            "/api/control/v1/commands",
            json={
                "channel": "gcloud",
                "identity": "alice",
                "operation": "replace_next_light",
                "target_token": "token-g",
                "target_flow_id": "flow-g",
            },
        )
        self.assertEqual(replayed.status_code, 202)
        self.assertEqual(runtime.submissions[1]["operation"], "replace_next_light")
        status = client.get(
            "/api/control/v1/status",
            params={"channel": "cs2", "identity": "alice", "request_id": "req-1"},
        )
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()["status"], "delivered")

    def test_flow_export_is_non_persistent_and_server_archive_routes_are_retired(self) -> None:
        runtime = _ControlRuntime()
        runtime.export_flow_bytes = mock.Mock(
            return_value=(
                b"download-only",
                {
                    "filename": "flow-1.tcpvflow.jsonl.gz",
                    "server_persisted": False,
                },
            )
        )
        with mock.patch.dict(os.environ, {"TCPV_AUTH_PASSWORD": "secret"}, clear=True):
            client = TestClient(create_app(runtime))
        client.post(
            "/login",
            content="password=secret&next=%2F",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

        exported = client.get("/flows/export", params={"account": "flow-1"})
        self.assertEqual(exported.status_code, 200)
        self.assertEqual(exported.content, b"download-only")
        self.assertEqual(exported.headers["x-tcpv-server-persisted"], "0")
        self.assertIn("flow-1.tcpvflow.jsonl.gz", exported.headers["content-disposition"])
        runtime.export_flow_bytes.assert_called_once_with("flow-1")

        self.assertEqual(
            client.post("/flows/save", params={"account": "flow-1"}).status_code,
            410,
        )
        self.assertEqual(client.get("/archives").status_code, 410)
        self.assertEqual(
            client.post("/archives/replay", params={"name": "old.tcpvflow.jsonl.gz"}).status_code,
            410,
        )

    def test_no_provider_means_no_button_config_and_control_api_is_absent(self) -> None:
        runtime = _ControlRuntime(provider=False)
        with mock.patch.dict(os.environ, {"TCPV_AUTH_PASSWORD": "secret"}, clear=True):
            client = TestClient(create_app(runtime))
        client.post(
            "/login",
            content="password=secret&next=%2F",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        page = client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn('"account_control_enabled": false', page.text)
        self.assertEqual(client.get("/api/control/v1/accounts").status_code, 404)

    def test_provider_without_auth_is_hidden_and_cannot_execute(self) -> None:
        runtime = _ControlRuntime(provider=True)
        with mock.patch.dict(os.environ, {}, clear=True):
            client = TestClient(create_app(runtime))
        page = client.get("/")
        self.assertIn('"account_control_enabled": false', page.text)
        self.assertEqual(client.get("/api/control/v1/accounts").status_code, 503)

    def test_modeless_panel_is_lazy_and_does_not_replace_tcpview_layout(self) -> None:
        source = APP_JS.read_text()
        install_start = source.index("function installAccountControlPanel()")
        install_end = source.index("function setAccountControlMessage(")
        install = source[install_start:install_end]
        self.assertIn("TCPV_CONFIG.account_control_enabled !== true", install)
        self.assertIn('document.createElement("dialog")', install)
        self.assertIn("document.body.appendChild(dialog)", install)
        self.assertIn("dialog.show()", install)
        self.assertNotIn("dialog.showModal()", install)
        self.assertIn("refreshAccountControlPanel()", install)
        self.assertLess(install.index("dialog.show()"), install.index("refreshAccountControlPanel()"))
        self.assertIn("window.clearInterval", install)
        self.assertIn("position:fixed", install)
        self.assertNotIn("::backdrop", install)
        self.assertIn("data-account-control-minimize", install)
        self.assertIn("data-account-control-drag", install)
        self.assertIn('geometryKey = "tcpv_account_control_geometry_v2"', install)
        self.assertIn('data-account-control-resize="se"', install)
        self.assertIn("saveGeometry", install)
        self.assertIn('window.addEventListener("pointermove", move)', install)
        self.assertNotIn("api/control/v1", source[:install_start])
        self.assertIn('apiJson("/api/control/v1/accounts")', source)
        self.assertIn('data-account-control-nav aria-label="在线 KeyProxy 账号"', install)
        self.assertIn("state.accountControl.selectedIdentity", source)

    def test_online_state_and_profile_buttons_are_independent(self) -> None:
        source = APP_JS.read_text()
        channel_start = source.index("function accountControlChannelNode(")
        channel_end = source.index("function renderAccountControlPanel(")
        channel = source[channel_start:channel_end]
        self.assertIn('online ? "online"', channel)
        self.assertIn('" · 在线"', channel)
        self.assertIn("channel.profile_states", channel)
        self.assertIn("profileState.ready === true", channel)
        self.assertIn("button.disabled = !profileReady", channel)
        self.assertIn("channel.request_replay", channel)
        self.assertIn('submitAccountControl(identity, channelKey, "", channel, key)', channel)

    def test_panel_filters_offline_accounts_and_channel_rows(self) -> None:
        source = APP_JS.read_text()
        render_start = source.index("function renderAccountControlPanel(")
        render_end = source.index("async function refreshAccountControlPanel(")
        render = source[render_start:render_end]
        self.assertIn("account?.cs2?.online === true || account?.gcloud?.online === true", render)
        self.assertIn('if (account?.cs2?.online === true)', render)
        self.assertIn('if (account?.gcloud?.online === true)', render)
        self.assertIn("当前没有在线的 CS2 或 GCloud 连接", render)

    @unittest.skipUnless(shutil.which("node"), "node is needed for the refresh focus test")
    def test_account_polling_keeps_focused_aux_input_and_applies_latest_snapshot_later(self) -> None:
        source = APP_JS.read_text()
        guard_start = source.index("function accountControlRangeEditing()")
        guard_end = source.index("function renderAccountControlPanel(", guard_start)
        refresh_start = source.index("async function refreshAccountControlPanel(")
        refresh_end = source.index("async function waitForAccountControlResult(", refresh_start)
        script = r'''
const state = {accountControl: {
  open: true, generation: 7, refreshGeneration: 0, snapshot: null,
}};
let renderCount = 0;
let renderedSnapshot = null;
const document = {activeElement: {
  matches(selector) { return selector.includes("account-control-range-field input"); },
}};
const apiJson = async () => ({accounts: [{identity: "Core"}], revision: 1});
const renderAccountControlPanel = snapshot => { renderCount += 1; renderedSnapshot = snapshot; };
const setAccountControlMessage = () => {};
''' + source[guard_start:guard_end] + source[refresh_start:refresh_end] + r'''
(async () => {
  await refreshAccountControlPanel({quiet: true});
  if (renderCount !== 0 || state.accountControl.snapshot?.revision !== 1) process.exit(2);
  document.activeElement = null;
  await refreshAccountControlPanel({quiet: true});
  if (renderCount !== 1 || renderedSnapshot?.revision !== 1) process.exit(3);
  process.stdout.write(JSON.stringify({renderCount, revision: renderedSnapshot.revision}));
})().catch(() => process.exit(4));
'''
        result = subprocess.run(
            [shutil.which("node"), "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertEqual(json.loads(result.stdout), {"renderCount": 1, "revision": 1})


if __name__ == "__main__":
    unittest.main()
