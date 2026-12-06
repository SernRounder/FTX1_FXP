#include "ft8_v3_tlsf.h"

enum {
    TLSF_BLK_FREE     = 1u << 0,
    TLSF_BLK_SENTINEL = 1u << 1,
    TLSF_BLK_FLAGS    = 7u,
    TLSF_HDR_OVERHEAD = (size_t)((offsetof(struct ft8_tlsf_blk, next_free) + 7u) & ~7u),
    TLSF_MIN_BLK_SIZE = (size_t)((sizeof(struct ft8_tlsf_blk) + 7u) & ~7u),
};

static inline size_t tlsf_blk_size(const struct ft8_tlsf_blk *b)
{
    return b->size & ~(size_t)TLSF_BLK_FLAGS;
}

static inline int tlsf_blk_is_free(const struct ft8_tlsf_blk *b)
{
    return (b->size & TLSF_BLK_FREE) != 0u;
}

static inline int tlsf_blk_is_sentinel(const struct ft8_tlsf_blk *b)
{
    return (b->size & TLSF_BLK_SENTINEL) != 0u;
}

static inline struct ft8_tlsf_blk *tlsf_blk_next(const struct ft8_tlsf_blk *b)
{
    return (struct ft8_tlsf_blk *)((const uint8_t *)b + tlsf_blk_size(b));
}

static inline int tlsf_fls(uint32_t v)
{
    return v ? (31 - __builtin_clz(v)) : -1;
}

static inline int tlsf_ffs(uint32_t v)
{
    return v ? __builtin_ctz(v) : -1;
}

static void tlsf_mapping(size_t size, int *fl, int *sl)
{
    if (size < (1u << FT8_TLSF_FL_SHIFT)) {
        *fl = 0;
        *sl = (int)(size >> (FT8_TLSF_FL_SHIFT - FT8_TLSF_SL_LOG2));
    } else {
        int f = tlsf_fls((uint32_t)size);
        int s = (int)((size >> (f - (int)FT8_TLSF_SL_LOG2)) ^ FT8_TLSF_SL_COUNT);
        f -= (int)FT8_TLSF_FL_SHIFT - 1;
        if (f >= (int)FT8_TLSF_FL_COUNT) {
            f = (int)FT8_TLSF_FL_COUNT - 1;
            s = (int)FT8_TLSF_SL_COUNT - 1;
        }
        *fl = f;
        *sl = s;
    }
}

static void tlsf_mapping_search(size_t size, int *fl, int *sl)
{
    if (size >= (1u << FT8_TLSF_FL_SHIFT)) {
        int lz = tlsf_fls((uint32_t)size);
        size_t round = ((size_t)1 << (lz - (int)FT8_TLSF_SL_LOG2)) - 1u;
        size += round;
    }
    tlsf_mapping(size, fl, sl);
}

static void tlsf_insert_free(struct ft8_tlsf_pool *pool, struct ft8_tlsf_blk *b)
{
    int fl = 0, sl = 0;
    tlsf_mapping(tlsf_blk_size(b), &fl, &sl);
    struct ft8_tlsf_blk *head = pool->blocks[fl][sl];
    b->prev_free = NULL;
    b->next_free = head;
    if (head)
        head->prev_free = b;
    pool->blocks[fl][sl] = b;
    pool->fl_bitmap |= (1u << (unsigned)fl);
    pool->sl_bitmap[fl] |= (uint8_t)(1u << (unsigned)sl);
}

static void tlsf_remove_free(struct ft8_tlsf_pool *pool, struct ft8_tlsf_blk *b)
{
    int fl = 0, sl = 0;
    tlsf_mapping(tlsf_blk_size(b), &fl, &sl);
    struct ft8_tlsf_blk *prev = b->prev_free;
    struct ft8_tlsf_blk *next = b->next_free;
    if (next)
        next->prev_free = prev;
    if (prev)
        prev->next_free = next;
    else {
        pool->blocks[fl][sl] = next;
        if (!next) {
            pool->sl_bitmap[fl] &= (uint8_t)~(1u << (unsigned)sl);
            if (!pool->sl_bitmap[fl])
                pool->fl_bitmap &= ~(1u << (unsigned)fl);
        }
    }
    b->prev_free = NULL;
    b->next_free = NULL;
}

static struct ft8_tlsf_blk *tlsf_find_suitable(struct ft8_tlsf_pool *pool, int *fl, int *sl)
{
    uint32_t sl_map = (uint32_t)pool->sl_bitmap[*fl] & (~0u << (unsigned)(*sl));
    if (!sl_map) {
        uint32_t fl_map = pool->fl_bitmap & (~0u << (unsigned)(*fl + 1));
        if (!fl_map)
            return NULL;
        *fl = tlsf_ffs(fl_map);
        sl_map = pool->sl_bitmap[*fl];
    }
    *sl = tlsf_ffs(sl_map);
    return pool->blocks[*fl][*sl];
}

