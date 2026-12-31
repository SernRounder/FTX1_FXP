#include <stdint.h>

#include "fsx_v3_font.h"
#include "fsx_v3_format.h"

#define FTX_HEADER_BYTES 64u
#define FTX_VERSION 1u
#define FTX_MAX_RANGES 4096u
#define FTX_MAX_SIZES 4u
#define FTX_PAGE_GLYPHS_MAX 32u
#define FTX_PAGE_RAW_MAX FSX_FONT_PAGE_RAW_BYTES
#define FTX_RLE_RAW_FLAG 0x8000u
#define FTX_DISPLAY_W 800
#define FTX_DISPLAY_H 480
#define FTX_CACHE_KEY_SOURCE_SHIFT 23u
#define FTX_CACHE_KEY_SIZE_SHIFT 21u
#define FTX_CACHE_BUCKETS 256u
#define FTX_CACHE_ENTRY_BYTES (FSX_FONT_GLYPH_CACHE_ENTRIES * 14u)
#define FTX_CACHE_BUCKET_BYTES (FTX_CACHE_BUCKETS * 2u)
#define FTX_CACHE_TABLE_BYTES (FTX_CACHE_ENTRY_BYTES + FTX_CACHE_BUCKET_BYTES)
#define FTX_GLYPH_MISSING 0u
#define FTX_GLYPH_READY 1u
#define FTX_GLYPH_UNAVAILABLE 2u
#define FTX_RAW_FAT_FOPEN  0x6046995Cu
#define FTX_RAW_FAT_FCLOSE 0x60469E90u
#define FTX_RAW_FAT_FSEEK  0x6046B5F0u
#define FTX_RAW_FAT_FTELL  0x6046B660u

typedef struct {
    uint32_t start_cp;
    uint16_t count;
    uint32_t first_glyph;
} __attribute__((packed)) ftx_range_t;

typedef struct {
    uint16_t px_size;
    uint16_t line_height;
    uint32_t glyph_count;
    uint32_t page_count;
    uint32_t page_dir_offset;
} __attribute__((packed)) ftx_size_t;

typedef struct {
    uint32_t file_offset;
    uint16_t encoded_size;
    uint16_t raw_size;
} __attribute__((packed)) ftx_page_t;

typedef struct {
    uint8_t width;
    uint8_t height;
    int8_t xoff;
    int8_t yoff;
    uint8_t advance;
    uint8_t flags;
    uint16_t data_offset;
} __attribute__((packed)) ftx_glyph_t;

typedef struct {
    uint32_t file_size;
    uint32_t glyph_count;
    uint32_t range_count;
    uint16_t size_count;
    uint16_t page_glyphs;
    uint32_t range_offset;
    uint32_t size_offset;
    uint32_t index_bytes;
    uint32_t data_offset;
    uint8_t *index;
    const uint8_t *mem_data;
    void *file;
    uint32_t file_base;
    uint32_t segment_size;
    uint32_t is_external;
    uint32_t valid;
} ftx_source_t;

typedef struct __attribute__((packed)) {
    uint32_t key;
    uint32_t stamp;
    uint16_t data_offset;
    uint16_t data_size;
    uint16_t next;
} ftx_cache_entry_t;

typedef struct {
    const fsx_api_t *legacy;
    uint8_t *workspace;
    uint32_t workspace_bytes;
    uint32_t (*io_allowed)(void);
    void (*draw_ascii)(uint32_t, int32_t, int32_t, uint8_t, uint16_t, uint32_t);
    ftx_source_t system;
    ftx_source_t supplement;
    uint8_t *cache;
    ftx_cache_entry_t *cache_entries;
    uint16_t *cache_buckets;
    uint32_t cache_bytes;
    uint32_t cache_used;
    uint32_t cache_clock;
    uint32_t index_used;
    uint32_t cache_hits;
    uint32_t cache_misses;
    uint32_t cache_evictions;
    uint32_t supplement_reserved_bytes;
} ftx_runtime_t;

typedef struct {
    ftx_source_t *source;
    const uint8_t *mem_ptr;
    uint32_t remaining;
    uint32_t buffered;
    uint32_t cursor;
    uint8_t bytes[256];
} ftx_stream_t;

typedef struct {
    ftx_stream_t input;
    uint32_t expected_crc;
    uint32_t raw_size;
    uint32_t out_count;
    uint32_t crc;
    uint32_t is_raw;
    uint32_t literal_remaining;
    uint32_t repeat_remaining;
    uint8_t repeat_value;
} ftx_page_decoder_t;

static ftx_runtime_t g_font;
static const char g_font_path[] = "I:\\FTX-1\\APP\\UI\\FONT.FXF";

static uint16_t read_le16(const uint8_t *p)
{
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8));
}

static uint32_t read_le32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static uint32_t crc_update(uint32_t crc, const uint8_t *data, uint32_t bytes)
{
    for (uint32_t i = 0u; i < bytes; ++i) {
        crc ^= data[i];
        for (uint32_t bit = 0u; bit < 8u; ++bit)
            crc = (crc >> 1) ^ ((crc & 1u) ? 0xEDB88320u : 0u);
    }
    return crc;
}

static uint32_t crc32(const uint8_t *data, uint32_t bytes)
{
    return ~crc_update(0xFFFFFFFFu, data, bytes);
}

static uint32_t io_allowed(void)
{
    return g_font.io_allowed ? g_font.io_allowed() : 0u;
}

static uint32_t read_at(ftx_source_t *source, uint32_t offset, void *dst, uint32_t bytes)
{
    uint32_t absolute;
    if (!source || bytes == 0u || offset > source->file_size ||
        bytes > source->file_size - offset)
        return 0u;
    if (source->mem_data != 0) {
        uint8_t *out = (uint8_t *)dst;
        const uint8_t *src = source->mem_data + offset;
        for (uint32_t i = 0u; i < bytes; ++i)
            out[i] = src[i];
        return 1u;
    }
    if (!source->file || !g_font.legacy || !g_font.legacy->sd_fseek ||
        !g_font.legacy->sd_fread || source->file_base > 0x7FFFFFFFu - offset)
        return 0u;
    absolute = source->file_base + offset;
    if (absolute > 0x7FFFFFFFu - bytes ||
        g_font.legacy->sd_fseek(source->file, (int32_t)absolute, FSX_SEEK_SET) != 0)
        return 0u;
    return g_font.legacy->sd_fread(dst, 1u, bytes, source->file) == bytes;
}

static uint32_t stream_fill(ftx_stream_t *stream)
{
    uint32_t amount;
    if (stream->remaining == 0u)
        return 0u;
    amount = stream->remaining > sizeof(stream->bytes) ?
             (uint32_t)sizeof(stream->bytes) : stream->remaining;
    if (stream->source && stream->source->mem_data != 0) {
        if (!stream->mem_ptr)
            return 0u;
        for (uint32_t i = 0u; i < amount; ++i)
            stream->bytes[i] = stream->mem_ptr[i];
        stream->mem_ptr += amount;
        stream->remaining -= amount;
        stream->buffered = amount;
        stream->cursor = 0u;
        return 1u;
    }
    if (!g_font.legacy || !g_font.legacy->sd_fread)
        return 0u;
    amount = g_font.legacy->sd_fread(stream->bytes, 1u, amount, stream->source->file);
    if (amount == 0u)
        return 0u;
    stream->remaining -= amount;
    stream->buffered = amount;
    stream->cursor = 0u;
    return 1u;
}

