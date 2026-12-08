/* osd_gx9.h -- OSD geometry + the fail-closed build guard for the GX9 "min draw" payload.
 *
 * The ONLY unknown in the whole L1 payload is OSD0_BASE (the first of the two
 * adjacent 1280x720x4 framebuffers the LCD scan-out reads). It must be measured
 * on the camera (reports/nova-minimal.md 3.3 A) and injected at build time:
 *
 *     build_min.sh --osd0 0x05C12345
 *     build_min.sh --dry-run                 # fake address, pipeline proof only
 *
 * There is deliberately no default and no runtime guess: without OSD0_BASE this
 * header refuses to compile. A binary that "looks like it works" must be
 * impossible to produce from an unmeasured address.
 *
 * Geometry is the GX80 one (the GX9 framebuffer distance OSD0+0x384000 is still
 * unverified on hardware -- the runtime validation layer re-checks it by content
 * similarity before a single byte is written).
 */
#pragma once

#ifndef OSD0_BASE
#error "OSD0_BASE is not measured. Pass -DOSD0_BASE=0x... (build_min.sh --osd0 0x...). Fail-closed: the payload never guesses a framebuffer address."
#endif

/* visible raster */
#define OSD_W        720u      /* pixels per row that the camera actually shows */
#define OSD_H        480u      /* visible rows (the buffer is letterboxed to 720) */
#define OSD_STRIDE   5120u     /* bytes per buffer row = 1280 px * 4 */
#define OSD_LINES    720u      /* rows in the 1280x720x4 buffer */
#define OSD_FRAME    (OSD_STRIDE * OSD_LINES)   /* 0x384000 = 3,686,400 B per buffer */

/* the second framebuffer. Override ONLY with a measurement; otherwise derive it
 * from the geometry above and let the runtime similarity check prove it. */
#ifndef OSD1_BASE
#define OSD1_BASE    (OSD0_BASE + OSD_FRAME)
#endif

/* The camera OSD word order is 0xRRGGBBAA (gfx.c:g_to_osd does (AARRGGBB<<8)|A).
 * So magenta (R=255,G=0,B=255,A=255) in OSD words is 0xFF00FFFF. */
#define OSD_WORD_MAGENTA 0xFF00FFFFu

/* the band we paint at the top of each buffer */
#define BOX_ROWS      48u                       /* rows from the top, <= OSD_H */
#define BOX_ROW_BYTES (OSD_W * 4u)              /* 2880 B of pixels per row */
#define BOX_BYTES     (BOX_ROWS * BOX_ROW_BYTES) /* 138,240 B actually stored */
#define BOX_SPAN      ((BOX_ROWS - 1u) * OSD_STRIDE + BOX_ROW_BYTES) /* 243,520 B extent */

/* hold the band visible for a bounded time (the firmware repaints its own UI
 * over the OSD, so a single write would flash for one frame and vanish).
 * Override on the build line; never make this unbounded -- entry() must return
 * to the loader so boot continues. */
#ifndef MIN_HOLD_MS
#define MIN_HOLD_MS   5000u
#endif
#ifndef MIN_FRAME_MS
#define MIN_FRAME_MS  33u
#endif

/* validation thresholds (calibration knobs; see reports/min-draw.md) */
#ifndef MIN_ALPHA_PCT
#define MIN_ALPHA_PCT      90u   /* percent of sampled pixels whose alpha is 0x00/0xFF */
#endif
#ifndef MIN_DIFF_PERMILLE
#define MIN_DIFF_PERMILLE  10u   /* max OSD0/OSD1 difference, 10 = 1.0 % */
#endif
