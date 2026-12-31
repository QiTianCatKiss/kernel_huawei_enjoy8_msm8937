#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# r20: fix all remaining vmlinux link errors for 3.18 (V12feat)
import io, os, shutil

K = "/home/qitian/kernsrc"

def load(rel):
    return io.open(os.path.join(K, rel), encoding="utf-8", errors="surrogateescape").read()

def save(rel, s, suffix):
    full = os.path.join(K, rel)
    shutil.copy2(full, full + suffix)
    io.open(full, "w", encoding="utf-8", errors="surrogateescape").write(s)

def patch(rel, old, new, tag, suffix=".bak_r20"):
    s = load(rel)
    cnt = s.count(old)
    if cnt == 0:
        raise SystemExit("MISS[%s]: %r" % (tag, old[:120]))
    if cnt != 1:
        raise SystemExit("DUP[%s]: count=%d" % (tag, cnt))
    save(rel, s.replace(old, new, 1), suffix)
    print("OK[%s]" % tag)

def add_include_before_first(rel, inc_line, tag):
    s = load(rel)
    if "kernel_compat.h" in s:
        print("SKIP[%s] (already)" % tag)
        return
    idx = s.find("#include")
    if idx < 0:
        raise SystemExit("NO_INCLUDE[%s]" % tag)
    save(rel, s[:idx] + inc_line + s[idx:], ".bak_r20")
    print("OK[%s]" % tag)

# ---- A) jump_label.h: 4.x static_branch API on 3.18 (inside guard) ----
patch("include/linux/jump_label.h",
      "static inline void static_key_disable(struct static_key *key)\n"
      "{\n"
      "\tif (static_key_enabled(key))\n"
      "\t\tstatic_key_slow_dec(key);\n"
      "}\n"
      "\n"
      "#endif\t/* _LINUX_JUMP_LABEL_H */",
      "static inline void static_key_disable(struct static_key *key)\n"
      "{\n"
      "\tif (static_key_enabled(key))\n"
      "\t\tstatic_key_slow_dec(key);\n"
      "}\n"
      "\n"
      "/* __KSU_318_STATIC_KEY_SHIM: 4.x static_branch API names on 3.18.\n"
      " * Callers pass the DEFINE_STATIC_KEY_FALSE object itself (no .key). */\n"
      "#define static_branch_unlikely(x) unlikely(static_key_enabled(x))\n"
      "#define static_branch_likely(x) likely(static_key_enabled(x))\n"
      "#define static_branch_enable(x) static_key_enable(x)\n"
      "#define static_branch_disable(x) static_key_disable(x)\n"
      "\n"
      "#endif\t/* _LINUX_JUMP_LABEL_H */",
      "jl_static_branch")

# ---- B) util.h: ksu_close_fd -> native sys_close on 3.18 ----
patch("drivers/kernelsu/include/util.h",
      "#define ksu_close_fd(fd) ({ ksyscall(close, fd); })",
      "#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,17,0)\n"
      "#define ksu_close_fd(fd) ({ ksyscall(close, fd); })\n"
      "#else\n"
      "/* __KSU_318: native sys_close(unsigned int); prototype comes from\n"
      " * linux/syscalls.h included above. */\n"
      "#define ksu_close_fd(fd) ((long)sys_close((unsigned int)(fd)))\n"
      "#endif",
      "util_close_fd")

# ---- C) kernel_compat.h: full rewrite with 3.18 shims ----
COMPAT = '''#ifndef __KSU_H_KERNEL_COMPAT
#define __KSU_H_KERNEL_COMPAT

#include <linux/fs.h>
#include <linux/version.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/preempt.h>
#include <linux/uaccess.h>
#include <linux/dcache.h>
#include <linux/seq_file.h>

#if LINUX_VERSION_CODE < KERNEL_VERSION(5,10,0)
/* __KSU_318: 5.x nofault uaccess helpers. On 3.18 arm64 strncpy_from_user
 * and the inatomic copies are pure asm (no sleeping), so they are safe
 * under pagefault_disable(). */
static inline long strncpy_from_user_nofault(char *dst, const void __user *src,
                                             size_t len)
{
    long ret;
    pagefault_disable();
    ret = strncpy_from_user(dst, src, len);
    pagefault_enable();
    return ret;
}

static inline long copy_from_user_nofault(void *dst, const void __user *src,
                                          size_t len)
{
    long ret;
    pagefault_disable();
    ret = __copy_from_user_inatomic(dst, src, len);
    pagefault_enable();
    return ret ? -EFAULT : 0;
}

static inline long copy_to_user_nofault(void __user *dst, const void *src,
                                        size_t len)
{
    long ret;
    pagefault_disable();
    ret = __copy_to_user_inatomic(dst, src, len);
    pagefault_enable();
    return ret ? -EFAULT : 0;
}
#endif

/* arm64 Top-Byte-Ignore tagging (5.4+); identity on 3.18. */
#ifndef untagged_addr
#define untagged_addr(addr) ((unsigned long)(addr))
#endif

/* 4.12+ */
#ifndef kvmalloc_array
#define kvmalloc_array(n, size, flags) kmalloc_array((n), (size), (flags))
#endif

/* 4.19+; strscpy exists since 4.3 and is backported here. */
#ifndef strscpy_pad
#define strscpy_pad(d, s, n) strscpy((d), (s), (n))
#endif

/* 4.3+ */
#ifndef seq_has_overflowed
#define seq_has_overflowed(m) ((m)->count >= (m)->size)
#endif

/* 4.5+ */
#ifndef d_is_reg
#define d_is_reg(d) ((d)->d_inode && S_ISREG((d)->d_inode->i_mode))
#endif

/*
 * ksu_copy_from_user_retry
 * try nofault copy first, if it fails, try with plain
 * paramters are the same as copy_from_user
 * 0 = success
 */
static long ksu_copy_from_user_retry(void *to, const void __user *from,
                                     unsigned long count)
{
    long ret = copy_from_user_nofault(to, from, count);
    if (likely(!ret))
        return ret;

    // we faulted! fallback to slow path
    return copy_from_user(to, from, count);
}

#endif
'''
save("drivers/kernelsu/kernel_compat.h", COMPAT, ".bak_r20")
print("OK[kernel_compat_rewrite]")

