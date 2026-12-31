#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# r17 -> r18: same static_key .key pattern in shell_su_adb_only.c and selinux_hide.c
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

def gate_en318(name):
    return ("#if LINUX_VERSION_CODE < KERNEL_VERSION(4,0,0)\n"
            "        static_key_enable(&%s);\n"
            "#else\n"
            "        static_key_enable(&%s.key);\n"
            "#endif") % (name, name)

def gate_dis318(name):
    return ("#if LINUX_VERSION_CODE < KERNEL_VERSION(4,0,0)\n"
            "        static_key_disable(&%s);\n"
            "#else\n"
            "        static_key_disable(&%s.key);\n"
            "#endif") % (name, name)

# 1) shell_su_adb_only.c feature_set
patch("drivers/kernelsu/feature/shell_su_adb_only.c",
      "    if (enable) {\n"
      "        static_key_enable(&ksu_shell_su_adb_only.key);\n"
      "    } else {\n"
      "        static_key_disable(&ksu_shell_su_adb_only.key);\n"
      "    }",
      "    if (enable) {\n"
      + gate_en318("ksu_shell_su_adb_only") + "\n"
      "    } else {\n"
      + gate_dis318("ksu_shell_su_adb_only") + "\n"
      "    }",
      "shell_adb_only_key", ".bak_key318", add_version=True)

# 2) selinux_hide.c handle_second_stage (8-space indent, inside if)
patch("drivers/kernelsu/feature/selinux_hide.c",
      "    if (fake_status) {\n"
      "        static_key_disable(&fake_status_initialize_key.key);\n"
      "    } else {",
      "    if (fake_status) {\n"
      + gate_dis318("fake_status_initialize_key") + "\n"
      "    } else {",
      "selinux_hide_second_stage", ".bak_key318a", add_version=True)

# 3) selinux_hide.c handle_post_fs_data (4-space indent, bare statement)
patch("drivers/kernelsu/feature/selinux_hide.c",
      "    static_key_disable(&fake_status_initialize_key.key);\n"
      "    if (!fake_status) {",
      "#if LINUX_VERSION_CODE < KERNEL_VERSION(4,0,0)\n"
      "    static_key_disable(&fake_status_initialize_key);\n"
      "#else\n"
      "    static_key_disable(&fake_status_initialize_key.key);\n"
      "#endif\n"
      "    if (!fake_status) {",
      "selinux_hide_postfsdata", ".bak_key318b")

# 4) selinux_hide.c init else-branch enable
patch("drivers/kernelsu/feature/selinux_hide.c",
      "    } else {\n"
      "        static_key_enable(&fake_status_initialize_key.key);\n"
      "    }",
      "    } else {\n"
      + gate_en318("fake_status_initialize_key") + "\n"
      "    }",
      "selinux_hide_init", ".bak_key318c")

print("ALL_PATCHES_APPLIED")
