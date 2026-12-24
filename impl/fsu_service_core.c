#include "fsu_service_core.h"
#include "fsu_sha256.h"

#define FSU_FLAG_FINAL 0x0001u
#define FSU_APP_FORMAT 1u
#define FSU_DATA_FORMAT 0u
#define FXV3_HEADER_BYTES 272u

static void sc_memcpy(void *dst, const void *src, uint32_t n)
{
    volatile uint8_t *d = (volatile uint8_t *)dst;
    const volatile uint8_t *s = (const volatile uint8_t *)src;
    while (n-- != 0u)
        *d++ = *s++;
}

static void sc_memset(void *dst, uint8_t v, uint32_t n)
{
    uint8_t *d = (uint8_t *)dst;
    while (n-- != 0u)
        *d++ = v;
}

static int sc_memcmp(const void *a, const void *b, uint32_t n)
{
    const uint8_t *pa = (const uint8_t *)a;
    const uint8_t *pb = (const uint8_t *)b;
    while (n-- != 0u) {
        if (*pa != *pb)
            return (int)*pa - (int)*pb;
        ++pa;
        ++pb;
    }
    return 0;
}

static uint32_t sc_strlen(const char *s)
{
    uint32_t n = 0u;
    while (s[n] != '\0')
        ++n;
    return n;
}

static int sc_strncmp(const char *a, const char *b, uint32_t n)
{
    while (n-- != 0u) {
        if (*a != *b)
            return (int)(uint8_t)*a - (int)(uint8_t)*b;
        if (*a == '\0')
            return 0;
        ++a;
        ++b;
    }
    return 0;
}

