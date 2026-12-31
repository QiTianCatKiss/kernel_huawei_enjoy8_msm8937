#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import io, os, shutil

K = "/home/qitian/kernsrc"

def add_include(rel):
    full = os.path.join(K, rel)
    s = io.open(full, encoding="utf-8", errors="surrogateescape").read()
    if "kernel_compat.h" in s:
        print("SKIP[%s]" % rel)
        return
    idx = s.find("#include")
    if idx < 0:
        raise SystemExit("NO_INCLUDE %s" % rel)
    shutil.copy2(full, full + ".bak_r25")
    s = s[:idx] + '#include "kernel_compat.h"\n' + s[idx:]
    io.open(full, "w", encoding="utf-8", errors="surrogateescape").write(s)
    print("OK[%s]" % rel)

add_include("drivers/kernelsu/supercall/dispatch.c")
add_include("drivers/kernelsu/feature/adb_root.c")
print("ALL_DONE")
