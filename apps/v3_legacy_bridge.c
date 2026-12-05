#include <stdint.h>
#include "fsx_api.h"
#include "fsx_v3_api.h"

extern void fxa_entry(const fsx_api_t *api);
static const fsx_v3_ctx *g_k;
static fsx_mem_region_t g_regions[FSX_MEM_REGION_MAX];
typedef struct {
    uint32_t raw_ptr;
    uint8_t pad_4[6];
    char name[256];
} bridge_dirent_t;
static uint8_t g_bridge_raw_dir[32];
static bridge_dirent_t g_bridge_dirent;

static uint32_t bridge_div_u32(uint32_t numerator, uint32_t denominator)
{
    uint32_t quotient = 0u;
    uint32_t bit = 1u;
    if (denominator == 0u) return 0u;
    while ((denominator << 1) > denominator &&
           (denominator << 1) <= numerator) {
        denominator <<= 1;
        bit <<= 1;
    }
    while (bit != 0u) {
        if (numerator >= denominator) {
            numerator -= denominator;
            quotient |= bit;
        }
        denominator >>= 1;
        bit >>= 1;
    }
    return quotient;
}

static void bridge_flip(void) { (void)g_k->gfx.present(0u, FSX_V3_SCREEN_H); }
static uint32_t bridge_canvas(void)
{
    return (uint32_t)(uintptr_t)g_k->gfx.canvas_acquire();
}
static uint32_t bridge_radio(fsx_radio_state_t *out)
{
    return g_k->radio.snapshot ? g_k->radio.snapshot((fsx_v3_radio_state_t *)(void *)out) : 0u;
}
static uint32_t bridge_sd_mounted(void)
{
    return g_k->fs.mounted ? g_k->fs.mounted() : 0u;
}
static void *bridge_sd_open(const char *path, const char *mode)
{
    uint32_t handle = g_k->fs.open ? g_k->fs.open(path, mode) : 0u;
    return (void *)(uintptr_t)handle;
}
static uint32_t bridge_sd_read(void *ptr, uint32_t size, uint32_t count, void *fp)
{
    uint32_t bytes = 0u;
    uint32_t want = size * count;
    if (!size || (count && want / size != count) || !g_k->fs.read ||
        g_k->fs.read((uint32_t)(uintptr_t)fp, ptr, want, &bytes) != FSX_V3_OK) {
        return 0u;
    }
    return bridge_div_u32(bytes, size);
}
static uint32_t bridge_sd_write(const void *ptr, uint32_t size, uint32_t count, void *fp)
{
    uint32_t bytes = 0u;
    uint32_t want = size * count;
    if (!size || (count && want / size != count) || !g_k->fs.write ||
        g_k->fs.write((uint32_t)(uintptr_t)fp, ptr, want, &bytes) != FSX_V3_OK) {
        return 0u;
    }
    return bridge_div_u32(bytes, size);
}
static int32_t bridge_sd_seek(void *fp, int32_t offset, int32_t whence)
{
    if (!g_k->fs.seek || g_k->fs.seek((uint32_t)(uintptr_t)fp, offset, whence) != FSX_V3_OK) {
        return -1;
    }
    return 0;
}
static int32_t bridge_sd_close(void *fp)
{
    if (!g_k->fs.close || g_k->fs.close((uint32_t)(uintptr_t)fp) != FSX_V3_OK) {
        return -1;
    }
    return 0;
}
static uint32_t bridge_fs_has_dir_ops(void)
{
    return (g_k && g_k->fs.struct_size >= sizeof(fsx_v3_fs_api_t)) ? 1u : 0u;
}
static void *bridge_sd_opendir(const char *path)
{
    uint32_t handle = (bridge_fs_has_dir_ops() && g_k->fs.opendir) ? g_k->fs.opendir(path) : 0u;
    return (void *)(uintptr_t)handle;
}
static void *bridge_sd_readdir(void *dp)
{
    if (!bridge_fs_has_dir_ops() || !g_k->fs.readdir)
        return (void *)(uintptr_t)-1;
    uint8_t attr = 0u;
    int32_t rc = g_k->fs.readdir((uint32_t)(uintptr_t)dp,
                                 g_bridge_dirent.name,
                                 (uint32_t)sizeof(g_bridge_dirent.name),
                                 &attr);
    if (rc < 0)
        return (void *)(uintptr_t)-1;
    if (rc == 0)
        return 0;
    for (uint32_t i = 0u; i < sizeof(g_bridge_raw_dir); ++i)
        g_bridge_raw_dir[i] = 0u;
    g_bridge_raw_dir[0x0Bu] = attr;
    g_bridge_dirent.raw_ptr = (uint32_t)(uintptr_t)g_bridge_raw_dir;
    return &g_bridge_dirent;
}
static int32_t bridge_sd_closedir(void *dp)
{
    if (!bridge_fs_has_dir_ops() || !g_k->fs.closedir ||
        g_k->fs.closedir((uint32_t)(uintptr_t)dp) != FSX_V3_OK) {
        return -1;
    }
    return 0;
}
int32_t v3_bridge_fs_last_error(void)
{
    if (!g_k || g_k->sys.struct_size < sizeof(fsx_v3_sys_api_t) || !g_k->sys.fs_last_error)
        return FSX_V3_OK;
    return g_k->sys.fs_last_error();
}
const char *v3_bridge_fs_error_string(int32_t err)
{
    if (!g_k || g_k->sys.struct_size < sizeof(fsx_v3_sys_api_t) || !g_k->sys.fs_error_string)
        return 0;
    return g_k->sys.fs_error_string(err);
}
uint32_t v3_bridge_rtos_available(void)
{
    return (g_k &&
            (g_k->capabilities & FSX_V3_CAP_RTOS_TASKS) != 0u &&
            g_k->rtos.struct_size >= sizeof(fsx_v3_rtos_api_t) &&
            g_k->rtos.version != 0u &&
            g_k->rtos.task_create && g_k->rtos.task_wait &&
            g_k->rtos.task_request_stop && g_k->rtos.task_should_stop &&
            g_k->mem.regions && g_k->mem.lease && g_k->mem.release) ? 1u : 0u;
}
int32_t v3_bridge_rtos_lease_stacks(uint32_t bytes, uint32_t exclude_addr,
                                     uint32_t *out_token, void **out_base)
{
    if (!v3_bridge_rtos_available() || !out_token || !out_base || bytes == 0u)
        return FSX_V3_E_INVALID;
    fsx_v3_mem_region_t regs[FSX_MEM_REGION_MAX];
    uint32_t count = g_k->mem.regions(regs, FSX_MEM_REGION_MAX);
    uint32_t back = g_k->gfx.backbuffer ? g_k->gfx.backbuffer() : 0u;
    if (count > FSX_MEM_REGION_MAX)
        count = FSX_MEM_REGION_MAX;
    for (uint32_t pass = 0u; pass < 2u; ++pass) {
        for (uint32_t i = 0u; i < count; ++i) {
            uint32_t want_fb = (pass == 0u) ? 1u : 0u;
            uint32_t is_fb = (regs[i].flags & FSX_V3_MEM_FRAMEBUFFER) ? 1u : 0u;
            if (is_fb != want_fb)
                continue;
            if ((regs[i].flags & (FSX_V3_MEM_READ | FSX_V3_MEM_WRITE)) !=
                    (FSX_V3_MEM_READ | FSX_V3_MEM_WRITE) ||
                (regs[i].flags & FSX_V3_MEM_CODE) != 0u ||
                regs[i].size < bytes ||
                (is_fb && regs[i].base == back))
                continue;
            if (exclude_addr >= regs[i].base && exclude_addr < regs[i].base + regs[i].size)
                continue;
            fsx_v3_mem_lease_t lease;
            if (g_k->mem.lease(i, bytes, 16u, &lease) == FSX_V3_OK) {
                *out_token = lease.token;
                *out_base = lease.base;
                return FSX_V3_OK;
            }
        }
    }
    return FSX_V3_E_FULL;
}
int32_t v3_bridge_rtos_release(uint32_t token)
{
    return (g_k && g_k->mem.release) ? g_k->mem.release(token) : FSX_V3_E_INVALID;
}
int32_t v3_bridge_rtos_task_create(void (*entry)(void *), void *arg, void *stack,
                                    uint32_t stack_bytes, uint32_t priority,
                                    const char *name, uint32_t *out_task)
{
    return v3_bridge_rtos_available()
        ? g_k->rtos.task_create(entry, arg, stack, stack_bytes, priority, name, out_task)
        : FSX_V3_E_UNSUPPORTED;
}
int32_t v3_bridge_rtos_task_wait(uint32_t task, uint32_t timeout_ms)
{
    return v3_bridge_rtos_available() ? g_k->rtos.task_wait(task, timeout_ms) : FSX_V3_E_UNSUPPORTED;
}
int32_t v3_bridge_rtos_task_request_stop(uint32_t task)
{
    return v3_bridge_rtos_available() ? g_k->rtos.task_request_stop(task) : FSX_V3_E_UNSUPPORTED;
}
uint32_t v3_bridge_rtos_task_should_stop(uint32_t task)
{
    return v3_bridge_rtos_available() ? g_k->rtos.task_should_stop(task) : 1u;
}
static uint32_t bridge_fsx_mem_info(uint32_t *stack_base, uint32_t *stack_size,
                                    uint32_t *stack_hw, uint32_t *icon_count,
                                    uint32_t *pool_used, uint32_t *pool_total)
{
    return g_k->sys.memory_info ? g_k->sys.memory_info(stack_base, stack_size,
        stack_hw, icon_count, pool_used, pool_total) : 0u;
}
static void *bridge_lease_framebuffer(uint32_t bytes, uint32_t alignment)
{
    if (!g_k->mem.lease || !g_k->mem.regions) return 0;
    fsx_v3_mem_region_t regions[FSX_MEM_REGION_MAX];
    uint32_t count = g_k->mem.regions(regions, FSX_MEM_REGION_MAX);
    uint32_t back = g_k->gfx.backbuffer ? g_k->gfx.backbuffer() : 0u;
    if (count > FSX_MEM_REGION_MAX) count = FSX_MEM_REGION_MAX;
    for (uint32_t i = 0u; i < count; ++i) {
        if ((regions[i].flags & FSX_V3_MEM_FRAMEBUFFER) == 0u ||
            regions[i].base == back || regions[i].size < bytes)
            continue;
        fsx_v3_mem_lease_t lease;
        if (g_k->mem.lease(i, bytes, alignment, &lease) == FSX_V3_OK)
            return lease.base;
    }
    return 0;
}
static void *bridge_pool_alloc(uint32_t bytes, uint32_t alignment)
{
    if (bytes == 800u * 480u * 2u) {
        return bridge_lease_framebuffer(bytes, alignment);
    }
    void *pool = g_k->mem.pool_alloc ? g_k->mem.pool_alloc(bytes, alignment) : 0;
    if (pool) return pool;
    /* Large audio/sample buffers can exceed the cacheable B1 pool. Lease an
       inactive framebuffer region so capture data cannot share the canvas. */
    if (bytes >= 160u * 1024u)
        return bridge_lease_framebuffer(bytes, alignment);
    return 0;
}
static uint32_t bridge_regions(fsx_mem_region_t *out, uint32_t max)
{
    fsx_v3_mem_region_t v3[FSX_MEM_REGION_MAX];
    uint32_t n = g_k->mem.regions(v3, FSX_MEM_REGION_MAX);
    if (n > FSX_MEM_REGION_MAX) n = FSX_MEM_REGION_MAX;
    if (n > max) n = max;
    for (uint32_t i = 0u; i < n; ++i) {
        g_regions[i].base = v3[i].base;
        g_regions[i].size = v3[i].size;
        g_regions[i].flags = v3[i].flags;
        out[i] = g_regions[i];
    }
    return n;
}

