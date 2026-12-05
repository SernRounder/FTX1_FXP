#ifndef FXA_RENDER_H
#define FXA_RENDER_H

#include "fsx_api.h"

#define FXA_RENDER_BYTES (800u * 480u * 2u)

/* All rasterization targets must be cacheable. The GR2 framebuffer is only
 * used as the destination of the final blit. */
static uint32_t fxa_find_cacheable_render_fb(const fsx_api_t *api)
{
    fsx_mem_region_t regions[FSX_MEM_REGION_MAX];
    uint32_t count;
    if (api == 0) return 0u;
    if (api->get_offscreen_fb != 0) {
        uint32_t fb = api->get_offscreen_fb();
        if (fb != 0u) return fb;
    }
    if (api->mem_regions != 0) {
        count = api->mem_regions(regions, FSX_MEM_REGION_MAX);
        if (count > FSX_MEM_REGION_MAX) count = FSX_MEM_REGION_MAX;
        for (uint32_t i = 0u; i < count; ++i) {
            uint32_t flags = regions[i].flags;
            if ((flags & (FSX_MEM_WRITE | FSX_MEM_CACHEABLE | FSX_MEM_FRAMEBUFFER)) ==
                (FSX_MEM_WRITE | FSX_MEM_CACHEABLE) &&
                (flags & FSX_MEM_CODE) == 0u && regions[i].size >= FXA_RENDER_BYTES)
                return regions[i].base;
        }
    }
    /* Check that a suitable range exists before asking the monotonic pool for
     * memory.  A failed post-allocation range check would leak the allocation. */
    if (api->pool_alloc != 0 && api->mem_regions != 0) {
        count = api->mem_regions(regions, FSX_MEM_REGION_MAX);
        if (count > FSX_MEM_REGION_MAX) count = FSX_MEM_REGION_MAX;
        uint32_t back = (api->get_back_fb != 0) ? api->get_back_fb() : 0u;
        uint32_t has_cacheable_range = 0u;
        for (uint32_t i = 0u; i < count; ++i) {
            uint32_t flags = regions[i].flags;
            if ((flags & FSX_MEM_WRITE) == 0u || (flags & FSX_MEM_CODE) != 0u ||
                regions[i].size < FXA_RENDER_BYTES)
                continue;
            if ((flags & FSX_MEM_FRAMEBUFFER) != 0u && regions[i].base == back)
                continue; /* GR2 blit target is not a pool segment. */
            has_cacheable_range =
                ((flags & (FSX_MEM_CACHEABLE | FSX_MEM_FRAMEBUFFER)) == FSX_MEM_CACHEABLE);
            /* pool_alloc selects the first large pool segment in region order.
             * Do not allocate if that segment would be an uncached framebuffer. */
            break;
        }
        if (has_cacheable_range == 0u)
            return 0u;
        uint32_t candidate = (uint32_t)(uintptr_t)api->pool_alloc(FXA_RENDER_BYTES, 16u);
        if (candidate != 0u) {
            for (uint32_t i = 0u; i < count; ++i) {
                uint32_t flags = regions[i].flags;
                if ((flags & (FSX_MEM_WRITE | FSX_MEM_CACHEABLE | FSX_MEM_FRAMEBUFFER | FSX_MEM_CODE)) ==
                    (FSX_MEM_WRITE | FSX_MEM_CACHEABLE) && candidate >= regions[i].base &&
                    candidate - regions[i].base <= regions[i].size &&
                    FXA_RENDER_BYTES <= regions[i].size - (candidate - regions[i].base))
                    return candidate;
            }
        }
    }
    return 0u;
}

/* Dynamic renderers use this only: an uncached framebuffer is never a
 * rasterization or readback target for a per-frame workload. */