static void tlsf_memzero(void *dst, size_t n)
{
    uint8_t *d = (uint8_t *)dst;
    for (size_t i = 0; i < n; ++i)
        d[i] = 0u;
}

int ft8_tlsf_add_region(struct ft8_tlsf_pool *pool, void *base, size_t bytes)
{
    if (!pool || !base || pool->region_count >= FT8_TLSF_MAX_REGIONS)
        return -1;
    uintptr_t a0 = ((uintptr_t)base + FT8_TLSF_ALIGN_SIZE - 1u) & ~(uintptr_t)(FT8_TLSF_ALIGN_SIZE - 1u);
    uintptr_t a1 = ((uintptr_t)base + bytes) & ~(uintptr_t)(FT8_TLSF_ALIGN_SIZE - 1u);
    if (a1 <= a0 || (size_t)(a1 - a0) < TLSF_MIN_BLK_SIZE + TLSF_HDR_OVERHEAD + 32u)
        return -1;

    size_t total = (size_t)(a1 - a0);
    size_t free_sz = (total - TLSF_HDR_OVERHEAD) & ~(size_t)(FT8_TLSF_ALIGN_SIZE - 1u);
    if (free_sz < TLSF_MIN_BLK_SIZE)
        return -1;

    struct ft8_tlsf_blk *blk = (struct ft8_tlsf_blk *)a0;
    blk->prev_phys = NULL;
    blk->size = free_sz | TLSF_BLK_FREE;
    blk->gen = 0u;
    blk->user_off = (uint32_t)TLSF_HDR_OVERHEAD;
    blk->next_free = NULL;
    blk->prev_free = NULL;

    struct ft8_tlsf_blk *sent = tlsf_blk_next(blk);
    sent->prev_phys = blk;
    sent->size = TLSF_BLK_SENTINEL;
    sent->gen = 0u;
    sent->user_off = 0u;

    pool->regions[pool->region_count].start = a0;
    pool->regions[pool->region_count].end = a0 + free_sz + TLSF_HDR_OVERHEAD;
    pool->region_count++;
    pool->total_bytes += free_sz;
    tlsf_insert_free(pool, blk);
    return 0;
}

int ft8_tlsf_init(struct ft8_tlsf_pool *pool, void *base, size_t bytes)
{
    if (!pool)
        return -1;
    tlsf_memzero(pool, sizeof(*pool));
    pool->gen_counter = 1u;
    if (!base || bytes == 0u)
        return 0;
    return ft8_tlsf_add_region(pool, base, bytes);
}

static struct ft8_tlsf_blk *tlsf_free_block(struct ft8_tlsf_pool *pool, struct ft8_tlsf_blk *blk)
{
    size_t sz = tlsf_blk_size(blk);
    if (pool->used_bytes >= sz)
        pool->used_bytes -= sz;
    else
        pool->used_bytes = 0u;

    blk->size = sz | TLSF_BLK_FREE;
    blk->gen = 0u;

    struct ft8_tlsf_blk *next = tlsf_blk_next(blk);
    if (!tlsf_blk_is_sentinel(next) && tlsf_blk_is_free(next)) {
        tlsf_remove_free(pool, next);
        sz += tlsf_blk_size(next);
        blk->size = sz | TLSF_BLK_FREE;
        struct ft8_tlsf_blk *nn = tlsf_blk_next(blk);
        nn->prev_phys = blk;
    }

    struct ft8_tlsf_blk *prev = blk->prev_phys;
    if (prev && tlsf_blk_is_free(prev)) {
        tlsf_remove_free(pool, prev);
        sz += tlsf_blk_size(prev);
        prev->size = sz | TLSF_BLK_FREE;
        struct ft8_tlsf_blk *after = tlsf_blk_next(prev);
        after->prev_phys = prev;
        blk = prev;
    }

    tlsf_insert_free(pool, blk);
    return blk;
}

