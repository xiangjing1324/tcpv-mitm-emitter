from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from test_packet_field_tables import _packet_function
from test_uagame_display_recovery import APP_JS


def runtime() -> str:
    """Use production protocol helpers, including the existing inner decoder."""
    source = APP_JS.read_text(encoding="utf-8")
    names = re.findall(r"^function (\w+)\(", source, re.M)
    todo = ["cs2VerifiedApplicationView", "cs2VerifiedApplicationBytes",
            "cs2HasSavedPlaintext", "cs2NeedsSavedPreview", "cs2SummaryDisplaySource",
            "cs2SavedPreviewMetadata", "cs2EventMatchesReport"]
    functions: dict[str, str] = {}
    while todo:
        name = todo.pop()
        if name in functions:
            continue
        body = _packet_function(source, name)
        functions[name] = body
        todo.extend(candidate for candidate in names if candidate not in functions
                    and re.search(r"\b" + re.escape(candidate) + r"\s*\(", body))
    constants = []
    for name in ("TSS_CRYPTO_KEY_LABELS", "TSS_FAMILY1_SBOX", "TSS_FAMILY1_WEAK_KEY_B",
                 "TSS_FAMILY2_TAIL_CONST", "TSS_FAMILY0_KEY_XOR"):
        start = source.index(f"const {name} = ")
        constants.append(source[start:source.index("];", start) + 2])
    return "\n".join([
        "const assert = require('node:assert/strict');",
        "const cs2SavedPreviewCache = new WeakMap();",
        "let tssCrc32TableCache = null; const tssFamily0TableCache = new Map();",
        "const tssFamily1ScheduleCache = new Map(); const tssFamily2ScheduleCache = new Map();",
        *constants, *functions.values(),
        r"""
function record(code = 0x010a001d, length = 104) {
  const b = Buffer.alloc(length);
  b.writeUInt32BE(1); b.writeUInt16BE(length, 4); b.writeUInt32BE(code, 6);
  return b;
}
function single(body = record(), extra = 0) {
  const b = Buffer.alloc(23 + extra + body.length);
  b[0] = 3; b[1] = 4; b[2] = extra;
  b.writeUInt32BE(body.length, 19 + extra); body.copy(b, 23 + extra);
  return b;
}
function event(bytes = single()) {
  return {len:bytes.length, pay:bytes.toString('base64'),
    summary:'protocol=cschannel2 status=unsupported_envelope',
    analysis:{schema:'tcpv.cschannel2.analysis.v1',
      crypto:{decrypt_status:'crc_validated'},
      validation:{crc_match:true, display_status:'unsupported_envelope', decrypted_wrapper_length:bytes.length},
      compression:{status:'unsupported_envelope'},
      display_mapping:{pay:'crc_validated_decrypted_wrapper', full_pay:'unavailable', raw_pay:'complete_wire_frame'},
      mutation:{modified:false, wire_mutated:false}}};
}
""",
    ])


def run(script: str) -> None:
    result = subprocess.run(["node"], input=runtime() + script, text=True,
                            capture_output=True, timeout=10)
    assert result.returncode == 0, result.stderr[-3000:]


def test_uncompressed_single_batch_and_existing_compressed_contract() -> None:
    run(r"""
const one = event(); const original = JSON.stringify(one);
const view = cs2VerifiedApplicationView(one);
assert.equal(view.uncompressed, true);
assert.equal(view.presentation.node_count, 1);
assert.equal(cs2SummaryDisplaySource(one).payloadKey, 'pay');
assert.equal(cs2HasSavedPlaintext(one), true);
assert.deepEqual([...cs2SavedPreviewMetadata(one).outer.keys()], ['0x010a001d']);
assert.equal(JSON.stringify(one), original, 'display must not mutate producer data');
const app = single();
const batch = Buffer.concat([Buffer.from([4,1,0,app.length]), app]);
assert.equal(cs2VerifiedApplicationView(event(batch)).presentation.layout, 'batch-items');
assert.equal(cs2VerifiedApplicationView(event(single(record(), 20))).bytes.length, 147);
const compressed = event();
compressed.full_pay = compressed.pay; compressed.full_len = compressed.len;
compressed.analysis.display_mapping.full_pay = 'snappy_decompressed_plaintext';
compressed.analysis.plaintext_presentation = view.presentation;
assert.equal(cs2VerifiedApplicationView(compressed).uncompressed, false);
assert.equal(cs2SummaryDisplaySource(compressed).payloadKey, 'full_pay');
const fragment = structuredClone(compressed);
fragment.analysis.display_mapping.full_pay = 'fragment_reassembled_plaintext';
assert.equal(cs2VerifiedApplicationView(fragment).uncompressed, false);
""")


