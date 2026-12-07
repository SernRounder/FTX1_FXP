#include "js8_codec.h"
#include "js8_ldpc_tables.h"

enum { JS8_BITS = 174, JS8_INFO_BITS = 87, JS8_PAYLOAD_BITS = 72 };

const uint8_t js8_costas_pattern[7] = { 4, 2, 5, 6, 1, 3, 0 };
static const char alphabet[] = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ /@";

/* Normal text frames use a two-bit data/encoding tag and a 0 then 1s as
   padding. These are the protocol's legacy Huffman codewords. */
static const struct { char ch; uint8_t bits, len; } huffman[] = {
    { ' ', 1, 2 }, { 'E', 4, 3 }, { 'T', 13, 4 }, { 'A', 3, 4 },
    { 'O', 31, 5 }, { 'I', 28, 5 }, { 'N', 23, 5 }, { 'S', 20, 5 },
    { 'H', 3, 5 }, { 'R', 0, 5 }, { 'D', 59, 6 }, { 'L', 51, 6 },
    { 'C', 49, 6 }, { 'U', 45, 6 }, { 'M', 43, 6 }, { 'W', 11, 6 },
    { 'F', 9, 6 }, { 'G', 5, 6 }, { 'Y', 3, 6 }, { 'P', 123, 7 },
    { 'B', 121, 7 }, { '.', 116, 7 }, { 'V', 101, 7 }, { 'K', 100, 7 },
    { '-', 97, 7 }, { '+', 96, 7 }, { '?', 89, 7 }, { '!', 88, 7 },
    { '"', 85, 7 }, { 'X', 84, 7 }, { '0', 21, 7 }, { 'J', 20, 7 },
    { '1', 17, 7 }, { 'Q', 16, 7 }, { '2', 9, 7 }, { 'Z', 8, 7 },
    { '3', 5, 7 }, { '5', 4, 7 }, { '4', 245, 8 }, { '9', 244, 8 },
    { '8', 241, 8 }, { '6', 240, 8 }, { '7', 235, 8 }, { '/', 234, 8 },
};

static uint64_t read_bits(const uint8_t *bytes, unsigned pos, unsigned count)
{
    uint64_t value = 0;
    while (count--) {
        value = (value << 1) | ((bytes[pos / 8u] >> (7u - pos % 8u)) & 1u);
        ++pos;
    }
    return value;
}

static void write_bits(uint8_t *bytes, unsigned pos, unsigned count, unsigned value)
{
    while (count--) {
        bytes[pos / 8u] |= ((value >> count) & 1u) << (7u - pos % 8u);
        ++pos;
    }
}

uint16_t js8_crc12(const uint8_t bytes[11])
{
    unsigned crc = 0;
    for (unsigned i = 0; i < 88u; ++i) {
        unsigned carry = crc & 0x800u;
        unsigned bit = i < 75u ? (unsigned)read_bits(bytes, i, 1u) : 0u;
        crc = ((crc << 1) | bit) & 0xfffu;
        if (carry)
            crc ^= 0xc06u;
    }
    return (uint16_t)(crc ^ 42u);
}

uint16_t js8_frame_hash(const uint8_t bytes[11])
{
    /* Include the frame flags via the CRC. A second fold reduces collisions
       between different frames sharing a 12-bit CRC. */
    return (uint16_t)(js8_crc12(bytes) ^ ((uint16_t)bytes[0] << 8) ^ bytes[4]);
}

void js8_encode_frame_bytes(const uint8_t bytes[11], uint8_t tones[FT8_TX_SYMBOLS])
{
    for (unsigned block = 0; block < 3u; ++block)
        ft8_rt_memcpy(tones + block * 36u, js8_costas_pattern, sizeof(js8_costas_pattern));
    for (unsigned i = 0; i < 29u; ++i) {
        unsigned parity = 0;
        for (unsigned j = 3u * i; j < 3u * i + 3u; ++j) {
            unsigned bit = 0;
            for (unsigned k = 0; k < 11u; ++k) {
                unsigned x = bytes[k] & js8_generator[j][k];
                x ^= x >> 4;
                x ^= x >> 2;
                x ^= x >> 1;
                bit ^= x & 1u;
            }
            parity = (parity << 1) | bit;
        }
        tones[7u + i] = (uint8_t)parity;
        tones[43u + i] = (uint8_t)read_bits(bytes, 3u * i, 3u);
    }
}

