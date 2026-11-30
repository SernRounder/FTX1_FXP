# SPDX-License-Identifier: MIT

"""Generate the C tables for the JS8 Normal wire protocol from JS8Call v3.0.3."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .build_js8_dictionary import UPSTREAM, load_source

JS8_CPP_SHA256 = "b72787f6e6473919872103997ef5dc9847810ff3e7783124a3961a2da2a86bf1"
JS8_H_SHA256 = "8927db1d7e8151ff00333b9fe0524b0c907b56e9c0895221e37b6882d7790dd1"
VARICODE_SHA256 = "2b4a877e7dae1a3fdd9141f4dd8af422185977d2e9363ad23ef6bc1918eaf53a"


def block(text: str, anchor: str) -> str:
    return text.split(anchor, 1)[1].split(";", 1)[0]


def c_rows(rows) -> str:
    return "\n".join("    { " + ", ".join(row) + " }," for row in rows)


def build_js8_tables(destination: Path, source: Path | None = None) -> None:
    mode = load_source("JS8_Mode/JS8.cpp", source, JS8_CPP_SHA256).decode()
    header = load_source("JS8_Mode/JS8.h", source, JS8_H_SHA256).decode()
    varicode = load_source("JS8_Main/Varicode.cpp", source, VARICODE_SHA256).decode()

    generator = re.findall(r'"([0-9a-f]{22})"', block(mode, "Rows> Data ="))
    generator_rows = c_rows([f"0x{byte:02x}" for byte in bytes.fromhex(row)] for row in generator)
    checks = re.findall(r"\{(\d), \{([\d, ]+)\}\}", block(mode, "Nm ="))
    check_rows = c_rows([count, *neighbors.split(", ")] for count, neighbors in checks)
    costas = re.findall(r"std::array\{([0-6](?:, [0-6]){6})\}", block(header, "auto COSTAS ="))
    alphabet = re.findall(r'"([^"]+)"', block(varicode, "QString alphanumeric ="))

    huffman = re.findall(r'\{("(?:[^"\\]|\\.)"), "([01]+)"\}', block(varicode, "hufftable ="))
    huffman_rows = c_rows(
        [f"0x{ord(json.loads(char)):02x}", str(int(code, 2)), str(len(code))] for char, code in huffman
    )

    groups = {
        int(idx): call for call, idx in
        re.findall(r'\{("[^"]+"), nbasecall \+ (\d+)\}', block(varicode, "basecalls ="))
    }
    # Treat the unused zero ID as the incomplete callsign.
    groups[0] = groups[1]
    commands = {}
    for label, idx in re.findall(r'^\s*\{"([^"]*)", (\d+)\}', block(varicode, "directed_cmds ="), re.M):
        # Keep the first name for command IDs with legacy aliases.
        commands.setdefault(int(idx), json.dumps(label.strip()))
    cq = {int(idx): label for idx, label in re.findall(r'\{(\d+), ("[^"]+")\}', block(varicode, "cqs ="))}

    if (len(generator) != 87 or len(checks) != 87 or len(costas) != 6 or len(set(costas[:3])) != 1
            or len(alphabet) != 1 or len(huffman) != 44 or sorted(groups) != list(range(55))
            or sorted(commands) != list(range(32)) or sorted(cq) != list(range(8))):
        raise ValueError("Unexpected JS8Call Normal table dimensions")

    text = f"""/* Generated from JS8Call-improved v3.0.3 protocol definitions.
 * JS8.cpp copyright (C) 2025 Allan Bazinet, based on ldpc_174_87_params.f90.
 * Varicode.cpp copyright (C) 2018 Jordan Sherer.
 * Upstream license and corresponding source: {UPSTREAM}
 */
#ifndef FXP_JS8_TABLES_H
#define FXP_JS8_TABLES_H

static const uint8_t js8_generator[87][11] = {{
{generator_rows}
}};
static const uint8_t js8_checks[87][8] = {{
{check_rows}
}};
#define JS8_COSTAS {{ {costas[0]} }}
#define JS8_ALPHABET "{alphabet[0]}"

static const struct {{ char ch; uint8_t bits, len; }} huffman[] = {{
{huffman_rows}
}};
#define JS8_GROUPS {{ {", ".join(groups[i] for i in range(len(groups)))} }}
#define JS8_COMMANDS {{ {", ".join(commands[i] for i in range(len(commands)))} }}
#define JS8_CQ {{ {", ".join(cq[i] for i in range(len(cq)))} }}
#endif
"""
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "js8_tables.h").write_text(text, encoding="ascii", newline="\n")