static uint32_t stream_byte(ftx_stream_t *stream, uint8_t *out)
{
    if (stream->cursor >= stream->buffered && !stream_fill(stream))
        return 0u;
    *out = stream->bytes[stream->cursor++];
    return 1u;
}

static uint32_t validate_index(ftx_source_t *source, uint32_t max_index_end)
{
    const uint8_t *index = source->index;
    uint32_t ordinal = 0u;
    uint32_t previous_end = 0u;
    uint32_t dir_cursor;
    uint32_t previous_page_end = source->data_offset;
    if (!index || source->range_count == 0u || source->range_count > FTX_MAX_RANGES ||
        source->size_count == 0u || source->size_count > FTX_MAX_SIZES ||
        source->page_glyphs != FTX_PAGE_GLYPHS_MAX ||
        source->range_offset != FTX_HEADER_BYTES || source->range_offset > max_index_end ||
        source->range_count > (max_index_end - source->range_offset) / 10u ||
        source->size_offset != source->range_offset + source->range_count * 10u ||
        source->size_offset > max_index_end ||
        source->size_count > (max_index_end - source->size_offset) / 16u)
        return 0u;
    dir_cursor = source->size_offset + source->size_count * 16u;
    for (uint32_t i = 0u; i < source->range_count; ++i) {
        const ftx_range_t *range = (const ftx_range_t *)(const void *)(
            index + source->range_offset - FTX_HEADER_BYTES + i * 10u);
        uint32_t end = range->start_cp + range->count;
        if (range->count == 0u || end < range->start_cp || range->start_cp > 0x10FFFFu ||
            end > 0x110000u || range->first_glyph != ordinal ||
            (i != 0u && range->start_cp < previous_end))
            return 0u;
        ordinal += range->count;
        previous_end = end;
    }
    if (ordinal != source->glyph_count)
        return 0u;
    for (uint32_t i = 0u; i < source->size_count; ++i) {
        const ftx_size_t *size = (const ftx_size_t *)(const void *)(
            index + source->size_offset - FTX_HEADER_BYTES + i * 16u);
        uint32_t expected_pages = (source->glyph_count + FTX_PAGE_GLYPHS_MAX - 1u) >> 5;
        if (size->px_size == 0u || size->line_height == 0u ||
            size->glyph_count != source->glyph_count || size->page_count != expected_pages ||
            size->page_dir_offset != dir_cursor ||
            size->page_dir_offset > max_index_end ||
            size->page_count > (max_index_end - size->page_dir_offset) / 8u)
            return 0u;
        dir_cursor += size->page_count * 8u;
        for (uint32_t p = 0u; p < size->page_count; ++p) {
            const ftx_page_t *page = (const ftx_page_t *)(const void *)(
                index + size->page_dir_offset - FTX_HEADER_BYTES + p * 8u);
            uint32_t encoded = page->encoded_size & 0x7FFFu;
            if ((page->encoded_size & 0x7FFFu) == 0u || page->raw_size < 4u ||
                page->raw_size > FTX_PAGE_RAW_MAX || page->file_offset < source->data_offset ||
                page->file_offset > source->file_size ||
                (uint32_t)encoded + 4u > source->file_size - page->file_offset)
                return 0u;
            if (page->file_offset < previous_page_end)
                return 0u;
            previous_page_end = page->file_offset + 4u + encoded;
        }
    }
    return dir_cursor == max_index_end && previous_page_end == source->file_size;
}

static uint32_t parse_source(ftx_source_t *source, uint8_t *index_dst,
                             uint32_t index_capacity, uint32_t segment_size)
{
    uint8_t header[FTX_HEADER_BYTES];
    uint8_t check[FTX_HEADER_BYTES];
    uint32_t index_crc;
    if (!source || (!source->file && !source->mem_data) ||
        !read_at(source, 0u, header, sizeof(header)) ||
        header[0] != 'F' || header[1] != 'T' || header[2] != 'X' || header[3] != '1' ||
        read_le16(header + 4u) != FTX_VERSION || read_le16(header + 6u) != FTX_HEADER_BYTES ||
        read_le32(header + 8u) != 0u || read_le32(header + 52u) != 0u ||
        read_le32(header + 56u) != 0u || read_le32(header + 12u) != 0x10FFFFu)
        return 0u;
    for (uint32_t i = 0u; i < sizeof(check); ++i)
        check[i] = header[i];
    uint32_t expected_header_crc = read_le32(check + 60u);
    check[60] = check[61] = check[62] = check[63] = 0u;
    if (crc32(check, sizeof(check)) != expected_header_crc)
        return 0u;
    source->file_size = read_le32(header + 16u);
    source->glyph_count = read_le32(header + 20u);
    source->range_count = read_le32(header + 24u);
    source->size_count = read_le16(header + 28u);
    source->page_glyphs = read_le16(header + 30u);
    source->range_offset = read_le32(header + 32u);
    source->size_offset = read_le32(header + 36u);
    source->index_bytes = read_le32(header + 40u);
    index_crc = read_le32(header + 44u);
    source->data_offset = read_le32(header + 48u);
    if (source->file_size < FTX_HEADER_BYTES || source->file_size > 0x7FFFFFFFu ||
        source->data_offset != FTX_HEADER_BYTES + source->index_bytes ||
        source->index_bytes == 0u || source->index_bytes > index_capacity ||
        source->data_offset > source->file_size ||
        (segment_size != 0u && source->file_size != segment_size))
        return 0u;
    source->index = index_dst;
    if (!read_at(source, FTX_HEADER_BYTES, index_dst, source->index_bytes) ||
        crc32(index_dst, source->index_bytes) != index_crc ||
        !validate_index(source, source->data_offset))
        return 0u;
    source->valid = 1u;
    return 1u;
}

static uint32_t source_lookup(const ftx_source_t *source, uint32_t cp, uint32_t *ordinal)
{
    uint32_t lo = 0u, hi;
    if (!source || source->valid == 0u || !ordinal)
        return 0u;
    hi = source->range_count;
    while (lo < hi) {
        uint32_t mid = lo + ((hi - lo) >> 1);
        const ftx_range_t *range = (const ftx_range_t *)(const void *)(
            source->index + source->range_offset - FTX_HEADER_BYTES + mid * 10u);
        if (cp < range->start_cp)
            hi = mid;
        else if (cp >= range->start_cp + range->count)
            lo = mid + 1u;
        else {
            *ordinal = range->first_glyph + cp - range->start_cp;
            return 1u;
        }
    }
    return 0u;
}

