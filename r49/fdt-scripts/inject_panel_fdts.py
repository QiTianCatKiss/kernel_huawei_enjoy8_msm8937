#!/usr/bin/env python3
"""Add standard qcom,mdss-dsi-* properties to the Huawei lcdkit panel node
inside every factory FDT that carries it, then rebuild the verified template
image with the patched FDT list.

The 4.9 CAF mdss driver only understands qcom,mdss-dsi-* properties, while the
Huawei 3.18 BSP stores the same data as hw,lcdkit-*.  We translate offline so
the driver stays untouched.

Output: E:\\111\\ldn_al20_root\\kernel_R9_panel_template.img
"""
import os, struct, subprocess, sys, tempfile, zlib

BASE = "/mnt/e/111/ldn_al20_root"
CUR = os.path.join(BASE, "kernel_R9_verified_template.img")
OUT = os.path.join(BASE, "kernel_R9_panel_template.img")
NODE = "lcdkit_lnd_al00_vc_txd_ili9881c_5p99_720p_video"

TMPL_PROPS = '''\t\t\tqcom,mdss-dsi-panel-name = "lcdkit_lnd_al00_vc_txd_ili9881c_5p99_720p_video";
\t\t\tqcom,mdss-dsi-panel-type = "dsi_video_mode";
\t\t\tqcom,mdss-dsi-panel-framerate = <60>;
\t\t\tqcom,mdss-dsi-virtual-channel-id = <0>;
\t\t\tqcom,mdss-dsi-stream = <0>;
\t\t\tqcom,mdss-dsi-panel-width = <720>;
\t\t\tqcom,mdss-dsi-panel-height = <1440>;
\t\t\tqcom,mdss-dsi-h-front-porch = <40>;
\t\t\tqcom,mdss-dsi-h-back-porch = <40>;
\t\t\tqcom,mdss-dsi-h-pulse-width = <20>;
\t\t\tqcom,mdss-dsi-h-sync-skew = <0>;
\t\t\tqcom,mdss-dsi-v-back-porch = <4>;
\t\t\tqcom,mdss-dsi-v-front-porch = <14>;
\t\t\tqcom,mdss-dsi-v-pulse-width = <6>;
\t\t\tqcom,mdss-dsi-h-left-border = <0>;
\t\t\tqcom,mdss-dsi-h-right-border = <0>;
\t\t\tqcom,mdss-dsi-v-top-border = <0>;
\t\t\tqcom,mdss-dsi-v-bottom-border = <0>;
\t\t\tqcom,mdss-dsi-bpp = <24>;
\t\t\tqcom,mdss-dsi-underflow-color = <0>;
\t\t\tqcom,mdss-dsi-border-color = <0>;
\t\t\tqcom,mdss-dsi-h-sync-pulse = <1>;
\t\t\tqcom,mdss-dsi-traffic-mode = "burst_mode";
\t\t\tqcom,mdss-dsi-bllp-eof-power-mode;
\t\t\tqcom,mdss-dsi-bllp-power-mode;
\t\t\tqcom,mdss-dsi-lane-0-state;
\t\t\tqcom,mdss-dsi-lane-1-state;
\t\t\tqcom,mdss-dsi-lane-2-state;
\t\t\tqcom,mdss-dsi-lane-3-state;
\t\t\tqcom,mdss-dsi-panel-timings = <0x7a1a1200 0x4042161e 0x14030400>;
\t\t\tqcom,mdss-dsi-t-clk-post = <0x04>;
\t\t\tqcom,mdss-dsi-t-clk-pre = <0x26>;
\t\t\tqcom,mdss-dsi-bl-min-level = <0x18>;
\t\t\tqcom,mdss-dsi-bl-max-level = <0xfff>;
\t\t\tqcom,mdss-dsi-dma-trigger = "trigger_sw";
\t\t\tqcom,mdss-dsi-mdp-trigger = "none";
\t\t\tqcom,mdss-dsi-on-command-state = "dsi_lp_mode";
\t\t\tqcom,mdss-dsi-off-command-state = "dsi_hs_mode";
\t\t\tqcom,mdss-dsi-bl-pmic-control-type = "bl_ctrl_wled";
\t\t\tqcom,mdss-dsi-reset-sequence = <1 1 0 1 1 10>;
\t\t\tqcom,mdss-dsi-tx-eot-append;
\t\t\tqcom,mdss-dsi-lp11-init;
\t\t\tqcom,mdss-dsi-post-init-delay = <1>;
\t\t\tqcom,mdss-dsi-panel-clockrate = <0x19c26410>;
'''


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


def hexbytes(lines, prefix):
    for l in lines:
        s = l.strip()
        if s.startswith(prefix + " = ["):
            a = s.find("[")
            b = s.rfind("]")
            if a >= 0 and b > a:
                return s[a + 1:b].split()
    return []


def patch_dts(text):
    lines = text.splitlines()
    for i, l in enumerate(lines):
        if l.strip() == NODE + " {":
            start = i
            break
    else:
        return None
    depth = 0
    end = None
    for j in range(start, len(lines)):
        depth += lines[j].count("{") - lines[j].count("}")
        if depth == 0 and j > start:
            end = j
            break
    if end is None:
        return None
    block = lines[start:end + 1]
    if any("qcom,mdss-dsi-panel-name" in x for x in block):
        return None  # already patched

    on = hexbytes(block, "hw,lcdkit-panel-on-command")
    don = hexbytes(block, "hw,lcdkit-panel-display-on-command")
    off = hexbytes(block, "hw,lcdkit-panel-off-command")
    if not on:
        return None

    extra = [TMPL_PROPS.rstrip("\n")]
    # lcdkit keeps the display-on (0x11/0x29) list separate, but its init
    # sequence already ends with it in most panels; append only if missing.
    seq = list(on)
    if don and seq[-len(don):] != don:
        seq += don
    extra.append("\t\t\tqcom,mdss-dsi-on-command = [" + " ".join(seq) + "];")
    if off:
        extra.append("\t\t\tqcom,mdss-dsi-off-command = [" + " ".join(off) + "];")
    new = lines[:end] + "\n".join(extra).splitlines() + lines[end:]
    return "\n".join(new) + "\n"


def patch_fdt(blob):
    if NODE.encode() not in blob:
        return blob, "skip"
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
            return blob, "no-node-or-patched"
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
    assert len(fdts) == 163, len(fdts)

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
    open(OUT, "wb").write(out)
    print("written %s (%d bytes)" % (OUT, len(out)))

    # verify
    pay2, page2, _ = payload_of(OUT)
    g2, f2, t2 = split_fdts(pay2)
    assert g2 == gz and len(f2) == 163 and t2 == tail
    bad = 0
    for b in f2:
        if struct.unpack_from(">I", b, 0)[0] != 0xD00DFEED:
            bad += 1
        if struct.unpack_from(">I", b, 4)[0] != len(b):
            bad += 1
    print("verify: fdts=%d bad=%d" % (len(f2), bad))


if __name__ == "__main__":
    main()
