#ifndef FSU_SERVICE_CORE_H
#define FSU_SERVICE_CORE_H

#include <stddef.h>
#include <stdint.h>

#define FSU_MAGIC_BYTES 4u
#define FSU_HEADER_BYTES 24u
#define FSU_MAX_DATA 238u
#define FSU_MAX_FRAME (FSU_HEADER_BYTES + FSU_MAX_DATA + 4u)
#define FSU_MAX_PATH 128u
#define FSU_SHA256_BYTES 32u
#define FSU_SIG_BYTES 64u
#define FSU_APP_MAX_BYTES 1048576u
#define FSU_DATA_MAX_BYTES 4194304u
#define FSU_SESSION_MAX_BYTES 8388608u
#define FSU_PLATFORM_VERSION 0x00030106u
#define FSU_ABI_VERSION 0x0301u

enum fsu_kind {
    FSU_HELLO = 1,
    FSU_OPEN = 2,
    FSU_LIST = 3,
    FSU_STAT = 4,
    FSU_READ = 5,
    FSU_WRITE_BEGIN = 6,
    FSU_WRITE_DATA = 7,
    FSU_WRITE_END = 8,
    FSU_INSTALL = 9,
    FSU_DELETE = 10,
    FSU_MKDIR = 11,
    FSU_SPACE = 12,
    FSU_PLATFORM = 13,
    FSU_CAPS = 14,
    FSU_CLOSE = 15,
    FSU_ABORT = 16,
    FSU_ACK = 0x80,
    FSU_NAK = 0x81,
    FSU_DATA = 0x82,
    FSU_ENTRY = 0x83,
    FSU_RESULT = 0x84
};

enum fsu_status {
    FSU_OK = 0,
    FSU_BAD_FRAME = 1,
    FSU_BAD_CRC = 2,
    FSU_BAD_SESSION = 3,
    FSU_BUSY = 4,
    FSU_DENIED = 5,
    FSU_BAD_PATH = 6,
    FSU_NO_SPACE = 7,
    FSU_IO = 8,
    FSU_BAD_PACKAGE = 9,
    FSU_BAD_SIGNATURE = 10,
    FSU_UNSUPPORTED = 11,
    FSU_BAD_SEQUENCE = 12
};

typedef struct {
    uint8_t kind;
    uint16_t flags;
    uint32_t session_id;
    uint32_t seq;
    uint32_t offset;
    uint16_t payload_len;
    uint16_t status;
    const uint8_t *payload;
} fsu_frame_t;

typedef struct {
    void *ctx;
    uint32_t (*random_id)(void *ctx);
    int (*is_busy)(void *ctx);
    uint64_t supported_capabilities;
    int (*list_page)(void *ctx, const char *path, uint32_t cursor,
                     uint8_t *out, uint16_t cap, uint16_t *out_len,
                     uint32_t *next_cursor, int *done);
    /* stat: 0 = found, -1 = not found, other nonzero = I/O error. */
    int (*stat)(void *ctx, const char *path, uint32_t *size, int *is_dir);
    int (*read_at)(void *ctx, const char *path, uint32_t offset,
                   uint8_t *out, uint16_t cap, uint16_t *out_len);
    int (*create_temp)(void *ctx, const char *path);
    int (*write_at)(void *ctx, const char *path, uint32_t offset,
                    const uint8_t *data, uint16_t length, uint16_t *written);
    int (*flush)(void *ctx, const char *path);
    int (*close_file)(void *ctx, const char *path);
    int (*rename_new)(void *ctx, const char *from, const char *to);
    int (*remove)(void *ctx, const char *path);
    int (*mkdir)(void *ctx, const char *path);
    int (*free_bytes)(void *ctx, uint64_t *out_bytes);
    int (*verify_signature)(void *ctx, const char *path, uint32_t size,
                            const uint8_t digest[FSU_SHA256_BYTES], uint32_t key_id,
                            const uint8_t signature[FSU_SIG_BYTES]);
} fsu_io_t;

typedef struct {
    fsu_io_t io;
    uint32_t session_id;
    uint32_t last_seq;
    uint32_t last_activity_ms;
    uint32_t write_size;
    uint32_t write_offset;
    uint32_t session_bytes;
    uint32_t committed_size;
    uint8_t expected_digest[FSU_SHA256_BYTES];
    uint8_t committed_digest[FSU_SHA256_BYTES];
    uint8_t active;
    uint8_t write_open;
    uint8_t write_category;
    uint8_t committed_is_app;
    uint8_t external_busy;
    uint8_t last_request[FSU_MAX_FRAME];
    uint16_t last_request_len;
    uint8_t last_response[FSU_MAX_FRAME];
    uint16_t last_response_len;
    char write_target[FSU_MAX_PATH + 1u];
    char temp_path[FSU_MAX_PATH + 1u];
    char committed_path[FSU_MAX_PATH + 1u];
} fsu_service_t;

void fsu_service_init(fsu_service_t *service, const fsu_io_t *io);
void fsu_service_set_busy(fsu_service_t *service, int busy);
int fsu_decode(const uint8_t *wire, uint16_t wire_len, fsu_frame_t *frame, uint16_t *error_status);
int fsu_encode(const fsu_frame_t *frame, uint8_t *out, uint16_t cap, uint16_t *out_len);
int fsu_service_handle(fsu_service_t *service, const uint8_t *request,
                       uint16_t request_len, uint8_t *response,
                       uint16_t response_cap, uint16_t *response_len,
                       uint32_t now_ms);
void fsu_service_tick(fsu_service_t *service, uint32_t now_ms);
int fsu_normalize_path(const uint8_t *input, uint16_t length, uint8_t operation,
                       char output[FSU_MAX_PATH + 1u]);
uint32_t fsu_crc32(const uint8_t *data, uint32_t length);

#endif
