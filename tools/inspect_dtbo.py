#!/usr/bin/env python3
"""Inspect Android DT table images and their flattened device-tree overlays.

This extracts raw DTBO entries and reports FDT structural metadata. It does not
apply external/local overlay fixups or merge an overlay into a base DTB.
"""
import argparse
import hashlib
import os
import re
import struct

DT_TABLE_MAGIC = 0xD7B7AB1E
FDT_MAGIC = 0xD00DFEED


def read_cstring(buf, off):
    if off < 0 or off >= len(buf):
        raise ValueError(f"string offset {off} outside buffer")
    end = buf.find(b"\0", off)
    if end < 0:
        raise ValueError("unterminated FDT string")
    return buf[off:end].decode("utf-8", "replace"), end + 1


def parse_fdt(blob):
    if len(blob) < 40:
        raise ValueError("FDT shorter than header")
    (magic, total, struct_off, strings_off, reserve_off, version,
     last_compatible, boot_cpuid, strings_size, struct_size) = struct.unpack_from(">10I", blob, 0)
    if magic != FDT_MAGIC:
        raise ValueError("entry is not a flattened device tree")
    if total > len(blob) or total < 40:
        raise ValueError("invalid FDT totalsize")
    if struct_off + struct_size > total or strings_off + strings_size > total:
        raise ValueError("FDT structure/string block exceeds totalsize")
    strings = blob[strings_off:strings_off + strings_size]
    structure = blob[struct_off:struct_off + struct_size]
    pos = 0
    stack = []
    nodes = {}
    property_count = 0
    while pos + 4 <= len(structure):
        token, = struct.unpack_from(">I", structure, pos)
        pos += 4
        if token == 1:  # FDT_BEGIN_NODE
            name, pos = read_cstring(structure, pos)
            pos = (pos + 3) & ~3
            parent = stack[-1] if stack else ""
            path = (parent.rstrip("/") + "/" + name) if parent else "/"
            if path in nodes:
                raise ValueError(f"duplicate FDT node {path}")
            nodes[path] = {}
            stack.append(path)
        elif token == 2:  # FDT_END_NODE
            if not stack:
                raise ValueError("unbalanced FDT_END_NODE")
            stack.pop()
        elif token == 3:  # FDT_PROP
            if not stack or pos + 8 > len(structure):
                raise ValueError("malformed FDT_PROP")
            length, nameoff = struct.unpack_from(">II", structure, pos)
            pos += 8
            key, _ = read_cstring(strings, nameoff)
            if pos + length > len(structure):
                raise ValueError(f"property {key} exceeds FDT structure block")
            nodes[stack[-1]][key] = structure[pos:pos + length]
            property_count += 1
            pos = (pos + length + 3) & ~3
        elif token == 4:  # FDT_NOP
            continue
        elif token == 9:  # FDT_END
            break
        else:
            raise ValueError(f"unknown FDT token {token} at offset {pos - 4}")
    if stack:
        raise ValueError("unterminated FDT nodes")
    if "/" not in nodes:
        raise ValueError("FDT root node missing")
    return {
        "total": total,
        "version": version,
        "nodes": nodes,
        "node_count": len(nodes),
        "property_count": property_count,
    }


def strings_prop(value):
    if not value:
        return []
    return [x.decode("utf-8", "replace") for x in value.rstrip(b"\0").split(b"\0")]


def cells_prop(value):
    if not value or len(value) % 4:
        return value.hex()
    cells = struct.unpack(">" + "I" * (len(value) // 4), value)
    return "<" + " ".join(f"0x{x:x}" for x in cells) + ">"


def inspect_entry(blob):
    fdt = parse_fdt(blob)
    nodes = fdt["nodes"]
    root = nodes["/"]
    fragments = sum(bool(re.fullmatch(r"/fragment@\d+", path)) for path in nodes)
    fixups = len(nodes.get("/__fixups__", {}))
    local_fixup_nodes = sum(
        path == "/__local_fixups__" or path.startswith("/__local_fixups__/")
        for path in nodes
    )
    symbols = len(nodes.get("/__symbols__", {}))
    return {
        **{k: fdt[k] for k in ("total", "version", "node_count", "property_count")},
        "model": strings_prop(root.get("model", b"")),
        "compatible": strings_prop(root.get("compatible", b"")),
        "board_id": cells_prop(root.get("qcom,board-id", b"")),
        "oplus_dtsi_no": cells_prop(root.get("oplus,dtsi_no", b"")),
        "oplus_pcb_range": cells_prop(root.get("oplus,pcb_range", b"")),
        "fragments": fragments,
        "external_fixup_symbols": fixups,
        "local_fixup_nodes": local_fixup_nodes,
        "overlay_symbols": symbols,
        "sha256": hashlib.sha256(blob).hexdigest(),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("image", help="Android dtbo partition image")
    ap.add_argument("--out", help="directory to extract entries")
    ap.add_argument("--entry", type=int, help="inspect only this zero-based entry")
    args = ap.parse_args()
    with open(args.image, "rb") as f:
        data = f.read()
    if len(data) < 32:
        raise SystemExit("input too small for Android DT table header")
    (magic, total, header_size, entry_size, count, entries_off,
     page_size, version) = struct.unpack_from(">8I", data, 0)
    if magic != DT_TABLE_MAGIC:
        raise SystemExit(f"bad DT table magic: 0x{magic:08x}")
    if header_size < 32 or entry_size < 32 or total > len(data):
        raise SystemExit("invalid DT table header bounds")
    if entries_off + count * entry_size > total:
        raise SystemExit("DT table entry array exceeds total_size")
    if args.entry is not None and not 0 <= args.entry < count:
        raise SystemExit(f"entry must be in range 0..{count - 1}")
    print(
        f"DT table: total_size={total} entries={count} "
        f"entry_size={entry_size} page_size={page_size} version={version}"
    )
    if args.out:
        os.makedirs(args.out, exist_ok=True)
    indices = [args.entry] if args.entry is not None else range(count)
    for i in indices:
        size, offset = struct.unpack_from(">2I", data, entries_off + i * entry_size)
        if offset + size > total:
            raise SystemExit(f"entry {i} exceeds DT table total_size")
        blob = data[offset:offset + size]
        try:
            info = inspect_entry(blob)
        except ValueError as exc:
            raise SystemExit(f"entry {i}: {exc}")
        if args.out:
            path = os.path.join(args.out, f"overlay_{i:02d}.dtbo")
            with open(path, "wb") as f:
                f.write(blob)
        print(f"\nentry {i}: {size} bytes")
        for key in (
            "model", "compatible", "board_id", "oplus_dtsi_no", "oplus_pcb_range",
            "fragments", "node_count", "property_count", "external_fixup_symbols",
            "local_fixup_nodes", "overlay_symbols", "sha256",
        ):
            print(f"  {key}: {info[key]}")


if __name__ == "__main__":
    main()