static void encode_frame(uint8_t bytes[11], unsigned flags, uint8_t tones[FT8_TX_SYMBOLS])
{
    write_bits(bytes, 72, 3, flags);
    write_bits(bytes, 75, 12, js8_crc12(bytes));
    js8_encode_frame_bytes(bytes, tones);
}

int js8_encode_text(const char *text, uint8_t tones[JS8_TX_FRAMES][FT8_TX_SYMBOLS])
{
    if (!text || !text[0])
        return -1;
    int frames = 0;
    while (*text && frames < JS8_TX_FRAMES) {
        uint8_t bytes[11] = { 0x80 };
        unsigned pos = 2;
        while (*text) {
            char ch = *text;
            if (ch >= 'a' && ch <= 'z')
                ch -= 'a' - 'A';
            unsigned c = 0;
            while (c < sizeof(huffman) / sizeof(huffman[0]) && huffman[c].ch != ch)
                ++c;
            if (c == sizeof(huffman) / sizeof(huffman[0]))
                return -1;
            if (pos + huffman[c].len >= JS8_PAYLOAD_BITS)
                break;
            write_bits(bytes, pos, huffman[c].len, huffman[c].bits);
            pos += huffman[c].len;
            ++text;
        }
        for (++pos; pos < JS8_PAYLOAD_BITS; ++pos)
            write_bits(bytes, pos, 1, 1);
        encode_frame(bytes, (frames == 0 ? 1u : 0u) | (*text ? 0u : 2u), tones[frames]);
        ++frames;
    }
    return *text ? -1 : frames;
}

static const uint8_t *symbol_row(const ftx_waterfall_t *wf, const ftx_candidate_t *cand, int block)
{
    return wf->mag + block * wf->block_stride
         + (cand->time_sub * wf->freq_osr + cand->freq_sub) * wf->num_bins + cand->freq_offset;
}

int js8_find_candidates(const ftx_waterfall_t *wf, int cap, ftx_candidate_t *out)
{
    int count = 0;
    for (int t = -3; t <= wf->num_blocks - 72; ++t) {
        for (int ts = 0; ts < wf->time_osr; ++ts) {
            for (int fs = 0; fs < wf->freq_osr; ++fs) {
                for (int f = 0; f + 7 < wf->num_bins; ++f) {
                    ftx_candidate_t cand = { .time_offset = t, .time_sub = ts, .freq_sub = fs, .freq_offset = f };
                    int score = 0;
                    int terms = 0;
                    for (int b = 0; b < 3; ++b) {
                        for (int n = 0; n < 7; ++n) {
                            int block = t + b * 36 + n;
                            if (block < 0 || block >= wf->num_blocks)
                                continue;
                            const uint8_t *row = symbol_row(wf, &cand, block);
                            unsigned tone = js8_costas_pattern[n];
                            if (tone > 0) {
                                score += row[tone] - row[tone - 1u];
                                ++terms;
                            }
                            score += row[tone] - row[tone + 1u];
                            ++terms;
                            if (n > 0 && block > 0) {
                                score += row[tone] - symbol_row(wf, &cand, block - 1)[tone];
                                ++terms;
                            }
                        }
                    }
                    if (terms == 0)
                        continue;
                    cand.score = score / terms;
                    if (cand.score < 11 || (count == cap && cand.score <= out[cap - 1].score))
                        continue;
                    int i = count < cap ? count++ : cap - 1;
                    while (i > 0 && out[i - 1].score < cand.score) {
                        out[i] = out[i - 1];
                        --i;
                    }
                    out[i] = cand;
                }
            }
        }
    }
    return count;
}

static float s_js8_llr[JS8_BITS];
static float s_js8_messages[JS8_INFO_BITS][7];