static uint32_t page_decoder_begin(ftx_source_t *source, const ftx_page_t *page,
                                   ftx_page_decoder_t *decoder)
{
    uint8_t crc_bytes[4];
    uint32_t encoded = page->encoded_size & 0x7FFFu;
    uint32_t page_absolute;
    uint32_t absolute;
    if (!source || !page || !decoder || encoded == 0u || page->raw_size > FTX_PAGE_RAW_MAX ||
        !read_at(source, page->file_offset, crc_bytes, sizeof(crc_bytes)))
        return 0u;
    if (source->mem_data != 0) {
        if (page->file_offset > source->file_size ||
            encoded + 4u > source->file_size - page->file_offset)
            return 0u;
        decoder->input.mem_ptr = source->mem_data + page->file_offset + 4u;
    } else {
        if (!io_allowed() || !source->file || !g_font.legacy || !g_font.legacy->sd_fseek ||
            !g_font.legacy->sd_fread || source->file_base > 0x7FFFFFFFu - page->file_offset)
            return 0u;
        page_absolute = source->file_base + page->file_offset;
        if (page_absolute > 0x7FFFFFFBu)
            return 0u;
        absolute = page_absolute + 4u;
        if (g_font.legacy->sd_fseek(source->file, (int32_t)absolute, FSX_SEEK_SET) != 0)
            return 0u;
        decoder->input.mem_ptr = 0;
    }
    decoder->expected_crc = read_le32(crc_bytes);
    decoder->raw_size = page->raw_size;
    decoder->out_count = 0u;
    decoder->crc = 0xFFFFFFFFu;
    decoder->is_raw = (page->encoded_size & FTX_RLE_RAW_FLAG) != 0u;
    decoder->literal_remaining = 0u;
    decoder->repeat_remaining = 0u;
    decoder->repeat_value = 0u;
    decoder->input.source = source;
    decoder->input.remaining = encoded;
    decoder->input.buffered = 0u;
    decoder->input.cursor = 0u;
    return 1u;
}

static uint32_t page_decoder_next(ftx_page_decoder_t *decoder, uint8_t *out)
{
    if (!decoder || !out || decoder->out_count >= decoder->raw_size)
        return 0u;
    if (decoder->is_raw != 0u) {
        if (!stream_byte(&decoder->input, out))
            return 0u;
    } else {
        for (;;) {
            if (decoder->literal_remaining != 0u) {
                if (!stream_byte(&decoder->input, out))
                    return 0u;
                --decoder->literal_remaining;
                break;
            }
            if (decoder->repeat_remaining != 0u) {
                *out = decoder->repeat_value;
                --decoder->repeat_remaining;
                break;
            }
            uint8_t token;
            if (!stream_byte(&decoder->input, &token))
                return 0u;
            if (token < 0x80u) {
                decoder->literal_remaining = (uint32_t)token + 1u;
            } else {
                decoder->repeat_remaining = (token & 0x7Fu) + 3u;
                if (!stream_byte(&decoder->input, &decoder->repeat_value))
                    return 0u;
            }
        }
    }
    decoder->crc = crc_update(decoder->crc, out, 1u);
    ++decoder->out_count;
    return 1u;
}

static uint32_t page_decoder_finish(const ftx_page_decoder_t *decoder)
{
    return decoder && decoder->out_count == decoder->raw_size &&
           decoder->literal_remaining == 0u && decoder->repeat_remaining == 0u &&
           decoder->input.remaining == 0u &&
           decoder->input.cursor == decoder->input.buffered &&
           ~decoder->crc == decoder->expected_crc;
}

static uint32_t cache_configure(void)
{
    uint32_t metadata_end;
    uint32_t avail_ws = g_font.workspace_bytes;
    if (g_font.supplement_reserved_bytes <= avail_ws)
        avail_ws -= g_font.supplement_reserved_bytes;
    else
        return 0u;
    if (!g_font.workspace || g_font.index_used > FSX_FONT_INDEX_BYTES ||
        g_font.index_used > avail_ws ||
        FTX_CACHE_TABLE_BYTES > avail_ws - g_font.index_used)
        return 0u;
    g_font.cache_entries = (ftx_cache_entry_t *)(void *)(g_font.workspace + g_font.index_used);
    g_font.cache_buckets = (uint16_t *)(void *)(g_font.workspace + g_font.index_used +
                                                FTX_CACHE_ENTRY_BYTES);
    metadata_end = g_font.index_used + FTX_CACHE_TABLE_BYTES;
    g_font.cache = g_font.workspace + metadata_end;
    g_font.cache_bytes = avail_ws - metadata_end;
    g_font.cache_used = 0u;
    g_font.cache_clock = 0u;
    for (uint32_t i = 0u; i < FSX_FONT_GLYPH_CACHE_ENTRIES; ++i) {
        uint8_t *entry = (uint8_t *)&g_font.cache_entries[i];
        for (uint32_t j = 0u; j < sizeof(ftx_cache_entry_t); ++j)
            entry[j] = 0u;
    }
    for (uint32_t i = 0u; i < FTX_CACHE_BUCKETS; ++i)
        g_font.cache_buckets[i] = 0u;
    return 1u;
}

static uint32_t cache_bucket(uint32_t key)
{
    key ^= key >> 16;
    key ^= key >> 8;
    return key & (FTX_CACHE_BUCKETS - 1u);
}

static void cache_hash_insert(uint32_t slot)
{
    ftx_cache_entry_t *entry = &g_font.cache_entries[slot];
    uint32_t bucket = cache_bucket(entry->key);
    entry->next = g_font.cache_buckets[bucket];
    g_font.cache_buckets[bucket] = (uint16_t)(slot + 1u);
}

static void cache_hash_remove(uint32_t slot)
{
    ftx_cache_entry_t *entry = &g_font.cache_entries[slot];
    uint32_t bucket = cache_bucket(entry->key);
    uint16_t cursor = g_font.cache_buckets[bucket];
    uint16_t previous = 0u;
    while (cursor != 0u) {
        uint32_t current = (uint32_t)cursor - 1u;
        if (current == slot) {
            uint16_t next = g_font.cache_entries[current].next;
            if (previous == 0u)
                g_font.cache_buckets[bucket] = next;
            else
                g_font.cache_entries[(uint32_t)previous - 1u].next = next;
            entry->next = 0u;
            return;
        }
        previous = cursor;
        cursor = g_font.cache_entries[current].next;
    }
}

static uint32_t next_cache_stamp(void)
{
    ++g_font.cache_clock;
    if (g_font.cache_clock == 0u) {
        for (uint32_t i = 0u; i < FSX_FONT_GLYPH_CACHE_ENTRIES; ++i)
            g_font.cache_entries[i].stamp = 0u;
        g_font.cache_clock = 1u;
    }
    return g_font.cache_clock;
}

static uint32_t glyph_cache_key(uint32_t cp, uint32_t source_id, uint32_t size_id)
{
    return cp | (size_id << FTX_CACHE_KEY_SIZE_SHIFT) |
           (source_id << FTX_CACHE_KEY_SOURCE_SHIFT);
}

static ftx_cache_entry_t *cache_find(uint32_t key)
{
    uint16_t cursor;
    if (!g_font.cache_entries || !g_font.cache_buckets)
        return 0;
    cursor = g_font.cache_buckets[cache_bucket(key)];
    while (cursor != 0u) {
        ftx_cache_entry_t *entry = &g_font.cache_entries[(uint32_t)cursor - 1u];
        if (entry->data_size != 0u && entry->key == key)
            return entry;
        cursor = entry->next;
    }
    return 0;
}

static void cache_compact(void)
{
    uint32_t old_cursor = 0u;
    uint32_t new_cursor = 0u;
    for (uint32_t step = 0u; step < FSX_FONT_GLYPH_CACHE_ENTRIES; ++step) {
        ftx_cache_entry_t *selected = 0;
        uint32_t selected_offset = UINT32_MAX;
        for (uint32_t i = 0u; i < FSX_FONT_GLYPH_CACHE_ENTRIES; ++i) {
            ftx_cache_entry_t *entry = &g_font.cache_entries[i];
            if (entry->data_size != 0u && entry->data_offset >= old_cursor &&
                entry->data_offset < selected_offset) {
                selected = entry;
                selected_offset = entry->data_offset;
            }
        }
        if (!selected)
            break;
        uint32_t bytes = selected->data_size;
        uint32_t old_offset = selected->data_offset;
        for (uint32_t i = 0u; i < bytes && new_cursor != old_offset; ++i)
            g_font.cache[new_cursor + i] = g_font.cache[old_offset + i];
        selected->data_offset = (uint16_t)new_cursor;
        old_cursor = old_offset + bytes;
        new_cursor += bytes;
    }
    g_font.cache_used = new_cursor;
}

