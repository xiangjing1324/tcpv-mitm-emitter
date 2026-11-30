"""Exercise served lifecycle functions without a browser or service startup."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import unittest


APP_JS = Path(__file__).resolve().parents[1] / "tcpv_mitm_emitter" / "app.js"


class PacketVisibilityUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        source = APP_JS.read_text()
        start = source.index("const TCPV_EXACT_FILTERED_COMMAND_BASES")
        end = source.index("function findEventNodeById(")
        event_filter = source[start:end]
        producer_start = source.index("function gcloudSummaryProducerCommandName(")
        producer_end = re.search(r"(?m)^}$", source[producer_start:])
        assert producer_end is not None
        producer_parser = source[producer_start:producer_start + producer_end.end()]
        cls.runtime = """
function escapeRegexLiteral(text) {
  return String(text || "").replace(/[.*+?^${}()|[\\]\\\\]/g, "\\\\$&");
}
function readSummaryValue(summaryText, key) {
  const raw = String(summaryText || "");
  const safeKey = escapeRegexLiteral(key);
  const match = raw.match(new RegExp(`(?:^|\\\\s)${safeKey}=([^\\\\s]+)`));
  return match ? match[1] : "";
}
function parseFlexibleInt(value) {
  const raw = String(value || "").trim();
  if (!raw) return null;
  const parsed = raw.toLowerCase().startsWith("0x")
    ? Number.parseInt(raw.slice(2), 16)
    : Number.parseInt(raw, 10);
  return Number.isFinite(parsed) ? parsed : null;
}
const state = {filters: {dir: "all", minLen: "", maxLen: "", csobOnly: false, aceMode: "all"}};
function eventHasCsob() { return false; }
function normalizeAceFilterMode() { return "all"; }
function currentFlowLooksLikeGcloud65010() { return true; }
function gcloudEventClass() { return ""; }
function gcloudReadableTypeName(value) { return String(value || ""); }
""" + producer_parser + "\n" + event_filter

    @classmethod
    def evaluate_visibility(cls, summary: str, *, direction: int = 0) -> bool:
        script = cls.runtime + "\nconst ev = " + json.dumps({"dir": direction, "len": 87, "summary": summary}) + ";"
        script += "\nconsole.log(JSON.stringify(eventMatchesFilters(ev)));"
        result = subprocess.run(
            ["node", "-e", script], check=True, capture_output=True, text=True, timeout=5,
        )
        return json.loads(result.stdout)

    def test_only_exact_operator_business_rules_are_automatic(self) -> None:
        source = APP_JS.read_text()
        for retired_symbol in (
            "hideBusiness", "hiddenBusinessCount", "eventIsConfirmedBusinessHidden",
            "installBusinessDisplayControl", "按当前规则展示隐藏",
        ):
            with self.subTest(retired_symbol=retired_symbol):
                self.assertNotIn(retired_symbol, source)
        event_filter = source[source.index("function eventMatchesFilters("):
                              source.index("function findEventNodeById(")]
        self.assertIn('state.filters.dir || "all"', event_filter)
        self.assertIn("eventIsTcpViewExactFilteredCommand", event_filter)

    def test_backend_business_label_does_not_hide_a_loaded_row(self) -> None:
        summary = "gcloud_observation_hidden=1 gcloud_observation_command=CSQuestGetAcceptedQuestsRes"
        self.assertTrue(self.evaluate_visibility(summary))

    def test_exact_request_response_commands_and_join_notification_are_filtered(self) -> None:
        bases = (
            "CSDepositQueryShowRoom",
            "CSPlayerInfoGetAppearance",
            "CSMPGetAllStarWeapon",
            "CSQuestSubmitProp",
            "CSQuestAccept",
            "CSSeasonGetRecordList",
            "CSSeasonGetRecord",
            "CSSeasonGetMatchScoreData",
            "CSSeasonGetMatchDeathHurtData",
            "CSSeasonGetMatchGainedData",
            "CSSeasonGetMatchKillData",
            "CSHeroChangeAccessoryReadStat",
            "CSHeroChangeAccessoryPlayStat",
        )
        prefix = "command=0x4013 crypto=decrypted gcloud_observation_command_names_verified=1"
        for base in bases:
            for suffix in ("Req", "Res", "ReqB", "ResB"):
                with self.subTest(command=base + suffix):
                    self.assertFalse(self.evaluate_visibility(
                        f"{prefix} gcloud_observation_command={base}{suffix}"
                    ))
        self.assertFalse(self.evaluate_visibility(
            f"{prefix} gcloud_observation_command=CSPlayerJoinMatchNtf"
        ))
        self.assertFalse(self.evaluate_visibility(
            f"{prefix} gcloud_observation_command=CSAchieveUpdateSteamProgressNtf"
        ))
        for command in (
            "CSPlayerCustomDataNtf",
            "CSWAssemblyGetAmmoLoadoutRes",
            "CSPlayerInfoGetPakKeysRes",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.evaluate_visibility(
                    f"{prefix} gcloud_observation_command={command}"
                ))

    def test_near_names_and_unverified_commands_remain_visible(self) -> None:
        verified = "command=0x4013 crypto=decrypted gcloud_observation_command_names_verified=1"
        controls = (
            f"{verified} gcloud_observation_command=CSSeasonGetInfoReq",
            f"{verified} gcloud_observation_command=CSPlayerJoinMatchReq",
            f"{verified} gcloud_observation_command=CSDepositQueryShowRoomNtf",
            f"{verified} gcloud_observation_command=CSSeasonGetRecordListAck",
            f"{verified} gcloud_observation_command=CSSeasonGetRecordListExtraReq",
            f"{verified} gcloud_observation_command=CSQuestSubmitPropAck",
            f"{verified} gcloud_observation_command=CSQuestSubmitPropExtraReq",
            f"{verified} gcloud_observation_command=CSSeasonGetMatchKillDataNtf",
            f"{verified} gcloud_observation_command=CSHeroChangeAccessoryReadStatAck",
            f"{verified} gcloud_observation_command=CSAchieveUpdateSteamProgressReq",
            f"{verified} gcloud_observation_command=CSAchieveUpdateSteamProgressNtfReq",
            f"{verified} gcloud_observation_command=CSAchieveUpdateSteamProgressNtfB",
            f"{verified} gcloud_observation_command=CSPlayerCustomDataReq",
            f"{verified} gcloud_observation_command=CSPlayerCustomDataNtfB",
            f"{verified} gcloud_observation_command=CSWAssemblyGetAmmoLoadoutReq",
            f"{verified} gcloud_observation_command=CSWAssemblyGetAmmoLoadoutResB",
            f"{verified} gcloud_observation_command=CSPlayerInfoGetPakKeysReq",
            f"{verified} gcloud_observation_command=CSPlayerInfoGetPakKeysResB",
            "command=0x4013 crypto=decrypted gcloud_observation_command=CSSeasonGetRecordListReq",
            "command=0x4012 crypto=decrypted gcloud_observation_command_names_verified=1 gcloud_observation_command=CSSeasonGetRecordListReq",
            "command=0x4013 crypto=encrypted gcloud_observation_command_names_verified=1 gcloud_observation_command=CSSeasonGetRecordListReq",
        )
        for summary in controls:
            with self.subTest(summary=summary):
                self.assertTrue(self.evaluate_visibility(summary))

    def test_verified_17500_numeric_quiet_events_are_filtered(self) -> None:
        cases = (
            ("GCloudWorldChatEvent", "observed_plaintext"),
            ("GCloudPlayerLabelChatEvent", "observed_plaintext"),
            ("GCloudGoodsExchangeChatEvent", "observed_plaintext"),
            ("GCloudHeartbeatReq", "correlated"),
            ("GCloudHeartbeatRes", "correlated"),
            ("GCloudNetworkStatusReq", "correlated"),
            ("GCloudNetworkStatusRes", "correlated"),
            ("GCloudPlayerSocialProfileQueryReq", "correlated"),
            ("GCloudPlayerSocialProfileQueryRes", "correlated"),
        )
        for command, confidence in cases:
            with self.subTest(command=command):
                summary = " ".join((
                    "command=0x4013",
                    "crypto=decrypted",
                    "gcloud_type_source=numeric",
                    f"gcloud_type_confidence={confidence}",
                    f"gcloud_type={command}",
                ))
                self.assertFalse(self.evaluate_visibility(summary))

    def test_unverified_or_near_17500_chat_names_remain_visible(self) -> None:
        controls = (
            "command=0x4013 crypto=decrypted gcloud_type=GCloudWorldChatEvent",
            "command=0x4013 crypto=decrypted gcloud_type_source=legacy "
            "gcloud_type_confidence=observed_plaintext gcloud_type=GCloudWorldChatEvent",
            "command=0x4013 crypto=decrypted gcloud_type_source=numeric "
            "gcloud_type_confidence=unknown gcloud_type=GCloudWorldChatEvent",
            "command=0x4013 crypto=decrypted gcloud_type_source=numeric "
            "gcloud_type_confidence=observed_plaintext gcloud_type=GCloudWorldChatEventExtra",
            "command=0x4013 crypto=encrypted gcloud_type_source=numeric "
            "gcloud_type_confidence=observed_plaintext gcloud_type=GCloudWorldChatEvent",
        )
        for summary in controls:
            with self.subTest(summary=summary):
                self.assertTrue(self.evaluate_visibility(summary))

    def test_verified_sent_0009_to_0037_rewrite_is_filtered(self) -> None:
        summary = " ".join((
            "command=0x4013",
            "crypto=decrypted",
            "payload_modified=1",
            "backend_rewrite_verified=1",
            "raw_pay_is_sent_wire=1",
            "gcloud_observation_command_names_verified=1",
            "gcloud_observation_command=CSAceSendAntiDataNtf",
            "gcloud_observation_ace_header_verified=1",
            "gcloud_observation_ace_reports=0x010a0037",
            "mutations=carrier=lz4,antidata_root_report=010a0009->010a0037,antidata_root_report_replacements=1,antidata_root_report_verified=1",
        ))
        self.assertFalse(self.evaluate_visibility(summary, direction=0))

    def test_native_or_unverified_0037_remains_visible(self) -> None:
        prefix = " ".join((
            "command=0x4013",
            "crypto=decrypted",
            "payload_modified=1",
            "backend_rewrite_verified=1",
            "raw_pay_is_sent_wire=1",
            "gcloud_observation_command_names_verified=1",
            "gcloud_observation_command=CSAceSendAntiDataNtf",
            "gcloud_observation_ace_header_verified=1",
            "gcloud_observation_ace_reports=0x010a0037",
        ))
        controls = (
            # Native 0037: current report is visible, but no verified 0009 -> 0037 rewrite exists.
            f"{prefix} mutations=carrier=lz4",
            f"{prefix} mutations=antidata_root_report=010a0009->010a0037",
            f"{prefix} mutations=antidata_root_report_verified=1",
            f"{prefix} mutations=antidata_root_report=010a0037->010a0037,antidata_root_report_verified=1",
            prefix.replace("command=0x4013", "command=0x4013garbage")
            + " mutations=antidata_root_report=010a0009->010a0037,antidata_root_report_verified=1",
            prefix.replace("crypto=decrypted", "crypto=encrypted")
            + " mutations=antidata_root_report=010a0009->010a0037,antidata_root_report_verified=1",
            prefix.replace("payload_modified=1 ", "")
            + " mutations=antidata_root_report=010a0009->010a0037,antidata_root_report_verified=1",
            prefix.replace("backend_rewrite_verified=1 ", "")
            + " mutations=antidata_root_report=010a0009->010a0037,antidata_root_report_verified=1",
            prefix.replace("gcloud_observation_command_names_verified=1 ", "")
            + " mutations=antidata_root_report=010a0009->010a0037,antidata_root_report_verified=1",
            prefix.replace("gcloud_observation_ace_header_verified=1 ", "")
            + " mutations=antidata_root_report=010a0009->010a0037,antidata_root_report_verified=1",
            prefix.replace("gcloud_observation_ace_reports=0x010a0037", "gcloud_observation_ace_reports=0x010a0009")
            + " mutations=antidata_root_report=010a0009->010a0037,antidata_root_report_verified=1",
            # A producer mutation label without proof that this was the sent wire stays observable.
            prefix.replace("raw_pay_is_sent_wire=1 ", "")
            + " mutations=antidata_root_report=010a0009->010a0037,antidata_root_report_verified=1",
            # The rule is for outbound AntiData only.
            prefix.replace("gcloud_observation_command=CSAceSendAntiDataNtf", "gcloud_observation_command=CSAceAntiDataTransferNtf")
            + " mutations=antidata_root_report=010a0009->010a0037,antidata_root_report_verified=1",
            prefix.replace("gcloud_observation_command=CSAceSendAntiDataNtf", "gcloud_observation_command=CSAceSendAntiDataNtfB")
            + " mutations=antidata_root_report=010a0009->010a0037,antidata_root_report_verified=1",
        )
        for summary in controls:
            with self.subTest(summary=summary):
                self.assertTrue(self.evaluate_visibility(summary, direction=0))
        self.assertTrue(self.evaluate_visibility(
            prefix + " mutations=antidata_root_report=010a0009->010a0037,antidata_root_report_verified=1",
            direction=1,
        ))
        uppercase_report = prefix.replace("gcloud_observation_ace_reports=0x010a0037", "gcloud_observation_ace_reports=0x010A0037")
        self.assertFalse(self.evaluate_visibility(
            uppercase_report + " mutations=antidata_root_report=010a0009->010a0037,antidata_root_report_verified=1",
            direction=0,
        ))

    def test_manual_direction_filter_still_applies(self) -> None:
        summary = "command=0x4013 crypto=decrypted gcloud_observation_command_names_verified=1 gcloud_observation_command=CSQuestGetAcceptedQuestsRes"
        source = self.runtime + "\nstate.filters.dir = 'resp';"
        source += "\nconsole.log(JSON.stringify(eventMatchesFilters(" + json.dumps({"dir": 0, "len": 87, "summary": summary}) + ")));"
        result = subprocess.run(["node", "-e", source], check=True, capture_output=True, text=True, timeout=5)
        self.assertFalse(json.loads(result.stdout))


class EventListScrollStabilityTests(unittest.TestCase):
    @staticmethod
    def _function(source: str, name: str) -> str:
        start = source.index(f"function {name}(")
        end = re.search(r"(?m)^}$", source[start:])
        assert end is not None
        return source[start:start + end.end()]

    def test_scroll_position_and_bottom_follow_are_restored(self) -> None:
        source = APP_JS.read_text()
        functions = "\n".join(self._function(source, name) for name in (
            "captureEventListScrollState",
            "restoreEventListScrollState",
        ))
        script = f"""
