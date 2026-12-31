#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
3.18 arm64 compat for SukiSU-Nova 3.0.0 execveat usage.

3.18's asm-generic syscall table has only __NR_syscalls=281 entries;
execveat (435) does not exist. Nova's sucompat:
  * sucompat.c calls ksu_syscall_table[__NR_execveat]  -> compile error + OOB
  * syscall_hook_manager.c registers __NR_execveat hook -> dispatcher OOB

Fix:
  * sucompat.c: emulate execveat(fd,"",argv,envp,AT_EMPTY_PATH) via
    do_execve(getname_kernel("/proc/self/fd/<fd>"), argv, envp).
    3.18 do_execve() takes 3 args (no regs); do_execve_common putname()s.
  * syscall_hook_manager.c: guard execveat register/unregister with
    #if LINUX_VERSION_CODE >= KERNEL_VERSION(3,19,0).
"""
import io

KSU = "/home/qitian/kernsrc/drivers/kernelsu"

# ---------------------------------------------------------------- sucompat.c
p = KSU + "/feature/sucompat.c"
s = io.open(p, encoding="utf-8").read()

old_call = "    ret = ksu_syscall_table[__NR_execveat](regs);"
new_call = """#if LINUX_VERSION_CODE >= KERNEL_VERSION(3,19,0)
    ret = ksu_syscall_table[__NR_execveat](regs);
#else
    /* __KSU_318_EXECVEAT_COMPAT: 3.18 arm64 has no execveat syscall
     * (__NR_syscalls = 281). Emulate execveat(fd, "", argv, envp,
     * AT_EMPTY_PATH) by exec'ing /proc/self/fd/<tmp_fd>, which resolves
     * to the same O_PATH file. 3.18 do_execve() takes 3 args and
     * do_execve_common() already putname()s the filename. */
    {
        char fd_path[64];
        struct filename *exe_name;
        snprintf(fd_path, sizeof(fd_path), "/proc/self/fd/%d", tmp_fd);
        exe_name = getname_kernel(fd_path);
        if (IS_ERR(exe_name)) {
            ret = PTR_ERR(exe_name);
        } else {
            ret = do_execve(exe_name, argv_user,
                            (const char __user *const __user *)envp);
        }
    }
#endif"""
assert s.count(old_call) == 1, "sucompat call count=%d" % s.count(old_call)
s = s.replace(old_call, new_call)

# snprintf / do_execve need explicit headers on 3.18
old_inc = "#include <linux/version.h>\n#include <linux/sched/task_stack.h>"
new_inc = ("#include <linux/version.h>\n#include <linux/kernel.h>\n"
           "#include <linux/sched.h>\n#include <linux/sched/task_stack.h>")
assert s.count(old_inc) == 1, "sucompat include anchor count=%d" % s.count(old_inc)
s = s.replace(old_inc, new_inc)

io.open(p, "w", encoding="utf-8").write(s)
print("[OK] patched sucompat.c")

# ------------------------------------------------------- syscall_hook_manager.c
p2 = KSU + "/hook/syscall_hook_manager.c"
s2 = io.open(p2, encoding="utf-8").read()

targets = [
    "    ksu_register_syscall_hook(__NR_execveat, ksu_hook_execveat);",
    "    ksu_unregister_syscall_hook(__NR_execveat);",
]
guard_open = "#if LINUX_VERSION_CODE >= KERNEL_VERSION(3,19,0)\n"
guard_close = "\n#endif /* __KSU_318_EXECVEAT_COMPAT: no execveat in 3.18 */"
for line in targets:
    assert s2.count(line) == 1, "hook_manager line count=%d for %r" % (s2.count(line), line)
    s2 = s2.replace(line, guard_open + line + guard_close)

io.open(p2, "w", encoding="utf-8").write(s2)
print("[OK] patched syscall_hook_manager.c")