# ---- D) patch_memory.c: arm64 4.7 pte/icache helpers ----
patch("drivers/kernelsu/hook/arm64/patch_memory.c",
      "#include <asm/fixmap.h> /* __KSU_318: arch header defines FIX_TEXT_POKE0/__end_of_fixed_addresses/FIXADDR_START and includes asm-generic */",
      "#include <asm/fixmap.h> /* __KSU_318: arch header defines FIX_TEXT_POKE0/__end_of_fixed_addresses/FIXADDR_START and includes asm-generic */\n"
      "\n"
      "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,7,0)\n"
      "/* __KSU_318: arm64 4.7 added/renamed these helpers */\n"
      "#ifndef __pte_to_phys\n"
      "#define __pte_to_phys(pte) (pte_val(pte) & PHYS_MASK)\n"
      "#endif\n"
      "#ifndef __flush_icache_range\n"
      "#define __flush_icache_range(s, e) flush_icache_range((s), (e))\n"
      "#endif\n"
      "#endif",
      "patch_mem_helpers")

# ---- E) include kernel_compat.h into consumers ----
INC = '#include "kernel_compat.h"\n'
for rel, tag in [
    ("drivers/kernelsu/feature/sucompat.c", "inc_sucompat"),
    ("drivers/kernelsu/runtime/ksud_integration.c", "inc_ksud_int"),
    ("drivers/kernelsu/runtime/boot_event.c", "inc_boot_event"),
    ("drivers/kernelsu/sulog/event.c", "inc_sulog"),
    ("drivers/kernelsu/hook/syscall_event_bridge.c", "inc_bridge"),
    ("drivers/kernelsu/feature/mount_hide.c", "inc_mount_hide"),
    ("drivers/kernelsu/infra/symbol_resolver.c", "inc_resolver"),
    ("drivers/kernelsu/policy/allowlist.c", "inc_allowlist"),
]:
    add_include_before_first(rel, INC, tag)

# ---- F) kernel_umount.c: path_umount -> sys_umount on 3.18 ----
patch("drivers/kernelsu/feature/kernel_umount.c",
      "#include <linux/types.h>",
      "#include <linux/types.h>\n"
      "#include <linux/syscalls.h>\n"
      "#include <asm/uaccess.h>",
      "umount_includes")

patch("drivers/kernelsu/feature/kernel_umount.c",
      "extern int path_umount(struct path *path, int flags);\n"
      "\n"
      "static void ksu_umount_mnt(const char *mnt, struct path *path, int flags)\n"
      "{\n"
      "    int err = path_umount(path, flags);\n"
      "    if (err) {\n"
      "        pr_info(\"umount %s failed: %d\\n\", mnt, err);\n"
      "    }\n"
      "}",
      "#if LINUX_VERSION_CODE >= KERNEL_VERSION(5,11,0)\n"
      "extern int path_umount(struct path *path, int flags);\n"
      "#endif\n"
      "\n"
      "static void ksu_umount_mnt(const char *mnt, struct path *path, int flags)\n"
      "{\n"
      "#if LINUX_VERSION_CODE >= KERNEL_VERSION(5,11,0)\n"
      "    int err = path_umount(path, flags);\n"
      "#else\n"
      "    /* __KSU_318: no path_umount(); call sys_umount() on the path string\n"
      "     * under KERNEL_DS (the mount points passed here are kernel strings). */\n"
      "    int err;\n"
      "    mm_segment_t old_fs = get_fs();\n"
      "\n"
      "    (void)path;\n"
      "    set_fs(KERNEL_DS);\n"
      "    err = sys_umount((const char __user *)mnt, flags);\n"
      "    set_fs(old_fs);\n"
      "#endif\n"
      "    if (err) {\n"
      "        pr_info(\"umount %s failed: %d\\n\", mnt, err);\n"
      "    }\n"
      "}",
      "umount_318")

