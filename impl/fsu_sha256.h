#ifndef FSU_SHA256_H
#define FSU_SHA256_H

#include <stdint.h>

typedef struct {
    uint32_t state[8];
    uint64_t bits;
    uint8_t block[64];
    uint32_t used;
} w20_sha256_t;

void w20_sha256_init(w20_sha256_t *ctx);
void w20_sha256_update(w20_sha256_t *ctx, const uint8_t *data, uint32_t length);
void w20_sha256_final(w20_sha256_t *ctx, uint8_t digest[32]);
void w20_sha256(const uint8_t *data, uint32_t length, uint8_t digest[32]);

#endif