static int decode_ldpc(const ftx_waterfall_t *wf, const ftx_candidate_t *cand, uint8_t bytes[11])
{
    float *llr = s_js8_llr;
    uint8_t hard0[JS8_BITS];
    ft8_rt_memset(s_js8_messages, 0, sizeof(s_js8_messages));
    for (int i = 0; i < 58; ++i) {
        int block = cand->time_offset + i + (i < 29 ? 7 : 14);
        if (block < 0 || block >= wf->num_blocks)
            return 0;
        const uint8_t *row = symbol_row(wf, cand, block);
        for (unsigned b = 0; b < 3u; ++b) {
            unsigned mask = 4u >> b;
            int zero = 0, one = 0;
            for (unsigned tone = 0; tone < 8; ++tone) {
                if (tone & mask) {
                    if (row[tone] > one) one = row[tone];
                } else if (row[tone] > zero) {
                    zero = row[tone];
                }
            }
            float v = (float)(zero - one) * 0.2f;
            llr[i * 3 + b] = v;
            hard0[i * 3 + b] = (uint8_t)(v < 0.0f);
        }
    }
    for (int iter = 0; iter < 18; ++iter) {
        unsigned errors = 0;
        for (unsigned r = 0; r < JS8_INFO_BITS; ++r) {
            unsigned parity = 0;
            for (unsigned j = 0; j < js8_checks[r][0]; ++j)
                parity ^= llr[js8_checks[r][j + 1u]] < 0.0f;
            errors += parity;
        }
        if (errors == 0) {
            unsigned nhard = 0u;
            for (unsigned b = 0u; b < JS8_BITS; ++b) {
                if ((uint8_t)(llr[b] < 0.0f) != hard0[b])
                    ++nhard;
            }
            if (nhard > 33u)
                return 0;
            for (unsigned b = 0; b < JS8_INFO_BITS; ++b)
                write_bits(bytes, b, 1, llr[JS8_INFO_BITS + b] < 0.0f);
            return js8_crc12(bytes) == read_bits(bytes, 75, 12);
        }
        for (unsigned r = 0; r < JS8_INFO_BITS; ++r) {
            unsigned len = js8_checks[r][0];
            unsigned parity = 0, min_index = 0;
            float first = 1e9f, second = 1e9f;
            float extrinsic[7];
            for (unsigned j = 0; j < len; ++j) {
                float v = llr[js8_checks[r][j + 1u]] - s_js8_messages[r][j];
                extrinsic[j] = v;
                parity ^= v < 0.0f;
                float amp = v < 0.0f ? -v : v;
                if (amp < first) {
                    second = first;
                    first = amp;
                    min_index = j;
                } else if (amp < second) {
                    second = amp;
                }
            }
            for (unsigned j = 0; j < len; ++j) {
                float v = 0.78f * (j == min_index ? second : first);
                if (parity ^ (extrinsic[j] < 0.0f))
                    v = -v;
                s_js8_messages[r][j] = v;
                llr[js8_checks[r][j + 1u]] = extrinsic[j] + v;
            }
        }
    }
    return 0;
}

static int fs_read_exact(const fsx_v3_ctx *k, fsx_v3_file_t file, void *dst, uint32_t bytes)
{
    uint8_t *p = (uint8_t *)dst;
    uint32_t rem = bytes;
    while (rem > 0u) {
        uint32_t got = 0u;
        if (k->fs.read(file, p, rem, &got) != FSX_V3_OK || got == 0u)
            return -1;
        p += got;
        rem -= got;
    }
    return 0;
}

static int fs_skip_bytes(const fsx_v3_ctx *k, fsx_v3_file_t file, uint32_t target_off, uint32_t *cur_off)
{
    if (cur_off && *cur_off == target_off)
        return 0;
    if (k->fs.seek && k->fs.seek(file, (int32_t)target_off, 0) == FSX_V3_OK) {
        if (cur_off) *cur_off = target_off;
        return 0;
    }
    if (!cur_off || target_off < *cur_off)
        return -1;
    uint8_t buf[256];
    uint32_t skip = target_off - *cur_off;
    while (skip > 0u) {
        uint32_t chunk = skip < sizeof(buf) ? skip : (uint32_t)sizeof(buf);
        if (fs_read_exact(k, file, buf, chunk) != 0)
            return -1;
        *cur_off += chunk;
        skip -= chunk;
    }
    return 0;
}

/* RAM cache for hot dictionary page 00.BIN (top 1024 most common words) to eliminate
   redundant SD I/O and 2-FD contention with FONT.FXF. */
static uint8_t *s_jsc_p0_buf = NULL;
static uint32_t s_jsc_p0_size = 0u;
static const struct ft8_app *s_jsc_p0_owner = NULL;
static const fsx_v3_ctx *s_jsc_p0_ctx = NULL;

void js8_dict_cache_reset(void)
{
    s_jsc_p0_buf = NULL;
    s_jsc_p0_size = 0u;
    s_jsc_p0_owner = NULL;
    s_jsc_p0_ctx = NULL;
}

