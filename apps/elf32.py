from __future__ import annotations

import struct
from pathlib import Path


class Elf32:
    def __init__(self, path: Path):
        self.data = path.read_bytes()
        if self.data[:4] != b"\x7fELF" or self.data[4] != 1 or self.data[5] != 1:
            raise ValueError("expected ELF32 little-endian image")
        (self.e_type, self.e_machine, self.e_version, self.e_entry,
         self.e_phoff, self.e_shoff, self.e_flags, self.e_ehsize,
         self.e_phentsize, self.e_phnum, self.e_shentsize,
         self.e_shnum, self.e_shstrndx) = struct.unpack_from("<HHIIIIIHHHHHH", self.data, 16)
        if self.e_shentsize != 40:
            raise ValueError(f"unexpected ELF32 section header size: {self.e_shentsize}")
        self.sections = []
        for index in range(self.e_shnum):
            fields = struct.unpack_from("<IIIIIIIIII", self.data,
                                        self.e_shoff + index * self.e_shentsize)
            self.sections.append({"name_off": fields[0], "type": fields[1],
                                  "flags": fields[2], "addr": fields[3],
                                  "offset": fields[4], "size": fields[5],
                                  "link": fields[6], "info": fields[7],
                                  "align": fields[8], "entsize": fields[9]})
        names = self._section_bytes(self.sections[self.e_shstrndx])
        for section in self.sections:
            section["name"] = self._string(names, section["name_off"])

    @staticmethod
    def _string(table: bytes, offset: int) -> str:
        if offset >= len(table):
            raise ValueError("ELF string offset outside table")
        end = table.find(b"\x00", offset)
        if end < 0:
            raise ValueError("unterminated ELF string")
        return table[offset:end].decode("ascii", errors="strict")

    def _section_bytes(self, section: dict) -> bytes:
        start, end = section["offset"], section["offset"] + section["size"]
        return self.data[start:end]

    def section(self, name: str) -> tuple[int, bytes]:
        for section in self.sections:
            if section["name"] == name:
                return section["addr"], self._section_bytes(section)
        raise ValueError(f"missing ELF section {name}")

    def symbols(self) -> dict[str, int]:
        result = {}
        for section in self.sections:
            if section["type"] != 2:
                continue
            strings = self._section_bytes(self.sections[section["link"]])
            entry_size = section["entsize"] or 16
            raw = self._section_bytes(section)
            if entry_size != 16 or len(raw) % entry_size:
                raise ValueError("unexpected ELF32 symbol table layout")
            for offset in range(0, len(raw), entry_size):
                name_off, value, _size, _info, _other, _shndx = struct.unpack_from(
                    "<IIIBBH", raw, offset)
                if name_off:
                    name = self._string(strings, name_off)
                    if name:
                        result[name] = value
        return result
