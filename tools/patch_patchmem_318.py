#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Adapt Nova's kernel text-patch infra (hook/arm64/patch_memory.c) to 3.18 arm64.

3.18 vs 4.9 differences:
  1. #include "asm-generic/fixmap.h" -> enum constants (__end_of_fixed_addresses,
     FIXADDR_START, FIX_TEXT_POKE0) live in the ARCH header asm/fixmap.h which
     itself includes asm-generic/fixmap.h. Include the arch header.
  2. 3.18 arm64 has 4-level paging: pud_offset(pgd_t *, addr) takes pgd directly.
     No p4d_t / p4d_offset / P4D_MASK. Guard the p4d walk with version check.
  3. copy_to_kernel_nofault() is 4.16+; 3.18 uses probe_kernel_write()
     (returns 0 / -EFAULT, same semantics).
"""
import io

p = "/home/qitian/kernsrc/drivers/kernelsu/hook/arm64/patch_memory.c"
s = io.open(p, encoding="utf-8").read()

# 1) fixmap header
old = '#include "asm-generic/fixmap.h"'
new = ('#include <asm/fixmap.h> /* __KSU_318: arch header defines '
       'FIX_TEXT_POKE0/__end_of_fixed_addresses/FIXADDR_START and includes asm-generic */')
assert s.count(old) == 1, "fixmap include count=%d" % s.count(old)
s = s.replace(old, new)

# 2a) p4d declaration
old = """    pgd_t *pgd;
    p4d_t *p4d;
    pud_t *pud;"""
new = """    pgd_t *pgd;
#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,11,0)
    p4d_t *p4d;
#endif
    pud_t *pud;"""
assert s.count(old) == 1, "p4d decl count=%d" % s.count(old)
s = s.replace(old, new)

# 2b) p4d walk block
old = """    p4d = p4d_offset(pgd, addr);
    if (p4d_none(*p4d) || p4d_bad(*p4d))
        goto fail;
#if defined(p4d_leaf)
    if (p4d_leaf(*p4d)) {
        return __p4d_to_phys(*p4d) + ((addr & ~P4D_MASK));
    }
#endif

    pud = pud_offset(p4d, addr);"""
new = """#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,11,0)
    p4d = p4d_offset(pgd, addr);
    if (p4d_none(*p4d) || p4d_bad(*p4d))
        goto fail;
#if defined(p4d_leaf)
    if (p4d_leaf(*p4d)) {
        return __p4d_to_phys(*p4d) + ((addr & ~P4D_MASK));
    }
#endif

    pud = pud_offset(p4d, addr);
#else
    /* __KSU_318: 4-level paging, pud_offset() takes pgd directly */
    pud = pud_offset(pgd, addr);
#endif"""
assert s.count(old) == 1, "p4d walk count=%d" % s.count(old)
s = s.replace(old, new)

# 3) copy_to_kernel_nofault -> probe_kernel_write
old = "    ret = (int)copy_to_kernel_nofault(map, src, len);"
new = """#if LINUX_VERSION_CODE >= KERNEL_VERSION(4,16,0)
    ret = (int)copy_to_kernel_nofault(map, src, len);
#else
    /* __KSU_318: copy_to_kernel_nofault is 4.16+, use probe_kernel_write */
    ret = (int)probe_kernel_write(map, src, len);
#endif"""
assert s.count(old) == 1, "copy_to_kernel_nofault count=%d" % s.count(old)
s = s.replace(old, new)

io.open(p, "w", encoding="utf-8").write(s)
print("[OK] patched hook/arm64/patch_memory.c")