static void js8_try_load_page0(const fsx_v3_ctx *k)
{
    if (!k || !k->fs.open || !k->fs.read || !k->fs.close || !S)
        return;
    if (s_jsc_p0_buf && s_jsc_p0_owner == S && s_jsc_p0_ctx == k)
        return;
    if (k->fs.mounted && k->fs.mounted() == 0u)
        return;

    uint32_t sz = 0u;
    if (k->fs.stat) {
        fsx_v3_file_stat_t st;
        if (k->fs.stat(JS8_JSC_DIR "\\00.BIN", &st) == FSX_V3_OK && !st.is_dir &&
            st.size >= 2050u && st.size <= 32768u)
            sz = st.size;
    }
    if (sz == 0u)
        return;

    fsx_v3_file_t file = k->fs.open(JS8_JSC_DIR "\\00.BIN", "rb");
    if (file == 0u)
        return;
    uint8_t *buf = (uint8_t *)ft8_mem_alloc_fast(sz, 16u);
    if (!buf) {
        (void)k->fs.close(file);
        return;
    }
    if (fs_read_exact(k, file, buf, sz) != 0) {
        (void)k->fs.close(file);
        ft8_mem_free(buf);
        return;
    }
    (void)k->fs.close(file);
    s_jsc_p0_buf = buf;
    s_jsc_p0_size = sz;
    s_jsc_p0_owner = S;
    s_jsc_p0_ctx = k;
}

struct js8_dict_session {
    int           open_page;
    fsx_v3_file_t file;
    uint32_t      cur_off;
};

static void js8_dict_session_close(const fsx_v3_ctx *k, struct js8_dict_session *ds)
{
    if (ds && ds->file != 0u && k && k->fs.close)
        (void)k->fs.close(ds->file);
    if (ds) {
        ds->file = 0u;
        ds->open_page = -1;
        ds->cur_off = 0u;
    }
}

/* Separate 1024-word dictionary pages limit each lookup to a small seek + read
   under I:\FTX-1\APP\DATA\js8\JSC\%02X.BIN with strictly one open file handle,
   reused across words within one frame and RAM-cached for hot page 00.BIN. */
static int dict_word(const fsx_v3_ctx *k, struct js8_dict_session *ds,
                     unsigned idx, char *out, size_t cap)
{
    if (!k || !k->fs.open || !k->fs.read || !k->fs.close || !out || cap == 0u)
        return -1;
    if (k->fs.mounted && k->fs.mounted() == 0u)
        return -1;

    unsigned page = idx / 1024u;
    unsigned slot = idx % 1024u;
    if (page == 0u) {
        if (!s_jsc_p0_buf || s_jsc_p0_owner != S || s_jsc_p0_ctx != k) {
            /* Close any open session handle first to keep strictly <= 1 open FD. */
            js8_dict_session_close(k, ds);
            js8_try_load_page0(k);
        }
        if (s_jsc_p0_buf && s_jsc_p0_owner == S && s_jsc_p0_ctx == k && s_jsc_p0_size >= 2050u) {
            uint32_t off_pos = slot * 2u;
            uint16_t o0 = (uint16_t)s_jsc_p0_buf[off_pos] |
                          ((uint16_t)s_jsc_p0_buf[off_pos + 1u] << 8);
            uint16_t o1 = (uint16_t)s_jsc_p0_buf[off_pos + 2u] |
                          ((uint16_t)s_jsc_p0_buf[off_pos + 3u] << 8);
            if (o0 < 2050u || o1 <= o0 || (uint32_t)o1 > s_jsc_p0_size)
                return -1;
            size_t len = (size_t)(o1 - o0);
            if (len >= cap)
                len = cap - 1u;
            ft8_rt_memcpy(out, s_jsc_p0_buf + o0, len);
            for (size_t i = 0u; i < len; ++i) {
                if ((unsigned char)out[i] < 32u || (unsigned char)out[i] > 126u)
                    out[i] = '?';
            }
            out[len] = '\0';
            return (int)len;
        }
    }

    if (ds->open_page != (int)page || ds->file == 0u) {
        js8_dict_session_close(k, ds);
        char path[80];
        ft8_rt_snprintf(path, sizeof(path), JS8_JSC_DIR "\\%02X.BIN", page);
        ds->file = k->fs.open(path, "rb");
        if (ds->file == 0u)
            return -1;
        ds->open_page = (int)page;
        ds->cur_off = 0u;
    }

    uint16_t offsets[2] = {0, 0};
    uint32_t off_pos = slot * 2u;
    if (fs_skip_bytes(k, ds->file, off_pos, &ds->cur_off) != 0) {
        /* If seek is unsupported and we needed to rewind, reopen once. */
        js8_dict_session_close(k, ds);
        char path[80];
        ft8_rt_snprintf(path, sizeof(path), JS8_JSC_DIR "\\%02X.BIN", page);
        ds->file = k->fs.open(path, "rb");
        if (ds->file == 0u)
            return -1;
        ds->open_page = (int)page;
        ds->cur_off = 0u;
        if (fs_skip_bytes(k, ds->file, off_pos, &ds->cur_off) != 0)
            return -1;
    }
    if (fs_read_exact(k, ds->file, offsets, (uint32_t)sizeof(offsets)) != 0)
        return -1;
    ds->cur_off += (uint32_t)sizeof(offsets);
    if (offsets[0] < 2050u || offsets[0] < off_pos + 4u || offsets[1] <= offsets[0])
        return -1;
    if (fs_skip_bytes(k, ds->file, offsets[0], &ds->cur_off) != 0)
        return -1;
    size_t len = (size_t)(offsets[1] - offsets[0]);
    if (len >= cap)
        len = cap - 1u;
    if (fs_read_exact(k, ds->file, out, (uint32_t)len) != 0)
        return -1;
    ds->cur_off += (uint32_t)len;
    for (size_t i = 0u; i < len; ++i) {
        if ((unsigned char)out[i] < 32u || (unsigned char)out[i] > 126u)
            out[i] = '?';
    }
    out[len] = '\0';
    return (int)len;
}

