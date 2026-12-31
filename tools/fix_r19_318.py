#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# r19: add 3.18 EXEC_HOOK_V2 adapters (sucompat.c), fix fs/exec.c call site,
#      gate Nova syscall-table-patch path on 3.18 (init.c)
import io, os, shutil

K = "/home/qitian/kernsrc"

def patch(rel, old, new, tag, backup_suffix):
    full = os.path.join(K, rel)
    s = io.open(full, encoding="utf-8", errors="surrogateescape").read()
    cnt = s.count(old)
    if cnt == 0:
        raise SystemExit("MISS[%s]: %r" % (tag, old[:120]))
    if cnt != 1:
        raise SystemExit("DUP[%s]: count=%d" % (tag, cnt))
    shutil.copy2(full, full + backup_suffix)
    s = s.replace(old, new, 1)
    io.open(full, "w", encoding="utf-8", errors="surrogateescape").write(s)
    print("OK[%s]" % tag)

def append(rel, block, tag, backup_suffix):
    full = os.path.join(K, rel)
    s = io.open(full, encoding="utf-8", errors="surrogateescape").read()
    if "ksu_handle_post_execve" in s:
        raise SystemExit("ALREADY_APPLIED[%s]" % tag)
    shutil.copy2(full, full + backup_suffix)
    if not s.endswith("\n"):
        s += "\n"
    s += block
    io.open(full, "w", encoding="utf-8", errors="surrogateescape").write(s)
    print("OK[%s]" % tag)

# ---- 1) sucompat.c: 3.18 adapters for the planted fs call sites ----
SHIM = r'''

#if LINUX_VERSION_CODE < KERNEL_VERSION(4,0,0)
/* __KSU_318_EXEC_HOOK_V2: adapters for the call sites planted in the 3.18 fs
 * tree (fs/exec.c do_execve_common / fs/stat.c vfs_fstatat /
 * fs/open.c SYSCALL_DEFINE3(faccessat)). The pt_regs handlers above serve the
 * syscall-table patch path and are unused on 3.18 (no execveat, native
 * syscall signatures). Here the exec target is kernel-visible
 * (struct filename->name), so redirect su -> KSUD_PATH by rewriting the
 * caller's pointer instead of the pt_regs. For stat/faccessat the caller
 * keeps using the user pointer after we return, so hand it a user-space
 * copy of the ksud path written just below the user stack pointer
 * (userspace_stack_buffer, same trick as the 4.x path). */
int ksu_handle_execve(int *fd, const char **filename_user, void *argv,
                      void *envp, int *flags)
{
    int ret;

    (void)fd; (void)argv; (void)envp; (void)flags;

    if (!filename_user || !*filename_user)
        return 0;
    if (!ksu_is_allow_uid_for_current(current_uid().val))
        return 0;
    if (memcmp(*filename_user, su_path, sizeof(su_path)))
        return 0;

    pr_info("3.18 execve su->ksud!\n");
    ret = escape_with_root_profile();
    if (ret)
        pr_err("escape_with_root_profile failed: %d\n", ret);
    *filename_user = KSUD_PATH;
    return 0;
}

int ksu_handle_post_execve(int *fd, const char *filename, void *argv,
                           void *envp, int *flags, int *retval)
{
    int su_fd;

    (void)fd; (void)argv; (void)envp; (void)flags;

    if (!retval || *retval < 0 || !filename)
        return 0;
    if (memcmp(filename, KSUD_PATH, sizeof(KSUD_PATH)))
        return 0;

    su_fd = ksu_install_su_fd();
    if (su_fd < 0)
        pr_warn("install su session fd failed: %d\n", su_fd);
    return 0;
}

int ksu_handle_stat(int *dfd, const char __user **filename_user, int *flags)
{
    char path[sizeof(su_path) + 1];

    (void)dfd; (void)flags;

    if (!filename_user || !*filename_user)
        return 0;
    if (!ksu_is_allow_uid_for_current(current_uid().val))
        return 0;
    if (strncpy_from_user(path, *filename_user, sizeof(path)) < 0)
        return 0;
    if (memcmp(path, su_path, sizeof(su_path)))
        return 0;

    pr_info("3.18 newfstatat su->ksud!\n");
    *filename_user = ksud_user_path();
    return 0;
}

int ksu_handle_faccessat(int *dfd, const char __user **filename_user,
                         int *mode, int *flags)
{
    char path[sizeof(su_path) + 1];

    (void)dfd; (void)mode; (void)flags;

    if (!filename_user || !*filename_user)
        return 0;
    if (!ksu_is_allow_uid_for_current(current_uid().val))
        return 0;
    if (strncpy_from_user(path, *filename_user, sizeof(path)) < 0)
        return 0;
    if (memcmp(path, su_path, sizeof(su_path)))
        return 0;

    pr_info("3.18 faccessat su->ksud!\n");
    *filename_user = ksud_user_path();
    return 0;
}
#endif
'''
append("drivers/kernelsu/feature/sucompat.c", SHIM, "sucompat_shim318", ".bak_shim318")

# ---- 2) fs/exec.c: pass &filename->name so the hook can rewrite it ----
patch("fs/exec.c",
      "\t\textern int ksu_handle_execve(int *fd, const char *filename,\n"
      "\t\t\tvoid *argv, void *envp, int *flags);",
      "\t\textern int ksu_handle_execve(int *fd, const char **filename_user,\n"
      "\t\t\tvoid *argv, void *envp, int *flags);",
      "fs_exec_decl", ".bak_hookv2")

patch("fs/exec.c",
      "\t\tksu_handle_execve(&ksu_fd, filename->name, &argv, &envp, &ksu_flags);",
      "\t\t/* pass &filename->name so the hook rewrites the exec target\n"
      "\t\t * (su -> /data/adb/ksud) before do_open_exec() consumes it */\n"
      "\t\tksu_handle_execve(&ksu_fd, &filename->name, &argv, &envp, &ksu_flags);",
      "fs_exec_callsite", ".bak_hookv2")

# ---- 3) core/init.c: gate the syscall-table patch path (3.18 syscalls use
#         native arg signatures; Nova's bridge/pt_regs path is 4.17+ flavoured) ----
GATE = "#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,0,0)"

patch("drivers/kernelsu/core/init.c",
      "    ksu_syscall_hook_init();\n\n    ksu_feature_init();",
      GATE + "\n    ksu_syscall_hook_init();\n#endif\n\n    ksu_feature_init();",
      "init_hook_init", ".bak_hookgate")

patch("drivers/kernelsu/core/init.c",
      "        ksu_dynamic_manager_load();\n\n        ksu_syscall_hook_manager_init();",
      "        ksu_dynamic_manager_load();\n\n" + GATE +
      "\n        ksu_syscall_hook_manager_init();\n#endif",
      "init_mgr_late", ".bak_hookgate")

patch("drivers/kernelsu/core/init.c",
      "    } else {\n        ksu_syscall_hook_manager_init();",
      "    } else {\n" + GATE + "\n        ksu_syscall_hook_manager_init();\n#endif",
      "init_mgr_else", ".bak_hookgate")

patch("drivers/kernelsu/core/init.c",
      "    // Phase 1: Stop all hooks first to prevent new callbacks\n    ksu_syscall_hook_manager_exit();",
      "    // Phase 1: Stop all hooks first to prevent new callbacks\n" + GATE +
      "\n    ksu_syscall_hook_manager_exit();\n#endif",
      "init_mgr_exit", ".bak_hookgate")

print("ALL_PATCHES_APPLIED")
