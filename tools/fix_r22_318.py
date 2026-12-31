#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# r22: fix remaining vmlinux link errors round 2 (file_wrapper stub header,
#       reboot planted call site, selinux_inode, misc 4.x API shims)
import io, os, shutil

K = "/home/qitian/kernsrc"

def load(rel):
    return io.open(os.path.join(K, rel), encoding="utf-8", errors="surrogateescape").read()

def save(rel, s, suffix):
    full = os.path.join(K, rel)
    shutil.copy2(full, full + suffix)
    io.open(full, "w", encoding="utf-8", errors="surrogateescape").write(s)

def patch(rel, old, new, tag, suffix=".bak_r22"):
    s = load(rel)
    cnt = s.count(old)
    if cnt == 0:
        raise SystemExit("MISS[%s]: %r" % (tag, old[:120]))
    if cnt != 1:
        raise SystemExit("DUP[%s]: count=%d" % (tag, cnt))
    save(rel, s.replace(old, new, 1), suffix)
    print("OK[%s]" % tag)

# ---- 1) file_wrapper.h: 3.18 inline stubs (whole impl is gated out) ----
FWH = '''#ifndef KSU_FILE_WRAPPER_H
#define KSU_FILE_WRAPPER_H

#include <linux/file.h>
#include <linux/fs.h>
#include <linux/version.h>

#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,4,0)

int ksu_install_file_wrapper(int fd);
void ksu_file_wrapper_init(void);

#else /* KSU_318_STUB: file_wrapper.c compiles to an empty object */

static inline int ksu_install_file_wrapper(int fd) { return -EOPNOTSUPP; }
static inline void ksu_file_wrapper_init(void) { }

#endif

#endif // KSU_FILE_WRAPPER_H
'''
save("drivers/kernelsu/infra/file_wrapper.h", FWH, ".bak_r22")
print("OK[file_wrapper_h]")

# ---- 2) kernel/reboot.c: planted call site only needed by legacy KSU ----
patch("kernel/reboot.c",
      "#ifdef CONFIG_KSU\n"
      "\textern int ksu_handle_sys_reboot(int magic1, int magic2, unsigned int cmd,\n"
      "\t\tvoid __user **arg);\n"
      "\tksu_handle_sys_reboot(magic1, magic2, cmd, &arg);\n"
      "#endif",
      "#ifdef CONFIG_KSU\n"
      "#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,0,0)\n"
      "\t/* Nova resolves reboot via kprobe (drivers/kernelsu supercall.c);\n"
      "\t * this planted call site exists only for the legacy KernelSU tree. */\n"
      "\textern int ksu_handle_sys_reboot(int magic1, int magic2, unsigned int cmd,\n"
      "\t\tvoid __user **arg);\n"
      "\tksu_handle_sys_reboot(magic1, magic2, cmd, &arg);\n"
      "#endif\n"
      "#endif",
      "reboot_callsite")

# ---- 3) selinux/inode.c: 3.18 keeps the blob directly in i_security ----
patch("drivers/kernelsu/selinux/inode.c",
      "    return security;\n"
      "#else\n"
      "    return selinux_inode(inode);\n"
      "#endif\n"
      "}",
      "    return security;\n"
      "#elif LINUX_VERSION_CODE >= KERNEL_VERSION(5,10,0)\n"
      "    return selinux_inode(inode);\n"
      "#else\n"
      "    /* __KSU_318: SELinux keeps the blob directly in inode->i_security */\n"
      "    return (struct inode_security_struct *)inode->i_security;\n"
      "#endif\n"
      "}",
      "inode_selinux_inode")

# ---- 4) kernel_compat.h: 5 more shims ----
patch("drivers/kernelsu/kernel_compat.h",
      "/* 4.5+ */\n"
      "#ifndef d_is_reg\n"
      "#define d_is_reg(d) ((d)->d_inode && S_ISREG((d)->d_inode->i_mode))\n"
      "#endif",
      "/* 4.5+ */\n"
      "#ifndef d_is_reg\n"
      "#define d_is_reg(d) ((d)->d_inode && S_ISREG((d)->d_inode->i_mode))\n"
      "#endif\n"
      "\n"
      "/* 4.6+; 3.18 arm64 equivalent is is_compat_task(). */\n"
      "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,6,0)\n"
      "#ifdef CONFIG_COMPAT\n"
      "#include <asm/compat.h>\n"
      "static inline bool in_compat_syscall(void) { return is_compat_task(); }\n"
      "#else\n"
      "static inline bool in_compat_syscall(void) { return false; }\n"
      "#endif\n"
      "#endif\n"
      "\n"
      "/* 4.12+; callers handle NULL, very large buffers may fail on a\n"
      " * kmalloc-only path. */\n"
      "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,12,0)\n"
      "#define kvmalloc(size, flags) kmalloc((size), (flags))\n"
      "#endif\n"
      "\n"
      "/* 4.18+ */\n"
      "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,18,0)\n"
      "#define kvcalloc(n, size, flags) kcalloc((n), (size), (flags))\n"
      "#endif\n"
      "\n"
      "/* kernel.h helper added post-3.18. */\n"
      "#ifndef ALIGN_DOWN\n"
      "#define ALIGN_DOWN(x, a) __ALIGN_KERNEL((x) & ~__ALIGN_MASK(x, (a)), (a))\n"
      "#endif\n"
      "\n"
      "/* 4.9 overflow helpers. GCC 4.9 (this toolchain) has no\n"
      " * __builtin_*_overflow, so detect unsigned wrap manually: for unsigned\n"
      " * types a + b wraps iff the result is smaller than a. All current KSU\n"
      " * call sites use unsigned types. */\n"
      "#ifndef check_add_overflow\n"
      "#define check_add_overflow(a, b, d)                                                          \\\n"
      "    __must_check(({                                                                          \\\n"
      "        typeof(*(d)) __ksu_a = (a);                                                          \\\n"
      "        typeof(*(d)) __ksu_b = (b);                                                          \\\n"
      "        typeof(*(d)) __ksu_r = __ksu_a + __ksu_b;                                            \\\n"
      "        int __ksu_of = (__ksu_r < __ksu_a);                                                  \\\n"
      "        if (!__ksu_of)                                                                       \\\n"
      "            *(d) = __ksu_r;                                                                  \\\n"
      "        __ksu_of;                                                                            \\\n"
      "    }))\n"
      "#endif",
      "compat_round2")

# ---- 5) syscall_hook_manager.c: no priority tracepoints before 4.3 ----
patch("drivers/kernelsu/hook/syscall_hook_manager.c",
      "#if defined(__riscv)\n"
      "#include \"hook/riscv64/syscall_regs.h\"\n"
      "#endif",
      "#if defined(__riscv)\n"
      "#include \"hook/riscv64/syscall_regs.h\"\n"
      "#endif\n"
      "\n"
      "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,3,0)\n"
      "/* __KSU_318: tracepoint priorities landed in 4.3; plain registration. */\n"
      "#define register_trace_prio_sys_enter(fn, data, prio) \\\n"
      "\tregister_trace_sys_enter((fn), (data))\n"
      "#endif",
      "hook_mgr_prio")

print("ALL_PATCHES_APPLIED")
