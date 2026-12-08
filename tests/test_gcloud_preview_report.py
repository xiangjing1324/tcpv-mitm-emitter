from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
import unittest


APP_JS = Path(__file__).resolve().parents[1] / "tcpv_mitm_emitter" / "app.js"


class GCloudPreviewReportTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is required")
    def test_verified_report_and_nested_path_are_visible_in_compact_preview(self) -> None:
        source = APP_JS.read_text(encoding="utf-8")
        start = source.index("function compactGcloudReportInsight(")
        end = source.index("function shouldHydrateSummaryBadges(", start)
        functions = source[start:end]
        script = r'''
function readSummaryValue(summary, key) {
  const match = String(summary || "").match(new RegExp(`(?:^|\\s)${key}=([^\\s]*)`));
  return match ? match[1] : "";
}
function parseReportCodeNumber(value) {
  const text = String(value || "").trim().toLowerCase();
  const compact = text.startsWith("0x") ? text.slice(2) : text;
  if (!/^[0-9a-f]{1,8}$/.test(compact)) return null;
  return Number.parseInt(compact, 16);
}
function formatReportCodeText(value) {
  const parsed = parseReportCodeNumber(value);
  return Number.isFinite(parsed) ? `0x${parsed.toString(16).padStart(8, "0")}` : "-";
}
function gcloudCommandDisplay(value) { return String(value || ""); }
const document = {createElement() { return {
  className: "", textContent: "", title: "", children: [],
  appendChild(node) { this.children.push(node); },
  get childElementCount() { return this.children.length; },
}; }};
''' + functions + r'''
const nested = compactGcloudReportInsight(
  "gcloud_observation_ace_header_verified=1 "
  + "gcloud_observation_ace_reports=0x010a0009 "
  + "gcloud_observation_ace_paths=0x010a0009>0x010a001d"
);
if (!nested || nested.text !== "report 0x010a0009 › 0x010a001d") process.exit(2);
if (!nested.title.includes("Reports: 0x010a001d, 0x010a0009")) process.exit(3);
if (!nested.title.includes("Paths: 0x010a0009 > 0x010a001d")) process.exit(4);

const direct = compactGcloudReportInsight(
  "gcloud_observation_ace_header_verified=1 gcloud_observation_ace_reports=0x010a0037"
);
if (!direct || direct.text !== "report 0x010a0037") process.exit(5);

if (compactGcloudReportInsight("gcloud_observation_ace_reports=0x010a0037") !== null) process.exit(6);
if (compactGcloudReportInsight("gcloud_observation_ace_header_verified=1") !== null) process.exit(7);

const strip = buildCompactGcloudSummaryStrip({},
  "command=0x4013 gcloud_observation_category=ace "
  + "gcloud_observation_ace_header_verified=1 "
  + "gcloud_observation_ace_reports=0x010a0009 "
  + "gcloud_observation_ace_paths=0x010a0009>0x010a001d"
);
if (!strip || strip.children.length !== 2) process.exit(8);
if (strip.children[1].textContent !== "report 0x010a0009 › 0x010a001d") process.exit(9);
if (!strip.children[1].className.includes("summary-insight-type")) process.exit(10);
'''
        subprocess.run(
            [shutil.which("node"), "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )

if __name__ == "__main__":
    unittest.main()
