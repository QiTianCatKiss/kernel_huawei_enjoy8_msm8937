#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fix 'initializer element is not constant' in supercall/dispatch.c on 3.18.

Root cause: Nova's uapi/supercall.h defines KSU_IOCTL_* as `static const __u32`,
which is NOT a compile-time constant expression in C89 -> illegal in a static
initializer (ksu_ioctl_handlers[].cmd).

Fix: in dispatch.c ONLY, inline the _IOC() expression at each `.cmd = NAME`
site (guarded by #if LINUX_VERSION_CODE < 4.4 so newer kernels keep original).
Does NOT touch the uapi header (it's a symlink into Nova userspace source).
"""
import io, re

UAPI = "/home/qitian/kernsrc/drivers/kernelsu/include/uapi/supercall.h"
EXT = "/home/qitian/kernsrc/drivers/kernelsu/include/uapi/extension.h"
DSP = "/home/qitian/kernsrc/drivers/kernelsu/supercall/dispatch.c"

# Collect `static const __u32 NAME = EXPR;` from both uapi headers
exprs = {}
for path in (UAPI, EXT):
    s = io.open(path, encoding="utf-8", errors="replace").read()
    for m in re.finditer(r'static\s+const\s+__u32\s+(\w+)\s*=\s*([^;]+);', s):
        exprs[m.group(1)] = m.group(2).strip()

s = io.open(DSP, encoding="utf-8").read()
if "__KSU_318_IOCTL_CONST" in s:
    print("[--] already patched")
else:
    # Insert a block right before the handler table that redefines each IOCTL
    # name as a macro ONLY when building the table. We achieve this by giving
    # the table its own macro names: for 3.18, .cmd uses the raw _IOC expression.
    # Strategy: replace each `.cmd = NAME,` with a version-guarded pair.
    count = 0
    missing = []
    def repl(m):
        global count
        name = m.group(1)
        expr = exprs.get(name)
        if not expr:
            missing.append(name)
            return m.group(0)
        count += 1
        return ("        .cmd =\n"
                "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,4,0) /* __KSU_318_IOCTL_CONST */\n"
                "            (unsigned int)(" + expr + "),\n"
                "#else\n"
                "            " + name + ",\n"
                "#endif")
    s2 = re.sub(r'\.cmd\s*=\s*(KSU_IOCTL_\w+)\s*,', repl, s)
    if missing:
        print("[WARN] no expr found for:", missing)
    assert count > 0, "no .cmd replaced"
    s2 = ("/* __KSU_318_IOCTL_CONST: Nova uapi defines IOCTLs as `static const __u32`,\n"
          " * not a C89 constant expression for this static table. Inline the _IOC()\n"
          " * expression on 3.18; newer kernels keep the original symbol. */\n") + s2
    io.open(DSP, "w", encoding="utf-8").write(s2)
    print("[OK] inlined %d IOCTL exprs into dispatch.c handler table" % count)
