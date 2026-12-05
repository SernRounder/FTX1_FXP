#include <stdint.h>

#include "fsx_v3_api.h"

#define COLOR_BG      0x0841u
#define COLOR_PANEL   0x18E3u
#define COLOR_CYAN    0x07FFu
#define COLOR_WHITE   0xFFFFu
#define COLOR_GREEN   0x07E0u

static volatile uint32_t g_worker_ticks;
static volatile uint32_t g_worker_stop;
static volatile fsx_v3_task_t g_worker_task;

static void worker(void *arg)
{
    const fsx_v3_ctx *k = (const fsx_v3_ctx *)arg;
    while (g_worker_stop == 0u &&
           (g_worker_task == 0u || k->rtos.task_should_stop(g_worker_task) == 0u)) {
        ++g_worker_ticks;
        k->time.delay_ticks(1);
    }
}

static void draw(const fsx_v3_ctx *k, uint32_t fb, uint32_t lang,
                 uint32_t worker_ready, uint32_t touch_seen)
{
    const char *title = (lang == FSX_V3_LANG_ZH) ? "FSX v3 示例" : "FSX v3 demo";
    const char *task = (lang == FSX_V3_LANG_ZH) ? "登记任务" : "Registered task";
    const char *back = (lang == FSX_V3_LANG_ZH) ? "按 BACK 返回" : "Press BACK to return";
    const char *shot = (lang == FSX_V3_LANG_ZH) ? "触摸右侧截图" : "Touch right side for screenshot";
    k->gfx.fill_rect(fb, 0u, 0u, FSX_V3_SCREEN_W, FSX_V3_SCREEN_H, COLOR_BG);
    k->gfx.fill_rect(fb, 40u, 58u, 720u, 356u, COLOR_PANEL);
    k->gfx.draw_text_aa(fb, 76, 92, title, COLOR_CYAN, 2u);
    k->gfx.draw_text_aa(fb, 76, 158, task, COLOR_WHITE, 1u);
    k->gfx.draw_utf8(fb, 76u, 210u, worker_ready ? "RTOS task: running" : "RTOS task: unavailable",
                     worker_ready ? COLOR_GREEN : COLOR_WHITE);
    k->gfx.draw_utf8(fb, 76u, 250u, touch_seen ? "Touch: received" : "Touch: waiting",
                     COLOR_WHITE);
    k->gfx.draw_text_aa(fb, 76, 336, back, COLOR_WHITE, 1u);
    k->gfx.draw_text_aa(fb, 470, 336, shot, COLOR_WHITE, 0u);
    (void)g_worker_ticks;
}

int app_main(const fsx_v3_ctx *k)
{
    if (!k || k->abi_version != FSX_V3_ABI_VERSION ||
        k->struct_size < sizeof(fsx_v3_ctx) ||
        k->gfx.canvas_acquire == 0 || k->gfx.present == 0 ||
        k->gfx.fill_rect == 0 || k->gfx.draw_text_aa == 0)
        return FSX_V3_E_INVALID;

    uint32_t language = k->sys.lang();
    uint32_t canvas = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();
    if (canvas == 0u)
        return FSX_V3_E_UNSUPPORTED;

    uint32_t worker_ready = 0u;
    fsx_v3_mem_region_t regions[8];
    uint32_t region_count = k->mem.regions(regions, 8u);
    fsx_v3_mem_lease_t task_mem;
    task_mem.token = 0u;
    for (uint32_t i = 0u; i < region_count && worker_ready == 0u; ++i) {
        if ((regions[i].flags & (FSX_V3_MEM_CODE | FSX_V3_MEM_FRAMEBUFFER)) != 0u)
            continue;
        if (k->mem.lease(i, 4096u, 8u, &task_mem) == FSX_V3_OK)
            worker_ready = 1u;
    }

    g_worker_ticks = 0u;
    g_worker_stop = 0u;
    g_worker_task = 0u;
    if (worker_ready != 0u) {
        fsx_v3_task_t created_task = 0u;
        int32_t rc = k->rtos.task_create(worker, (void *)k, task_mem.base, 4096u,
                                         8u, "demo3-work", &created_task);
        if (rc != FSX_V3_OK)
            worker_ready = 0u;
        else
            g_worker_task = created_task;
    }

    uint32_t touch_seen = 0u;
    uint32_t done = 0u;
    while (done == 0u) {
        draw(k, canvas, language, worker_ready, touch_seen);
        (void)k->gfx.present(0u, FSX_V3_SCREEN_H);
        int32_t x = 0, y = 0;
        if (k->input.poll_touch && k->input.poll_touch(&x, &y) != 0u) {
            touch_seen = 1u;
            if (x >= 600 && y >= 280)
                (void)k->gfx.screenshot_request();
            else if (x < 180 && y >= 380)
                done = 1u;
        }
        if (k->sys.exit_requested() != 0u)
            done = 1u;
        if (done == 0u)
            k->time.delay_ticks(2);
    }

    if (worker_ready != 0u) {
        g_worker_stop = 1u;
        (void)k->rtos.task_request_stop(g_worker_task);
        if (k->rtos.task_wait(g_worker_task, 5000u) != FSX_V3_OK)
            return FSX_V3_E_TIMEOUT;
        (void)k->mem.release(task_mem.token);
    }
    return FSX_V3_OK;
}