static int unpack_data(const uint8_t *bytes, unsigned flags, const fsx_v3_ctx *k, char *text, size_t cap)
{
    int fast = (flags & 4u) != 0u;
    unsigned pos = fast ? 0u : 2u;
    int compressed = fast || read_bits(bytes, 1u, 1u);
    unsigned end = JS8_PAYLOAD_BITS;
    while (end > pos && read_bits(bytes, end - 1u, 1u))
        --end;
    if (end <= pos)
        return JS8_UNPACK_FAIL;
    --end;
    size_t len = 0u;
    int dict_missing = 0;
    unsigned word_count = 0u;
    struct js8_dict_session ds = { -1, 0u, 0u };

    while (pos < end) {
        if (compressed) {
            unsigned prefix = 0u, digit;
            do {
                if (pos + 4u > end) {
                    js8_dict_session_close(k, &ds);
                    return JS8_UNPACK_FAIL;
                }
                digit = (unsigned)read_bits(bytes, pos, 4u);
                pos += 4u;
                if (digit >= 7u)
                    prefix = prefix * 9u + digit - 6u;
                if (prefix > 262144u / 7u) {
                    js8_dict_session_close(k, &ds);
                    return JS8_UNPACK_FAIL;
                }
            } while (digit >= 7u);
            unsigned idx = prefix * 7u + digit;
            if (pos >= end || idx >= 262144u) {
                js8_dict_session_close(k, &ds);
                return JS8_UNPACK_FAIL;
            }
            unsigned has_space = (unsigned)read_bits(bytes, pos++, 1u);
            ++word_count;
            if (!dict_missing && len + 1u < cap) {
                int n = dict_word(k, &ds, idx, text + len, cap - len);
                if (n < 0) {
                    /* Continue validating the entire remaining bitstream before accepting. */
                    dict_missing = 1;
                } else {
                    len += (size_t)n;
                    if (has_space && len + 1u < cap)
                        text[len++] = ' ';
                }
            }
        } else {
            unsigned i = 0u;
            for (; i < sizeof(huffman) / sizeof(huffman[0]); ++i) {
                if (pos + huffman[i].len <= end && read_bits(bytes, pos, huffman[i].len) == huffman[i].bits)
                    break;
            }
            if (i == sizeof(huffman) / sizeof(huffman[0])) {
                js8_dict_session_close(k, &ds);
                return JS8_UNPACK_FAIL;
            }
            if (len + 1u < cap)
                text[len++] = huffman[i].ch;
            pos += huffman[i].len;
        }
    }
    js8_dict_session_close(k, &ds);
    if (dict_missing) {
        if (word_count == 0u)
            return JS8_UNPACK_FAIL;
        ft8_rt_strlcpy(text, "[JS8 TEXT: DICTIONARY MISSING]", cap);
        return JS8_UNPACK_DICT_MISSING;
    }
    text[len] = '\0';
    return (len != 0u) ? JS8_UNPACK_OK : JS8_UNPACK_FAIL;
}

