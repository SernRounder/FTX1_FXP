#ifndef FXP_JS8_CODEC_H
#define FXP_JS8_CODEC_H

#include "ft8_v3_app.h"
#include <ft8/decode.h>

/* Normal submode, 15 s slots and 79 symbols. */
extern const uint8_t js8_costas_pattern[7];
extern const uint8_t js8_generator[87][11];
extern const uint8_t js8_checks[87][8];

enum {
    JS8_UNPACK_FAIL         = 0,
    JS8_UNPACK_OK           = 1,
    JS8_UNPACK_DICT_MISSING = 2,
};

uint16_t js8_crc12(const uint8_t bytes[11]);
uint16_t js8_frame_hash(const uint8_t bytes[11]);
void js8_encode_frame_bytes(const uint8_t bytes[11], uint8_t tones[FT8_TX_SYMBOLS]);
int js8_encode_text(const char *text, uint8_t tones[JS8_TX_FRAMES][FT8_TX_SYMBOLS]);
int js8_find_candidates(const ftx_waterfall_t *wf, int cap, ftx_candidate_t *out);
int js8_decode_candidate(const ftx_waterfall_t *wf, const ftx_candidate_t *cand,
                         uint8_t bytes[11], uint16_t *hash);
int js8_unpack_frame(const uint8_t bytes[11], const fsx_v3_ctx *k, char *text, size_t cap);
void js8_dict_cache_reset(void);

#endif
