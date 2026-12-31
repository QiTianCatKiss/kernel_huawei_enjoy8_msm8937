#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import io, shutil

p = "/home/qitian/kernsrc/drivers/kernelsu/kernel_compat.h"
s = io.open(p, encoding="utf-8", errors="surrogateescape").read()

# locate the check_add_overflow macro tail: a statement-expression close
# followed by the stray extra ')'
old = "__ksu_of;"
idx = s.find(old)
if idx < 0:
    raise SystemExit("no __ksu_of found")
tail_start = s.find("    }))", idx)
if tail_start < 0:
    raise SystemExit("no })) found after __ksu_of")
end = tail_start + len("    }))")
tail = s[tail_start:end]
fixed = tail.replace("}))", "})")
print("before: %r" % tail)
print("after : %r" % fixed)
shutil.copy2(p, p + ".bak_paren")
s = s[:tail_start] + fixed + s[end:]
io.open(p, "w", encoding="utf-8", errors="surrogateescape").write(s)
print("OK[paren]")