void *ft8_tlsf_alloc(struct ft8_tlsf_pool *pool, size_t bytes, size_t align)
{
    if (!pool || bytes == 0u)
        return NULL;
    if (align < FT8_TLSF_ALIGN_SIZE)
        align = FT8_TLSF_ALIGN_SIZE;
    if ((align & (align - 1u)) != 0u || align > 4096u)
        return NULL;

    size_t extra_align = (align - 1u) + sizeof(void *);
    size_t req = (bytes + TLSF_HDR_OVERHEAD + extra_align + FT8_TLSF_ALIGN_SIZE - 1u) & ~(size_t)(FT8_TLSF_ALIGN_SIZE - 1u);
    if (req < TLSF_MIN_BLK_SIZE)
        req = TLSF_MIN_BLK_SIZE;

    int fl = 0, sl = 0;
    tlsf_mapping_search(req, &fl, &sl);
    struct ft8_tlsf_blk *blk = tlsf_find_suitable(pool, &fl, &sl);
    if (!blk) {
        tlsf_mapping(req, &fl, &sl);
        for (int f = fl; f < (int)FT8_TLSF_FL_COUNT && !blk; ++f) {
            int s0 = (f == fl) ? sl : 0;
            for (int s = s0; s < (int)FT8_TLSF_SL_COUNT && !blk; ++s) {
                for (struct ft8_tlsf_blk *cur = pool->blocks[f][s]; cur; cur = cur->next_free) {
                    if (tlsf_blk_size(cur) >= req) {
                        blk = cur;
                        break;
                    }
                }
            }
        }
        if (!blk)
            return NULL;
    }

    tlsf_remove_free(pool, blk);
    size_t avail = tlsf_blk_size(blk);
    size_t rem = avail - req;
    if (rem >= TLSF_MIN_BLK_SIZE) {
        struct ft8_tlsf_blk *tail = (struct ft8_tlsf_blk *)((uint8_t *)blk + req);
        struct ft8_tlsf_blk *after = tlsf_blk_next(blk);
        tail->prev_phys = blk;
        tail->size = rem | TLSF_BLK_FREE;
        tail->gen = 0u;
        tail->user_off = (uint32_t)TLSF_HDR_OVERHEAD;
        after->prev_phys = tail;
        tlsf_insert_free(pool, tail);
        blk->size = req;
    } else {
        blk->size = avail;
    }

    uintptr_t raw_start = (uintptr_t)blk + TLSF_HDR_OVERHEAD + sizeof(void *);
    uintptr_t user_addr = (raw_start + align - 1u) & ~(uintptr_t)(align - 1u);
    ((struct ft8_tlsf_blk **)user_addr)[-1] = blk;

    blk->gen = pool->gen_counter;
    blk->user_off = (uint32_t)(user_addr - (uintptr_t)blk);

    size_t final_sz = tlsf_blk_size(blk);
    pool->used_bytes += final_sz;
    if (pool->used_bytes > pool->peak_bytes)
        pool->peak_bytes = pool->used_bytes;

    return (void *)user_addr;
}

static struct ft8_tlsf_blk *tlsf_validate_ptr(const struct ft8_tlsf_pool *pool, const void *ptr)
{
    if (!pool || !ptr)
        return NULL;
    uintptr_t up = (uintptr_t)ptr;
    if (up < sizeof(void *) || (up & (FT8_TLSF_ALIGN_SIZE - 1u)) != 0u)
        return NULL;
    int in_region = 0;
    for (uint32_t i = 0; i < pool->region_count; ++i) {
        if (up >= pool->regions[i].start + TLSF_HDR_OVERHEAD && up < pool->regions[i].end) {
            in_region = 1;
            break;
        }
    }
    if (!in_region)
        return NULL;
    struct ft8_tlsf_blk *blk = ((struct ft8_tlsf_blk *const *)ptr)[-1];
    uintptr_t bp = (uintptr_t)blk;
    int hdr_ok = 0;
    for (uint32_t i = 0; i < pool->region_count; ++i) {
        if (bp >= pool->regions[i].start && bp < pool->regions[i].end) {
            hdr_ok = 1;
            break;
        }
    }
    if (!hdr_ok || tlsf_blk_is_free(blk) || tlsf_blk_is_sentinel(blk))
        return NULL;
    if (bp + blk->user_off != up)
        return NULL;
    return blk;
}

void ft8_tlsf_free(struct ft8_tlsf_pool *pool, void *ptr)
{
    struct ft8_tlsf_blk *blk = tlsf_validate_ptr(pool, ptr);
    if (!blk)
        return;
    tlsf_free_block(pool, blk);
}

size_t ft8_tlsf_avail(const struct ft8_tlsf_pool *pool)
{
    if (!pool || pool->used_bytes > pool->total_bytes)
        return 0u;
    return pool->total_bytes - pool->used_bytes;
}

size_t ft8_tlsf_used(const struct ft8_tlsf_pool *pool)
{
    return pool ? pool->used_bytes : 0u;
}
