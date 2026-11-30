from __future__ import annotations

import base64
import io
import json
import re
import subprocess
import unittest
import zipfile
import zlib
from pathlib import Path



APP_JS = Path(__file__).parents[1] / "tcpv_mitm_emitter" / "app.js"


def js_runtime() -> str:
    """Exercise the real view functions without starting a browser or server."""
    source = APP_JS.read_text()
    names = re.findall(r"^function (\w+)\(", source, re.M)
    # Include protocol helpers, not DOM render/bootstrap functions. The same
    # functions drive collapsed badges and expanded message details.
    core = {
        "extractPrintableRuns", "escapeRegexLiteral", "readSummaryValue", "parseFlexibleInt", "formatHexValue", "b64ToBytes",
        "bytesFromHexPrefix", "normalizeHex", "childHexByteText", "shortenText",
        "readBe16", "readBe32", "readLe32", "isDecodedFlowEvent", "getCurrentFlowMeta",
        "buildGcloudSummaryInsights", "chooseGcloudCommandDisplay", "findGcloudCommandMatches",
        "walkGcloudProtoNodes", "parseGcloudProtoNodes", "decodeGcloudLz4Block",
        "getGcloudBusinessProtoCached", "inspectUagameMrpcsResource", "uagameDisplayCrc32",
        "getUagameDisplayEnvelope", "shouldHydrateSummaryBadges",
        "gcloudEventClass", "isMrpcsResourceFilename", "extractMrpcsResourceNames",
        "hasMrpcsCompactResourceHint", "isMrpcsGcloudResourceCandidate",
        "isMrpcsObservationCandidate",
    }
    selected = [name for name in names if name in core or "Uagame" in name or name.startswith("uagame") or re.match(r"(?:gcloud|analyzeGcloud|analyzeUagame|parseGcloud|readGcloud|isUagame|isGcloud|normalizeGcloud|getGcloud|detectGcloud)", name)]
    def extract(name: str) -> str:
        # Top-level function braces in this source close at column zero. This
        # avoids mistaking quoted regex/comment text for JavaScript braces.
        start = source.index(f"function {name}(")
        end = re.search(r"(?m)^}$", source[start:])
        assert end is not None, name
        return source[start:start + end.end()]
    # Resolve the transitive helper functions actually called by these entry
    # points, so the harness does not replace protocol behavior with stubs.
    pending = list(selected)
    extracted: dict[str, str] = {}
    while pending:
        name = pending.pop()
        if name in extracted:
            continue
        function = extract(name)
        extracted[name] = function
        pending.extend(candidate for candidate in names if candidate not in extracted
                       and re.search(r"\b" + candidate + r"\s*\(", function))
    functions = "\n".join(extracted.values())
    maps = []
    for name in (
        "GCLOUD_UAGAME_OPCODE_NAMES", "GCLOUD_CS_COMMAND_STEM_LABELS",
        "GCLOUD_CS_COMMAND_TOKEN_LABELS", "GCLOUD_COMMAND_FULL_LABELS",
        "GCLOUD_17500_NUMERIC_COMMANDS",
    ):
        start = source.index(f"const {name} = new Map([");
        maps.append(source[start:source.index("]);", start) + 3])
    start = source.index("const PRINTABLE_RUN_ANCHOR_PATTERNS = [")
    maps.append(source[start:source.index("];", start) + 2])
    return "\n".join([
        "const state = {events: [], flows: [], flowId: ''};",
        "const MRPCS_OBSERVATION_MAX_EVENT_BYTES = 128 * 1024;",
        "const MRPCS_REFERENCE_EVENT_CLASSES = new Set(['account_login','ace_antidata','ace_ack','ace_light','ace_report','ace_other','cstss_all']);",
        functions, *maps,
        "function getCurrentFlowMeta() { return null; }",
    ])


def varint(n: int) -> bytes:
    out = bytearray()
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def field(n: int, value: bytes | int) -> bytes:
    if isinstance(value, int):
        return varint(n << 3) + varint(value)
    return varint((n << 3) | 2) + varint(len(value)) + value


