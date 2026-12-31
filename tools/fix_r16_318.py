#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# r16 -> r17: fix TWA_RESUME (supercall.c) and static_key .key/enable API (adb_root.c)
import io, os, shutil

K = "/home/qitian/kernsrc"

def ensure_version_include(s):
    if "linux/version.h" in s:
        return s
    idx = s.find("#include")
    if idx < 0:
        raise SystemExit("NO_INCLUDE")
    return s[:idx] + "#include <linux/version.h>\n" + s[idx:]

def patch(rel, old, new, tag, backup_suffix, add_version=False):
    full = os.path.join(K, rel)
    s = io.open(full, encoding="utf-8", errors="surrogateescape").read()
    if add_version:
        s2 = ensure_version_include(s)
        if s2 != s:
            shutil.copy2(full, full + ".bak_ver")
            io.open(full, "w", encoding="utf-8", errors="surrogateescape").write(s2)
            s = s2
            print("OK[%s:version_include]" % tag)
    cnt = s.count(old)
    if cnt == 0:
        raise SystemExit("MISS[%s]: %r" % (tag, old[:100]))
    if cnt != 1:
        raise SystemExit("DUP[%s]: count=%d" % (tag, cnt))
    shutil.copy2(full, full + backup_suffix)
    s = s.replace(old, new, 1)
    io.open(full, "w", encoding="utf-8", errors="surrogateescape").write(s)
    print("OK[%s]" % tag)

# 1) jump_label.h: add 3.18 equivalents of the 4.x static_key_enable/disable API
#    placed INSIDE the header guard so they are defined exactly once.
patch(
    "include/linux/jump_label.h",
    "static inline bool static_key_enabled(struct static_key *key)\n"
    "{\n"
    "\treturn static_key_count(key) > 0;\n"
    "}\n"
    "\n"
    "#endif\t/* _LINUX_JUMP_LABEL_H */",
    "static inline bool static_key_enabled(struct static_key *key)\n"
    "{\n"
    "\treturn static_key_count(key) > 0;\n"
    "}\n"
    "\n"
    "/* __KSU_318_STATIC_KEY_SHIM: 4.x renamed slow_inc/dec -> enable/disable */\n"
    "static inline void static_key_enable(struct static_key *key)\n"
    "{\n"
    "\tif (!static_key_enabled(key))\n"
    "\t\tstatic_key_slow_inc(key);\n"
    "}\n"
    "\n"
    "static inline void static_key_disable(struct static_key *key)\n"
    "{\n"
    "\tif (static_key_enabled(key))\n"
    "\t\tstatic_key_slow_dec(key);\n"
    "}\n"
    "\n"
    "#endif\t/* _LINUX_JUMP_LABEL_H */",
    "jump_label_enable_api", ".bak_before_enableapi")

# 2) supercall.c: TWA_RESUME -> true on 3.18
patch(
    "drivers/kernelsu/supercall/supercall.c",
    "        if (task_work_add(current, &tw->cb, TWA_RESUME)) {",
    "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,4,0)\n"
    "        if (task_work_add(current, &tw->cb, true)) {\n"
    "#else\n"
    "        if (task_work_add(current, &tw->cb, TWA_RESUME)) {\n"
    "#endif",
    "supercall_twa", ".bak_twa318", add_version=True)

# 3) adb_root.c: 3.18 struct static_key has no .key; pass the key itself
patch(
    "drivers/kernelsu/feature/adb_root.c",
    "    if (enable) {\n"
    "        static_key_enable(&ksu_adb_root.key);\n"
    "    } else {\n"
    "        static_key_disable(&ksu_adb_root.key);\n"
    "    }",
    "    if (enable) {\n"
    "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,0,0)\n"
    "        static_key_enable(&ksu_adb_root);\n"
    "#else\n"
    "        static_key_enable(&ksu_adb_root.key);\n"
    "#endif\n"
    "    } else {\n"
    "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,0,0)\n"
    "        static_key_disable(&ksu_adb_root);\n"
    "#else\n"
    "        static_key_disable(&ksu_adb_root.key);\n"
    "#endif\n"
    "    }",
    "adb_root_key", ".bak_key318", add_version=True)

print("ALL_PATCHES_APPLIED")