const state = {{ flowId: 'flow-a' }};
const root = {{
  dataset: {{ renderFlowId: 'flow-a' }},
  scrollTop: 420, scrollHeight: 1000, clientHeight: 300,
  querySelector: () => ({{}}),
}};
{functions}
const middle = captureEventListScrollState(root);
root.scrollHeight = 1300;
restoreEventListScrollState(root, middle);
const middleRestored = root.scrollTop;
root.scrollTop = 1000;
const bottom = captureEventListScrollState(root);
root.scrollHeight = 1600;
restoreEventListScrollState(root, bottom);
const bottomRestored = root.scrollTop;
root.dataset.renderFlowId = 'flow-b';
const crossFlow = captureEventListScrollState(root);
console.log(JSON.stringify({{ middleRestored, bottomRestored, crossFlow }}));
"""
        result = subprocess.run(
            ["node", "-e", script], check=True, capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(json.loads(result.stdout), {
            "middleRestored": 420,
            "bottomRestored": 1300,
            "crossFlow": None,
        })

    def test_live_render_is_deferred_only_while_detail_is_open(self) -> None:
        source = APP_JS.read_text()
        function = self._function(source, "shouldDeferLiveEventRender")
        script = f"""
let open = true;
function hasOpenEventDetails() {{ return open; }}
{function}
const values = [
  shouldDeferLiveEventRender(false, true),
  shouldDeferLiveEventRender(true, true),
  shouldDeferLiveEventRender(false, false),
];
open = false;
values.push(shouldDeferLiveEventRender(false, true));
console.log(JSON.stringify(values));
"""
        result = subprocess.run(
            ["node", "-e", script], check=True, capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(json.loads(result.stdout), [True, False, False, False])


class FlowLifecycleUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        source = APP_JS.read_text()
        functions = []
        for name in ("getFlowPacketActivity", "isFlowOpen", "getFlowTimeInfo", "flowLifecycleStateText"):
            start = source.index(f"function {name}(")
            end = re.search(r"(?m)^}$", source[start:])
            assert end is not None
            functions.append(source[start:start + end.end()])
        constant = re.search(r"(?m)^const FLOW_ACTIVITY_FRESH_MS = .*;$", source)
        assert constant is not None
        cls.runtime = constant.group(0) + "\n" + "\n".join(functions)

    def evaluate(self, item: dict, now: int = 1_000_000) -> dict:
        script = self.runtime + "\nconst t = getFlowTimeInfo(" + json.dumps(item) + "," + str(now) + ");"
        script += "\nconsole.log(JSON.stringify({...t, stateText:flowLifecycleStateText(t)}));"
        result = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True, timeout=5)
        return json.loads(result.stdout)

    def test_stale_open_record_is_unconfirmed_and_duration_stops_at_last_packet(self) -> None:
        row = {"tcp_start_ts": 1000, "tcp_end_ts": 0, "is_open": True, "status": "open", "status_source": "tcp_start", "last_packet_ts": 800_000}
        first = self.evaluate(row)
        later = self.evaluate(row, 1_300_000)
        self.assertTrue(first["open"])
        self.assertTrue(later["open"])
        self.assertEqual(first["displayState"], "unconfirmed")
        self.assertEqual(later["displayState"], "unconfirmed")
        self.assertEqual(first["durationMs"], 799_000)
        self.assertEqual(later["durationMs"], first["durationMs"])
        self.assertIn("状态未确认", first["stateText"])
        self.assertEqual(first["statusSource"], "tcp_start")

    def test_end_with_late_fresh_packet_never_reopens(self) -> None:
        row = {"tcp_start_ts": 1000, "tcp_end_ts": 990_000, "is_open": True, "status": "open", "last_packet_ts": 999_999, "duration_ms": 989_000}
        result = self.evaluate(row)
        self.assertFalse(result["open"])
        self.assertEqual(result["recordedEndTs"], 990_000)
        self.assertEqual(result["durationMs"], 989_000)
        self.assertEqual(result["statusSource"], "tcp_end")

    def test_closed_boolean_with_fresh_packet_stays_closed(self) -> None:
        result = self.evaluate({"is_open": False, "last_packet_ts": 999_999})
        self.assertFalse(result["open"])

    def test_start_without_packets_is_open(self) -> None:
        result = self.evaluate({"tcp_start_ts": 1000})
        self.assertTrue(result["open"])
        self.assertEqual(result["displayState"], "unconfirmed")
        recent = self.evaluate({"tcp_start_ts": 970_000})
        self.assertTrue(recent["open"])
        self.assertEqual(recent["displayState"], "recent")
        self.assertEqual(recent["durationMs"], 30_000)

    def test_late_traffic_refreshes_activity_without_changing_lifecycle(self) -> None:
        row = {"tcp_start_ts": 1000, "last_packet_ts": 910_000, "is_open": True}
        self.assertEqual(self.evaluate(row)["displayState"], "recent")
        self.assertEqual(self.evaluate(row, 1_000_001)["displayState"], "unconfirmed")
        row["last_packet_ts"] = 1_000_001
        self.assertEqual(self.evaluate(row, 1_000_001)["displayState"], "recent")

    def test_status_only_open_does_not_expire(self) -> None:
        result = self.evaluate({"status": " OPEN ", "last_packet_ts": 1000})
        self.assertTrue(result["open"])

    def test_legacy_unknown_can_only_infer_activity(self) -> None:
        fresh = self.evaluate({"last_packet_ts": 999_999})
        idle = self.evaluate({"last_packet_ts": 1000})
        self.assertTrue(fresh["open"])
        self.assertIn("推测", fresh["stateText"])
        self.assertFalse(idle["open"])
        self.assertEqual(idle["statusSource"], "legacy_activity_inferred")

    def test_closed_duration_is_not_extended_by_later_packets_or_clock(self) -> None:
        row = {"tcp_start_ts": 1000, "tcp_end_ts": 2000, "last_packet_ts": 999_999, "is_open": False}
        first = self.evaluate(row)
        later = self.evaluate(row, 1_300_000)
        self.assertEqual(first["durationMs"], 1000)
        self.assertEqual(later["durationMs"], 1000)
        self.assertEqual(later["displayEndTs"], 2000)

    def test_ended_timestamp_wins_over_contradictory_open_status(self) -> None:
        self.assertFalse(self.evaluate({"ended_ts": 2000, "status": "open", "last_packet_ts": 999_999})["open"])


if __name__ == "__main__":
    unittest.main()
