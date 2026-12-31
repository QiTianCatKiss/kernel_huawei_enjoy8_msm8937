#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# r23: reboot.c missing version.h; check_add_overflow cannot carry __must_check
import io, os, shutil

K = "/home/qitian/kernsrc"

def load(rel):
    return io.open(os.path.join(K, rel), encoding="utf-8", errors="surrogateescape").read()

def save(rel, s, suffix=".bak_r23"):
    full = os.path.join(K, rel)
    shutil.copy2(full, full + suffix)
    io.open(full, "w", encoding="utf-8", errors="surrogateescape").write(s)

def patch(rel, old, new, tag):
    s = load(rel)
    cnt = s.count(old)
    if cnt == 0:
        raise SystemExit("MISS[%s]: %r" % (tag, old[:120]))
    if cnt != 1:
        raise SystemExit("DUP[%s]: count=%d" % (tag, cnt))
    save(rel, s.replace(old, new, 1))
    print("OK[%s]" % tag)

# 1) reboot.c needs linux/version.h for KERNEL_VERSION in the preprocessor
s = load("kernel/reboot.c")
if "linux/version.h" not in s:
    idx = s.find("#include")
    if idx < 0:
        raise SystemExit("NO_INCLUDE reboot.c")
    save("kernel/reboot.c", s[:idx] + "#include <linux/version.h>\n" + s[idx:])
    print("OK[reboot_version_include]")
else:
    print("SKIP[reboot_version_include]")

# 2) drop __must_check from check_add_overflow (attribute cannot be applied
#    to a GCC statement expression with gcc-4.9)
patch("drivers/kernelsu/kernel_compat.h",
      "#ifndef check_add_overflow\n"
      "#define check_add_overflow(a, b, d)                                                          \\\n"
      "    __must_check(({                                                                          \\\n"
      "        typeof(*(d)) __ksu_a = (a);                                                          \\",
      "#ifndef check_add_overflow\n"
      "#define check_add_overflow(a, b, d)                                                          \\\n"
      "    ({                                                                                       \\\n"
      "        typeof(*(d)) __ksu_a = (a);                                                          \\",
      "check_add_overflow_nomustcheck")

# 2b) the macro body ended with an extra ')' (statement expression only
#     needs '})' - the stray paren broke every expansion site)
patch("drivers/kernelsu/kernel_compat.h",
      "        __ksu_of;                                                                            \\\n"
      "    }))\n",
      "        __ksu_of;                                                                            \\\n"
      "    })\n",
      "check_add_overflow_paren")

print("ALL_PATCHES_APPLIED")