static uint16_t get_u16(const uint8_t *p)
{
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static uint32_t get_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void put_u16(uint8_t *p, uint16_t value)
{
    p[0] = (uint8_t)value;
    p[1] = (uint8_t)(value >> 8);
}

static void put_u32(uint8_t *p, uint32_t value)
{
    p[0] = (uint8_t)value;
    p[1] = (uint8_t)(value >> 8);
    p[2] = (uint8_t)(value >> 16);
    p[3] = (uint8_t)(value >> 24);
}

static uint32_t crc32_update(uint32_t crc, const uint8_t *data, uint32_t length)
{
    uint32_t i;
    uint8_t bit;
    for (i = 0u; i < length; ++i) {
        crc ^= data[i];
        for (bit = 0u; bit < 8u; ++bit)
            crc = (crc >> 1) ^ ((crc & 1u) ? 0xEDB88320u : 0u);
    }
    return crc;
}

uint32_t fsu_crc32(const uint8_t *data, uint32_t length)
{
    return crc32_update(0xFFFFFFFFu, data, length) ^ 0xFFFFFFFFu;
}

int fsu_decode(const uint8_t *wire, uint16_t wire_len, fsu_frame_t *frame,
               uint16_t *error_status)
{
    uint16_t payload_len;
    uint32_t expected;
    if (error_status != 0)
        *error_status = FSU_BAD_FRAME;
    if (wire == 0 || frame == 0 || wire_len < FSU_HEADER_BYTES + 4u ||
        wire_len > FSU_MAX_FRAME)
        return -1;
    if (wire[0] != 'F' || wire[1] != 'S' || wire[2] != 'U' || wire[3] != '1' ||
        wire[4] != 1u || (get_u16(wire + 6) & (uint16_t)~FSU_FLAG_FINAL) != 0u)
        return -1;
    payload_len = get_u16(wire + 20);
    if (payload_len > FSU_MAX_DATA || wire_len != FSU_HEADER_BYTES + payload_len + 4u)
        return -1;
    expected = get_u32(wire + FSU_HEADER_BYTES + payload_len);
    if ((crc32_update(0xFFFFFFFFu, wire, FSU_HEADER_BYTES + payload_len) ^ 0xFFFFFFFFu) != expected) {
        if (error_status != 0)
            *error_status = FSU_BAD_CRC;
        return -1;
    }
    frame->kind = wire[5];
    frame->flags = get_u16(wire + 6);
    frame->session_id = get_u32(wire + 8);
    frame->seq = get_u32(wire + 12);
    frame->offset = get_u32(wire + 16);
    frame->payload_len = payload_len;
    frame->status = get_u16(wire + 22);
    frame->payload = wire + FSU_HEADER_BYTES;
    if (error_status != 0)
        *error_status = FSU_OK;
    return 0;
}

int fsu_encode(const fsu_frame_t *frame, uint8_t *out, uint16_t cap,
               uint16_t *out_len)
{
    uint16_t length;
    uint32_t crc;
    if (out_len != 0)
        *out_len = 0u;
    if (frame == 0 || out == 0 || frame->payload_len > FSU_MAX_DATA ||
        (frame->payload_len != 0u && frame->payload == 0) ||
        (frame->flags & (uint16_t)~FSU_FLAG_FINAL) != 0u)
        return -1;
    length = (uint16_t)(FSU_HEADER_BYTES + frame->payload_len + 4u);
    if (cap < length)
        return -1;
    out[0] = 'F'; out[1] = 'S'; out[2] = 'U'; out[3] = '1';
    out[4] = 1u; out[5] = frame->kind;
    put_u16(out + 6, frame->flags);
    put_u32(out + 8, frame->session_id);
    put_u32(out + 12, frame->seq);
    put_u32(out + 16, frame->offset);
    put_u16(out + 20, frame->payload_len);
    put_u16(out + 22, frame->status);
    if (frame->payload_len != 0u)
        sc_memcpy(out + FSU_HEADER_BYTES, frame->payload, frame->payload_len);
    crc = crc32_update(0xFFFFFFFFu, out, FSU_HEADER_BYTES + frame->payload_len) ^ 0xFFFFFFFFu;
    put_u32(out + FSU_HEADER_BYTES + frame->payload_len, crc);
    if (out_len != 0)
        *out_len = length;
    return 0;
}

static uint8_t upper_ascii(uint8_t c)
{
    return c >= 'a' && c <= 'z' ? (uint8_t)(c - ('a' - 'A')) : c;
}

static int equal_ascii(const char *a, const char *b)
{
    while (*a != '\0' && *b != '\0') {
        if (upper_ascii((uint8_t)*a) != upper_ascii((uint8_t)*b))
            return 0;
        ++a; ++b;
    }
    return *a == '\0' && *b == '\0';
}

static int valid_utf8(const uint8_t *data, uint16_t length)
{
    uint16_t i = 0u;
    while (i < length) {
        uint8_t c = data[i++];
        uint8_t need;
        uint8_t second_min = 0x80u;
        uint8_t second_max = 0xBFu;
        if (c <= 0x7Fu)
            continue;
        if (c >= 0xC2u && c <= 0xDFu) {
            need = 1u;
        } else if (c == 0xE0u) {
            need = 2u; second_min = 0xA0u;
        } else if ((c >= 0xE1u && c <= 0xECu) || (c >= 0xEEu && c <= 0xEFu)) {
            need = 2u;
        } else if (c == 0xEDu) {
            need = 2u; second_max = 0x9Fu;
        } else if (c == 0xF0u) {
            need = 3u; second_min = 0x90u;
        } else if (c >= 0xF1u && c <= 0xF3u) {
            need = 3u;
        } else if (c == 0xF4u) {
            need = 3u; second_max = 0x8Fu;
        } else {
            return 0;
        }
        if ((uint16_t)(length - i) < need || data[i] < second_min || data[i] > second_max)
            return 0;
        ++i;
        while (--need != 0u) {
            if ((data[i] & 0xC0u) != 0x80u)
                return 0;
            ++i;
        }
    }
    return 1;
}

static int segment_equals(const uint8_t *folded, uint16_t start, uint16_t end,
                          const char *literal)
{
    uint16_t i = 0u;
    while (start < end && literal[i] != '\0') {
        if (folded[start++] != (uint8_t)literal[i++])
            return 0;
    }
    return start == end && literal[i] == '\0';
}

int fsu_normalize_path(const uint8_t *input, uint16_t length, uint8_t operation,
                       char output[FSU_MAX_PATH + 1u])
{
    char parts[FSU_MAX_PATH + 1u];
    uint8_t folded[FSU_MAX_PATH + 1u];
    uint16_t i, start, out_len = 0u;
    uint8_t count = 0u;
    uint16_t starts[8], ends[8];
    int is_data;

    if (input == 0 || output == 0 || length == 0u || length > FSU_MAX_PATH ||
        input[0] == '/' || input[0] == '\\' || !valid_utf8(input, length))
        return -1;
    for (i = 0u; i < length; ++i) {
        uint8_t c = input[i];
        if (c == '\\')
            c = '/';
        if (c == 0u || c < 0x20u || c == 0x7Fu || c == ':')
            return -1;
        parts[i] = (char)c;
        folded[i] = upper_ascii(c);
    }
    parts[length] = '\0';
    folded[length] = '\0';

    start = 0u;
    for (i = 0u; i <= length; ++i) {
        if (i == length || parts[i] == '/') {
            uint16_t n = (uint16_t)(i - start);
            if (n == 0u || n > 64u || count >= 8u ||
                (n == 1u && parts[start] == '.') ||
                (n == 2u && parts[start] == '.' && parts[start + 1u] == '.'))
                return -1;
            starts[count] = start;
            ends[count] = i;
            ++count;
            start = (uint16_t)(i + 1u);
        }
    }
    if (count < 2u || !segment_equals(folded, starts[0], ends[0], "FTX-1") ||
        !segment_equals(folded, starts[1], ends[1], "APP"))
        return -1;
    if (count == 2u) {
        if (operation != FSU_LIST && operation != FSU_STAT)
            return -1;
        sc_memcpy(output, "FTX-1/APP", 10u);
        return 0;
    }

    is_data = segment_equals(folded, starts[2], ends[2], "DATA");
    for (i = 2u; i < count; ++i) {
        uint16_t n = (uint16_t)(ends[i] - starts[i]);
        if (segment_equals(folded, starts[i], ends[i], "UI") ||
            segment_equals(folded, starts[i], ends[i], "SWAP.BIN") ||
            segment_equals(folded, starts[i], ends[i], "FSX.LOG") ||
            segment_equals(folded, starts[i], ends[i], "BUILD.ID") ||
            (n >= 5u && folded[starts[i]] == '.' && folded[starts[i] + 1u] == 'O' &&
             folded[starts[i] + 2u] == 'T' && folded[starts[i] + 3u] == 'A' &&
             folded[starts[i] + 4u] == '-') ||
            (n >= 5u && folded[ends[i] - 5u] == '.' && folded[ends[i] - 4u] == 'P' &&
             folded[ends[i] - 3u] == 'A' && folded[ends[i] - 2u] == 'R' && folded[ends[i] - 1u] == 'T') ||
            (n >= 4u && folded[ends[i] - 4u] == '.' && folded[ends[i] - 3u] == 'T' &&
             folded[ends[i] - 2u] == 'M' && folded[ends[i] - 1u] == 'P'))
            return -1;
    }

    if (is_data) {
        if (count == 3u) {
            if (operation != FSU_LIST && operation != FSU_STAT)
                return -1;
        } else if (operation != FSU_READ && operation != FSU_WRITE_BEGIN && operation != FSU_STAT &&
                   operation != FSU_DELETE && operation != FSU_LIST && operation != FSU_MKDIR) {
            return -1;
        }
        sc_memcpy(output, "FTX-1/APP/DATA", 15u);
        out_len = 14u;
        for (i = 14u; i < length; ++i)
            output[out_len++] = parts[i];
    } else {
        uint16_t leaf_start;
        uint16_t leaf_len;
        if (count != 3u || (operation != FSU_READ && operation != FSU_WRITE_BEGIN &&
                            operation != FSU_STAT && operation != FSU_DELETE &&
                            operation != FSU_LIST))
            return -1;
        leaf_start = starts[2];
        leaf_len = (uint16_t)(ends[2] - leaf_start);
        if (leaf_len < 8u || !segment_equals(folded, (uint16_t)(ends[2] - 8u), ends[2], ".FTX1APP"))
            return -1;
        sc_memcpy(output, "FTX-1/APP/", 10u);
        out_len = 10u;
        for (i = leaf_start; i < ends[2]; ++i)
            output[out_len++] = parts[i];
    }
    if (out_len > FSU_MAX_PATH)
        return -1;
    output[out_len] = '\0';
    return 0;
}

static void clear_write(fsu_service_t *service, int remove_temp)
{
    if (service->write_open != 0u) {
        if (service->io.close_file != 0)
            service->io.close_file(service->io.ctx, service->temp_path);
        if (remove_temp && service->io.remove != 0)
            service->io.remove(service->io.ctx, service->temp_path);
    }
    service->write_open = 0u;
    service->write_size = 0u;
    service->write_offset = 0u;
    service->write_category = FSU_DATA_FORMAT;
    service->write_target[0] = '\0';
    service->temp_path[0] = '\0';
}

void fsu_service_init(fsu_service_t *service, const fsu_io_t *io)
{
    sc_memset(service, 0u, (uint32_t)sizeof(*service));
    if (io != 0)
        sc_memcpy(&service->io, io, (uint32_t)sizeof(service->io));
}

void fsu_service_tick(fsu_service_t *service, uint32_t now_ms)
{
    if (service != 0 && service->active != 0u &&
        (uint32_t)(now_ms - service->last_activity_ms) >= 60000u) {
        clear_write(service, 1);
        service->active = 0u;
        service->session_id = 0u;
        service->committed_is_app = 0u;
    }
}

void fsu_service_set_busy(fsu_service_t *service, int busy)
{
    if (service != 0)
        service->external_busy = busy != 0;
}

static int service_busy(fsu_service_t *service)
{
    return service->external_busy != 0u ||
           (service->io.is_busy != 0 && service->io.is_busy(service->io.ctx) != 0);
}

static int put_response(uint8_t kind, uint16_t status, uint16_t flags,
                        uint32_t session_id, uint32_t seq, uint32_t offset,
                        const uint8_t *payload, uint16_t payload_len,
                        uint8_t *out, uint16_t out_cap, uint16_t *out_len)
{
    fsu_frame_t response;
    response.kind = kind;
    response.flags = flags;
    response.session_id = session_id;
    response.seq = seq;
    response.offset = offset;
    response.payload_len = payload_len;
    response.status = status;
    response.payload = payload;
    return fsu_encode(&response, out, out_cap, out_len);
}

static int put_nak(uint16_t status, uint32_t sid, uint32_t seq, uint8_t *out,
                   uint16_t cap, uint16_t *out_len)
{
    return put_response(FSU_NAK, status, 0u, sid, seq, 0u, 0, 0u, out, cap, out_len);
}

static int parse_path_payload(const fsu_frame_t *frame, uint8_t operation,
                              char out_path[FSU_MAX_PATH + 1u], uint16_t *used)
{
    uint8_t path_len;
    if (frame->payload_len < 1u)
        return -1;
    path_len = frame->payload[0];
    if (path_len == 0u || path_len > FSU_MAX_PATH ||
        frame->payload_len < (uint16_t)(path_len + 1u) ||
        fsu_normalize_path(frame->payload + 1u, path_len, operation, out_path) != 0)
        return -1;
    if (used != 0)
        *used = (uint16_t)(path_len + 1u);
    return 0;
}

static int make_temp_name(const char *target, uint32_t session, uint32_t seq,
                          char out[FSU_MAX_PATH + 1u])
{
    static const char hex[] = "0123456789ABCDEF";
    uint16_t n = (uint16_t)sc_strlen(target);
    uint16_t base = n;
    uint16_t i;
    uint32_t tag = session ^ seq;
    while (base > 0u && target[base - 1u] != '/')
        --base;
    if ((uint16_t)(base + 17u) > FSU_MAX_PATH)
        return -1;
    for (i = 0u; i < base; ++i)
        out[i] = target[i];
    out[base++] = '.'; out[base++] = 'O'; out[base++] = 'T'; out[base++] = 'A'; out[base++] = '-';
    for (i = 0u; i < 8u; ++i)
        out[base++] = hex[(tag >> ((7u - i) * 4u)) & 0x0Fu];
    out[base++] = '.'; out[base++] = 'T'; out[base++] = 'M'; out[base++] = 'P';
    out[base] = '\0';
    return 0;
}

static int hash_equal(const uint8_t *a, const uint8_t *b)
{
    uint8_t i;
    uint8_t diff = 0u;
    for (i = 0u; i < FSU_SHA256_BYTES; ++i)
        diff |= (uint8_t)(a[i] ^ b[i]);
    return diff == 0u;
}

static int hash_path(fsu_service_t *service, const char *path, uint32_t size,
                     uint8_t digest[FSU_SHA256_BYTES])
{
    uint8_t block[FSU_MAX_DATA];
    uint32_t offset = 0u;
    w20_sha256_t sha;
    if (service->io.read_at == 0)
        return -1;
    w20_sha256_init(&sha);
    while (offset < size) {
        uint16_t want = (uint16_t)((size - offset) > FSU_MAX_DATA ? FSU_MAX_DATA : size - offset);
        uint16_t got = 0u;
        if (service->io.read_at(service->io.ctx, path, offset, block, want, &got) != 0 || got != want)
            return -1;
        w20_sha256_update(&sha, block, got);
        offset += got;
    }
    w20_sha256_final(&sha, digest);
    return 0;
}

static uint16_t package_error(fsu_service_t *service, const char *path, uint32_t size)
{
    uint8_t header[FXV3_HEADER_BYTES];
    uint8_t zeroed[FXV3_HEADER_BYTES];
    uint8_t block[FSU_MAX_DATA];
    uint8_t digest[FSU_SHA256_BYTES];
    uint32_t code_offset, code_size, bss_size, file_size, actual_size, pos, crc;
    uint32_t entry_offset, icon_offset, icon_size;
    uint64_t required_caps;
    uint16_t got;
    uint16_t i;
    int is_dir;

    if (service->io.read_at == 0 || service->io.stat == 0)
        return FSU_UNSUPPORTED;
    if (service->io.read_at(service->io.ctx, path, 0u, header, FXV3_HEADER_BYTES, &got) != 0 ||
        got != FXV3_HEADER_BYTES)
        return FSU_BAD_PACKAGE;
    if (header[0] != 'F' || header[1] != 'X' || header[2] != 'V' || header[3] != '3' ||
        get_u16(header + 4) != 2u || get_u16(header + 6) != FXV3_HEADER_BYTES ||
        get_u32(header + 8) != FSU_ABI_VERSION || get_u32(header + 24) > FSU_PLATFORM_VERSION ||
        (get_u32(header + 12) & ~7u) != 0u || (get_u32(header + 68) & 3u) == 0u)
        return FSU_BAD_PACKAGE;
    for (i = 248u; i < FXV3_HEADER_BYTES; ++i)
        if (header[i] != 0u)
            return FSU_BAD_PACKAGE;
    file_size = get_u32(header + 56);
    code_offset = get_u32(header + 36);
    code_size = get_u32(header + 40);
    bss_size = get_u32(header + 44);
    entry_offset = get_u32(header + 32);
    icon_offset = get_u32(header + 48);
    icon_size = get_u32(header + 52);
    required_caps = (uint64_t)get_u32(header + 16) | ((uint64_t)get_u32(header + 20) << 32);
    if (file_size != size || code_offset < FXV3_HEADER_BYTES || code_size == 0u ||
        entry_offset >= code_size || code_offset > file_size || code_size > file_size - code_offset ||
        bss_size > 0xC0000u || code_size > 0xC0000u - bss_size ||
        (required_caps & ~service->io.supported_capabilities) != 0u)
        return FSU_BAD_PACKAGE;
    if ((icon_size == 0u && icon_offset != 0u) ||
        (icon_size != 0u && (icon_size != 12304u || icon_offset < FXV3_HEADER_BYTES ||
                             icon_offset > file_size || icon_size > file_size - icon_offset ||
                             (icon_offset < code_offset + code_size && code_offset < icon_offset + icon_size))))
        return FSU_BAD_PACKAGE;
    sc_memcpy(zeroed, header, (uint32_t)sizeof(header));
    sc_memset(zeroed + 64, 0u, 4u);
    if (fsu_crc32(zeroed, FXV3_HEADER_BYTES) != get_u32(header + 64))
        return FSU_BAD_PACKAGE;
    crc = 0xFFFFFFFFu;
    pos = 0u;
    while (pos < code_size) {
        uint16_t want = (uint16_t)((code_size - pos) > FSU_MAX_DATA ? FSU_MAX_DATA : code_size - pos);
        if (service->io.read_at(service->io.ctx, path, code_offset + pos, block, want, &got) != 0 || got != want)
            return FSU_BAD_PACKAGE;
        crc = crc32_update(crc, block, got);
        pos += got;
    }
    crc ^= 0xFFFFFFFFu;
    if (crc != get_u32(header + 60))
        return FSU_BAD_PACKAGE;
    if (service->io.stat(service->io.ctx, path, &actual_size, &is_dir) != 0 ||
        is_dir || actual_size != size)
        return FSU_BAD_PACKAGE;
    if (hash_path(service, path, size, digest) != 0 ||
        !hash_equal(digest, service->committed_digest))
        return FSU_BAD_PACKAGE;
    return FSU_OK;
}

static int cache_response(fsu_service_t *service, const uint8_t *request,
                          uint16_t request_len, const uint8_t *response,
                          uint16_t response_len, uint16_t out_cap,
                          uint16_t *out_len)
{
    if (response_len > out_cap || request_len > FSU_MAX_FRAME || response_len > FSU_MAX_FRAME)
        return -1;
    sc_memcpy(service->last_request, request, request_len);
    sc_memcpy(service->last_response, response, response_len);
    service->last_request_len = request_len;
    service->last_response_len = response_len;
    *out_len = response_len;
    return 0;
}

int fsu_service_handle(fsu_service_t *service, const uint8_t *request,
                       uint16_t request_len, uint8_t *response,
                       uint16_t response_cap, uint16_t *response_len,
                       uint32_t now_ms)
{
    fsu_frame_t frame;
    uint16_t decode_error;
    uint16_t reply_len = 0u;
    uint16_t status = FSU_OK;
    uint8_t reply_kind = FSU_ACK;
    uint8_t reply_payload[FSU_MAX_DATA];
    uint16_t reply_payload_len = 0u;
    uint16_t path_used = 0u;
    uint32_t reply_session;
    uint32_t reply_offset = 0u;
    uint16_t reply_flags = 0u;
    char path[FSU_MAX_PATH + 1u];
    int result = -1;

    if (service == 0 || request == 0 || response == 0 || response_len == 0)
        return -1;
    *response_len = 0u;
    fsu_service_tick(service, now_ms);
    if (fsu_decode(request, request_len, &frame, &decode_error) != 0) {
        uint32_t sid = 0u, seq = 0u;
        if (request_len >= FSU_HEADER_BYTES && request[0] == 'F' && request[1] == 'S' &&
            request[2] == 'U' && request[3] == '1') {
            sid = get_u32(request + 8);
            seq = get_u32(request + 12);
        }
        return put_nak(decode_error, sid, seq, response, response_cap, response_len);
    }
    if (service->last_request_len == request_len &&
        sc_memcmp(service->last_request, request, request_len) == 0 &&
        ((frame.kind == FSU_HELLO && frame.session_id == 0u) ||
         (frame.kind == FSU_OPEN && frame.session_id == 0u && service->active != 0u) ||
         (service->active != 0u && frame.session_id == service->session_id))) {
        if (service->last_response_len > response_cap)
            return -1;
        sc_memcpy(response, service->last_response, service->last_response_len);
        *response_len = service->last_response_len;
        if (frame.kind != FSU_HELLO)
            service->last_activity_ms = now_ms;
        return 0;
    }
    if (service->active != 0u && service->last_request_len != 0u &&
        (int32_t)(frame.seq - service->last_seq) <= 0)
        return put_nak(FSU_BAD_SEQUENCE, service->session_id, frame.seq,
                       response, response_cap, response_len);
    reply_session = service->active != 0u ? service->session_id : 0u;

    if (frame.status != 0u || frame.flags != 0u) {
        status = FSU_BAD_FRAME;
        reply_kind = FSU_NAK;
        goto done;
    }
    if (frame.kind != FSU_HELLO && service_busy(service) &&
        frame.kind != FSU_CLOSE && frame.kind != FSU_ABORT) {
        status = FSU_BUSY;
        reply_kind = FSU_NAK;
        goto done;
    }

    switch (frame.kind) {
    case FSU_HELLO:
        if (frame.session_id != 0u || frame.payload_len != 0u) {
            status = FSU_BAD_FRAME; reply_kind = FSU_NAK; break;
        }
        put_u32(reply_payload, FSU_PLATFORM_VERSION);
        put_u16(reply_payload + 4, FSU_ABI_VERSION);
        put_u16(reply_payload + 6, FSU_MAX_DATA);
        put_u16(reply_payload + 8, 2u); /* 2-frame sliding window */
        put_u16(reply_payload + 10, 0u); /* no radio-screen confirmation required */
        reply_payload_len = 12u;
        reply_session = 0u;
        break;

    case FSU_OPEN:
        if (service->active != 0u) {
            status = FSU_BUSY; reply_kind = FSU_NAK; break;
        }
        if (frame.session_id != 0u) {
            status = FSU_DENIED; reply_kind = FSU_NAK; break;
        }
        service->session_id = service->io.random_id != 0 ? service->io.random_id(service->io.ctx) : 0u;
        if (service->session_id == 0u) {
            status = FSU_IO; reply_kind = FSU_NAK; break;
        }
        service->active = 1u;
        service->session_bytes = 0u;
        service->committed_is_app = 0u;
        service->last_activity_ms = now_ms;
        service->last_seq = frame.seq;
        reply_session = service->session_id;
        reply_payload[0] = 1u;
        reply_payload_len = 1u;
        break;

    case FSU_PLATFORM:
    case FSU_CAPS:
        put_u32(reply_payload, FSU_PLATFORM_VERSION);
        put_u16(reply_payload + 4, FSU_ABI_VERSION);
        put_u16(reply_payload + 6, FSU_MAX_DATA);
        put_u16(reply_payload + 8, 0u); /* no SFL or firmware writing operations */
        reply_payload_len = 10u;
        break;

    default:
        if (service->active == 0u || frame.session_id != service->session_id) {
            status = FSU_BAD_SESSION; reply_kind = FSU_NAK; break;
        }
        service->last_activity_ms = now_ms;
        reply_session = service->session_id;
        switch (frame.kind) {
        case FSU_LIST: {
            uint32_t next_cursor = frame.offset;
            int done = 0;
            if (parse_path_payload(&frame, FSU_LIST, path, &path_used) != 0) {
                status = FSU_BAD_PATH; reply_kind = FSU_NAK; break;
            }
            if (service->io.list_page == 0 ||
                service->io.list_page(service->io.ctx, path, frame.offset, reply_payload,
                                      FSU_MAX_DATA, &reply_payload_len, &next_cursor, &done) != 0 ||
                reply_payload_len > FSU_MAX_DATA) {
                status = FSU_IO; reply_kind = FSU_NAK; break;
            }
            reply_kind = FSU_ENTRY;
            reply_flags = done ? FSU_FLAG_FINAL : 0u;
            reply_offset = next_cursor;
            break;
        }
        case FSU_STAT: {
            uint32_t size = 0u;
            int is_dir = 0;
            if (parse_path_payload(&frame, FSU_STAT, path, &path_used) != 0) {
                status = FSU_BAD_PATH; reply_kind = FSU_NAK; break;
            }
            if (service->io.stat == 0 || service->io.stat(service->io.ctx, path, &size, &is_dir) != 0) {
                status = FSU_IO; reply_kind = FSU_NAK; break;
            }
            put_u32(reply_payload, size);
            reply_payload[4] = is_dir ? 1u : 0u;
            reply_payload_len = 5u;
            break;
        }
        case FSU_READ: {
            uint32_t size = 0u;
            int is_dir = 0;
            uint16_t read_len = 0u;
            if (parse_path_payload(&frame, FSU_READ, path, &path_used) != 0) {
                status = FSU_BAD_PATH; reply_kind = FSU_NAK; break;
            }
            if (service->io.stat == 0 || service->io.stat(service->io.ctx, path, &size, &is_dir) != 0 || is_dir) {
                status = FSU_IO; reply_kind = FSU_NAK; break;
            }
            if (frame.offset > size) {
                status = FSU_BAD_SEQUENCE; reply_kind = FSU_NAK; break;
            }
            if (service->io.read_at == 0 ||
                service->io.read_at(service->io.ctx, path, frame.offset, reply_payload,
                                    FSU_MAX_DATA, &read_len) != 0 || read_len > FSU_MAX_DATA) {
                status = FSU_IO; reply_kind = FSU_NAK; break;
            }
            reply_kind = FSU_DATA;
            reply_payload_len = read_len;
            reply_offset = frame.offset + read_len;
            if (reply_offset >= size)
                reply_flags = FSU_FLAG_FINAL;
            break;
        }
        case FSU_WRITE_BEGIN: {
            uint8_t path_len;
            uint32_t size;
            uint16_t meta_offset;
            uint8_t category;
            uint64_t free_bytes;
            uint32_t target_size;
            int target_is_dir;
            int exists;
            if (service->write_open != 0u || frame.payload_len < 1u) {
                status = FSU_BUSY; reply_kind = FSU_NAK; break;
            }
            path_len = frame.payload[0];
            meta_offset = (uint16_t)(1u + path_len);
            if (path_len == 0u || path_len > FSU_MAX_PATH ||
                frame.payload_len != (uint16_t)(1u + path_len + 4u + FSU_SHA256_BYTES + 1u) ||
                fsu_normalize_path(frame.payload + 1u, path_len, FSU_WRITE_BEGIN, path) != 0) {
                status = FSU_BAD_PATH; reply_kind = FSU_NAK; break;
            }
            size = get_u32(frame.payload + meta_offset);
            category = frame.payload[meta_offset + 4u + FSU_SHA256_BYTES];
            if (category > 1u || size == 0u ||
                size > (category == FSU_APP_FORMAT ? FSU_APP_MAX_BYTES : FSU_DATA_MAX_BYTES) ||
                (category == FSU_APP_FORMAT && !equal_ascii(path + sc_strlen(path) - 8u, ".FTX1APP")) ||
                (category == FSU_DATA_FORMAT && sc_strncmp(path, "FTX-1/APP/DATA/", 15u) != 0)) {
                status = FSU_BAD_PATH; reply_kind = FSU_NAK; break;
            }
            if ((uint64_t)service->session_bytes + size > FSU_SESSION_MAX_BYTES) {
                status = FSU_NO_SPACE; reply_kind = FSU_NAK; break;
            }
            if (service->io.free_bytes != 0 &&
                (service->io.free_bytes(service->io.ctx, &free_bytes) != 0 || free_bytes < size)) {
                status = FSU_NO_SPACE; reply_kind = FSU_NAK; break;
            }
            if (service->io.stat == 0) {
                status = FSU_UNSUPPORTED; reply_kind = FSU_NAK; break;
            }
            exists = service->io.stat(service->io.ctx, path, &target_size, &target_is_dir);
            if (exists == 0) {
                status = FSU_BUSY; reply_kind = FSU_NAK; break;
            }
            if (exists != -1) {
                status = FSU_IO; reply_kind = FSU_NAK; break;
            }
            if (make_temp_name(path, service->session_id, frame.seq, service->temp_path) != 0 ||
                service->io.create_temp == 0 || service->io.create_temp(service->io.ctx, service->temp_path) != 0) {
                status = FSU_IO; reply_kind = FSU_NAK; break;
            }
            sc_memcpy(service->write_target, path, sc_strlen(path) + 1u);
            sc_memcpy(service->expected_digest, frame.payload + meta_offset + 4u, FSU_SHA256_BYTES);
            service->write_size = size;
            service->write_offset = 0u;
            service->write_category = category;
            service->write_open = 1u;
            service->session_bytes += size;
            break;
        }
        case FSU_WRITE_DATA: {
            uint16_t written = 0u;
            if (service->write_open == 0u || frame.offset != service->write_offset ||
                service->write_offset > service->write_size || frame.payload_len == 0u ||
                frame.payload_len > service->write_size - service->write_offset) {
                status = FSU_BAD_SEQUENCE; reply_kind = FSU_NAK; break;
            }
            if (service->io.write_at == 0 ||
                service->io.write_at(service->io.ctx, service->temp_path, frame.offset,
                                     frame.payload, frame.payload_len, &written) != 0 ||
                written != frame.payload_len) {
                status = FSU_IO; reply_kind = FSU_NAK; break;
            }
            service->write_offset += written;
            reply_offset = service->write_offset;
            break;
        }
        case FSU_WRITE_END: {
            uint8_t digest[FSU_SHA256_BYTES];
            if (service->write_open == 0u || frame.offset != service->write_size ||
                service->write_offset != service->write_size ||
                frame.payload_len != FSU_SHA256_BYTES ||
                !hash_equal(frame.payload, service->expected_digest)) {
                status = FSU_BAD_SEQUENCE; reply_kind = FSU_NAK; break;
            }
            if (service->io.flush == 0 || service->io.flush(service->io.ctx, service->temp_path) != 0 ||
                hash_path(service, service->temp_path, service->write_size, digest) != 0 ||
                !hash_equal(digest, service->expected_digest)) {
                clear_write(service, 1);
                status = FSU_BAD_PACKAGE; reply_kind = FSU_NAK; break;
            }
            if (service->io.close_file == 0 || service->io.close_file(service->io.ctx, service->temp_path) != 0) {
                clear_write(service, 1);
                status = FSU_IO; reply_kind = FSU_NAK; break;
            }
            service->write_open = 0u;
            if (service->io.rename_new == 0 || service->io.rename_new(service->io.ctx, service->temp_path, service->write_target) != 0) {
                if (service->io.remove != 0)
                    service->io.remove(service->io.ctx, service->temp_path);
                service->write_open = 0u;
                status = FSU_IO; reply_kind = FSU_NAK; break;
            }
            sc_memcpy(service->committed_path, service->write_target, sc_strlen(service->write_target) + 1u);
            sc_memcpy(service->committed_digest, digest, FSU_SHA256_BYTES);
            service->committed_size = service->write_size;
            service->committed_is_app = service->write_category == FSU_APP_FORMAT;
            service->write_target[0] = '\0';
            service->temp_path[0] = '\0';
            service->write_size = 0u;
            service->write_offset = 0u;
            service->write_category = FSU_DATA_FORMAT;
            break;
        }
        case FSU_INSTALL: {
            uint32_t key_id;
            uint16_t check;
            if (frame.payload_len != 4u + FSU_SIG_BYTES || service->committed_is_app == 0u ||
                frame.offset != service->committed_size) {
                status = FSU_DENIED; reply_kind = FSU_NAK; break;
            }
            check = package_error(service, service->committed_path, service->committed_size);
            if (check != FSU_OK) {
                status = check; reply_kind = FSU_NAK; break;
            }
            key_id = get_u32(frame.payload);
            if (service->io.verify_signature == 0) {
                status = FSU_UNSUPPORTED; reply_kind = FSU_NAK; break;
            }
            if (service->io.verify_signature(service->io.ctx, service->committed_path,
                    service->committed_size, service->committed_digest, key_id,
                    frame.payload + 4u) == 0) {
                status = FSU_BAD_SIGNATURE; reply_kind = FSU_NAK; break;
            }
            reply_kind = FSU_RESULT;
            reply_payload[0] = 1u;
            reply_payload_len = 1u;
            service->committed_is_app = 0u;
            break;
        }
        case FSU_DELETE:
            if (parse_path_payload(&frame, FSU_DELETE, path, &path_used) != 0) {
                status = FSU_BAD_PATH; reply_kind = FSU_NAK; break;
            }
            if (service->io.remove == 0 || service->io.remove(service->io.ctx, path) != 0) {
                status = FSU_IO; reply_kind = FSU_NAK; break;
            }
            break;
        case FSU_MKDIR:
            if (parse_path_payload(&frame, FSU_MKDIR, path, &path_used) != 0 ||
                service->io.mkdir == 0 || service->io.mkdir(service->io.ctx, path) != 0) {
                status = FSU_BAD_PATH; reply_kind = FSU_NAK; break;
            }
            break;
        case FSU_SPACE: {
            uint64_t free_bytes;
            if (service->io.free_bytes == 0) {
                status = FSU_UNSUPPORTED; reply_kind = FSU_NAK; break;
            }
            if (service->io.free_bytes(service->io.ctx, &free_bytes) != 0) {
                status = FSU_IO; reply_kind = FSU_NAK; break;
            }
            put_u32(reply_payload, (uint32_t)free_bytes);
            put_u32(reply_payload + 4, (uint32_t)(free_bytes >> 32));
            reply_payload_len = 8u;
            break;
        }
        case FSU_CLOSE:
        case FSU_ABORT:
            clear_write(service, 1);
            service->active = 0u;
            service->session_id = 0u;
            service->committed_is_app = 0u;
            reply_session = 0u;
            break;
        default:
            status = FSU_UNSUPPORTED; reply_kind = FSU_NAK; break;
        }
        break;
    }

 done:
    if (reply_kind == FSU_NAK && status == FSU_OK)
        status = FSU_IO;
    if (put_response(reply_kind, status, reply_flags, reply_session, frame.seq,
                     reply_offset, reply_payload, reply_payload_len,
                     response, response_cap, &reply_len) != 0)
        return -1;
    result = cache_response(service, request, request_len, response, reply_len,
                            response_cap, response_len);
    if (result == 0)
        service->last_seq = frame.seq;
    return result;
}