static void unpack_call50(uint64_t value, char call[12])
{
    char chars[11];
    for (int i = 10; i >= 0; --i) {
        unsigned base = i == 3 || i == 7 ? 2u : (i == 0 ? 39u : 38u);
        unsigned n = (unsigned)(value % base);
        value /= base;
        chars[i] = base == 2u ? (n ? '/' : ' ') : alphabet[n];
    }
    unsigned len = 0;
    for (unsigned i = 0; i < sizeof(chars); ++i) {
        if (chars[i] != ' ')
            call[len++] = chars[i];
    }
    call[len] = '\0';
}

static int js8_valid_call(const char *s, int allow_group, int allow_hash)
{
    if (!s || !s[0])
        return 0;
    if (ft8_rt_strcmp(s, "<....>") == 0)
        return allow_hash ? 1 : 0;
    size_t len = ft8_rt_strlen(s);
    if (len < 3u || len > 13u)
        return 0;
    if (s[0] == '@') {
        if (!allow_group)
            return 0;
        int has_alpha = 0;
        for (size_t i = 1u; i < len; ++i) {
            char c = s[i];
            if (c >= 'A' && c <= 'Z') {
                has_alpha = 1;
            } else if ((c >= '0' && c <= '9') || c == '/') {
                if (c == '/' && (i == 1u || i + 1u == len || s[i - 1u] == '/'))
                    return 0;
            } else {
                return 0;
            }
        }
        return has_alpha;
    }
    if (s[0] == '/' || s[len - 1u] == '/')
        return 0;
    int has_alpha = 0, has_digit = 0;
    int seg_alpha = 0, seg_digit = 0, best_seg_ok = 0;
    size_t seg_len = 0u;
    for (size_t i = 0u; i <= len; ++i) {
        char c = s[i];
        if (c == '/' || c == '\0') {
            if (seg_len == 0u)
                return 0;
            if (seg_len >= 3u && seg_alpha && seg_digit)
                best_seg_ok = 1;
            seg_len = 0u;
            seg_alpha = 0;
            seg_digit = 0;
            continue;
        }
        if (c >= 'A' && c <= 'Z') {
            has_alpha = 1;
            seg_alpha = 1;
        } else if (c >= '0' && c <= '9') {
            has_digit = 1;
            seg_digit = 1;
        } else {
            return 0;
        }
        ++seg_len;
    }
    return has_alpha && has_digit && best_seg_ok;
}

static void unpack_call28(unsigned value, unsigned portable, char call[14])
{
    enum { CALL_BASE = 37 * 36 * 10 * 27 * 27 * 27 };
    if (value >= CALL_BASE) {
        static const char *const groups[] = {
            "<....>", "<....>", "@ALLCALL", "@JS8NET",
            "@DX/NA", "@DX/SA", "@DX/EU", "@DX/AS", "@DX/AF", "@DX/OC", "@DX/AN",
            "@REGION/1", "@REGION/2", "@REGION/3",
            "@GROUP/0", "@GROUP/1", "@GROUP/2", "@GROUP/3", "@GROUP/4",
            "@GROUP/5", "@GROUP/6", "@GROUP/7", "@GROUP/8", "@GROUP/9",
            "@COMMAND", "@CONTROL", "@NET", "@NTS",
            "@RESERVE/0", "@RESERVE/1", "@RESERVE/2", "@RESERVE/3", "@RESERVE/4",
            "@APRSIS", "@RAGCHEW", "@JS8", "@EMCOMM", "@ARES", "@MARS", "@AMRRON",
            "@RACES", "@RAYNET", "@RADAR", "@SKYWARN", "@CQ", "@HB", "@QSO",
            "@QSOPARTY", "@CONTEST", "@FIELDDAY", "@SOTA", "@IOTA", "@POTA", "@QRP", "@QRO",
        };
        unsigned idx = value - CALL_BASE;
        const char *special = idx < sizeof(groups) / sizeof(groups[0]) ? groups[idx] : "<....>";
        ft8_rt_strlcpy(call, special, 14u);
        return;
    }
    static const uint8_t bases[] = {37, 36, 10, 27, 27, 27};
    char chars[6];
    for (int i = 5; i >= 0; --i) {
        unsigned n = value % bases[i];
        value /= bases[i];
        chars[i] = alphabet[n + (i > 2 ? 10u : 0u)];
    }
    unsigned len = 0;
    for (unsigned i = 0; i < sizeof(chars); ++i) {
        if (chars[i] != ' ')
            call[len++] = chars[i];
    }
    call[len] = '\0';
    if (len >= 4u && call[0] == '3' && call[1] == 'D' && call[2] == '0') {
        ft8_rt_memmove(call + 3, call + 2, len - 1u);
        call[2] = 'A';
        ++len;
    } else if (len >= 2u && call[0] == 'Q' && call[1] >= 'A' && call[1] <= 'Z') {
        ft8_rt_memmove(call + 2, call + 1, len);
        call[0] = '3';
        call[1] = 'X';
        ++len;
    }
    if (portable)
        ft8_rt_strlcpy(call + len, "/P", 14u - len);
}

