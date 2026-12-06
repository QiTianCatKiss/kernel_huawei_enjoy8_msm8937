#!/usr/bin/env python3
"""Mirror the labibb mode property under the 4.9 driver's expected name.

4.9 qpnp-labibb-regulator.c:4151 reads "qcom,qpnp-labibb-mode";
the Huawei factory FDT only carries "qpnp,qpnp-labibb-mode" (with qpnp
prefix), so probe fails with
  "qpnp_labibb: qcom,qpnp-labibb-mode is missing." -> -EINVAL (-22)
and the lab/ibb regulators never register (dsi -517).

For every FDT that has qpnp,qpnp-labibb-mode, insert an identical
qcom,qpnp-labibb-mode property right after it (idempotent).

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
    if "qpnp,qpnp-labibb-mode" not in text:
        return None
    if "qcom,qpnp-labibb-mode" in text:
        return None  # already mirrored
    pat = re.compile(r"^(\s*)qpnp,qpnp-labibb-mode\s*=\s*\"([^\"]*)\";\s*$", re.M)
    n = 0

    def repl(m):
        nonlocal n
        n += 1
        return (m.group(0) + "\n" + m.group(1) +
                'qcom,qpnp-labibb-mode = "%s";' % m.group(2))

    out = pat.sub(repl, text)
    if n == 0:
        return None
    print("    labibb-mode-mirrored=%d" % n, end=" ")
    return out


def patch_fdt(blob):
    if b"qpnp,qpnp-labibb-mode" not in blob:
        return blob, "no-labibb"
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
            return blob, "dtc-t2d-fail: " + r.stderr.decode()[:200]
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
    mirrored = 0
    for b in f2:
        if struct.unpack_from(">I", b, 0)[0] != 0xD00DFEED:
            bad += 1
        if struct.unpack_from(">I", b, 4)[0] != len(b):
            bad += 1
        if b"qcom,qpnp-labibb-mode" in b:
            mirrored += 1
    print("verify: fdts=%d bad=%d mirrored=%d" % (len(f2), bad, mirrored))


if __name__ == "__main__":
    main()
