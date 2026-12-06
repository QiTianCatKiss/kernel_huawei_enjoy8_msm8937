#!/usr/bin/env python3
"""Add compatible = "qcom,spmi-pmic" to every qcom,pmi8940@X container node
in every factory FDT that carries it, then rewrite the panel template image.

Why: 4.9 CAF needs drivers/mfd/qcom-spmi-pmic.c to probe the PMIC container
(so a regmap is attached and of_platform_populate creates the child platform
devices).  The driver matches "qcom,spmi-pmic", but the Huawei factory FDT
gives qcom,pmi8940@X no compatible at all.  Without it:
  - qpnp-labibb-regulator never probes  -> lab/ibb regulators never register
  - dsi_panel_device_register fails rc=-517 forever (EPROBE_DEFER)
Kernel side is already complete: CONFIG_MFD_SPMI_PMIC=y, CONFIG_QPNP_REVID=y,
qpnp-revid.o and get_revid_data are present in the np7 Image.

Input : E:\\111\\ldn_al20_root\\kernel_R9_panel_template.img  (panel attrs already injected)
Output: same path, patched in place (verified).
"""
import os, struct, subprocess, tempfile, zlib

BASE = "/mnt/e/111/ldn_al20_root"
CUR = os.path.join(BASE, "kernel_R9_panel_template.img")
NODES = ("qcom,pmi8940@2", "qcom,pmi8940@3")
COMPAT_LINE = '\t\t\t\tcompatible = "qcom,spmi-pmic";'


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
    lines = text.splitlines(keepends=True)
    changed = 0
    for node in NODES:
        for i, l in enumerate(lines):
            if l.strip() == node + " {":
                # collect block end
                depth = 0
                end = None
                for j in range(i, len(lines)):
                    depth += lines[j].count("{") - lines[j].count("}")
                    if depth == 0 and j > i:
                        end = j
                        break
                if end is None:
                    break
                block = lines[i:end + 1]
                if any('"qcom,spmi-pmic"' in x for x in block):
                    break  # already patched
                lines[i + 1:i + 1] = [COMPAT_LINE + "\n"]
                changed += 1
                break
    if changed == 0:
        return None
    return "".join(lines)


def patch_fdt(blob):
    if b"qcom,pmi8940" not in blob:
        return blob, "no-pmic"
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
            return blob, "already-or-no-node"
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
        if st == "patched":
            print("  fdt %d: %d -> %d bytes" % (i, len(b), len(nb)))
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

    # verify round-trip
    pay2, _, _ = payload_of(CUR)
    g2, f2, t2 = split_fdts(pay2)
    assert g2 == gz and len(f2) == len(fdts) and t2 == tail, "structure changed"
    bad = 0
    patched = 0
    for b in f2:
        if struct.unpack_from(">I", b, 0)[0] != 0xD00DFEED:
            bad += 1
        if struct.unpack_from(">I", b, 4)[0] != len(b):
            bad += 1
        if b'"qcom,spmi-pmic"' in b or b"qcom,spmi-pmic" in b:
            patched += 1
    print("verify: fdts=%d bad=%d fdts-with-spmi-pmic-string=%d" %
          (len(f2), bad, patched))


if __name__ == "__main__":
    main()