static uint32_t cache_evict_lru(void)
{
    ftx_cache_entry_t *victim = 0;
    for (uint32_t i = 0u; i < FSX_FONT_GLYPH_CACHE_ENTRIES; ++i) {
        ftx_cache_entry_t *entry = &g_font.cache_entries[i];
        if (entry->data_size != 0u && (!victim || entry->stamp < victim->stamp))
            victim = entry;
    }
    if (!victim)
        return 0u;
    cache_hash_remove((uint32_t)(victim - g_font.cache_entries));
    if (g_font.cache_used >= victim->data_size)
        g_font.cache_used -= victim->data_size;
    else
        g_font.cache_used = 0u;
    victim->data_size = 0u;
    ++g_font.cache_evictions;
    return 1u;
}

static uint32_t cache_make_room(uint32_t bytes, uint32_t *slot_out)
{
    uint32_t slot;
    if (!g_font.cache || !g_font.cache_entries || bytes > g_font.cache_bytes || !slot_out)
        return 0u;
    for (;;) {
        slot = FSX_FONT_GLYPH_CACHE_ENTRIES;
        for (uint32_t i = 0u; i < FSX_FONT_GLYPH_CACHE_ENTRIES; ++i) {
            if (g_font.cache_entries[i].data_size == 0u) {
                slot = i;
                break;
            }
        }
        if (slot < FSX_FONT_GLYPH_CACHE_ENTRIES &&
            g_font.cache_used <= g_font.cache_bytes - bytes)
            break;
        if (!cache_evict_lru())
            return 0u;
    }
    cache_compact();
    for (slot = 0u; slot < FSX_FONT_GLYPH_CACHE_ENTRIES; ++slot)
        if (g_font.cache_entries[slot].data_size == 0u)
            break;
    if (slot >= FSX_FONT_GLYPH_CACHE_ENTRIES ||
        g_font.cache_used > g_font.cache_bytes - bytes)
        return 0u;
    *slot_out = slot;
    return 1u;
}

/* Decode the complete page stream, retaining only this glyph's metrics and bitmap. */
static uint32_t load_glyph_locked(ftx_source_t *source, uint32_t source_id,
                                  uint32_t size_id, uint32_t page_index,
                                  uint32_t in_page, uint32_t cp,
                                  ftx_glyph_t *glyph_out, const uint8_t **bitmap_out)
{
    uint8_t table[4u + FTX_PAGE_GLYPHS_MAX * sizeof(ftx_glyph_t)];
    ftx_page_decoder_t decoder;
    const ftx_size_t *size;
    const ftx_page_t *page;
    const ftx_glyph_t *page_glyph;
    uint32_t expected_glyphs, actual_glyphs, table_end, bitmap_bytes, needed;
    uint32_t slot, cache_offset;
    if (!source || !source->valid || size_id >= source->size_count)
        return 0u;
    size = (const ftx_size_t *)(const void *)(
        source->index + source->size_offset - FTX_HEADER_BYTES + size_id * 16u);
    if (page_index >= size->page_count)
        return 0u;
    page = (const ftx_page_t *)(const void *)(
        source->index + size->page_dir_offset - FTX_HEADER_BYTES + page_index * 8u);
    if (!page_decoder_begin(source, page, &decoder))
        return 0u;
    for (uint32_t i = 0u; i < 4u; ++i)
        if (!page_decoder_next(&decoder, &table[i]))
            return 0u;
    actual_glyphs = read_le16(table);
    expected_glyphs = source->glyph_count - page_index * FTX_PAGE_GLYPHS_MAX;
    if (expected_glyphs > source->page_glyphs)
        expected_glyphs = source->page_glyphs;
    if (actual_glyphs != expected_glyphs || actual_glyphs == 0u ||
        actual_glyphs > FTX_PAGE_GLYPHS_MAX || read_le16(table + 2u) != 0u)
        return 0u;
    table_end = 4u + actual_glyphs * (uint32_t)sizeof(ftx_glyph_t);
    if (table_end > page->raw_size)
        return 0u;
    for (uint32_t i = 4u; i < table_end; ++i)
        if (!page_decoder_next(&decoder, &table[i]))
            return 0u;
    for (uint32_t i = 0u; i < actual_glyphs; ++i) {
        const ftx_glyph_t *glyph = (const ftx_glyph_t *)(const void *)(
            table + 4u + i * sizeof(ftx_glyph_t));
        uint32_t bytes = ((uint32_t)glyph->width + 1u) / 2u * glyph->height;
        if (glyph->data_offset < table_end || glyph->data_offset > page->raw_size ||
            bytes > page->raw_size - glyph->data_offset)
            return 0u;
    }
    if (in_page >= actual_glyphs)
        return 0u;
    page_glyph = (const ftx_glyph_t *)(const void *)(
        table + 4u + in_page * sizeof(ftx_glyph_t));
    bitmap_bytes = ((uint32_t)page_glyph->width + 1u) / 2u * page_glyph->height;
    needed = (uint32_t)sizeof(ftx_glyph_t) + bitmap_bytes;
    if (!cache_make_room(needed, &slot)) {
        for (uint32_t i = table_end; i < page->raw_size; ++i) {
            uint8_t ignored;
            if (!page_decoder_next(&decoder, &ignored))
                return 0u;
        }
        return page_decoder_finish(&decoder) ? 0u : 0u;
    }
    cache_offset = g_font.cache_used;
    const uint8_t *metric_bytes = (const uint8_t *)(const void *)page_glyph;
    for (uint32_t i = 0u; i < sizeof(ftx_glyph_t); ++i)
        g_font.cache[cache_offset + i] = metric_bytes[i];
    uint32_t bitmap_start = page_glyph->data_offset;
    for (uint32_t i = table_end; i < page->raw_size; ++i) {
        uint8_t value;
        if (!page_decoder_next(&decoder, &value))
            return 0u;
        if (i >= bitmap_start && i - bitmap_start < bitmap_bytes)
            g_font.cache[cache_offset + sizeof(ftx_glyph_t) + i - bitmap_start] = value;
    }
    if (!page_decoder_finish(&decoder))
        return 0u;
    ftx_cache_entry_t *entry = &g_font.cache_entries[slot];
    entry->key = glyph_cache_key(cp, source_id, size_id);
    entry->stamp = next_cache_stamp();
    entry->data_offset = (uint16_t)cache_offset;
    entry->data_size = (uint16_t)needed;
    cache_hash_insert(slot);
    g_font.cache_used += needed;
    if (glyph_out)
        *glyph_out = *page_glyph;
    if (bitmap_out)
        *bitmap_out = g_font.cache + cache_offset + sizeof(ftx_glyph_t);
    return 1u;
}