# ---- G) app_profile.c: groups_sort gate + disable_seccomp 3.18 path ----
patch("drivers/kernelsu/policy/app_profile.c",
      "    groups_sort(group_info);\n"
      "    set_groups(cred, group_info);",
      "#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,0,0)\n"
      "    groups_sort(group_info);\n"
      "#else\n"
      "    /* __KSU_318: set_groups() sorts internally (groups_sort is static) */\n"
      "#endif\n"
      "    set_groups(cred, group_info);",
      "app_profile_groupsort")

patch("drivers/kernelsu/policy/app_profile.c",
      "static void disable_seccomp(void)\n"
      "{\n"
      "    struct task_struct *fake;",
      "static void disable_seccomp(void)\n"
      "{\n"
      "#if LINUX_VERSION_CODE < KERNEL_VERSION(5,11,0)\n"
      "    /* __KSU_318: no seccomp_filter_release(); keep the filter attached\n"
      "     * to current so exit_seccomp() frees it normally. Just drop\n"
      "     * TIF_SECCOMP and clear mode. */\n"
      "    spin_lock_irq(&current->sighand->siglock);\n"
      "    clear_thread_flag(TIF_SECCOMP);\n"
      "    current->seccomp.mode = 0;\n"
      "    spin_unlock_irq(&current->sighand->siglock);\n"
      "    return;\n"
      "#else\n"
      "    struct task_struct *fake;",
      "app_profile_seccomp_a")

patch("drivers/kernelsu/policy/app_profile.c",
      "    seccomp_filter_release(fake);\n"
      "    kfree(fake);\n"
      "}",
      "    seccomp_filter_release(fake);\n"
      "    kfree(fake);\n"
      "#endif\n"
      "}",
      "app_profile_seccomp_b")

# ---- H) boot_event.c: ext4_unregister_sysfs gate ----
patch("drivers/kernelsu/runtime/boot_event.c",
      "extern void ext4_unregister_sysfs(struct super_block *sb);",
      "#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,10,0)\n"
      "extern void ext4_unregister_sysfs(struct super_block *sb);\n"
      "#endif",
      "boot_event_decl")

patch("drivers/kernelsu/runtime/boot_event.c",
      "    ext4_unregister_sysfs(path.dentry->d_inode->i_sb);\n"
      "    path_put(&path);",
      "#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,10,0)\n"
      "    ext4_unregister_sysfs(path.dentry->d_inode->i_sb);\n"
      "#else\n"
      "    /* __KSU_318: ext4 sysfs teardown helper does not exist yet */\n"
      "#endif\n"
      "    path_put(&path);",
      "boot_event_call")

# ---- I) selinux_hide.h / lsm_hook.h: broken guard/#else structure ----
patch("drivers/kernelsu/feature/selinux_hide.h",
      "void ksu_selinux_hide_handle_post_fs_data();\n"
      "\n"
      "#endif\n"
      "\n"
      "#else /* 3.18: selinux_hide relies on LSM hooks -> no-op */",
      "void ksu_selinux_hide_handle_post_fs_data();\n"
      "\n"
      "#else /* 3.18: selinux_hide relies on LSM hooks -> no-op */",
      "selinux_hide_h_fix")

tail = load("drivers/kernelsu/feature/selinux_hide.h")
if not tail.rstrip().endswith("#endif /* KSU_318_STUB */"):
    raise SystemExit("UNEXPECTED selinux_hide.h tail")
save("drivers/kernelsu/feature/selinux_hide.h",
     tail.rstrip() + "\n\n#endif /* include guard */\n", ".bak_r20")
print("OK[selinux_hide_h_guard]")

patch("drivers/kernelsu/hook/lsm_hook.h",
      "void ksu_lsm_hook_exit(void);\n"
      "\n"
      "#endif\n"
      "\n"
      "#else /* 3.18: no LSM hooks framework */",
      "void ksu_lsm_hook_exit(void);\n"
      "\n"
      "#else /* 3.18: no LSM hooks framework */",
      "lsm_hook_h_fix")

tail = load("drivers/kernelsu/hook/lsm_hook.h")
if not tail.rstrip().endswith("#endif /* KSU_318_STUB */"):
    raise SystemExit("UNEXPECTED lsm_hook.h tail")
save("drivers/kernelsu/hook/lsm_hook.h",
     tail.rstrip() + "\n\n#endif /* include guard */\n", ".bak_r20")
print("OK[lsm_hook_h_guard]")

# ---- J) sched Makefile: build tune.o when CGROUP_SCHEDTUNE=y ----
patch("kernel/sched/Makefile",
      "obj-$(CONFIG_SCHED_CORE_CTL) += core_ctl.o",
      "obj-$(CONFIG_SCHED_CORE_CTL) += core_ctl.o\n"
      "obj-$(CONFIG_CGROUP_SCHEDTUNE) += tune.o",
      "sched_tune")

print("ALL_PATCHES_APPLIED")
