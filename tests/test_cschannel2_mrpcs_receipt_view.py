from __future__ import annotations

import base64
import json
import subprocess
from pathlib import Path

from test_packet_field_tables import _packet_function


APP_JS = Path(__file__).resolve().parents[1] / "tcpv_mitm_emitter" / "app.js"


def _run_node(program: str) -> object:
    result = subprocess.run(
        ["node"],
        input=program,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_exact_43_byte_receipt_accepts_observed_proxy_flag_and_rejects_lookalikes() -> None:
    source = APP_JS.read_text(encoding="utf-8")
    detector = _packet_function(source, "cs2MrpcsEmptyAckInfo")
    sample = bytes.fromhex(
        "03 04 14 26 5a bb 03 00 00 16 4f 02 41 b2 e1 02 "
        "41 c7 4c 17 76 fb 02 03 e9 00 00 6b 1b 0b 3a "
        "00 00 00 00 00 00 00 02 00 00 00 00"
    )
    proxy_flag = bytearray(sample)
    proxy_flag[0x23] = 1
    wrong_status = bytearray(sample)
    wrong_status[0x26] = 1
    wrong_body = bytearray(sample)
    wrong_body[-1] = 1
    program = "\n".join(
        (
            "const TIMESTAMP_SECONDS_MIN = 1672531200;",
            "const TIMESTAMP_SECONDS_MAX = 1893456000;",
            detector,
            "console.log(JSON.stringify(["
            + ",".join(
                "cs2MrpcsEmptyAckInfo(" + json.dumps(list(item)) + ")"
                for item in (sample, proxy_flag, wrong_status, wrong_body)
            )
            + "]));",
        )
    )
    exact, proxied, rejected_status, rejected_body = _run_node(program)
    assert exact["status"] == 2
    assert exact["bodyLength"] == 0
    assert exact["plaintextLength"] == 43
    assert exact["sequenceFieldHex"] == "0x76fb02"
    assert exact["proxyFlag"] == 0
    assert proxied["proxyFlag"] == 1
    assert rejected_status is None
    assert rejected_body is None


def test_receipt_uses_verified_original_plaintext_for_modified_events() -> None:
    source = APP_JS.read_text(encoding="utf-8")
    detector = _packet_function(source, "cs2MrpcsEmptyAckInfo")
    inspect_event = _packet_function(source, "cs2MrpcsReceiptInfoForEvent")
    before_bytes = _packet_function(source, "cs2BeforeApplicationBytes")
    before_presentation = _packet_function(source, "cs2BeforePlaintextPresentation")
    validate_presentation = _packet_function(source, "cs2ValidPlaintextPresentation")
    sample = bytes.fromhex(
        "03 04 14 26 5a bb 03 00 00 16 4f 02 41 b2 e1 02 "
        "41 c7 4c 17 76 fb 02 03 e9 00 00 6b 1b 0b 3a "
        "00 00 00 00 00 00 00 02 00 00 00 00"
    )
    event = {
        "dir": 0,
        "before_pay": base64.b64encode(sample).decode(),
        "before_len": len(sample),
        "summary": "protocol=cschannel2 mutation=verified_rebuild",
        "analysis": {
            "schema": "tcpv.cschannel2.analysis.v1",
            "analysis_authoritative": True,
            "crypto": {"decrypt_status": "crc_validated"},
            "validation": {"parse_status": "valid", "crc_match": True},
            "display_mapping": {
                "full_pay": "modified_snappy_decompressed_plaintext",
                "before_pay": "original_snappy_decompressed_plaintext",
                "raw_pay": "rebuilt_complete_wire_frame",
            },
            "before_plaintext_presentation": {
                "schema": "tcpv.cschannel2.plaintext-presentation.v1",
                "source": "verified_original_plaintext",
                "coordinate_space": "application_plaintext",
                "exact_partition": True,
                "actual_length": len(sample),
                "root": {
                    "offset": 0,
                    "end": len(sample),
                    "length": len(sample),
                    "coordinate_space": "application_plaintext",
                    "kind": "container",
                    "status": "observed",
                    "children": [],
                },
            },
            "mutation": {"modified": True, "wire_mutated": True},
        },
    }
    program = "\n".join(
        (
            "const TIMESTAMP_SECONDS_MIN = 1672531200;",
            "const TIMESTAMP_SECONDS_MAX = 1893456000;",
            "function b64ToBytes(value) { return Array.from(Buffer.from(value, 'base64')); }",
            "function isCSChannel2Event(ev) { return ev && ev.analysis && ev.analysis.schema === 'tcpv.cschannel2.analysis.v1'; }",
            "function cs2VerifiedApplicationView() { return {bytes:[3], presentation:{}}; }",
            "function cs2PlaintextPresentationFromBytes() { throw new Error('stored presentation should validate'); }",
            detector,
            validate_presentation,
            before_bytes,
            before_presentation,
            inspect_event,
            "const event = " + json.dumps(event) + ";",
            "const accepted = cs2MrpcsReceiptInfoForEvent(event);",
            "event.summary = 'protocol=cschannel2';",
            "const rejected = cs2MrpcsReceiptInfoForEvent(event);",
            "console.log(JSON.stringify([accepted, rejected]));",
        )
    )
    receipt, rejected = _run_node(program)
    assert receipt["source"] == "verified_original_plaintext"
    assert receipt["bodyLength"] == 0
    assert rejected is None


def test_status_report_is_separate_and_accepts_v_ic_3e_shape() -> None:
    source = APP_JS.read_text(encoding="utf-8")
    detector = _packet_function(source, "cs2MrpcsStatusReportInfo")
    def status_record(resource: str, report: int = 0x0112233E) -> tuple[bytes, bytes]:
        text = (
            f"dl:{resource},stat:0;model:iPad14,3;"
            "ver:16.30;inc_id:61;obf_id:52"
        ).encode()
        body = b"\0" * 39 + (len(text) + 1).to_bytes(4, "big") + text + b"\0" + b"\0" * 63
        return (
            b"\0\0\0\1"
            + (10 + len(body)).to_bytes(2, "big")
            + report.to_bytes(4, "big")
            + body,
            text,
        )

    record, text = status_record("mrpcs_i_v_ic.data")
    record_ij, _ = status_record("mrpcs_i_j.data")
    record_vv, _ = status_record("mrpcs_i_vv.data")
    unrelated = bytearray(record)
    unrelated[6:10] = (0x010A0036).to_bytes(4, "big")
    wrong_length = bytearray(record)
    wrong_length[49:53] = (3).to_bytes(4, "big")
    program = "\n".join(
        (
            "function readBe16(bytes, at) { return ((bytes[at] << 8) | bytes[at + 1]) >>> 0; }",
            "function readBe32(bytes, at) { return (((bytes[at] * 0x1000000) + (bytes[at + 1] << 16) + (bytes[at + 2] << 8) + bytes[at + 3]) >>> 0); }",
            detector,
            "console.log(JSON.stringify(["
            + "cs2MrpcsStatusReportInfo(" + json.dumps(list(record)) + "),"
            + "cs2MrpcsStatusReportInfo(" + json.dumps(list(record_ij)) + "),"
            + "cs2MrpcsStatusReportInfo(" + json.dumps(list(record_vv)) + "),"
            + "cs2MrpcsStatusReportInfo(" + json.dumps(list(unrelated)) + "),"
            + "cs2MrpcsStatusReportInfo(" + json.dumps(list(record)) + ", 0x0112232e),"
            + "cs2MrpcsStatusReportInfo(" + json.dumps(list(wrong_length)) + ")"
            + "]));",
        )
    )
    status, status_ij, status_vv, rejected, mismatched_report, bad_length = _run_node(program)
    assert status == {
        "reportCode": "0x0112233e",
        "resourceName": "mrpcs_i_v_ic.data",
        "status": 0,
        "model": "iPad14,3",
        "version": "16.30",
        "incId": "61",
        "obfId": "52",
        "textOffset": 53,
        "textLength": len(text),
    }
    assert status_ij["resourceName"] == "mrpcs_i_j.data"
    assert status_vv["resourceName"] == "mrpcs_i_vv.data"
    assert rejected is None
    assert mismatched_report is None
    assert bad_length is None


def test_relationship_pairs_responses_and_receipts_fifo_across_inserted_rows() -> None:
    source = APP_JS.read_text(encoding="utf-8")
    relationship = _packet_function(source, "buildCs2MrpcsRelationshipAnnotations")
    events = [
        {"id": "resp-vtl", "cid": "session-A", "seq": 827, "ts": 1000, "preview": {"resourceResponse": {"resourceName": "mrpcs_i_v_tl.data", "associationHex": "aa"}}},
        {"id": "fragment-pending", "cid": "session-A", "seq": 828, "ts": 1010, "preview": {}},
        {"id": "resp-vv", "cid": "session-A", "seq": 829, "ts": 1020, "preview": {"resourceResponse": {"resourceName": "mrpcs_i_vv.data", "associationHex": "bb"}}},
        {"id": "generic-43", "cid": "session-A", "seq": 830, "ts": 1030, "preview": {"receipt": {"bodyLength": 0, "associationHex": "xx"}}},
        {"id": "ack-1", "cid": "session-A", "seq": 831, "ts": 1058, "preview": {"receipt": {"bodyLength": 0, "associationHex": "aa"}}},
        {"id": "ack-2", "cid": "session-A", "seq": 832, "ts": 1063, "preview": {"receipt": {"bodyLength": 0, "associationHex": "bb"}}},
        {"id": "cross-response", "cid": "session-A", "seq": 840, "ts": 1100, "preview": {"resourceResponse": {"resourceName": "mrpcs_i_j.data", "associationHex": "cc"}}},
        {"id": "cross-ack", "cid": "session-B", "seq": 841, "ts": 1110, "preview": {"receipt": {"bodyLength": 0, "associationHex": "cc"}}},
        {"id": "future-response", "cid": "session-A", "seq": 850, "ts": 2000, "preview": {"resourceResponse": {"resourceName": "mrpcs_i_j.data", "associationHex": "dd"}}},
        {"id": "past-ack", "cid": "session-A", "seq": 851, "ts": 1990, "preview": {"receipt": {"bodyLength": 0, "associationHex": "dd"}}},
    ]
    program = "\n".join(
        (
            "function getEventId(ev) { return ev.id; }",
            relationship,
            "const events = " + json.dumps(events) + ";",
            "const result = buildCs2MrpcsRelationshipAnnotations(events, (ev) => ev.preview);",
            "console.log(JSON.stringify([...result.entries()]));",
        )
    )
    mapped = dict(_run_node(program))
    assert mapped["resp-vtl"]["receiptSeq"] == 831
    assert mapped["resp-vtl"]["latencyMs"] == 58
    assert mapped["ack-1"]["responseSeq"] == 827
    assert mapped["resp-vv"]["receiptSeq"] == 832
    assert mapped["resp-vv"]["latencyMs"] == 43
    assert mapped["ack-2"]["responseSeq"] == 829
    assert "generic-43" not in mapped
    assert "cross-response" not in mapped
    assert "cross-ack" not in mapped
    assert "future-response" not in mapped
    assert "past-ack" not in mapped


def test_ui_copy_distinguishes_response_receipt_and_status_report() -> None:
    source = APP_JS.read_text(encoding="utf-8")
    summary = _packet_function(source, "buildCS2SummaryInsightStrip")
    child = _packet_function(source, "cs2SharedComparableChild")
    metadata = _packet_function(source, "cs2SavedPreviewMetadata")

    assert "MRPCS 资源响应 · 已重组" in summary
    assert "资源响应回执" in summary
    assert "应用回执 · 43 B 空正文" in summary
    assert "MRPCS 资源状态报告" in summary
    assert "不等于文件已写入或加载成功" in summary
    assert 'child.semanticRole = "application_empty_ack_candidate"' in child
    assert 'child.semanticLabel = "应用回执候选 · 43 B 空正文"' in child
    assert "cs2MrpcsStatusReportInfo" in metadata
    assert "cs2MrpcsResourceResponseInfo" in metadata
    assert "cs2MrpcsReceiptInfoForEvent" in metadata