/* Caller holds the module resource lock while accessing the shared glyph LRU. */
static void *font_raw_fopen(const char *path, const char *mode)
{
    if (!path || !mode || !g_font.legacy ||
        (g_font.legacy->sd_is_mounted && g_font.legacy->sd_is_mounted() == 0u))
        return 0;
    return ((void *(*)(const char *, const char *))(uintptr_t)FTX_RAW_FAT_FOPEN)(path, mode);
}

static int32_t font_raw_fclose(void *fp)
{
    if (!fp)
        return -1;
    return ((int32_t (*)(void *))(uintptr_t)FTX_RAW_FAT_FCLOSE)(fp);
}

static uint32_t font_raw_fsize(void *fp)
{
    if (!fp)
        return 0u;
    int32_t (*fseek_fn)(void *, int32_t, int32_t) =
        (int32_t (*)(void *, int32_t, int32_t))(uintptr_t)FTX_RAW_FAT_FSEEK;
    int32_t (*ftell_fn)(void *) =
        (int32_t (*)(void *))(uintptr_t)FTX_RAW_FAT_FTELL;
    if (fseek_fn(fp, 0, 2) != 0)
        return 0u;
    int32_t sz = ftell_fn(fp);
    (void)fseek_fn(fp, 0, 0);
    return (sz > 0) ? (uint32_t)sz : 0u;
}

static uint32_t find_glyph_locked(uint32_t cp, uint32_t size_id,
                                  ftx_glyph_t *glyph_out, const uint8_t **bitmap_out)
{
    uint32_t valid_source = 0u;
    for (uint32_t sid = 1u;; --sid) {
        ftx_source_t *source = sid ? &g_font.supplement : &g_font.system;
        uint32_t ordinal;
        if (source->valid != 0u) {
            valid_source = 1u;
            if (source_lookup(source, cp, &ordinal)) {
                uint32_t use_size = size_id < source->size_count ? size_id : 0u;
                uint32_t key = glyph_cache_key(cp, sid, use_size);
                ftx_cache_entry_t *entry = cache_find(key);
                if (entry) {
                    ++g_font.cache_hits;
                    entry->stamp = next_cache_stamp();
                    if (glyph_out)
                        *glyph_out = *(const ftx_glyph_t *)(const void *)(
                            g_font.cache + entry->data_offset);
                    if (bitmap_out)
                        *bitmap_out = g_font.cache + entry->data_offset + sizeof(ftx_glyph_t);
                    return FTX_GLYPH_READY;
                }
                ++g_font.cache_misses;
                if (!source->mem_data) {
                    if (!io_allowed())
                        return FTX_GLYPH_UNAVAILABLE;
                    if (!source->file) {
                        if (source != &g_font.system || !fsx_v3_font_can_reopen_locked() ||
                            !g_font.legacy ||
                            (g_font.legacy->sd_is_mounted && g_font.legacy->sd_is_mounted() == 0u))
                            return FTX_GLYPH_UNAVAILABLE;
                        source->file = font_raw_fopen(g_font_path, "rb");
                        if (!source->file)
                            return FTX_GLYPH_UNAVAILABLE;
                    }
                }
                uint32_t page_index = ordinal >> 5;
                uint32_t in_page = ordinal & (FTX_PAGE_GLYPHS_MAX - 1u);
                return load_glyph_locked(source, sid, use_size, page_index, in_page,
                                         cp, glyph_out, bitmap_out)
                           ? FTX_GLYPH_READY : FTX_GLYPH_UNAVAILABLE;
            }
        }
        if (sid == 0u)
            break;
    }
    return valid_source ? FTX_GLYPH_MISSING : FTX_GLYPH_UNAVAILABLE;
}

static inline __attribute__((always_inline))
uint16_t blend_565(uint16_t dst, uint16_t src, uint8_t alpha)
{
    uint32_t inverse = 255u - alpha;
    uint32_t r = ((((src >> 11) & 31u) * alpha) + (((dst >> 11) & 31u) * inverse) + 127u) / 255u;
    uint32_t g = ((((src >> 5) & 63u) * alpha) + (((dst >> 5) & 63u) * inverse) + 127u) / 255u;
    uint32_t b = (((src & 31u) * alpha) + ((dst & 31u) * inverse) + 127u) / 255u;
    return (uint16_t)((r << 11) | (g << 5) | b);
}

static uint32_t clamp_scale(uint32_t scale)
{
    if (scale == FSX_FONT_SCALE_5_3) return scale;
    return (scale == 0u) ? 1u : (scale > 8u) ? 8u : scale;
}

static int32_t scale_length(int32_t value, uint32_t scale)
{
    if (scale != FSX_FONT_SCALE_5_3) return value * (int32_t)scale;
    return (value * 5 + ((value < 0) ? -1 : 1)) / 3;
}

/* Built-in ASCII and missing-glyph boxes only support whole scales. */
static uint32_t whole_scale(uint32_t scale)
{
    return (scale == FSX_FONT_SCALE_5_3) ? 2u : scale;
}

static void draw_box(uint32_t fb, int32_t x, int32_t y, uint32_t cp,
                     uint16_t color, uint32_t scale)
{
    static const char hex[] = "0123456789ABCDEF";
    if (fb == 0u)
        return;
    if (color == 0u)
        color = 0x0841u;
    if (scale == 0u)
        scale = 1u;
    if (scale > 8u)
        scale = 8u;
    uint32_t digits = cp > 0xFFFFu ? 6u : 4u;
    uint32_t width = digits * 8u + 4u;
    uint32_t height = 18u;
    uint16_t *dst = (uint16_t *)(uintptr_t)fb;
    width *= scale;
    height *= scale;
    for (uint32_t i = 0u; i < width; ++i) {
        int32_t px0 = x + (int32_t)i;
        int32_t py0 = y;
        int32_t py1 = y + (int32_t)height - 1;
        if (px0 >= 0 && px0 < FTX_DISPLAY_W && py0 >= 0 && py0 < FTX_DISPLAY_H)
            dst[py0 * FTX_DISPLAY_W + px0] = color;
        if (px0 >= 0 && px0 < FTX_DISPLAY_W && py1 >= 0 && py1 < FTX_DISPLAY_H)
            dst[py1 * FTX_DISPLAY_W + px0] = color;
    }
    for (uint32_t i = 0u; i < height; ++i) {
        int32_t py = y + (int32_t)i;
        int32_t px0 = x;
        int32_t px1 = x + (int32_t)width - 1;
        if (py >= 0 && py < FTX_DISPLAY_H && px0 >= 0 && px0 < FTX_DISPLAY_W)
            dst[py * FTX_DISPLAY_W + px0] = color;
        if (py >= 0 && py < FTX_DISPLAY_H && px1 >= 0 && px1 < FTX_DISPLAY_W)
            dst[py * FTX_DISPLAY_W + px1] = color;
    }
    for (uint32_t i = 0u; i < digits; ++i) {
        uint32_t shift = (digits - i - 1u) * 4u;
        char ch = hex[(cp >> shift) & 0xFu];
        if (g_font.draw_ascii)
            g_font.draw_ascii(fb, x + (int32_t)((2u + 8u * i) * scale),
                              y + (int32_t)(5u * scale), (uint8_t)ch, color, scale);
    }
}

#define ENLARGE_CELLS 258u /* 255 px glyph width plus one empty column on each side */