def envelope(body: bytes, opcode: int = 0x08000001) -> bytes:
    return len(body).to_bytes(4, "big") + opcode.to_bytes(4, "big") + bytes(30) + b"\xab\xab" + body


def literal_lz4(data: bytes) -> bytes:
    out = bytearray([min(len(data), 15) << 4])
    extra = len(data) - 15
    if extra >= 0:
        while extra >= 255:
            out.append(255)
            extra -= 255
        out.append(extra)
    return bytes(out) + data


def event(data: bytes, *, direction: int = 1, port: int = 20001) -> dict:
    return {
        "dir": direction, "len": len(data), "pay": base64.b64encode(data).decode(),
        "pfx": data[:192].hex(),
        "summary": f"transport=tgcp65010 command=0x4013 target_port={port} crypto=decrypted",
        "analysis": {
            "schema": "tcpv.gcloud.analysis.v1", "analysis_authoritative": True,
            "generic_semantic_reparse": "skipped",
            "transport": {"command": "0x4013", "target_port": port, "decrypted": True},
            "packet": {"shape": {}, "fields": [], "children": []},
        },
    }


class UagameDisplayRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runtime = js_runtime()
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("unzipmrpcs.data", b"synthetic safe resource" * 12)
        cls.zip = stream.getvalue()
        cls.tuple = b"".join([
            field(1, b"mrpcs-uam-ios-167.data"), field(2, 123),
            field(3, cls.zip), field(4, 456), field(5, zlib.crc32(cls.zip)),
        ])
        cls.body = field(4, field(25, cls.tuple))

    def run_js(self, events: list[dict], assertions: str) -> dict:
        script = self.runtime + "\nconst events=" + json.dumps(events) + ";\n" + assertions
        result = subprocess.run(["node"], input=script, capture_output=True, text=True)
        if result.returncode:
            raise AssertionError(result.stderr[-1800:])
        return json.loads(result.stdout)

    def test_direct_and_compressed_resource_use_exact_body_and_crc(self) -> None:
        frames = [envelope(self.body), literal_lz4(envelope(self.body))]
        result = self.run_js([event(frame) for frame in frames], """
const results = events.map(ev => {
  const before = JSON.stringify({analysis:ev.analysis,pay:ev.pay,summary:ev.summary});
  const meta = parseGcloud65010Summary(ev.summary,ev);
  const preview = getGcloudPreviewBytes(ev);
  const proto = getGcloudBusinessProtoCached(ev,preview.bytes,preview.complete);
  const chips = buildGcloudSummaryInsights(ev).map(x=>x.text);
  return {resource:proto.uagameResource,carrier:meta.uagameEnvelope.carrier,
    opcode:meta.gcloudOpcode,body:proto.viewBytes.length,start:proto.start,
    name:gcloudUagameOpcodeInfo(meta).name,chips,
    unchanged:before===JSON.stringify({analysis:ev.analysis,pay:ev.pay,summary:ev.summary})};
}); console.log(JSON.stringify({results}));
""")
        for row in result["results"]:
            self.assertEqual(row["resource"]["name"], "mrpcs-uam-ios-167.data")
            self.assertTrue(row["resource"]["crcMatch"])
            self.assertEqual(row["resource"]["zipLength"], len(self.zip))
            self.assertEqual(row["body"], len(self.body))
            self.assertEqual(row["start"], 0)
            self.assertEqual(row["name"], "")  # inbound 08000001 != LoginReq
            self.assertIn("ZIP blob CRC32 ✓", row["chips"])
            self.assertTrue(row["unchanged"])
        self.assertEqual([row["carrier"] for row in result["results"]], ["direct", "lz4_raw"])

    def test_mrpcs_observer_candidate_includes_verified_inbound_uagame_resource(self) -> None:
        direct = event(envelope(self.body))
        compact = dict(direct, pay="")
        compressed = event(literal_lz4(envelope(self.body)))
        unrelated = event(envelope(b"", 0x08F30001))
        bootstrap_payload = bytes(224) + b"mrpcs-ios-l.data"
        bootstrap = event(bootstrap_payload, port=17500)
        bootstrap["summary"] += (
            " gcloud_schema=pubgm_numeric_v1"
            " gcloud_message_id=0x5ba272"
            " gcloud_type=GCloudPostLoginBootstrapData"
            " gcloud_type_source=numeric"
            " gcloud_type_confidence=observed_sequence"
        )
        bootstrap_compact = dict(bootstrap, pay="")
        result = self.run_js(
            [direct, compact, compressed, unrelated, bootstrap, bootstrap_compact],
            """
console.log(JSON.stringify({values:events.map(ev=>({
  cls:gcloudEventClass(ev),
  hint:hasMrpcsCompactResourceHint(ev),
  resource:isMrpcsGcloudResourceCandidate(ev),
  candidate:isMrpcsObservationCandidate(ev),
  names:extractMrpcsResourceNames(b64ToBytes(ev.pay)),
}))}));
""",
        )
        for row in result["values"][:3]:
            self.assertEqual(row["cls"], "gcloud_4013")
            self.assertTrue(row["resource"])
            self.assertTrue(row["candidate"])
        self.assertTrue(result["values"][0]["hint"])
        self.assertTrue(result["values"][1]["hint"])
        self.assertFalse(result["values"][3]["resource"])
        self.assertFalse(result["values"][3]["candidate"])
        for row in result["values"][4:]:
            self.assertEqual(row["cls"], "gcloud_4013")
            self.assertFalse(row["hint"])
            self.assertTrue(row["resource"])
            self.assertTrue(row["candidate"])
        self.assertEqual(result["values"][4]["names"], ["mrpcs-ios-l.data"])
        self.assertEqual(result["values"][5]["names"], [])

    def test_crc_mismatch_is_explicit_not_verified(self) -> None:
        bad = self.tuple[:-1] + bytes([self.tuple[-1] ^ 1])
        result = self.run_js([event(envelope(field(4, field(25, bad))))], """
const proto=getGcloudBusinessProtoCached(events[0],getGcloudPreviewBytes(events[0]).bytes,true);
console.log(JSON.stringify({resource:proto.uagameResource}));
""")
        self.assertFalse(result["resource"]["crcMatch"])

    def test_header_length_marker_port_cipher_and_truncation_controls(self) -> None:
        good = envelope(self.body)
        controls = [event(good[:-1]), event(good[:38]+b"\xab\xac"+good[40:]),
                    event(b"\x00\x00\x00\x00"+good[4:]), event(good, port=65010),
                    event(literal_lz4(good)[:-2])]
        cipher = event(good)
        cipher["summary"] = cipher["summary"].replace("decrypted", "encrypted")
        cipher["analysis"]["transport"]["decrypted"] = False
        controls.append(cipher)
        result = self.run_js(controls, "console.log(JSON.stringify({values:events.map(ev=>getUagameDisplayEnvelope(ev))}));")
        self.assertEqual(result["values"], [None] * len(controls))

    def test_prefix_exposes_opcode_but_never_resource_or_negative_full_scan(self) -> None:
        compact = event(envelope(self.body))
        compact["pay"] = ""
        result = self.run_js([compact], """
const ev=events[0], meta=parseGcloud65010Summary(ev.summary,ev),p=getGcloudPreviewBytes(ev);
const proto=getGcloudBusinessProtoCached(ev,p.bytes,p.complete);
console.log(JSON.stringify({opcode:meta.gcloudOpcode,complete:proto.sourceComplete,
  resource:proto.uagameResource,chips:buildGcloudSummaryInsights(ev).map(x=>x.text),hydrate:shouldHydrateSummaryBadges(ev)}));
""")
        self.assertEqual(result["opcode"], "0x08000001")
        self.assertFalse(result["complete"])
        self.assertIsNone(result["resource"])
        self.assertNotIn("01 0a report 无命中", result["chips"])
        self.assertIn("正文待加载", result["chips"])
        self.assertTrue(result["hydrate"])

    def test_structured_handoff_empty_body_unknown_opcode_and_direction(self) -> None:
        structured = event(b"\x08\x01")
        structured["summary"] = ""
        structured["analysis"]["packet"]["shape"] = {"gcloud_schema": "uagame_binary_v1", "gcloud_opcode": "0x08100003"}
        result = self.run_js([structured, event(envelope(b"",0x08f30001)), event(envelope(b"",0x08000001),direction=0)], """
const meta=events.map(ev=>parseGcloud65010Summary(ev.summary,ev));
const e=events[1], p=getGcloudPreviewBytes(e), proto=getGcloudBusinessProtoCached(e,p.bytes,p.complete);
console.log(JSON.stringify({structured:isUagameGcloudMeta(meta[0]),unknown:gcloudUagameOpcodeInfo(meta[1]).name,
  empty:gcloudEventPayloadStatusText(proto,meta[1]),request:gcloudUagameOpcodeInfo(meta[2]).name}));
""")
        self.assertTrue(result["structured"])
        self.assertEqual(result["unknown"], "")
        self.assertEqual(result["empty"], "空正文")
        self.assertEqual(result["request"], "CSAccountLoginReq")

    def test_duplicate_wrong_path_and_non_resource_controls(self) -> None:
        bodies = [field(4, field(25,self.tuple)+field(25,self.tuple)),
                  field(2, field(25,self.tuple)), field(4, field(20,self.tuple)), b"opaque binary"]
        result = self.run_js([event(envelope(body)) for body in bodies], """
console.log(JSON.stringify({values:events.map(ev=>{const p=getGcloudPreviewBytes(ev);return getGcloudBusinessProtoCached(ev,p.bytes,p.complete).uagameResource;})}));
""")
        self.assertEqual(result["values"], [None] * len(bodies))

    def test_inbound_hydration_is_bounded_and_scoped(self) -> None:
        compact = event(envelope(self.body)); compact["pay"] = ""
        other = dict(compact, summary=compact["summary"].replace("20001","65010"))
        other["analysis"] = {}
        oversized = dict(compact, len=1024*1024+1)
        result = self.run_js([compact,other,oversized], "console.log(JSON.stringify({values:events.map(ev=>shouldHydrateSummaryBadges(ev))}));")
        self.assertEqual(result["values"], [True,False,False])

    def test_17500_numeric_names_and_shared_push_marker_cover_existing_rows(self) -> None:
        cases = []
        for message_id in (
            0x2CFC9F, 0x2D03C8, 0x042408, 0x5BA272,
            0x40BEC0, 0x40C5E9, 0x55A598, 0x55ACC1, 0x6E0B55, 0x6E127E,
        ):
            current = event(b"numeric payload", port=17500)
            current["summary"] += (
                f" gcloud_schema=pubgm_numeric_v1 gcloud_message_id=0x{message_id:x}"
            )
            cases.append(current)
        goods = event(b"prefix\x22\x1bgoods_exchange_channel_chat suffix", port=17500)
        goods["summary"] += " gcloud_schema=pubgm_numeric_v1 gcloud_message_id=0x5a64f4"
        cases.append(goods)
        result = self.run_js(cases, """
console.log(JSON.stringify({values:events.map(ev=>gcloudNumericCommandInfo(ev,null,ev.summary))}));
""")
        self.assertEqual(
            [row["commandName"] for row in result["values"]],
            [
                "GCloudPlayerSocialProfileQueryReq",
                "GCloudPlayerSocialProfileQueryRes",
                "GCloudPlayerRosterSnapshotCandidate",
                "GCloudPostLoginBootstrapData",
                "GCloudScreenRatioConfigReq",
                "GCloudScreenRatioConfigRes",
                "GCloudControlLayoutConfigReq",
                "GCloudControlLayoutConfigRes",
                "GCloudGyroscopeSensitivityConfigReq",
                "GCloudGyroscopeSensitivityConfigRes",
                "GCloudGoodsExchangeChatEvent",
            ],
        )
        self.assertEqual(result["values"][-1]["confidence"], "observed_plaintext")

    def test_all_observed_17500_startup_ids_have_historical_row_names(self) -> None:
        message_ids = (
            0x60BB2D, 0x664D7F, 0x5A6147, 0x5269CA, 0x19C34D, 0x457C67,
            0x31A264, 0x15C176, 0x0F78F3, 0x2B4AC4, 0x3EB102, 0x36F0FD,
            0x1B53A6, 0x4B9AA5, 0x12B600, 0x1BCFDD, 0x5CF96A, 0x5F728E,
            0x54ECC0, 0x2C0072, 0x10850E, 0x41109B, 0x37160B, 0x06260D,
            0x684E02, 0x68552B, 0x08114B, 0x081874, 0x4D1468, 0x4D1B91,
            0x40BEC0, 0x40C5E9, 0x55A598, 0x55ACC1, 0x6E0B55, 0x6E127E,
            0x4AF354, 0x4AFA7D, 0x51C621, 0x51CD4A, 0x09BDF0, 0x09C519,
            0x34F11F, 0x34F848, 0x0BF510, 0x0BFC39, 0x2727C3, 0x272EEC,
            0x4AAE88, 0x4AB5B1, 0x255B1B, 0x256244, 0x6BF961, 0x6C008A,
            0x09805D, 0x098786, 0x18F71F, 0x18FE48, 0x58AC47, 0x58B370,
            0x00D1D3, 0x00D8FC, 0x30DAA8, 0x30E1D1, 0x614233, 0x61495C,
            0x43A773, 0x43AE9C, 0x57F8DE, 0x580007, 0x02B6C1, 0x02BDEA,
            0x2258B2, 0x225FDB, 0x18CD43, 0x18D46C, 0x4E3A68, 0x4E4191,
            0x488AEF, 0x489218, 0x27968B, 0x279DB4,
            0x055ED5, 0x0565FE, 0x24D9B5, 0x24E0DE, 0x2A50A8, 0x2A57D1,
            0x2C3D28, 0x2C4451, 0x2D418E, 0x2D48B7, 0x359531, 0x359C5A,
            0x418659, 0x418D82, 0x49BB44, 0x49C26D, 0x5ACFE6, 0x5AD70F,
            0x5B2784,
        )
        cases = []
        for message_id in message_ids:
            current = event(b"numeric payload", port=17500)
            current["summary"] += (
                f" gcloud_schema=pubgm_numeric_v1 gcloud_message_id=0x{message_id:x}"
            )
            cases.append(current)
        result = self.run_js(cases, """
console.log(JSON.stringify({values:events.map(ev=>gcloudNumericCommandInfo(ev,null,ev.summary))}));
""")
        self.assertEqual(len(message_ids), 101)
        self.assertTrue(all(row and row["commandName"].startswith("GCloud") for row in result["values"]))
        self.assertTrue(all(row["confidence"] != "unknown" for row in result["values"]))

    def test_37160b_uses_dynamic_ace_report_record_and_deep_node_view(self) -> None:
        records = [
            bytes.fromhex("000000010016010a002700000000000000000000000c"),
            bytes.fromhex("000000010016010a0057000000000000000000000000"),
            bytes.fromhex(
                "000000010032010a00080000000000000000000000027230c2630016"
                "641649daacfb526d1e29ef45f77bc01d96454b9d8eff"
            ),
        ]
        cases = []
        for record in records:
            body = field(2, len(record)) + field(1, record)
            current = event(numeric_message := field(2, body) + field(1, field(1, 0x37160B) + field(2, 0)), port=17500)
            current["summary"] += (
                " gcloud_schema=pubgm_numeric_v1"
                " gcloud_message_id=0x37160b"
                " gcloud_type=GCloudAceReportPush"
                " gcloud_type_source=numeric"
                " gcloud_type_confidence=observed_content"
            )
            self.assertEqual(len(numeric_message), current["len"])
            cases.append(current)
        legacy = json.loads(json.dumps(cases[-1]))
        legacy["summary"] = legacy["summary"].replace(
            "gcloud_type=GCloudAceReportPush",
            "gcloud_type=GCloudAceReport0008Push",
        )
        cases.append(legacy)

        result = self.run_js(cases, """
const values = events.map(ev => {
  const info = analyzeGcloudEvent(ev, ev.summary);
  return {
    kind: info && info.kind,
    commandName: info && info.ace && info.ace.commandName,
    commandKind: info && info.ace && info.ace.kind,
    rootReport: info && info.ace && info.ace.carrier.rootReport,
    payloadLength: info && info.ace && info.ace.carrier.payload.length,
    meaning: info && info.ace && info.ace.meaning,
    deepKind: gcloudSecurityDeepPanelKind(ev, ev.summary),
  };
});
console.log(JSON.stringify({values}));
""")
        self.assertEqual(
            [row["rootReport"] for row in result["values"]],
            [0x010A0027, 0x010A0057, 0x010A0008, 0x010A0008],
        )
        self.assertEqual(
            [row["payloadLength"] for row in result["values"]],
            [22, 22, 50, 50],
        )
        for row in result["values"]:
            self.assertEqual(row["kind"], "ace")
            self.assertEqual(row["commandKind"], "ace_report")
            self.assertEqual(row["deepKind"], "ace_report")
        self.assertEqual(
            [row["commandName"] for row in result["values"]],
            [
                "GCloudAceReportPush",
                "GCloudAceReportPush",
                "GCloudAceReportPush",
                "GCloudAceReport0008Push",
            ],
        )
        self.assertEqual(
            result["values"][0]["meaning"],
            "响应反馈/状态字段（结合前序请求解释）",
        )
        self.assertEqual(result["values"][1]["meaning"], "配置/文件同步反馈")
        self.assertEqual(result["values"][2]["meaning"], "TSS 内层加密响应封套")

    def test_already_extracted_uagame_body_is_never_stripped_again(self) -> None:
        body = bytearray(41)
        body[:4] = bytes.fromhex("00000001")
        body[4:6] = (41).to_bytes(2,"big")
        body[6:10] = bytes.fromhex("010a0011")
        body[38:40] = bytes.fromhex("abab")
        e = event(bytes(body),direction=0)
        e["analysis"]["generic_semantic_reparse"] = "uagame_body"
        e["analysis"]["packet"]["shape"] = {"gcloud_schema":"uagame_binary_v1", "gcloud_opcode":"0x08100003"}
        result = self.run_js([e], "console.log(JSON.stringify({envelope:getUagameDisplayEnvelope(events[0]),opcode:parseGcloud65010Summary(events[0].summary,events[0]).gcloudOpcode}));")
        self.assertIsNone(result["envelope"])
        self.assertEqual(result["opcode"],"0x08100003")
        for identity in ({"application_schema":"uagame_binary_v1"}, {"gcloud_proto":"uagame_message"}):
            e["analysis"]["generic_semantic_reparse"] = "skipped"
            e["analysis"]["packet"]["shape"] = identity
            result = self.run_js([e], "console.log(JSON.stringify({envelope:getUagameDisplayEnvelope(events[0])}));")
            self.assertIsNone(result["envelope"])

    def test_zip_signature_without_directory_is_not_a_resource_archive(self) -> None:
        fake = bytes.fromhex("504b0304") + bytes(18)
        resource = b"".join([field(1,b"mrpcs-uam-ios-167.data"),field(2,1),field(3,fake),field(4,2),field(5,zlib.crc32(fake))])
        result = self.run_js([event(envelope(field(4,field(25,resource))))], "const p=getGcloudPreviewBytes(events[0]);console.log(JSON.stringify({resource:getGcloudBusinessProtoCached(events[0],p.bytes,p.complete).uagameResource}));")
        self.assertIsNone(result["resource"])


if __name__ == "__main__":
    unittest.main()
