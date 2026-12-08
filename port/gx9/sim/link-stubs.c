/* link-stubs.c -- the linker's needs for memmode-test, and nothing else.
 *
 * memmode-test links the whole patched src/fw.c object, because that is where the function under
 * test lives: `memmode_live()` is `static` and `p_arena_free()` is its only public door.  fw.c
 * refers to the rest of NOVA (menu/pages/gfx/disp/native/theme2/hud/...), to the camera linker
 * script's section symbols (__bss_start ...), and to the trampoline labels from src/tramp.S and
 * src/disp.c.  None of them is reachable from p_arena_free():
 *
 *     p_arena_free -> memmode_live -> p_peek32   (all inside fw.c)
 *                  -> st_recording -> p_peek8    (inline in src/gx80_state.h, p_peek8 in fw.c)
 *
 * but the linker still wants one definition per referenced symbol.
 *
 * So: one definition per missing symbol, each aborting loudly with its own name.  If a future
 * change ever makes the tested path call one of these, this test cannot silently pass on a fake
 * return value -- it dies with "CALLED".  That is why they abort instead of returning 0.
 *
 * `void f(void)` is fine even where the real prototype returns int/u32 or is a data object: C
 * symbols are untyped at link time, and nothing here is ever executed on the tested path.
 *
 * The list was produced from the linker's own undefined-symbol report (three rounds), not guessed.
 */
#include <stdio.h>
#include <stdlib.h>

static void stub_called(const char *n)
{
    fprintf(stderr, "link-stubs: %s() was CALLED -- memmode-test only expects the p_arena_free path\n", n);
    fflush(stderr);
    abort();
}

#define STUB(n) void n(void) { stub_called(#n); }

/* ---- native / theme / display modules ---- */
STUB(cinelike_active)                       /* native.h */
STUB(cinelike_disable)                      /* native.h */
STUB(cinelike_enable)                       /* native.h */
STUB(ui_call)                               /* native.h */
STUB(ui_hook_enable)                        /* native.h */
STUB(nv_icache_all)                         /* native.c: cache helper */
STUB(nv_store32)                            /* native.c: trampoline helper */
STUB(ip_tramp)                              /* src/disp.c trampoline */
STUB(touch_tramp)                           /* src/tramp.S */
STUB(key_tramp)                             /* src/tramp.S */
STUB(disp_alive)                            /* disp.h */
STUB(disp_task_dead)                        /* disp.h */
STUB(disp_reset)                            /* disp.h */
STUB(disp_front)                            /* disp.h */
STUB(disp_installed)                        /* disp.h */
STUB(disp_own)                              /* disp.h */
STUB(disp_owned)                            /* disp.h */
STUB(disp_poll)                             /* disp.h */
STUB(disp_release)                          /* disp.h */
STUB(theme2_apply)                          /* theme2.h */
STUB(theme2_flags)                          /* theme2.h */
STUB(theme2_font_state)                     /* theme2.h */
STUB(theme2_restore)                        /* theme2.h */
STUB(hud_suspend)                           /* hud.h */
STUB(hud_get_stats)                         /* hud.h */
STUB(hud_recheck)                           /* hud.h */
STUB(ovl_init)                              /* ovl.c */
STUB(ovl_menu)                              /* ovl.c */
STUB(ovl_tick)                              /* ovl.c */
STUB(ovl_band_claim)                        /* ovl.c */
STUB(ucam_poll)                             /* usbcam.h */
STUB(can_lease)                             /* can.h */
STUB(can_lease_forget)                      /* can.h */

/* ---- menu / pages / features ---- */
STUB(menu_compact)                          /* menu.h */
STUB(menu_close)                            /* menu.h */
STUB(menu_is_open)                          /* menu.h */
STUB(menu_open)                             /* menu.h */
STUB(menu_open_classic)                     /* menu.h */
STUB(menu_key)                              /* menu.h */
STUB(menu_touch)                            /* menu.h */
STUB(menu_tick)                             /* menu.h */
STUB(menu_animating)                        /* menu.h */
STUB(menu_draw)                             /* menu.h */
STUB(pages_init)                            /* pages.c */
STUB(feat_init)                             /* feat.h */
STUB(feat_tick)                             /* feat.h */
STUB(feat_note)                             /* feat.h */
STUB(feat_ip_edit)                          /* feat.h */
STUB(feat_boot_apply)                       /* feat.h */
STUB(feat_boot_chip_pending)                /* feat.h */
STUB(step_max)                              /* feat.h */
STUB(g9_fnx_key_filter)                     /* g9_fnx.h */
STUB(s9_native_active)                      /* s9menu.h */
STUB(s9_native_poll)                        /* s9menu.h */

/* ---- patch 36 (one-shot RAM dump): fw.c calls it; the dump has its own test, not this one ---- */
STUB(ramdump_run)

/* ---- boot / gfx ---- */
STUB(boot_led)                              /* boot.h */
STUB(boot_led_tick)                         /* boot.h */
STUB(boot_progress)                         /* boot.h */
STUB(g_init)                                /* gfx.c */
STUB(tr)                                    /* gfx.c: translation table */

/* ---- data objects and linker symbols (a function symbol satisfies the reference) ---- */
STUB(g_band)                                /* gfx.c: the band buffer */
STUB(g_band_hash)                           /* gfx.c */
STUB(g_present)                             /* gfx.c */
STUB(cfg)                                   /* menu.c: NOVA settings */
STUB(s9_enabled)                            /* s9menu.c */
STUB(g9_fn_hold_mask)                       /* g9_fnx.c */
STUB(__bss_start) STUB(__bss_end)           /* camera linker script section bounds */
STUB(__data_start) STUB(__data_end) STUB(__data_load)

/* ---- the memmode-test entry point ---- */
int main(void);
