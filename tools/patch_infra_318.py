#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Adapt Nova infra modules to 3.18.

  1. linux/overflow.h shim: struct_size() (kernel 4.3+). event_queue only uses
     struct_size(node, payload, len) on a __u8 flexible array -> sizeof(*node)+len.
  2. __poll_t typedef (4.16+) in linux/poll.h -> unsigned int on 3.18.
  3. seccomp_cache.c: 3.18 struct seccomp_filter has NO action cache and is an
     opaque type. The Nova code redefines it to inject `cache` — that would be
     memory corruption on 3.18. Stub both exported funcs to no-op.
  4. file_wrapper.c: 600 lines of fops members absent on 3.18 (iopoll,
     iterate_shared, copy_file_range, remap_file_range, fadvise,
     mmap_supported_flags), __poll_t, REMAP_FILE_DEDUP, incomplete dir contexts.
     Only caller is core/init.c:ksu_file_wrapper_init(). Stub entire file on 3.18
     with an empty ksu_file_wrapper_init().
"""
import io

K = "/home/qitian/kernsrc"

# ------------------------------------------------ 1) linux/overflow.h shim
ov = K + "/include/linux/overflow.h"
io.open(ov, "w", encoding="utf-8").write(
    "#ifndef _LINUX_OVERFLOW_H\n"
    "#define _LINUX_OVERFLOW_H\n"
    "/* __KSU_318: struct_size() landed in 4.3. Minimal compat for 3.18. */\n"
    "#define struct_size(p, member, n) \\\n"
    "    (sizeof(*(p)) + sizeof(*((p)->member)) * (n))\n"
    "#endif\n")
print("[OK] created include/linux/overflow.h shim")

# ------------------------------------------------ 2) __poll_t in poll.h
ph = K + "/include/linux/poll.h"
s = io.open(ph, encoding="utf-8").read()
if "__KSU_318_POLL_T" not in s:
    assert "#endif" in s
    idx = s.rfind("#endif")
    typedef = ("/* __KSU_318_POLL_T: __poll_t is 4.16+, 3.18 poll returns unsigned int */\n"
               "#ifndef __poll_t\n"
               "typedef unsigned int __poll_t;\n"
               "#endif\n\n")
    s = s[:idx] + typedef + s[idx:]
    io.open(ph, "w", encoding="utf-8").write(s)
    print("[OK] added __poll_t typedef to linux/poll.h")
else:
    print("[--] __poll_t typedef already present")

# ------------------------------------------------ 3) seccomp_cache.c stub
sc = K + "/drivers/kernelsu/infra/seccomp_cache.c"
s = io.open(sc, encoding="utf-8").read()
if "__KSU_318_SECCOMP_STUB" not in s:
    # original file starts with #include <linux/version.h>
    marker = "#include <linux/version.h>\n"
    assert s.startswith(marker), repr(s[:40])
    body = s[len(marker):]
    new = (marker +
           "/* __KSU_318_SECCOMP_STUB: 3.18 seccomp_filter is opaque with no\n"
           " * action cache; Nova's cache injection would corrupt memory. */\n"
           "#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,14,0)\n" +
           body +
           "#else\n"
           "struct seccomp_filter;\n"
           "void ksu_seccomp_clear_cache(struct seccomp_filter *filter, int nr) { }\n"
           "void ksu_seccomp_allow_cache(struct seccomp_filter *filter, int nr) { }\n"
           "#endif /* __KSU_318_SECCOMP_STUB */\n")
    io.open(sc, "w", encoding="utf-8").write(new)
    print("[OK] stubbed seccomp_cache.c for 3.18")
else:
    print("[--] seccomp_cache.c already stubbed")

# ------------------------------------------------ 4) file_wrapper.c stub
fw = K + "/drivers/kernelsu/infra/file_wrapper.c"
s = io.open(fw, encoding="utf-8").read()
if "__KSU_318_FILEWRAP_STUB" not in s:
    new = ("#include <linux/version.h>\n"
           "/* __KSU_318_FILEWRAP_STUB: 3.18 file_operations lacks iopoll /\n"
           " * iterate_shared / copy_file_range / remap_file_range / fadvise /\n"
           " * mmap_supported_flags, and __poll_t/REMAP_FILE_DEDUP don't exist.\n"
           " * Only caller is core/init.c:ksu_file_wrapper_init(). No-op on 3.18. */\n"
           "#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,4,0)\n\n" +
           s +
           "\n#else /* __KSU_318_FILEWRAP_STUB */\n"
           "void ksu_file_wrapper_init(void) { }\n"
           "#endif\n")
    io.open(fw, "w", encoding="utf-8").write(new)
    print("[OK] stubbed file_wrapper.c for 3.18")
else:
    print("[--] file_wrapper.c already stubbed")