static void unpack_glyph_row(uint8_t *out, const uint8_t *bits, uint32_t row_bytes,
                             uint32_t w, int32_t h, int32_t row)
{
    const uint8_t *src = (row >= 0 && row < h) ? bits + (uint32_t)row * row_bytes : 0;
    for (uint32_t i = 0u; i < w + 2u; ++i)
        out[i] = 0u;
    if (!src)
        return;
    for (uint32_t col = 0u; col < w; ++col)
        out[col + 1u] = (col & 1u) ? (src[col >> 1] & 0x0Fu) : (uint8_t)(src[col >> 1] >> 4);
}

/* Enlarged glyphs: bilinear coverage with a steeper edge, so 2x text has no pixel steps. */
static void draw_glyph_enlarged(uint16_t *dst, int32_t gx, int32_t gy, const uint8_t *bits,
                                uint32_t row_bytes, int32_t w, int32_t h,
                                uint16_t color, uint32_t scale)
{
    /* Output pixels step by 2*den in units of 1/(2*num) source pixel: no per-pixel division. */
    const int32_t num = (scale == FSX_FONT_SCALE_5_3) ? 5 : (int32_t)scale;
    const int32_t den = (scale == FSX_FONT_SCALE_5_3) ? 3 : 1;
    const int32_t unit = 2 * num;
    const int32_t step = 2 * den;
    const int32_t pad = num / (2 * den);
    const int32_t start = den + num - step * pad;
    const int32_t out_w = (w * num + den - 1) / den + pad;
    const int32_t out_h = (h * num + den - 1) / den + pad;
    const uint32_t gain = (34u << 16) / (uint32_t)(unit * unit);
    uint8_t rows[2][ENLARGE_CELLS];
    uint32_t upper = 0u;
    int32_t row = -1;
    int32_t wy = start;
    unpack_glyph_row(rows[0], bits, row_bytes, (uint32_t)w, h, -1);
    unpack_glyph_row(rows[1], bits, row_bytes, (uint32_t)w, h, 0);
    for (int32_t oy = -pad; oy < out_h; ++oy, wy += step) {
        if (wy >= unit) {
            wy -= unit;
            ++row;
            unpack_glyph_row(rows[upper], bits, row_bytes, (uint32_t)w, h, row + 1);
            upper ^= 1u;
        }
        int32_t py = gy + oy;
        if (py < 0 || py >= FTX_DISPLAY_H) continue;
        uint16_t *line = dst + py * FTX_DISPLAY_W;
        const uint8_t *top = rows[upper], *bottom = rows[upper ^ 1u];
        uint32_t right = 0u; /* cell 0 is always empty */
        int32_t ox = -pad;
        int32_t wx = start;
        for (int32_t cell = 0; cell <= w; ++cell, wx -= unit) {
            uint32_t left = right;
            right = top[cell + 1] * (uint32_t)(unit - wy) + bottom[cell + 1] * (uint32_t)wy;
            if ((left | right) == 0u) {
                uint32_t steps = 0u;
                for (int32_t at = wx; at < unit; at += step) ++steps;
                ox += (int32_t)steps;
                wx += step * (int32_t)steps;
                continue;
            }
            for (; wx < unit && ox < out_w; wx += step, ++ox) {
                int32_t px = gx + ox;
                if (px < 0 || px >= FTX_DISPLAY_W) continue;
                uint32_t sum = left * (uint32_t)(unit - wx) + right * (uint32_t)wx;
                int32_t alpha = (int32_t)((sum * gain) >> 16) - 48;
                if (alpha <= 0) continue;
                line[px] = (alpha >= 255) ? color : blend_565(line[px], color, (uint8_t)alpha);
            }
        }
    }
}

static uint32_t font_draw_glyph_status(uint32_t fb, int32_t x, int32_t y, uint32_t cp,
                                       uint16_t color, uint32_t size_id, uint32_t scale,
                                       uint32_t *advance)
{
    ftx_glyph_t glyph;
    const uint8_t *bits = 0;
    uint16_t *dst;
    if (advance) *advance = 0u;
    if (fb == 0u)
        return FTX_GLYPH_UNAVAILABLE;
    scale = clamp_scale(scale);
    if (fsx_v3_font_lock() != 0)
        return FTX_GLYPH_UNAVAILABLE;
    uint32_t found = find_glyph_locked(cp, size_id, &glyph, &bits);
    if (found != FTX_GLYPH_READY) {
        fsx_v3_font_unlock();
        return found;
    }
    if (advance) *advance = (uint32_t)scale_length(glyph.advance, scale);
    if (glyph.width == 0u || glyph.height == 0u) {
        fsx_v3_font_unlock();
        return FTX_GLYPH_READY;
    }
    dst = (uint16_t *)(uintptr_t)fb;
    uint32_t row_bytes = ((uint32_t)glyph.width + 1u) >> 1;
    int32_t gx = x + scale_length(glyph.xoff, scale);
    int32_t gy = y + scale_length(glyph.yoff, scale);
    if (scale > 1u) {
        draw_glyph_enlarged(dst, gx, gy, bits, row_bytes, glyph.width, glyph.height,
                            color, scale);
        fsx_v3_font_unlock();
        return FTX_GLYPH_READY;
    }
    for (uint32_t row = 0u; row < glyph.height; ++row) {
        const uint8_t *src = bits + row * row_bytes;
        int32_t py = gy + (int32_t)row;
        if (py < 0 || py >= FTX_DISPLAY_H) continue;
        uint16_t *line = dst + py * FTX_DISPLAY_W;
        for (uint32_t col = 0u; col < glyph.width; ++col) {
            uint8_t byte = src[col >> 1];
            uint8_t a4 = (col & 1u) ? (byte & 0x0Fu) : (byte >> 4);
            if (a4 == 0u) continue;
            int32_t px = gx + (int32_t)col;
            if (px < 0 || px >= FTX_DISPLAY_W) continue;
            line[px] = (a4 == 15u) ? color :
                blend_565(line[px], color, (uint8_t)(a4 * 17u));
        }
    }
    fsx_v3_font_unlock();
    return FTX_GLYPH_READY;
}

static uint32_t font_glyph(uint32_t fb, int32_t x, int32_t y, uint32_t cp,
                           uint16_t color, uint32_t size_id, uint32_t scale,
                           uint32_t *advance)
{
    return font_draw_glyph_status(fb, x, y, cp, color, size_id, scale, advance) ==
           FTX_GLYPH_READY;
}

static uint32_t decode_utf8(const uint8_t **cursor)
{
    const uint8_t *p = *cursor;
    uint32_t cp;
    if (p[0] < 0x80u) {
        *cursor = p + 1u;
        return p[0];
    }
    if ((p[0] & 0xE0u) == 0xC0u && (p[1] & 0xC0u) == 0x80u) {
        cp = ((uint32_t)(p[0] & 0x1Fu) << 6) | (uint32_t)(p[1] & 0x3Fu);
        *cursor = p + 2u;
        return cp >= 0x80u ? cp : 0xFFFDu;
    }
    if ((p[0] & 0xF0u) == 0xE0u && p[1] != 0u && p[2] != 0u &&
        (p[1] & 0xC0u) == 0x80u && (p[2] & 0xC0u) == 0x80u) {
        cp = ((uint32_t)(p[0] & 0x0Fu) << 12) |
             ((uint32_t)(p[1] & 0x3Fu) << 6) | (uint32_t)(p[2] & 0x3Fu);
        *cursor = p + 3u;
        return cp >= 0x800u && !(cp >= 0xD800u && cp <= 0xDFFFu) ? cp : 0xFFFDu;
    }
    if ((p[0] & 0xF8u) == 0xF0u && p[1] != 0u && p[2] != 0u && p[3] != 0u &&
        (p[1] & 0xC0u) == 0x80u && (p[2] & 0xC0u) == 0x80u &&
        (p[3] & 0xC0u) == 0x80u) {
        cp = ((uint32_t)(p[0] & 0x07u) << 18) |
             ((uint32_t)(p[1] & 0x3Fu) << 12) |
             ((uint32_t)(p[2] & 0x3Fu) << 6) | (uint32_t)(p[3] & 0x3Fu);
        *cursor = p + 4u;
        return cp >= 0x10000u && cp <= 0x10FFFFu ? cp : 0xFFFDu;
    }
    *cursor = p + 1u;
    return 0xFFFDu;
}

