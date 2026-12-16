#!/usr/bin/env python3
"""Validate an Android base DTB + DTBO pair without merging them."""
import argparse
import pathlib
import struct

MAGIC = 0xD00DFEED


def parse(path):
    b = pathlib.Path(path).read_bytes()
    if len(b) < 40:
        raise ValueError("file shorter than FDT header")
    magic, total, so, xo, _, version, _, _, xs, ss = struct.unpack_from(">10I", b)
    if magic != MAGIC or total > len(b) or so + ss > total or xo + xs > total:
        raise ValueError("invalid FDT header or block bounds")
    st, strings = b[so:so + ss], b[xo:xo + xs]
    pos, stack, nodes = 0, [], {}
    while pos + 4 <= len(st):
        token, = struct.unpack_from(">I", st, pos)
        pos += 4
        if token == 1:
            end = st.find(b"\0", pos)
            if end < 0:
                raise ValueError("unterminated node name")
            name = st[pos:end].decode("utf-8", "replace")
            pos = (end + 4) & ~3
            path = stack[-1].rstrip("/") + "/" + name if stack else "/"
            if path in nodes:
                raise ValueError("duplicate node " + path)
            nodes[path] = {}
            stack.append(path)
        elif token == 2:
            if not stack:
                raise ValueError("unbalanced end-node token")
            stack.pop()
        elif token == 3:
            if not stack or pos + 8 > len(st):
                raise ValueError("malformed property")
            length, nameoff = struct.unpack_from(">II", st, pos)
            pos += 8
            if nameoff >= len(strings) or pos + length > len(st):
                raise ValueError("property exceeds FDT bounds")
            end = strings.find(b"\0", nameoff)
            if end < 0:
                raise ValueError("unterminated property name")
            name = strings[nameoff:end].decode("utf-8", "replace")
            nodes[stack[-1]][name] = st[pos:pos + length]
            pos = (pos + length + 3) & ~3
        elif token == 4:
            continue
        elif token == 9:
            break
        else:
            raise ValueError("unknown FDT token " + str(token))
    if stack or "/" not in nodes:
        raise ValueError("incomplete FDT")
    return total, version, nodes


def cstrings(v):
    return [x.decode("utf-8", "replace") for x in v.rstrip(b"\0").split(b"\0")] if v else []


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("base_dtb")
    ap.add_argument("overlay_dtbo")
    a = ap.parse_args()
    bt, bv, base = parse(a.base_dtb)
    ot, ov, overlay = parse(a.overlay_dtbo)
    br, rr = base["/"], overlay["/"]
    for key in ("qcom,board-id", "oplus,dtsi_no"):
        if br.get(key) != rr.get(key):
            raise SystemExit("MISMATCH " + key)
    bc = set(cstrings(br.get("compatible", b"")))
    oc = set(cstrings(rr.get("compatible", b"")))
    if not bc.intersection(oc):
        raise SystemExit("base and overlay compatible strings do not intersect")
    symbols = base.get("/__symbols__", {})
    fixups = overlay.get("/__fixups__", {})
    if not fixups:
        raise SystemExit("overlay has no external __fixups__ table")
    missing = sorted(set(fixups) - set(symbols))
    if missing:
        raise SystemExit("unresolved base symbols: " + ", ".join(missing))
    checked = 0
    for symbol, refs in fixups.items():
        base_path = cstrings(symbols[symbol])
        if len(base_path) != 1 or base_path[0] not in base:
            raise SystemExit("symbol points to missing base node: " + symbol)
        for ref in cstrings(refs):
            try:
                node, prop, offset = ref.rsplit(":", 2)
                offset = int(offset)
                value = overlay[node][prop]
            except Exception as exc:
                raise SystemExit("bad fixup " + ref + ": " + str(exc))
            if offset < 0 or offset + 4 > len(value):
                raise SystemExit("fixup outside property: " + ref)
            checked += 1
    board = " ".join("0x%08x" % int.from_bytes(br["qcom,board-id"][i:i+4], "big")
                     for i in range(0, len(br["qcom,board-id"]), 4))
    dtsi = int.from_bytes(br["oplus,dtsi_no"], "big")
    print("base DTB: %s (%d bytes, %d nodes)" % (a.base_dtb, bt, len(base)))
    print("overlay: %s (%d bytes, %d nodes)" % (a.overlay_dtbo, ot, len(overlay)))
    print("board-id: %s (base/overlay match)" % board)
    print("oplus,dtsi_no: 0x%08x (base/overlay match)" % dtsi)
    print("overlay model: %s" % "; ".join(cstrings(rr.get("model", b""))))
    print("root compatible intersection: %s" % ", ".join(sorted(bc & oc)))
    print("external fixups: %d symbols, %d locations; all resolve in base __symbols__" %
          (len(fixups), checked))
    print("NOTE: validates identity and external fixup references; does not apply the overlay.")


if __name__ == "__main__":
    main()
