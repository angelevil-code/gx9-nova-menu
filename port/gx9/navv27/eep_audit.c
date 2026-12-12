/* eep_audit.c -- navv14: snapshot / diff / render the 664-byte settings block around every call.
 * See eep_audit.h for what the firmware does and why this exists (red team's P0-1).
 */
#include "eep_audit.h"

/* two blocks x (before, after): [0,EA_LEN) is eep, [EA_LEN,2*EA_LEN) is its RAM mirror */
#define EA_ALL (EA_LEN * 2u)
static u8 ea_a[EA_ALL];                 /* before the call  */
static u8 ea_b[EA_ALL];                 /* after the call   */

static u8 ea_get(u32 i)                 /* the byte at index i of the concatenated blocks */
{
    return (i < EA_LEN) ? p_peek8(EA_BASE + i) : p_peek8(EA_MIR + (i - EA_LEN));
}
static u32 ea_addr_of(u32 i)
{
    return (i < EA_LEN) ? (EA_BASE + i) : (EA_MIR + (i - EA_LEN));
}
static u32 ea_addr[EA_LOG];             /* the first EA_LOG changed bytes ...              */
static u8  ea_old[EA_LOG];
static u8  ea_new[EA_LOG];
static u32 ea_n;                        /* ... and the FULL count of changed bytes          */
static u32 ea_k;                        /* how many of them are in the arrays               */
static int ea_on;                       /* 0 = a snapshot is open (entry() clears it)       */

void ea_reset(void)
{
    ea_n = 0u;
    ea_k = 0u;
    ea_on = 0;
    ea_a[0] = 0u;
}

void ea_begin(void)
{
    u32 i;
    for (i = 0u; i < EA_ALL; i++) ea_a[i] = ea_get(i);
    ea_n = 0u;
    ea_k = 0u;
    ea_on = 1;
}

u32 ea_end(void)
{
    u32 i;
    if (!ea_on) return 0u;
    ea_on = 0;
    ea_n = 0u;
    ea_k = 0u;
    for (i = 0u; i < EA_ALL; i++) {
        u8 v = ea_get(i);
        ea_b[i] = v;
        if (v == ea_a[i]) continue;
        if (ea_k < EA_LOG) {
            ea_addr[ea_k] = ea_addr_of(i);
            ea_old[ea_k] = ea_a[i];
            ea_new[ea_k] = v;
            ea_k++;
        }
        ea_n++;
    }
    return ea_n;
}

__attribute__((used)) u32 ea_count(void) { return ea_n; }
__attribute__((used)) u32 ea_named(void) { return ea_k; }

/* "03EAF008:20:21;03EAF05B:00:01;" -- the NAMED bytes (<= EA_LOG), never the whole block */
int ea_text(char *dst, int cap)
{
    static const char hx[] = "0123456789ABCDEF";
    int n = 0;
    u32 k, sh;
    if (cap <= 0) return 0;
    dst[0] = 0;
    if (!ea_k) return 0;
    for (k = 0u; k < ea_k; k++) {
        int sh;
        if (n + 15 + 1 >= cap) break;                  /* addr(8) ':' old(2) ':' new(2) ';' = 15 */
        for (sh = 28; sh >= 0; sh -= 4) {              /* 8 hex digits of the ABSOLUTE address */
            if (n < cap - 1) dst[n++] = hx[(ea_addr[k] >> sh) & 15u];
        }
        dst[n++] = ':';
        dst[n++] = hx[(ea_old[k] >> 4) & 15u];
        dst[n++] = hx[ea_old[k] & 15u];
        dst[n++] = ':';
        dst[n++] = hx[(ea_new[k] >> 4) & 15u];
        dst[n++] = hx[ea_new[k] & 15u];
        dst[n++] = ';';
    }
    dst[n] = 0;
    return n;
}

/* navv18: first changed byte outside both [lo,hi) ranges (0xFFFFFFFF = none named) */
u32 ea_first_outside(u32 lo_a, u32 hi_a, u32 lo_b, u32 hi_b)
{
    u32 k;
    for (k = 0u; k < ea_k; k++) {
        u32 a = ea_addr[k];
        if (a >= lo_a && a < hi_a) continue;
        if (a >= lo_b && a < hi_b) continue;
        return a;
    }
    return 0xFFFFFFFFu;
}
