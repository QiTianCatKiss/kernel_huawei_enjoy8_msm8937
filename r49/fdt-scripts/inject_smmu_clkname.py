#!/usr/bin/env python3
"""Fix arm-smmu-kgsl clock-names to match the 4.9 GCC lookup con_id.

4.9 drivers/iommu/arm-smmu.c:4163 calls devm_clk_get(dev, cname) for each
entry of the node's clock-names.  devm_clk_get resolves via the global
clk_lookup con_id table, and clock-gcc-8952.c registers this clock as
  CLK_LIST(gcc_oxili_ahb_clk)   -> con_id "gcc_oxili_ahb_clk"
The Huawei 3.18 FDT says "gpu_ahb_clk", so probe fails with
  "arm-smmu 1c40000.arm,smmu-kgsl: Couldn't get clock: gpu_ahb_clk"
-> SMMU never gets its AHB clock -> GPU IOMMU faults -> kgsl/gralloc/SF die.

So rename that one clock-name string to the 4.9 con_id.  Zero kernel change.

Input : kernel_R9_panel_template.img (patched in place, verified)
"""
import os
import re
import struct
import subprocess
import tempfile
import zlib

BASE = "/mnt/e/111/ldn_al20_root"
CUR = os.path.join(BASE, "kernel_R9_panel_template.img")
OLD = "gpu_ahb_clk"
NEW = "gcc_oxili_ahb_clk"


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


def patch_dts(text):
    if OLD not in text:
        return None
    if NEW in text:
        return None  # already renamed
    # only inside the smmu-kgsl node block
    m = re.search(r"smmu-kgsl@\w+ \{", text)
    if not m:
        return None
    i = m.start()
    depth, j = 0, i
    while True:
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                break
        j += 1
    blk = text[i:j + 1]
    if OLD not in blk:
        return None
    # NOTE: dtc renders the property as ONE string
    #   clock-names = "gpu_ahb_clk\0gcc_bimc_gfx_clk";
    # so replace the bare token, not a quoted literal.
    newblk = blk.replace(OLD, NEW)
    if newblk == blk:
        return None
    print("    smmu-clk-renamed=1", end=" ")
    return text[:i] + newblk + text[j + 1:]


def patch_fdt(blob):
    if b"smmu-kgsl" not in blob or b"gpu_ahb_clk" not in blob:
        return blob, "no-smmu"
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
    renamed = 0
    for b in f2:
        if struct.unpack_from(">I", b, 0)[0] != 0xD00DFEED:
            bad += 1
        if struct.unpack_from(">I", b, 4)[0] != len(b):
            bad += 1
        if b"gcc_oxili_ahb_clk" in b:
            renamed += 1
    print("verify: fdts=%d bad=%d renamed=%d" % (len(f2), bad, renamed))


if __name__ == "__main__":
    main()