def test_uncompressed_path_rejects_unverified_truncated_or_unknown_data() -> None:
    run(r"""
const bad = [];
let e = event(); e.analysis.validation.crc_match = false; bad.push(e);
e = event(); e.analysis.crypto.decrypt_status = 'not_attempted'; bad.push(e);
e = event(); e.analysis.display_mapping.pay = 'encrypted_payload'; bad.push(e);
e = event(); e.analysis.validation.decrypted_wrapper_length++; bad.push(e);
e = event(); e.len--; bad.push(e);
e = event(); e.pay = Buffer.from(e.pay,'base64').subarray(0,-1).toString('base64'); bad.push(e);
e = event(); e.analysis.mutation.wire_mutated = true; bad.push(e);
e = event(); e.analysis.compression.status = 'fragment_pending'; bad.push(e);
let b = single(); b[1] = 99; bad.push(event(b));
b = single(); b.writeUInt32BE(1,19); bad.push(event(b));
b = single(); b[2] = 255; bad.push(event(b));
b = Buffer.concat([Buffer.from([4,2,0,127]),single()]); bad.push(event(b));
b = Buffer.concat([Buffer.from([4,1,0,127]),single(),Buffer.from([0])]); bad.push(event(b));
b = single(); b[0] = 6; bad.push(event(b));
for (const item of bad) {
  const original = JSON.stringify(item);
  assert.equal(cs2VerifiedApplicationView(item), null);
  assert.equal(cs2SavedPreviewMetadata(item), null);
  assert.equal(JSON.stringify(item), original);
}
const compact = {summary:'protocol=cschannel2 status=unsupported_envelope'};
assert.equal(cs2NeedsSavedPreview(compact), true, 'compact summary may request detail');
assert.equal(cs2HasSavedPlaintext(compact), false, 'summary alone never proves plaintext');
const pending = []; assert.equal(cs2EventMatchesReport(compact,'0x010a0035',pending),false);
assert.deepEqual(pending,[compact]);
""")


def test_exact_saved_18092_event_reaches_crc_verified_inner_report_without_mutation() -> None:
    fixture = Path(__file__).parents[1] / "private_cases" / "18092-214801.json"
    if not fixture.exists():
        import pytest
        pytest.skip("private captured event is not distributed with the patch")
    event = json.loads(fixture.read_text())
    run("const saved = " + json.dumps(event) + r""";
const original = JSON.stringify(saved);
const view = cs2VerifiedApplicationView(saved);
assert.equal(view.bytes.length,148);
assert.equal(view.presentation.node_count,1);
const metadata = cs2SavedPreviewMetadata(saved);
assert.deepEqual([...metadata.outer.keys()],['0x010a0008']);
assert.deepEqual([...metadata.inner.keys()],['0x010a0035']);
assert.equal(cs2EventMatchesReport(saved,'0x010a0035'),true);
assert.equal(cs2SummaryDisplaySource(saved).length,148);
assert.equal(JSON.stringify(saved),original);
assert.equal(saved.analysis.validation.display_status,'unsupported_envelope');
assert.equal(saved.analysis.display_mapping.full_pay,'unavailable');
const damaged = structuredClone(saved);
const corrupt = Buffer.from(damaged.pay,'base64'); corrupt[corrupt.length-1] ^= 1;
damaged.pay = corrupt.toString('base64');
const rejectedInner = cs2SavedPreviewMetadata(damaged);
assert.deepEqual([...rejectedInner.outer.keys()],['0x010a0008']);
assert.deepEqual([...rejectedInner.inner.keys()],[], 'inner CRC failure must not expose a report');
""")