int js8_unpack_frame(const uint8_t bytes[11], const fsx_v3_ctx *k, char *text, size_t cap)
{
    unsigned flags = bytes[9] >> 5;
    if ((flags & 4u) || (bytes[0] & 0x80u))
        return unpack_data(bytes, flags, k, text, cap);
    unsigned type = bytes[0] >> 5;
    if (type == 3u) {
        static const char *const commands[] = {
            "SNR?", "DIT DIT", "NACK", "HEARING?", "GRID?", ">", "STATUS?", "STATUS",
            "HEARING", "MSG", "MSG TO:", "QUERY", "QUERY MSGS", "QUERY CALL", "ACK", "GRID",
            "INFO?", "INFO", "FB", "HW CPY?", "SK", "RR", "QSL?", "QSL",
            "CMD", "SNR", "NO", "YES", "73", "HEARTBEAT SNR", "AGN?", "",
        };
        char from[14], to[14];
        unsigned cmd = (unsigned)read_bits(bytes, 59, 5);
        unsigned extra = bytes[8] & 63u;
        unpack_call28((unsigned)read_bits(bytes, 3, 28), bytes[8] & 128u, from);
        unpack_call28((unsigned)read_bits(bytes, 31, 28), bytes[8] & 64u, to);
        if (!js8_valid_call(from, 0, 1) || !js8_valid_call(to, 1, 1))
            return JS8_UNPACK_FAIL;
        if (ft8_rt_strcmp(from, "<....>") == 0 && ft8_rt_strcmp(to, "<....>") == 0)
            return JS8_UNPACK_FAIL;
        if (extra)
            ft8_rt_snprintf(text, cap, "%s: %s %s %d", from, to, commands[cmd], (int)extra - 31);
        else
            ft8_rt_snprintf(text, cap, "%s: %s %s", from, to, commands[cmd]);
        return JS8_UNPACK_OK;
    }
    char call[12];
    unpack_call50(read_bits(bytes, 3, 50), call);
    if (!js8_valid_call(call, 1, 0))
        return JS8_UNPACK_FAIL;
    unsigned info = (unsigned)read_bits(bytes, 53, 16);
    unsigned grid = info & 0x7fffu;
    char loc[5] = "";
    if (grid < 32400u && type != 2u) {
        unsigned lon = 179u - grid / 180u;
        unsigned lat = grid % 180u;
        loc[0] = 'A' + lon / 10u;
        loc[1] = 'A' + lat / 10u;
        loc[2] = '0' + lon % 10u;
        loc[3] = '0' + lat % 10u;
    }
    static const char *const cq[] = { "CQ CQ CQ", "CQ DX", "CQ QRP", "CQ CONTEST",
                                      "CQ FIELD", "CQ FD", "CQ CQ", "CQ" };
    const char *label = type == 0u ? ((info & 0x8000u) ? cq[bytes[8] & 7u] : "HB") : "CALL";
    ft8_rt_snprintf(text, cap, "%s %s %s", label, call, loc);
    return JS8_UNPACK_OK;
}

int js8_decode_candidate(const ftx_waterfall_t *wf, const ftx_candidate_t *cand,
                         uint8_t bytes[11], uint16_t *hash)
{
    ft8_rt_memset(bytes, 0, 11u);
    if (!decode_ldpc(wf, cand, bytes))
        return 0;
    *hash = js8_frame_hash(bytes);
    return 1;
}
