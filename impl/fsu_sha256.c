#include "fsu_sha256.h"

static void sha_memcpy(void *dst, const void *src, uint32_t n)
{
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    while (n-- != 0u)
        *d++ = *s++;
}

static void sha_memset(void *dst, uint8_t v, uint32_t n)
{
    uint8_t *d = (uint8_t *)dst;
    while (n-- != 0u)
        *d++ = v;
}

static const uint32_t k[64] = {
    0x428A2F98u,0x71374491u,0xB5C0FBCFu,0xE9B5DBA5u,0x3956C25Bu,0x59F111F1u,0x923F82A4u,0xAB1C5ED5u,
    0xD807AA98u,0x12835B01u,0x243185BEu,0x550C7DC3u,0x72BE5D74u,0x80DEB1FEu,0x9BDC06A7u,0xC19BF174u,
    0xE49B69C1u,0xEFBE4786u,0x0FC19DC6u,0x240CA1CCu,0x2DE92C6Fu,0x4A7484AAu,0x5CB0A9DCu,0x76F988DAu,
    0x983E5152u,0xA831C66Du,0xB00327C8u,0xBF597FC7u,0xC6E00BF3u,0xD5A79147u,0x06CA6351u,0x14292967u,
    0x27B70A85u,0x2E1B2138u,0x4D2C6DFCu,0x53380D13u,0x650A7354u,0x766A0ABBu,0x81C2C92Eu,0x92722C85u,
    0xA2BFE8A1u,0xA81A664Bu,0xC24B8B70u,0xC76C51A3u,0xD192E819u,0xD6990624u,0xF40E3585u,0x106AA070u,
    0x19A4C116u,0x1E376C08u,0x2748774Cu,0x34B0BCB5u,0x391C0CB3u,0x4ED8AA4Au,0x5B9CCA4Fu,0x682E6FF3u,
    0x748F82EEu,0x78A5636Fu,0x84C87814u,0x8CC70208u,0x90BEFFFAu,0xA4506CEBu,0xBEF9A3F7u,0xC67178F2u
};

static uint32_t rotr(uint32_t x, uint8_t n)
{
    return (x >> n) | (x << (32u - n));
}

static uint32_t get_be32(const uint8_t *p)
{
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) |
           ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}

static void put_be32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v >> 24);
    p[1] = (uint8_t)(v >> 16);
    p[2] = (uint8_t)(v >> 8);
    p[3] = (uint8_t)v;
}

static void transform(w20_sha256_t *ctx, const uint8_t block[64])
{
    uint32_t w[64];
    uint32_t a, b, c, d, e, f, g, h, t1, t2;
    uint8_t i;
    for (i = 0u; i < 16u; ++i)
        w[i] = get_be32(block + (uint32_t)i * 4u);
    for (i = 16u; i < 64u; ++i) {
        uint32_t s0 = rotr(w[i - 15u], 7u) ^ rotr(w[i - 15u], 18u) ^ (w[i - 15u] >> 3);
        uint32_t s1 = rotr(w[i - 2u], 17u) ^ rotr(w[i - 2u], 19u) ^ (w[i - 2u] >> 10);
        w[i] = w[i - 16u] + s0 + w[i - 7u] + s1;
    }
    a = ctx->state[0]; b = ctx->state[1]; c = ctx->state[2]; d = ctx->state[3];
    e = ctx->state[4]; f = ctx->state[5]; g = ctx->state[6]; h = ctx->state[7];
    for (i = 0u; i < 64u; ++i) {
        uint32_t s1 = rotr(e, 6u) ^ rotr(e, 11u) ^ rotr(e, 25u);
        uint32_t ch = (e & f) ^ (~e & g);
        uint32_t s0 = rotr(a, 2u) ^ rotr(a, 13u) ^ rotr(a, 22u);
        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        t1 = h + s1 + ch + k[i] + w[i];
        t2 = s0 + maj;
        h = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
    }
    ctx->state[0] += a; ctx->state[1] += b; ctx->state[2] += c; ctx->state[3] += d;
    ctx->state[4] += e; ctx->state[5] += f; ctx->state[6] += g; ctx->state[7] += h;
}

void w20_sha256_init(w20_sha256_t *ctx)
{
    static const uint32_t initial[8] = {
        0x6A09E667u,0xBB67AE85u,0x3C6EF372u,0xA54FF53Au,
        0x510E527Fu,0x9B05688Cu,0x1F83D9ABu,0x5BE0CD19u
    };
    sha_memcpy(ctx->state, initial, (uint32_t)sizeof(initial));
    ctx->bits = 0u;
    ctx->used = 0u;
}

void w20_sha256_update(w20_sha256_t *ctx, const uint8_t *data, uint32_t length)
{
    uint32_t take;
    while (length != 0u) {
        take = 64u - ctx->used;
        if (take > length)
            take = length;
        sha_memcpy(ctx->block + ctx->used, data, take);
        ctx->used += take;
        ctx->bits += (uint64_t)take * 8u;
        data += take;
        length -= take;
        if (ctx->used == 64u) {
            transform(ctx, ctx->block);
            ctx->used = 0u;
        }
    }
}

void w20_sha256_final(w20_sha256_t *ctx, uint8_t digest[32])
{
    uint32_t hi, lo;
    uint64_t bits = ctx->bits;
    ctx->block[ctx->used++] = 0x80u;
    if (ctx->used > 56u) {
        sha_memset(ctx->block + ctx->used, 0u, 64u - ctx->used);
        transform(ctx, ctx->block);
        ctx->used = 0u;
    }
    sha_memset(ctx->block + ctx->used, 0u, 56u - ctx->used);
    hi = (uint32_t)(bits >> 32);
    lo = (uint32_t)bits;
    put_be32(ctx->block + 56u, hi);
    put_be32(ctx->block + 60u, lo);
    transform(ctx, ctx->block);
    for (uint8_t i = 0u; i < 8u; ++i)
        put_be32(digest + (uint32_t)i * 4u, ctx->state[i]);
    sha_memset(ctx, 0u, (uint32_t)sizeof(*ctx));
}

void w20_sha256(const uint8_t *data, uint32_t length, uint8_t digest[32])
{
    w20_sha256_t ctx;
    w20_sha256_init(&ctx);
    w20_sha256_update(&ctx, data, length);
    w20_sha256_final(&ctx, digest);
}
