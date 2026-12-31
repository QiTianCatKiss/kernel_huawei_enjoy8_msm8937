#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# r18 -> r19: kpm.c case label uses static const SUKISU_KPM_VERSION (C89 forbids)
import io, os, shutil

P = "/home/qitian/kernsrc/drivers/kernelsu/extension/kpm.c"
old = (
    "    switch (op) {\n"
    "    case SUKISU_KPM_VERSION:\n"
    "#ifdef CONFIG_KPM\n"
    "        pr_info(\"extension/kpm: forced VERSION probe, KPM is built in (arg=%u)\\n\", arg);\n"
    "#else\n"
    "        pr_warn(\"extension/kpm: forced VERSION probe, KPM is *not* built in (arg=%u)\\n\", arg);\n"
    "#endif\n"
    "        return;\n"
    "    default:\n"
    "        pr_warn(\"extension/kpm: forced op=%u arg=%u not honoured\\n\", op, arg);\n"
    "        return;\n"
    "    }"
)
new = (
    "    /* C89: SUKISU_KPM_VERSION is static const, not an integer constant\n"
    "     * expression, so it cannot be a case label. Use if/else. */\n"
    "    if (op == SUKISU_KPM_VERSION) {\n"
    "#ifdef CONFIG_KPM\n"
    "        pr_info(\"extension/kpm: forced VERSION probe, KPM is built in (arg=%u)\\n\", arg);\n"
    "#else\n"
    "        pr_warn(\"extension/kpm: forced VERSION probe, KPM is *not* built in (arg=%u)\\n\", arg);\n"
    "#endif\n"
    "        return;\n"
    "    } else {\n"
    "        pr_warn(\"extension/kpm: forced op=%u arg=%u not honoured\\n\", op, arg);\n"
    "        return;\n"
    "    }"
)

s = io.open(P, encoding="utf-8", errors="surrogateescape").read()
cnt = s.count(old)
if cnt != 1:
    raise SystemExit("MATCH_COUNT=%d" % cnt)
shutil.copy2(P, P + ".bak_case318")
io.open(P, "w", encoding="utf-8", errors="surrogateescape").write(s.replace(old, new, 1))
print("OK[kpm_case318]")
