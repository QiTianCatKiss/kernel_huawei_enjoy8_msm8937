#!/usr/bin/env python3
"""Fix Huawei 3.18-style SPMI FDT for the 4.9 CAF spmi-pmic-arb driver.

Three mismatches fixed per factory FDT (all inside spmi@200f000):
1. spmi@ node: 4.9 probe reads "qcom,channel"/"qcom,ee" and calls
   platform_get_irq_byname("periph_irq").  The 3.18-style FDT only has
   qcom,pmic-arb-channel/-ee and no interrupt-names -> probe exits
   SILENTLY before spmi_controller_add, so of_spmi_register_devices
   never runs and no spmi_device is ever created.
2. First-level container nodes (pm8937@0/@1, pmi8940@2/@3): Huawei FDT
   uses 1-cell reg = <usid>; 4.9 requires 2-cell reg = <usid SPMI_USID>.
   1-cell nodes are skipped with a dev_err and no device is created.
3. qcom,pmi8940@2/@3 get compatible = "qcom,spmi-pmic" so the MFD
   container driver (regmap + of_platform_populate) runs; without it
   qpnp-labibb-regulator never probes and lab/ibb regulators never
   register -> dsi_panel_device_register fails -517 forever.

Input : kernel_R9_panel_template.img (patched in place, verified)
Run from WSL: python3 /mnt/e/111/upstream/r9_tools/inject_spmi_reg2cell.py
"""
import os
import re
import struct
import subprocess
import tempfile
import zlib

BASE = "/mnt/e/111/ldn_al20_root"
CUR = os.path.join(BASE, "kernel_R9_panel_template.img")
COMPAT_LINE = '\t\t\t\tcompatible = "qcom,spmi-pmic";'
NODES = ("qcom,pmi8940@2", "qcom,pmi8940@3")


def payload_of(path):
    with open(path, "rb") as f:
        hdr = f.read(2048)
        assert hdr[:8] == b"ANDROID!", path
        ksz = struct.unpack_from("<I", hdr, 8)[0]
        page = struct.unpack_from("<I", hdr, 36)[0]
        f.seek(page)
        return f.read(ksz), page, bytearray(hdr)


def split_fdts(buf):
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    d.decompress(buf)
    used = len(buf) - len(d.unused_data)
    rest = buf[used:]
    fdts = []
    off = 0
    while off + 8 <= len(rest):
        if struct.unpack_from(">I", rest, off)[0] != 0xD00DFEED:
            break
        t = struct.unpack_from(">I", rest, off + 4)[0]
        if t < 40 or off + t > len(rest):
            break
        fdts.append(rest[off:off + t])
        off += t
    return buf[:used], fdts, rest[off:]


def find_block(lines, start):
    depth, end = 0, None
    for q in range(start, len(lines)):
        depth += lines[q].count("{") - lines[q].count("}")
        if depth == 0 and q > start:
            end = q
            break
    return end


