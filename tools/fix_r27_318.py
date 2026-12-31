#!/usr/bin/env python3
# fix_r27_318.py -- make SukiSU-Nova manager fd install work on 3.18.
#
# Device dmesg (2026-12-06) proved three independent defects:
#   1. ksu_handle_setresuid is only reached via syscall-hook (>=4.0 gate), so on
#      3.18 nothing ever calls ksu_install_fd() for the manager process.
#   2. reboot magic install is a kprobe on __arm64_sys_reboot; CONFIG_KPROBES is
#      gated off (HUAWEI_KERNEL_DEBUG=n) -> register_kprobe returns -ENOSYS (-38).
#   3. REBOOT_SYMBOL is __arm64_sys_reboot which does not exist on 3.18
#      (System.map has only sys_reboot / SyS_reboot).
#
# This script plants a 3.18-compatible setresuid hook and a direct reboot hook.
import io
import os
import shutil

K = "/home/qitian/kernsrc"
MARK = "__KSU_318_R27"


def patch(rel, old, new, label):
    p = os.path.join(K, rel)
    with io.open(p, "r", encoding="utf-8", errors="surrogateescape") as f:
        s = f.read()
    if MARK in s and old not in s:
        print("SKIP[%s] already applied" % label)
        return True
    if old not in s:
        print("MISS[%s] anchor not found in %s" % (label, rel))
        return False
    bak = p + ".bak_r27"
    if not os.path.exists(bak):
        shutil.copy2(p, bak)
    s = s.replace(old, new, 1)
    with io.open(p, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(s)
    print("OK[%s]" % label)
    return True


ok = True

# ---------------------------------------------------------------- sys.c
# Declare the hook once, just before the first uid syscall.
ok &= patch(
    "kernel/sys.c",
    "SYSCALL_DEFINE2(setreuid, uid_t, ruid, uid_t, euid)",
    "#ifdef CONFIG_KSU\n"
    "/* " + MARK + ": 3.18 has no syscall-table hook route (>=4.0 gated);\n"
    " * plant a direct call so the manager process gets its supercall fd. */\n"
    "extern int ksu_handle_setresuid(uid_t old_uid, uid_t new_uid);\n"
    "#endif\n"
    "\n"
    "SYSCALL_DEFINE2(setreuid, uid_t, ruid, uid_t, euid)",
    "sys.c decl",
)

# Common replacement: commit creds, then notify KSU with (old_uid, new_uid).
WRAP = (
    "#ifdef CONFIG_KSU\n"
    "\t{\n"
    "\t\tuid_t __ksu_old = old->uid.val;\n"
    "\t\tint __ksu_rc = commit_creds(new);\n"
    "\t\tif (!__ksu_rc)\n"
    "\t\t\tksu_handle_setresuid(__ksu_old, current_uid().val);\n"
    "\t\treturn __ksu_rc;\n"
    "\t}\n"
    "#else\n"
    "\treturn commit_creds(new);\n"
    "#endif"
)

# setreuid -- distinguished by the setuid() comment block that follows.
ok &= patch(
    "kernel/sys.c",
    "\treturn commit_creds(new);\n"
    "\n"
    "error:\n"
    "\tabort_creds(new);\n"
    "\treturn retval;\n"
    "}\n"
    "\n"
    "/*\n"
    " * setuid() is implemented like SysV",
    WRAP + "\n"
    "\n"
    "error:\n"
    "\tabort_creds(new);\n"
    "\treturn retval;\n"
    "}\n"
    "\n"
    "/*\n"
    " * setuid() is implemented like SysV",
    "sys.c setreuid",
)

# setuid -- distinguished by checkroot_setuid (not setresuid).
ok &= patch(
    "kernel/sys.c",
    "#ifdef CONFIG_HUAWEI_PROC_CHECK_ROOT\n"
    "\tif (!uid && (checkroot_setuid(old->uid.val)))\n"
    "\t\tgoto error;\n"
    "#endif\n"
    "\n"
    "\treturn commit_creds(new);",
    "#ifdef CONFIG_HUAWEI_PROC_CHECK_ROOT\n"
    "\tif (!uid && (checkroot_setuid(old->uid.val)))\n"
    "\t\tgoto error;\n"
    "#endif\n"
    "\n" + WRAP,
    "sys.c setuid",
)

# setresuid -- distinguished by the getresuid prototype that follows.
ok &= patch(
    "kernel/sys.c",
    "\treturn commit_creds(new);\n"
    "\n"
    "error:\n"
    "\tabort_creds(new);\n"
    "\treturn retval;\n"
    "}\n"
    "\n"
    "SYSCALL_DEFINE3(getresuid,",
    WRAP + "\n"
    "\n"
    "error:\n"
    "\tabort_creds(new);\n"
    "\treturn retval;\n"
    "}\n"
    "\n"
    "SYSCALL_DEFINE3(getresuid,",
    "sys.c setresuid",
)

# ------------------------------------------------------------- reboot.c
# Route the magic install through the planted site on 3.18, and stop the
# real reboot from running when the magic matches.
ok &= patch(
    "kernel/reboot.c",
    "#ifdef CONFIG_KSU\n"
    "#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,0,0)\n"
    "\t/* Nova resolves reboot via kprobe (drivers/kernelsu supercall.c);\n"
    "\t * this planted call site exists only for the legacy KernelSU tree. */\n"
    "\textern int ksu_handle_sys_reboot(int magic1, int magic2, unsigned int cmd,\n"
    "\t\tvoid __user **arg);\n"
    "\tksu_handle_sys_reboot(magic1, magic2, cmd, &arg);\n"
    "#endif\n"
    "#endif",
    "#ifdef CONFIG_KSU\n"
    "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,0,0)\n"
    "\t/* " + MARK + ": CONFIG_KPROBES is gated off (HUAWEI_KERNEL_DEBUG=n), so\n"
    "\t * the Nova kprobe never registers (dmesg: reboot kprobe failed: -38).\n"
    "\t * Route the magic fd install through this planted site instead. */\n"
    "\textern int ksu_handle_sys_reboot(int magic1, int magic2, unsigned int cmd,\n"
    "\t\tvoid __user **arg);\n"
    "\tif (ksu_handle_sys_reboot(magic1, magic2, cmd, &arg))\n"
    "\t\treturn -EINVAL;\n"
    "#else\n"
    "\t/* 4.x+: Nova resolves reboot via kprobe (drivers/kernelsu supercall.c). */\n"
    "#endif\n"
    "#endif",
    "reboot.c",
)

# ---------------------------------------------------------- supercall.c
# Implement ksu_handle_sys_reboot (3.18 substitute for the kprobe handler).
ok &= patch(
    "drivers/kernelsu/supercall/supercall.c",
    "void __init ksu_supercalls_init(void)\n"
    "{",
    "/* " + MARK + ": kprobe path is dead on this tree (CONFIG_KPROBES requires\n"
    " * HUAWEI_KERNEL_DEBUG which is off). kernel/reboot.c calls this instead\n"
    " * to install the supercall fd when userspace issues the magic reboot. */\n"
    "int ksu_handle_sys_reboot(int magic1, int magic2, unsigned int cmd,\n"
    "                          void __user **arg)\n"
    "{\n"
    "    int fd;\n"
    "\n"
    "    (void)cmd;\n"
    "    if (magic1 != (int)KSU_INSTALL_MAGIC1 || magic2 != (int)KSU_INSTALL_MAGIC2)\n"
    "        return 0;\n"
    "\n"
    "    fd = ksu_install_fd();\n"
    "    pr_info(\"[%d] install ksu fd: %d\\n\", current->pid, fd);\n"
    "    if (fd < 0)\n"
    "        return 1;\n"
    "\n"
    "    if (!arg || copy_to_user(*arg, &fd, sizeof(fd))) {\n"
    "        pr_err(\"install ksu fd reply err\\n\");\n"
    "        ksu_close_fd(fd);\n"
    "    }\n"
    "    return 1;\n"
    "}\n"
    "\n"
    "void __init ksu_supercalls_init(void)\n"
    "{",
    "supercall.c reboot hook",
)

# ---------------------------------------------------------------- arch.h
# Point REBOOT_SYMBOL at the name 3.18 actually exports.
ok &= patch(
    "drivers/kernelsu/include/arch.h",
    "#define REBOOT_SYMBOL \"__arm64_sys_reboot\"\n"
    "#define SYS_READ_SYMBOL \"__arm64_sys_read\"\n"
    "#define SYS_EXECVE_SYMBOL \"__arm64_sys_execve\"",
    "/* " + MARK + ": 3.18 exports SyS_reboot/sys_reboot; the __arm64_sys_ prefix\n"
    " * only appears with the 4.17 pt_regs syscall wrappers. */\n"
    "#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,17,0)\n"
    "#define REBOOT_SYMBOL \"__arm64_sys_reboot\"\n"
    "#define SYS_READ_SYMBOL \"__arm64_sys_read\"\n"
    "#define SYS_EXECVE_SYMBOL \"__arm64_sys_execve\"\n"
    "#else\n"
    "#define REBOOT_SYMBOL \"sys_reboot\"\n"
    "#define SYS_READ_SYMBOL \"sys_read\"\n"
    "#define SYS_EXECVE_SYMBOL \"sys_execve\"\n"
    "#endif",
    "arch.h symbol",
)

# -------------------------------------- supercall.c kprobe handler (3.18 args)
# 3.18 sys_reboot(magic1, magic2, cmd, arg) passes args directly in x0-x3,
# not a pt_regs pointer -- PT_REAL_REGS would dereference 0xDEADBEEF.
ok &= patch(
    "drivers/kernelsu/supercall/supercall.c",
    "static int reboot_handler_pre(struct kprobe *p, struct pt_regs *regs)\n"
    "{\n"
    "    struct pt_regs *real_regs = PT_REAL_REGS(regs);\n"
    "    int magic1 = (int)PT_REGS_SYSCALL_PARM1(real_regs);\n"
    "    int magic2 = (int)PT_REGS_PARM2(real_regs);\n"
    "\n"
    "    if (magic1 == KSU_INSTALL_MAGIC1 && magic2 == KSU_INSTALL_MAGIC2) {\n"
    "        struct ksu_install_fd_tw *tw;\n"
    "        unsigned long arg4 = (unsigned long)PT_REGS_SYSCALL_PARM4(real_regs);",
    "static int reboot_handler_pre(struct kprobe *p, struct pt_regs *regs)\n"
    "{\n"
    "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,4,0)\n"
    "    /* " + MARK + ": 3.18 sys_reboot takes real C args in x0-x3, so read them\n"
    "     * straight off the kprobe regs instead of PT_REAL_REGS. */\n"
    "    int magic1 = (int)PT_REGS_PARM1(regs);\n"
    "    int magic2 = (int)PT_REGS_PARM2(regs);\n"
    "#else\n"
    "    struct pt_regs *real_regs = PT_REAL_REGS(regs);\n"
    "    int magic1 = (int)PT_REGS_SYSCALL_PARM1(real_regs);\n"
    "    int magic2 = (int)PT_REGS_PARM2(real_regs);\n"
    "#endif\n"
    "\n"
    "    if (magic1 == (int)KSU_INSTALL_MAGIC1 && magic2 == (int)KSU_INSTALL_MAGIC2) {\n"
    "        struct ksu_install_fd_tw *tw;\n"
    "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,4,0)\n"
    "        unsigned long arg4 = (unsigned long)PT_REGS_SYSCALL_PARM4(regs);\n"
    "#else\n"
    "        unsigned long arg4 = (unsigned long)PT_REGS_SYSCALL_PARM4(real_regs);\n"
    "#endif",
    "supercall.c kprobe args",
)

# ------------------------------------------------- mkv12feat.sh stale assert
mk = "/mnt/e/111/upstream/kh8/tools/mkv12feat.sh"
if os.path.exists(mk):
    with io.open(mk, "r", encoding="utf-8", errors="surrogateescape") as f:
        s = f.read()
    if "assert_yes CGROUP_SCHEDTUNE" in s:
        s = s.replace(
            "assert_yes CGROUP_SCHEDTUNE",
            "# " + MARK + ": CGROUP_SCHEDTUNE withdrawn (no EAS sge/sd_ea on QHMP)\n# assert_yes CGROUP_SCHEDTUNE",
            1,
        )
        with io.open(mk, "w", encoding="utf-8", errors="surrogateescape") as f:
            f.write(s)
        print("OK[mkv12feat.sh assert]")
    else:
        print("SKIP[mkv12feat.sh assert] already gone")

print("RESULT:", "ALL OK" if ok else "SOME PATCHES MISSED")