static uint32_t __attribute__((unused)) fxa_get_render_fb_dynamic(const fsx_api_t *api)
{
    /* Prefer the cacheable B0 canvas when the loaded app leaves it available.
     * Rasterizers such as CUBE3D must never render directly to uncached VRAM. */
    if (api != 0 && api->get_offscreen_fb != 0) {
        uint32_t canvas = api->get_offscreen_fb();
        if (canvas != 0u) return canvas;
    }
    return fxa_find_cacheable_render_fb(api);
}

/* Static screens may use an inactive display framebuffer as a canvas when no
 * cacheable full-frame range exists.  It is chosen and validated before pool
 * allocation, and the currently selected display/back buffer is excluded. */
static uint32_t __attribute__((unused)) fxa_get_render_fb_static(const fsx_api_t *api)
{
    fsx_mem_region_t regions[FSX_MEM_REGION_MAX];
    uint32_t count;
    uint32_t back;
    if (api == 0) return 0u;
    uint32_t cacheable = fxa_find_cacheable_render_fb(api);
    if (cacheable != 0u) return cacheable;
    back = (api->get_back_fb != 0) ? api->get_back_fb() : 0u;
    /* A static screen without a cacheable canvas can render directly into
     * the current inactive backbuffer when selected per frame. */
    if (back != 0u) return back;
    if (api->pool_alloc == 0 || api->mem_regions == 0) return 0u;
    count = api->mem_regions(regions, FSX_MEM_REGION_MAX);
    if (count > FSX_MEM_REGION_MAX) count = FSX_MEM_REGION_MAX;
    for (uint32_t i = 0u; i < count; ++i) {
        uint32_t flags = regions[i].flags;
        if ((flags & FSX_MEM_WRITE) == 0u || (flags & FSX_MEM_CODE) != 0u ||
            regions[i].size < FXA_RENDER_BYTES)
            continue;
        if ((flags & FSX_MEM_FRAMEBUFFER) != 0u && regions[i].base == back)
            continue; /* GR2 blit target is not a pool segment. */
        uint32_t is_cacheable =
            ((flags & (FSX_MEM_CACHEABLE | FSX_MEM_FRAMEBUFFER)) == FSX_MEM_CACHEABLE);
        uint32_t is_inactive_fb =
            ((flags & (FSX_MEM_CACHEABLE | FSX_MEM_FRAMEBUFFER)) == FSX_MEM_FRAMEBUFFER);
        /* Do not let pool_alloc consume a large region we cannot use. */
        if (is_cacheable == 0u && is_inactive_fb == 0u)
            return 0u;
        uint32_t fb = (uint32_t)(uintptr_t)api->pool_alloc(FXA_RENDER_BYTES, 16u);
        if (fb >= regions[i].base && fb - regions[i].base <= regions[i].size &&
            FXA_RENDER_BYTES <= regions[i].size - (fb - regions[i].base))
            return fb;
        /* If the allocator chose another pool segment, it cannot be freed. Do
         * not make another speculative allocation. */
        return 0u;
    }
    return 0u;
}

static uint32_t __attribute__((unused)) fxa_get_display_fb(const fsx_api_t *api)
{
    return (api != 0 && api->get_back_fb != 0) ? api->get_back_fb() : 0u;
}

static void __attribute__((unused)) fxa_present(const fsx_api_t *api, uint32_t display_fb, uint32_t render_fb)
{
    if (display_fb != 0u && render_fb != 0u && display_fb != render_fb) {
        uint32_t canvas = (api != 0 && api->get_offscreen_fb != 0) ? api->get_offscreen_fb() : 0u;
        if (canvas == 0u && render_fb == FXA_OFFSCREEN_B0_ADDR)
            canvas = render_fb;
        /* The v3 host copies the B0 canvas while presenting. Avoid a redundant
         * uncached framebuffer copy before that present operation. */
        if (render_fb != canvas && api->blit_rect != 0)
            api->blit_rect(display_fb, (const uint16_t *)(uintptr_t)render_fb, 0u, 0u, 800u, 480u, 800u);
    }
    api->flip();
}

#endif