def patch_dts(text):
    n_spmi_props = n_reg = n_compat = 0

    # 1) spmi@ node: insert 4.9-style props after its header line
    mm = re.search(r"(\t+)(?:qcom,)?spmi@\w+ \{", text)
    if not mm:
        return None
    indent = mm.group(1)
    tlines = text.splitlines(keepends=True)
    node_idx = None
    for k, l in enumerate(tlines):
        if re.match(r"^" + re.escape(indent) + r"(?:qcom,)?spmi@\w+ \{", l.rstrip("\n")):
            node_idx = k
            break
    if node_idx is None:
        return None
    end = find_block(tlines, node_idx)
    if end is None:
        return None
    blk = "".join(tlines[node_idx:end + 1])
    # node's OWN properties have exactly `indent` of leading tabs
    # (children are deeper); dtc forbids duplicates within one node.
    own = re.compile(r"^" + re.escape(indent) + r"\t(\w[\w,.-]*)\s*=", re.M)
    own_names = set(own.findall(blk))
    add = []
    if "interrupt-names" not in own_names:
        add.append(indent + 'interrupt-names = "periph_irq";\n')
    if "qcom,channel" not in own_names:
        add.append(indent + "qcom,channel = <0x00>;\n")
    if "qcom,ee" not in own_names:
        add.append(indent + "qcom,ee = <0x00>;\n")
    if add:
        tlines[node_idx + 1:node_idx + 1] = add
        n_spmi_props = len(add)
        text = "".join(tlines)

    # 2) spmi@ block: single-cell reg -> 2-cell
    mm = re.search(r"spmi@\w+ \{", text)
    i = mm.end()
    depth, j = 1, i
    while depth > 0:
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
        j += 1
    body = text[i:j]
    new_body, n_reg = re.subn(r"reg = <(0x[0-9a-fA-F]+)>;",
                              r"reg = <\1 0x00>;", body)

    # 3) pmi8940@2/@3 compatible (idempotent)
    lines = new_body.splitlines(keepends=True)
    for node in NODES:
        for k, l in enumerate(lines):
            if l.strip() == node + " {":
                end = find_block(lines, k)
                if end is None:
                    break
                block = lines[k:end + 1]
                if any('"qcom,spmi-pmic"' in x for x in block):
                    break
                lines[k + 1:k + 1] = [COMPAT_LINE + "\n"]
                n_compat += 1
                break
    new_body = "".join(lines)

    if n_spmi_props == 0 and n_reg == 0 and n_compat == 0:
        return None
    print("    reg=%d compat=%d spmi-props=%d" % (n_reg, n_compat, n_spmi_props),
          end=" ")
    return text[:i] + new_body + text[j:]


def patch_fdt(blob):
    if b"spmi@" not in blob:
        return blob, "no-spmi"
    with tempfile.TemporaryDirectory() as td:
        dp = os.path.join(td, "a.dtb")
        ds = os.path.join(td, "a.dts")
        op = os.path.join(td, "b.dtb")
        open(dp, "wb").write(blob)
        r = subprocess.run(["dtc", "-I", "dtb", "-O", "dts", "-o", ds, dp],
                           capture_output=True)
        if r.returncode:
            return blob, "dtc-d2t-fail"
        txt = open(ds, encoding="utf-8", errors="replace").read()
        new = patch_dts(txt)
        if new is None:
            return blob, "already-ok"
        open(ds, "w", encoding="utf-8").write(new)
        r = subprocess.run(["dtc", "-I", "dts", "-O", "dtb", "-o", op, ds],
                           capture_output=True)
        if r.returncode:
            return blob, "dtc-t2d-fail"
        out = open(op, "rb").read()
        if out[:4] != b"\xd0\x0d\xfe\xed":
            return blob, "bad-magic"
        return out, "patched"


def main():
    pay, page, hdr = payload_of(CUR)
    gz, fdts, tail = split_fdts(pay)
    print("template: gzip=%d fdts=%d tail=%d" % (len(gz), len(fdts), len(tail)))

    new_fdts = []
    stats = {}
    for i, b in enumerate(fdts):
        nb, st = patch_fdt(b)
        stats[st] = stats.get(st, 0) + 1
        new_fdts.append(nb)
    print("stats:", stats)

    new_pay = gz + b"".join(new_fdts)
    struct.pack_into("<I", hdr, 8, len(new_pay))
    body = new_pay
    r = len(body) % page
    if r:
        body += b"\x00" * (page - r)
    out = bytes(hdr[:1632]) + b"\x00" * (page - 1632) + body
    open(CUR, "wb").write(out)
    print("written %s (%d bytes)" % (CUR, len(out)))

    pay2, _, _ = payload_of(CUR)
    g2, f2, t2 = split_fdts(pay2)
    assert g2 == gz and len(f2) == len(fdts) and t2 == tail
    bad = 0
    for b in f2:
        if struct.unpack_from(">I", b, 0)[0] != 0xD00DFEED:
            bad += 1
        if struct.unpack_from(">I", b, 4)[0] != len(b):
            bad += 1
    print("verify: fdts=%d bad=%d" % (len(f2), bad))


if __name__ == "__main__":
    main()