int app_main(const fsx_v3_ctx *k)
{
    fsx_api_t api;
    uint32_t *api_words = (uint32_t *)(void *)&api;
    if (!k || k->abi_version != FSX_V3_ABI_VERSION || k->struct_size < sizeof(*k))
        return FSX_V3_E_INVALID;
#ifdef FSX_V3_REQUIRE_TRUSTED_DIAGNOSTIC
    if (k->sys.trusted_diagnostic == 0u)
        return FSX_V3_E_UNSUPPORTED;
#endif
    for (uint32_t i = 0u; i < sizeof(api) / sizeof(uint32_t); ++i)
        api_words[i] = 0u;
    g_k = k;
    api.api_version = 6u;
    api.vfp_enabled = k->sys.vfp_enabled ? k->sys.vfp_enabled() : 0u;
    api.vfp_fpsid = k->sys.vfp_fpsid ? k->sys.vfp_fpsid() : 0u;
    api.get_back_fb = k->gfx.backbuffer;
    api.flip = bridge_flip;
    api.fill_rect = k->gfx.fill_rect;
    api.draw_utf8 = k->gfx.draw_utf8;
    api.poll_touch = k->input.poll_touch;
    api.poll_keys = k->input.poll_keys;
    api.pmccntr_read = k->time.pmccntr_read;
    api.delay_ticks = k->time.delay_ticks;
    api.pool_alloc = bridge_pool_alloc;
    api.pool_avail = k->mem.pool_avail;
    api.get_radio_state = bridge_radio;
    api.sd_is_mounted = bridge_sd_mounted;
    api.sd_fopen = bridge_sd_open;
    api.sd_fread = bridge_sd_read;
    api.sd_fwrite = bridge_sd_write;
    api.sd_fseek = bridge_sd_seek;
    api.sd_fclose = bridge_sd_close;
    api.sd_opendir = bridge_sd_opendir;
    api.sd_readdir = bridge_sd_readdir;
    api.sd_closedir = bridge_sd_closedir;
    api.get_fsx_mem_info = bridge_fsx_mem_info;
    api.audiocap_arm = k->audio.arm_rx;
    api.audiocap_disarm = k->audio.disarm_rx;
    api.audiocap_status = k->audio.rx_status;
    api.exit_reboot = k->sys.exit_reboot;
    api.get_offscreen_fb = bridge_canvas;
    api.blit_rect = k->gfx.blit_rect;
    api.fill_grad_v = k->gfx.fill_grad_v;
    api.fill_rrect_aa = k->gfx.fill_rrect_aa;
    api.fill_circle_aa = k->gfx.fill_circle_aa;
    api.draw_utf8_scale = k->gfx.draw_utf8_scale;
    api.frosted_rrect = k->gfx.frosted_rrect;
    api.draw_text_aa = k->gfx.draw_text_aa;
    api.measure_text_aa = k->gfx.measure_text_aa;
    api.poll_encoder = k->input.poll_encoder;
    api.pop_key_event = k->input.pop_key_event;
    api.get_touch_diag = k->input.get_touch_diag;
    api.get_uptime_ticks = k->time.uptime_ticks;
    api.get_main_msg_count = k->sys.main_msg_count;
    api.check_canary = k->sys.check_canary;
    api.get_rtc_bcd = k->time.rtc_bcd;
    api.get_tz_index = k->time.timezone_index;
    api.enc_claim = k->input.encoder_claim;
    api.back_pending = k->input.back_pending;
    api.lang = k->sys.lang;
    api.mem_regions = bridge_regions;
    fxa_entry(&api);
    return FSX_V3_OK;
}