static uint32_t fallback_advance(uint32_t cp, uint32_t scale)
{
    if (cp < 0x80u)
        return 8u * scale;
    return ((cp > 0xFFFFu ? 6u : 4u) * 8u + 4u) * scale;
}

static void font_draw_text(uint32_t fb, int32_t x, int32_t y, const char *text,
                           uint16_t color, uint32_t size_id, uint32_t scale)
{
    const uint8_t *p = (const uint8_t *)text;
    if (fb == 0u || !text) return;
    scale = clamp_scale(scale);
    while (*p != 0u && x < FTX_DISPLAY_W) {
        uint32_t cp = decode_utf8(&p);
        uint32_t advance = 0u;
        uint32_t status = font_draw_glyph_status(fb, x, y, cp, color,
                                                 size_id, scale, &advance);
        if (status == FTX_GLYPH_READY) {
            x += (int32_t)advance;
        } else if (cp < 0x80u && g_font.draw_ascii) {
            g_font.draw_ascii(fb, x, y, (uint8_t)cp, color, whole_scale(scale));
            x += (int32_t)(8u * whole_scale(scale));
        } else {
            if (status == FTX_GLYPH_MISSING)
                draw_box(fb, x, y, cp, color, whole_scale(scale));
            x += (int32_t)fallback_advance(cp, whole_scale(scale));
        }
    }
}

static uint32_t font_measure_text(const char *text, uint32_t size_id, uint32_t scale)
{
    const uint8_t *p = (const uint8_t *)text;
    uint32_t width = 0u;
    if (!text) return 0u;
    scale = clamp_scale(scale);
    if (fsx_v3_font_lock() != 0)
        return 0u;
    while (*p != 0u) {
        uint32_t cp = decode_utf8(&p);
        ftx_glyph_t glyph;
        if (find_glyph_locked(cp, size_id, &glyph, 0) == FTX_GLYPH_READY)
            width += (uint32_t)scale_length(glyph.advance, scale);
        else
            width += fallback_advance(cp, whole_scale(scale));
    }
    fsx_v3_font_unlock();
    return width;
}

static uint32_t mount_system(const fsx_api_t *legacy, void *workspace,
                             uint32_t workspace_bytes, uint32_t (*allow_io)(void),
                             void (*draw_ascii)(uint32_t, int32_t, int32_t,
                                                uint8_t, uint16_t, uint32_t))
{
    if (g_font.system.file)
        (void)font_raw_fclose(g_font.system.file);
    for (uint32_t i = 0u; i < sizeof(g_font); ++i)
        ((uint8_t *)&g_font)[i] = 0u;
    if (!legacy || !workspace || workspace_bytes < FSX_FONT_WORKSPACE_BYTES ||
        !legacy->sd_fopen || !legacy->sd_fread || !legacy->sd_fseek ||
        !legacy->sd_fclose || !allow_io || !draw_ascii)
        return 0u;
    g_font.legacy = legacy;
    g_font.workspace = (uint8_t *)workspace;
    g_font.workspace_bytes = workspace_bytes;
    g_font.io_allowed = allow_io;
    g_font.draw_ascii = draw_ascii;
    if (!allow_io())
        return 0u;
    if (legacy->sd_is_mounted && legacy->sd_is_mounted() == 0u)
        return 0u;
    g_font.system.file = font_raw_fopen(g_font_path, "rb");
    if (!g_font.system.file)
        return 0u;
    uint32_t actual_size = font_raw_fsize(g_font.system.file);
    g_font.system.file_size = (actual_size >= FTX_HEADER_BYTES) ? actual_size : 0x7FFFFFFFu;
    g_font.system.file_base = 0u;
    g_font.system.is_external = 1u;
    if (!parse_source(&g_font.system, g_font.workspace,
                      FSX_FONT_INDEX_BYTES, 0u)) {
        (void)font_raw_fclose(g_font.system.file);
        g_font.system.file = 0;
        g_font.system.valid = 0u;
        return 0u;
    }
    g_font.index_used = g_font.system.index_bytes;
    if (!cache_configure()) {
        (void)font_raw_fclose(g_font.system.file);
        g_font.system.file = 0;
        g_font.system.valid = 0u;
        return 0u;
    }
    return 1u;
}

static uint32_t mount_supplement(void *app_file, uint32_t offset,
                                uint32_t size, uint32_t expected_crc)
{
    uint32_t read_done = 0u;
    uint32_t reserve_bytes;
    uint8_t *supp_blob;
    ftx_source_t *source = &g_font.supplement;
    if (!app_file || size < FTX_HEADER_BYTES || size > FSX_FONT_SUPPLEMENT_MAX_BYTES ||
        !g_font.legacy || !g_font.legacy->sd_fseek || !g_font.legacy->sd_fread ||
        !g_font.workspace || g_font.workspace_bytes < FSX_FONT_SUPPLEMENT_MAX_BYTES ||
        !io_allowed() || offset > 0x7FFFFFFFu ||
        size > 0x7FFFFFFFu - offset || g_font.index_used > FSX_FONT_INDEX_BYTES)
        return 0u;
    if (fsx_v3_font_lock() != 0)
        return 0u;
    reserve_bytes = (size + 3u) & ~3u;
    supp_blob = g_font.workspace + g_font.workspace_bytes - reserve_bytes;
    source->valid = 0u;
    source->file = 0;
    source->mem_data = 0;
    source->index = 0;
    g_font.supplement_reserved_bytes = reserve_bytes;
    g_font.index_used = g_font.system.valid ? g_font.system.index_bytes : 0u;
    if (!cache_configure()) {
        g_font.supplement_reserved_bytes = 0u;
        (void)cache_configure();
        fsx_v3_font_unlock();
        return 0u;
    }
    if (g_font.legacy->sd_fseek(app_file, (int32_t)offset, FSX_SEEK_SET) != 0) {
        g_font.supplement_reserved_bytes = 0u;
        (void)cache_configure();
        fsx_v3_font_unlock();
        return 0u;
    }
    while (read_done < size) {
        uint32_t chunk = size - read_done;
        if (chunk > 512u)
            chunk = 512u;
        uint32_t got = g_font.legacy->sd_fread(supp_blob + read_done, 1u, chunk, app_file);
        if (got == 0u) {
            g_font.supplement_reserved_bytes = 0u;
            (void)cache_configure();
            fsx_v3_font_unlock();
            return 0u;
        }
        read_done += got;
    }
    if (crc32(supp_blob, size) != expected_crc) {
        g_font.supplement_reserved_bytes = 0u;
        (void)cache_configure();
        fsx_v3_font_unlock();
        return 0u;
    }
    source->mem_data = supp_blob;
    source->file = 0;
    source->file_base = 0u;
    source->segment_size = size;
    source->is_external = 0u;
    source->file_size = size;
    source->index = g_font.workspace + g_font.index_used;
    uint32_t capacity = FSX_FONT_INDEX_BYTES - g_font.index_used;
    uint32_t valid = parse_source(source, source->index, capacity, size);
    if (valid) {
        g_font.index_used += source->index_bytes;
        if (!cache_configure()) {
            g_font.index_used -= source->index_bytes;
            source->valid = 0u;
            valid = 0u;
            g_font.supplement_reserved_bytes = 0u;
            (void)cache_configure();
        }
    }
    if (!valid) {
        source->mem_data = 0;
        source->index = 0;
        source->valid = 0u;
        g_font.supplement_reserved_bytes = 0u;
        (void)cache_configure();
    }
    fsx_v3_font_unlock();
    return valid;
}

