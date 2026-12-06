#ifndef FSX_FT8_V3_TLSF_H
#define FSX_FT8_V3_TLSF_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum {
    FT8_TLSF_ALIGN_LOG2   = 3u,
    FT8_TLSF_ALIGN_SIZE   = 1u << FT8_TLSF_ALIGN_LOG2, /* 8 bytes */
    FT8_TLSF_SL_LOG2      = 3u,
    FT8_TLSF_SL_COUNT     = 1u << FT8_TLSF_SL_LOG2,    /* 8 second-level bins */
    FT8_TLSF_FL_MAX       = 22u,                       /* up to 4 MiB blocks */
    FT8_TLSF_FL_SHIFT     = FT8_TLSF_SL_LOG2 + FT8_TLSF_ALIGN_LOG2, /* 6 (64 B) */
    FT8_TLSF_FL_COUNT     = FT8_TLSF_FL_MAX - FT8_TLSF_FL_SHIFT + 1u, /* 17 */
    FT8_TLSF_MAX_REGIONS  = 8u,
};

struct ft8_tlsf_blk {
    struct ft8_tlsf_blk *prev_phys;
    size_t               size;     /* bit0=FREE, bit1=SENTINEL, bits>=3=total bytes */
    uint32_t             gen;
    uint32_t             user_off; /* offset from blk to returned user ptr */
    struct ft8_tlsf_blk *next_free;
    struct ft8_tlsf_blk *prev_free;
};

struct ft8_tlsf_region {
    uintptr_t start;
    uintptr_t end;
};

struct ft8_tlsf_pool {
    uint32_t               fl_bitmap;
    uint8_t                sl_bitmap[FT8_TLSF_FL_COUNT];
    struct ft8_tlsf_blk   *blocks[FT8_TLSF_FL_COUNT][FT8_TLSF_SL_COUNT];
    struct ft8_tlsf_region regions[FT8_TLSF_MAX_REGIONS];
    uint32_t               region_count;
    uint32_t               gen_counter;
    size_t                 total_bytes;
    size_t                 used_bytes;
    size_t                 peak_bytes;
};

int      ft8_tlsf_init(struct ft8_tlsf_pool *pool, void *base, size_t bytes);
int      ft8_tlsf_add_region(struct ft8_tlsf_pool *pool, void *base, size_t bytes);
void    *ft8_tlsf_alloc(struct ft8_tlsf_pool *pool, size_t bytes, size_t align);
void     ft8_tlsf_free(struct ft8_tlsf_pool *pool, void *ptr);
size_t   ft8_tlsf_avail(const struct ft8_tlsf_pool *pool);
size_t   ft8_tlsf_used(const struct ft8_tlsf_pool *pool);

#ifdef __cplusplus
}
#endif

#endif /* FSX_FT8_V3_TLSF_H */
