#!/usr/bin/env python3
"""Extract the offline Web Serial page script and verify v3.1.6l FSU behavior."""
from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
import re
import sys


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.scripts: list[str] = []
        self.ids: set[str] = set()
        self.in_script = False
        self.current_script: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if "id" in values and values["id"]:
            self.ids.add(values["id"])
        if tag == "script":
            self.in_script = True
            self.current_script = []

    def handle_data(self, data: str) -> None:
        if self.in_script:
            self.current_script.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self.in_script:
            self.scripts.append("".join(self.current_script))
            self.current_script = []
            self.in_script = False


def validate_html(html: str) -> tuple[bool, str, str]:
    parser = PageParser()
    parser.feed(html)
    required = {"langToggle", "connect", "disconnect", "list", "download", "delete", "deletePath",
                "upload", "progress", "log"}
    missing = sorted(required - parser.ids)
    if missing or not parser.scripts:
        return False, f"missing_ids={missing} scripts={len(parser.scripts)}", ""
    if re.search(r"https?://", html, re.IGNORECASE):
        return False, "external URL found in offline webserial.html", ""
    script_text = "\n".join(parser.scripts)
    if "0x26AA" not in script_text or "0x0030" not in script_text:
        return False, "missing YAESU HRI VID 0x26AA / PID 0x0030 filter", ""
    if "FTX-1 File Service" not in script_text or "FTX-1 文件服务" not in script_text:
        return False, "missing bilingual zh/en translations", ""
    required_fs = (
        "confirmationFlags !== 0 && confirmationFlags !== 1",
        "confirmationRequired = confirmationFlags === 1",
        "DELETE: 10",
        "normalizePath(ui.deletePath.value.trim(),",
        "window.confirm(question)",
        "await sendRequest(Kind.DELETE, payload, 0, timeout, retries)",
        "v3.1.6l",
        "v3.1.6k",
        "4s without a platform heartbeat",
    )
    missing_fs = [item for item in required_fs if item not in script_text]
    if missing_fs:
        return False, f"missing FSU v3.1.6l checks: {missing_fs}", ""
    if "win > 4 || confirmationFlags !== 1" in script_text:
        return False, "HELLO confirmation validation rejects v3.1.6l flag 0", ""
    return True, f"extracted {len(parser.scripts)} script blocks; bilingual + VID/PID + flags + DELETE + offline verified", script_text


def main() -> int:
    page = Path(sys.argv[1])
    output = Path(sys.argv[2])
    ok, msg, script_text = validate_html(page.read_text(encoding="utf-8"))
    if not ok:
        print(f"FAIL {msg}")
        return 1
    output.write_text(script_text, encoding="utf-8")
    print(f"PASS {msg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