static void unmount_supplement_locked(void)
{
    uint32_t had_supp = (g_font.supplement.valid || g_font.supplement_reserved_bytes) ? 1u : 0u;
    g_font.supplement.valid = 0u;
    g_font.supplement.file = 0;
    g_font.supplement.mem_data = 0;
    g_font.supplement.index = 0;
    g_font.supplement_reserved_bytes = 0u;
    g_font.index_used = g_font.system.valid ? g_font.system.index_bytes : 0u;
    if (had_supp != 0u)
        (void)cache_configure();
}

static void unmount_supplement(void)
{
    if (fsx_v3_font_lock() != 0)
        return;
    unmount_supplement_locked();
    fsx_v3_font_unlock();
}

static void font_shutdown(void)
{
    int32_t locked = fsx_v3_font_lock();
    void *system_file = g_font.system.file;
    g_font.system.file = 0;
    unmount_supplement_locked();
    if (system_file)
        (void)font_raw_fclose(system_file);
    g_font.system.valid = 0u;
    g_font.cache = 0;
    g_font.cache_entries = 0;
    g_font.cache_buckets = 0;
    g_font.cache_bytes = 0u;
    g_font.cache_used = 0u;
    g_font.legacy = 0;
    if (locked == 0)
        fsx_v3_font_unlock();
}

static uint32_t font_stats(uint32_t *hits, uint32_t *misses, uint32_t *evictions,
                           uint32_t *system_index_bytes, uint32_t *supplement_index_bytes)
{
    if (hits) *hits = g_font.cache_hits;
    if (misses) *misses = g_font.cache_misses;
    if (evictions) *evictions = g_font.cache_evictions;
    if (system_index_bytes) *system_index_bytes = g_font.system.valid ? g_font.system.index_bytes : 0u;
    if (supplement_index_bytes) *supplement_index_bytes =
        g_font.supplement.valid ? g_font.supplement.index_bytes : 0u;
    return (g_font.system.valid ? 1u : 0u) | (g_font.supplement.valid ? 2u : 0u);
}

static uint32_t register_renderer(uint32_t renderer_id, const void *ops)
{
    (void)ops;
    /* Renderer id 1 is the current bitmap pipeline. The slot is reserved for
       a future TrueType backend; no alternate backend is implemented here. */
    return renderer_id == 1u ? 1u : 0u;
}

static uint32_t prewarm_text(const char *text, uint32_t size_id)
{
    const uint8_t *p = (const uint8_t *)text;
    uint32_t ready = 0u;
    if (!text || fsx_v3_font_lock() != 0)
        return 0u;
    while (*p != 0u) {
        uint32_t cp = decode_utf8(&p);
        ftx_glyph_t glyph;
        if (cp >= 0x20u &&
            find_glyph_locked(cp, size_id, &glyph, 0) == FTX_GLYPH_READY)
            ++ready;
    }
    fsx_v3_font_unlock();
    return ready;
}

static uint32_t cache_info(uint32_t *resident_glyphs, uint32_t *bytes_used,
                           uint32_t *bytes_capacity)
{
    uint32_t resident = 0u;
    if (fsx_v3_font_lock() != 0)
        return 0u;
    for (uint32_t i = 0u; i < FSX_FONT_GLYPH_CACHE_ENTRIES; ++i)
        if (g_font.cache_entries && g_font.cache_entries[i].data_size != 0u)
            ++resident;
    if (resident_glyphs) *resident_glyphs = resident;
    if (bytes_used) *bytes_used = g_font.cache_used;
    if (bytes_capacity) *bytes_capacity = g_font.cache_bytes;
    fsx_v3_font_unlock();
    return resident;
}

uint32_t fsx_v3_font_file_is_open_locked(void)
{
    return (g_font.system.file != 0) ? 1u : 0u;
}

uint32_t fsx_v3_font_suspend_file_locked(void)
{
    if (!g_font.system.file)
        return 1u;
    void *fp = g_font.system.file;
    /* Always clear handle even if FAT_FCLOSE fails so we never double-close or use-after-close. */
    g_font.system.file = 0;
    return (font_raw_fclose(fp) == 0) ? 1u : 0u;
}

static uint32_t font_suspend_file(void)
{
    if (fsx_v3_font_lock() != 0)
        return 0u;
    uint32_t ok = fsx_v3_font_suspend_file_locked();
    fsx_v3_font_unlock();
    return ok;
}

static uint32_t font_recover_system(void)
{
    uint8_t magic[4];
    if (fsx_v3_font_lock() != 0)
        return 0u;
    if (g_font.system.valid == 0u && !g_font.legacy) {
        fsx_v3_font_unlock();
        return 1u;
    }
    if (g_font.system.valid == 0u || !g_font.legacy || !g_font.legacy->sd_fopen ||
        (g_font.legacy->sd_is_mounted && g_font.legacy->sd_is_mounted() == 0u)) {
        fsx_v3_font_unlock();
        return 0u;
    }
    if (!g_font.system.file)
        g_font.system.file = g_font.legacy->sd_fopen(g_font_path, "rb");
    if (!g_font.system.file || !read_at(&g_font.system, 0u, magic, sizeof(magic)) ||
        magic[0] != 'F' || magic[1] != 'T' || magic[2] != 'X' || magic[3] != '1') {
        if (g_font.system.file && g_font.legacy->sd_fclose)
            (void)g_font.legacy->sd_fclose(g_font.system.file);
        g_font.system.file = 0;
        g_font.system.valid = 0u;
        fsx_v3_font_unlock();
        return 0u;
    }
    (void)fsx_v3_font_suspend_file_locked();
    fsx_v3_font_unlock();
    return 1u;
}

static fsx_v3_font_service_t g_service = {
    .struct_size = sizeof(fsx_v3_font_service_t),
    .initialize = mount_system,
    .mount_supplement = mount_supplement,
    .unmount_supplement = unmount_supplement,
    .shutdown = font_shutdown,
    .draw_text = font_draw_text,
    .measure_text = font_measure_text,
    .glyph = font_glyph,
    .stats = font_stats,
    .register_renderer = register_renderer,
    .prewarm_text = prewarm_text,
    .cache_info = cache_info,
    .suspend_file = font_suspend_file,
    .recover_system = font_recover_system,
};

__attribute__((used, section(".text.font_service_get")))
fsx_v3_font_service_t *fsx_v3_get_font_service(void)
{
    return &g_service;
}
