#include "ft8_v3_app.h"

struct ft8_cfg_blob {
    uint32_t          magic;
    uint16_t          schema_ver;
    uint16_t          payload_sz;
    uint32_t          crc32;
    struct ft8_config cfg;
};

static uint32_t crc32_calc(const void *data, size_t len)
{
    const uint8_t *p = (const uint8_t *)data;
    uint32_t c = 0xFFFFFFFFu;
    for (size_t i = 0u; i < len; ++i) {
        c ^= p[i];
        for (int b = 0; b < 8; ++b)
            c = (c & 1u) ? ((c >> 1) ^ 0xEDB88320u) : (c >> 1);
    }
    return ~c;
}

static void upper_trim(char *dst, const char *src, size_t cap)
{
    size_t j = 0u;
    if (!dst || !cap)
        return;
    if (src) {
        while (*src == ' ')
            src++;
        while (*src && *src != ' ' && *src != '\r' && *src != '\n' && j + 1u < cap) {
            char c = *src++;
            if (c >= 'a' && c <= 'z')
                c = (char)(c - ('a' - 'A'));
            dst[j++] = c;
        }
    }
    dst[j] = '\0';
}

static uint8_t band_id_from_hz(uint64_t hz)
{
    if (hz >= 1800000ull && hz <= 2000000ull) return 1u;
    if (hz >= 3500000ull && hz <= 4000000ull) return 2u;
    if (hz >= 7000000ull && hz <= 7300000ull) return 3u;
    if (hz >= 10100000ull && hz <= 10150000ull) return 4u;
    if (hz >= 14000000ull && hz <= 14350000ull) return 5u;
    if (hz >= 18068000ull && hz <= 18168000ull) return 6u;
    if (hz >= 21000000ull && hz <= 21450000ull) return 7u;
    if (hz >= 24890000ull && hz <= 24990000ull) return 8u;
    if (hz >= 28000000ull && hz <= 29700000ull) return 9u;
    if (hz >= 50000000ull && hz <= 54000000ull) return 10u;
    return 0u;
}

static uint8_t band_id_from_name(const char *s)
{
    char u[12];
    upper_trim(u, s, sizeof(u));
    if (ft8_rt_strcmp(u, "160M") == 0) return 1u;
    if (ft8_rt_strcmp(u, "80M") == 0)  return 2u;
    if (ft8_rt_strcmp(u, "40M") == 0)  return 3u;
    if (ft8_rt_strcmp(u, "30M") == 0)  return 4u;
    if (ft8_rt_strcmp(u, "20M") == 0)  return 5u;
    if (ft8_rt_strcmp(u, "17M") == 0)  return 6u;
    if (ft8_rt_strcmp(u, "15M") == 0)  return 7u;
    if (ft8_rt_strcmp(u, "12M") == 0)  return 8u;
    if (ft8_rt_strcmp(u, "10M") == 0)  return 9u;
    if (ft8_rt_strcmp(u, "6M") == 0)   return 10u;
    return 0u;
}

static uint64_t approx_hz_from_band_id(uint8_t bid)
{
    static const uint64_t f[11] = {
        0ull, 1840000ull, 3573000ull, 7074000ull, 10136000ull, 14074000ull,
        18100000ull, 21074000ull, 24915000ull, 28074000ull, 50313000ull
    };
    return (bid <= 10u) ? f[bid] : 0ull;
}

static const char *band_adif_name(uint8_t bid)
{
    static const char *const nm[11] = {
        "20M", "160M", "80M", "40M", "30M", "20M", "17M", "15M", "12M", "10M", "6M"
    };
    return (bid <= 10u) ? nm[bid] : "20M";
}

static const fsx_v3_ctx *s_dirs_ready_ctx = NULL;

static void ensure_app_data_dirs(void)
{
    if (!K || !K->fs.mkdir)
        return;
    if (K->fs.mounted && K->fs.mounted() == 0u) {
        s_dirs_ready_ctx = NULL;
        return;
    }
    if (s_dirs_ready_ctx == K)
        return;
    (void)K->fs.mkdir(FT8_DATA_ROOT_APP);
    (void)K->fs.mkdir(FT8_DATA_ROOT_DATA);
    (void)K->fs.mkdir(FT8_DATA_DIR);
    s_dirs_ready_ctx = K;
}

static int file_exists_nonempty(const char *path)
{
    if (!K || !path)
        return 0;
    if (K->fs.stat) {
        fsx_v3_file_stat_t st;
        ft8_rt_memset(&st, 0, sizeof(st));
        return (K->fs.stat(path, &st) == FSX_V3_OK && !st.is_dir && st.size > 0u) ? 1 : 0;
    }
    return 0;
}

static int cfg_load_from_path(const char *path, struct ft8_config *cfg)
{
    fsx_v3_file_t f = K->fs.open(path, "rb");
    if (f == 0u)
        return -1;
    struct ft8_cfg_blob blob;
    ft8_rt_memset(&blob, 0, sizeof(blob));
    uint32_t got = 0u;
    int32_t rc = K->fs.read(f, &blob, (uint32_t)sizeof(blob), &got);
    (void)K->fs.close(f);
    if (rc != FSX_V3_OK)
        return -1;
    const size_t hdr_sz = sizeof(blob) - sizeof(blob.cfg);
    if (got < hdr_sz || blob.magic != FT8_APP_MAGIC)
        return -1;
    if (blob.schema_ver == FT8_CFG_SCHEMA_VER) {
        if (blob.payload_sz != sizeof(struct ft8_config) || got != sizeof(blob))
            return -1;
    } else if (blob.schema_ver == 4u) {
        if (blob.payload_sz == 0u || blob.payload_sz > sizeof(struct ft8_config) ||
            got < hdr_sz + (size_t)blob.payload_sz)
            return -1;
    } else {
        return -1;
    }
    if (crc32_calc(&blob.cfg, blob.payload_sz) != blob.crc32)
        return -1;
    ft8_rt_memset(cfg, 0, sizeof(*cfg));
    ft8_rt_memcpy(cfg, &blob.cfg, blob.payload_sz);
    if (blob.schema_ver < 5u)
        cfg->perf_log = 0u;
    return 0;
}

int ft8_cfg_load(struct ft8_config *cfg)
{
    if (!K || !cfg || !K->fs.open || !K->fs.read || !K->fs.close)
        return -1;
    if (K->fs.mounted && K->fs.mounted() == 0u)
        return -1;
    if (cfg_load_from_path(FT8_CFG_PATH, cfg) == 0)
        return 0;
    /* Power-loss fallback: recover from valid temp file if main was removed mid-rename. */
    if (cfg_load_from_path(FT8_CFG_TMP_PATH, cfg) == 0)
        return 0;
    return -1;
}

int ft8_cfg_save(const struct ft8_config *cfg)
{
    if (!K || !cfg || !K->fs.open || !K->fs.write || !K->fs.close)
        return -1;
    if (K->fs.mounted && K->fs.mounted() == 0u)
        return -1;
    ensure_app_data_dirs();

    struct ft8_cfg_blob blob;
    blob.magic = FT8_APP_MAGIC;
    blob.schema_ver = FT8_CFG_SCHEMA_VER;
    blob.payload_sz = (uint16_t)sizeof(struct ft8_config);
    blob.crc32 = crc32_calc(cfg, sizeof(*cfg));
    blob.cfg = *cfg;

    if (K->fs.rename) {
        fsx_v3_file_t f = K->fs.open(FT8_CFG_TMP_PATH, "wb");
        if (f != 0u) {
            uint32_t wr = 0u;
            int32_t wrc = K->fs.write(f, &blob, (uint32_t)sizeof(blob), &wr);
            int32_t crc = K->fs.close(f);
            if (wrc == FSX_V3_OK && wr == (uint32_t)sizeof(blob) && crc == FSX_V3_OK) {
                /* Prefer direct atomic rename; only remove destination if filesystem rejects overwrite. */
                if (K->fs.rename(FT8_CFG_TMP_PATH, FT8_CFG_PATH) == FSX_V3_OK)
                    return 0;
                if (K->fs.remove)
                    (void)K->fs.remove(FT8_CFG_PATH);
                if (K->fs.rename(FT8_CFG_TMP_PATH, FT8_CFG_PATH) == FSX_V3_OK)
                    return 0;
            }
            if (K->fs.remove)
                (void)K->fs.remove(FT8_CFG_TMP_PATH);
        }
    }

    fsx_v3_file_t f = K->fs.open(FT8_CFG_PATH, "wb");
    if (f == 0u)
        return -1;
    uint32_t wr = 0u;
    int32_t wrc = K->fs.write(f, &blob, (uint32_t)sizeof(blob), &wr);
    int32_t crc = K->fs.close(f);
    return (wrc == FSX_V3_OK && wr == (uint32_t)sizeof(blob) && crc == FSX_V3_OK) ? 0 : -1;
}

static void add_worked_entry(const char *call, uint8_t bid)
{
    if (!S || !call || !call[0])
        return;
    struct ft8_worked_entry *entries = S->worked;
    uint16_t count = S->worked_count;
    for (uint16_t i = 0u; i < count; ++i) {
        if (entries[i].band_id == bid && ft8_rt_strcmp(entries[i].call, call) == 0)
            return;
    }
    if (count < FT8_WORKED_CAP) {
        ft8_rt_strlcpy(entries[count].call, call, sizeof(entries[count].call));
        entries[count].band_id = bid;
        ++S->worked_count;
    } else {
        /* Evict oldest entry so recent QSOs are never silently dropped. */
        ft8_rt_memmove(&entries[0], &entries[1], (FT8_WORKED_CAP - 1u) * sizeof(entries[0]));
        ft8_rt_strlcpy(entries[FT8_WORKED_CAP - 1u].call, call, sizeof(entries[0].call));
        entries[FT8_WORKED_CAP - 1u].band_id = bid;
    }
}

static int norm_grid4(const char *src, char out[5])
{
    if (!src || !out)
        return 0;
    while (*src == ' ')
        src++;
    char g[4];
    for (int i = 0; i < 4; ++i) {
        char c = src[i];
        if (!c) return 0;
        if (c >= 'a' && c <= 'z')
            c = (char)(c - ('a' - 'A'));
        g[i] = c;
    }
    if (g[0] < 'A' || g[0] > 'R' || g[1] < 'A' || g[1] > 'R' ||
        g[2] < '0' || g[2] > '9' || g[3] < '0' || g[3] > '9')
        return 0;
    if (g[0] == 'R' && g[1] == 'R' && g[2] == '7' && g[3] == '3')
        return 0;
    out[0] = g[0]; out[1] = g[1]; out[2] = g[2]; out[3] = g[3]; out[4] = '\0';
    return 1;
}

static void add_worked_grid(const char *grid)
{
    char g4[5];
    if (!S || !norm_grid4(grid, g4))
        return;
    uint16_t n = S->worked_grid_count;
    for (uint16_t i = 0u; i < n; ++i) {
        if (ft8_rt_strcmp(S->worked_grids[i], g4) == 0)
            return;
    }
    if (n < FT8_WORKED_GRID_CAP) {
        ft8_rt_memcpy(S->worked_grids[n], g4, 5u);
        ++S->worked_grid_count;
    }
}

void ft8_call_grid_remember(const char *call, const char *grid4)
{
    char norm[14], g4[5];
    if (!S || !call || !call[0] || !norm_grid4(grid4, g4))
        return;
    upper_trim(norm, call, sizeof(norm));
    if (!norm[0])
        return;
    for (unsigned i = 0u; i < FT8_CALL_GRID_CAP; ++i) {
        if (S->call_grids[i].call[0] && ft8_rt_strcmp(S->call_grids[i].call, norm) == 0) {
            ft8_rt_memcpy(S->call_grids[i].grid4, g4, 5u);
            return;
        }
    }
    unsigned idx = S->call_grid_wr % FT8_CALL_GRID_CAP;
    ft8_rt_strlcpy(S->call_grids[idx].call, norm, sizeof(S->call_grids[idx].call));
    ft8_rt_memcpy(S->call_grids[idx].grid4, g4, 5u);
    S->call_grid_wr = (uint8_t)((idx + 1u) % FT8_CALL_GRID_CAP);
}

int ft8_call_grid_lookup(const char *call, char out_grid4[5])
{
    char norm[14];
    if (!S || !call || !call[0] || !out_grid4)
        return 0;
    upper_trim(norm, call, sizeof(norm));
    if (!norm[0])
        return 0;
    for (unsigned i = 0u; i < FT8_CALL_GRID_CAP; ++i) {
        if (S->call_grids[i].call[0] && ft8_rt_strcmp(S->call_grids[i].call, norm) == 0) {
            ft8_rt_memcpy(out_grid4, S->call_grids[i].grid4, 5u);
            return 1;
        }
    }
    return 0;
}

int ft8_log_is_grid_worked(const char *grid4)
{
    char g4[5];
    if (!S || !norm_grid4(grid4, g4))
        return 0;
    for (uint16_t i = 0u; i < S->worked_grid_count; ++i) {
        if (ft8_rt_strcmp(S->worked_grids[i], g4) == 0)
            return 1;
    }
    return 0;
}

void ft8_call_country(const char *call, char out_cc[3])
{
    if (!out_cc)
        return;
    out_cc[0] = '\0';
    if (!call || !call[0])
        return;

    /* Strip leading '<' / trailing '>' (hashed callsigns) and normalize uppercase. */
    char raw[16];
    size_t n = 0u;
    for (const char *p = call; *p && *p != ' ' && n + 1u < sizeof(raw); ++p) {
        char c = *p;
        if (c == '<' || c == '>' || c == '.')
            continue;
        if (c >= 'a' && c <= 'z')
            c = (char)(c - ('a' - 'A'));
        raw[n++] = c;
    }
    raw[n] = '\0';
    if (n < 2u || ft8_rt_strcmp(raw, "CQ") == 0 || ft8_rt_strcmp(raw, "DE") == 0)
        return;

    /* Handle portable slash callsigns: DL/K1ABC -> DL, JA1AA/P -> JA1AA, W1AW/VE3 -> VE3. */
    const char *pfx = raw;
    size_t slash = 0u;
    while (slash < n && raw[slash] != '/')
        slash++;
    if (slash < n) {
        raw[slash] = '\0';
        const char *left = raw;
        const char *right = raw + slash + 1u;
        size_t llen = slash;
        size_t rlen = n - slash - 1u;
        int r_has_digit = 0;
        for (size_t i = 0u; i < rlen; ++i)
            if (right[i] >= '0' && right[i] <= '9')
                r_has_digit = 1;
        if (rlen >= 2u && r_has_digit && rlen < llen)
            pfx = right;
        else
            pfx = left;
    }

    char c0 = pfx[0];
    char c1 = pfx[1];
    char c2 = c1 ? pfx[2] : '\0';
    if (!c0)
        return;

    /* Specific 3-character ITU exceptions checked before 2-char range table. */
    if (c0 == 'H' && c1 == 'B' && c2 == '0') { out_cc[0] = 'L'; out_cc[1] = 'I'; out_cc[2] = '\0'; return; }
    if (c0 == '3' && c1 == 'D' && c2 == 'A') { out_cc[0] = 'S'; out_cc[1] = 'Z'; out_cc[2] = '\0'; return; }
    if (c0 == '4' && c1 == 'U' && c2 == '1') { out_cc[0] = 'U'; out_cc[1] = 'N'; out_cc[2] = '\0'; return; }

    /* Single-letter ITU blocks (unambiguous across all second chars). */
    static const struct { char p0; char cc[2]; } single_tbl[] = {
        { '2', "GB" }, { 'F', "FR" }, { 'G', "GB" }, { 'I', "IT" },
        { 'K', "US" }, { 'M', "GB" }, { 'N', "US" }, { 'R', "RU" }, { 'W', "US" },
    };
    for (unsigned i = 0u; i < sizeof(single_tbl) / sizeof(single_tbl[0]); ++i) {
        if (c0 == single_tbl[i].p0) {
            out_cc[0] = single_tbl[i].cc[0];
            out_cc[1] = single_tbl[i].cc[1];
            out_cc[2] = '\0';
            return;
        }
    }
    if (!c1)
        return;

    /* Compact 2-character ITU prefix range table: { p0, c1_lo, c1_hi, ISO-2 }. */
    static const struct { char p0; char lo; char hi; char cc[2]; } range_tbl[] = {
        /* 3 */
        { '3', 'A', 'A', "MC" }, { '3', 'B', 'B', "MU" }, { '3', 'C', 'C', "GQ" },
        { '3', 'D', 'D', "FJ" }, { '3', 'E', 'F', "PA" }, { '3', 'G', 'G', "CL" },
        { '3', 'H', 'U', "CN" }, { '3', 'V', 'V', "TN" }, { '3', 'W', 'W', "VN" },
        { '3', 'X', 'X', "GN" }, { '3', 'Y', 'Y', "NO" }, { '3', 'Z', 'Z', "PL" },
        /* 4 */
        { '4', 'A', 'C', "MX" }, { '4', 'D', 'I', "PH" }, { '4', 'J', 'K', "AZ" },
        { '4', 'L', 'L', "GE" }, { '4', 'M', 'M', "VE" }, { '4', 'O', 'O', "ME" },
        { '4', 'P', 'S', "LK" }, { '4', 'T', 'T', "PE" }, { '4', 'W', 'W', "TL" },
        { '4', 'X', 'X', "IL" }, { '4', 'Z', 'Z', "IL" },
        /* 5 */
        { '5', 'A', 'A', "LY" }, { '5', 'B', 'B', "CY" }, { '5', 'C', 'G', "MA" },
        { '5', 'H', 'I', "TZ" }, { '5', 'J', 'K', "CO" }, { '5', 'L', 'M', "LR" },
        { '5', 'N', 'O', "NG" }, { '5', 'P', 'Q', "DK" }, { '5', 'R', 'S', "MG" },
        { '5', 'T', 'T', "MR" }, { '5', 'U', 'U', "NE" }, { '5', 'V', 'V', "TG" },
        { '5', 'W', 'W', "WS" }, { '5', 'X', 'X', "UG" }, { '5', 'Y', 'Z', "KE" },
        /* 6 */
        { '6', 'A', 'B', "EG" }, { '6', 'C', 'C', "SY" }, { '6', 'D', 'J', "MX" },
        { '6', 'K', 'N', "KR" }, { '6', 'O', 'O', "SO" }, { '6', 'P', 'S', "PK" },
        { '6', 'T', 'U', "SD" }, { '6', 'V', 'W', "SN" }, { '6', 'X', 'X', "MG" },
        { '6', 'Y', 'Y', "JM" }, { '6', 'Z', 'Z', "LR" },
        /* 7 */
        { '7', 'A', 'I', "ID" }, { '7', 'J', 'N', "JP" }, { '7', 'O', 'O', "YE" },
        { '7', 'P', 'P', "LS" }, { '7', 'Q', 'Q', "MW" }, { '7', 'R', 'R', "DZ" },
        { '7', 'S', 'S', "SE" }, { '7', 'T', 'Y', "DZ" }, { '7', 'Z', 'Z', "SA" },
        /* 8 */
        { '8', 'A', 'I', "ID" }, { '8', 'J', 'N', "JP" }, { '8', 'O', 'O', "BW" },
        { '8', 'P', 'P', "BB" }, { '8', 'Q', 'Q', "MV" }, { '8', 'R', 'R', "GY" },
        { '8', 'S', 'S', "SE" }, { '8', 'T', 'Y', "IN" }, { '8', 'Z', 'Z', "SA" },
        /* 9 */
        { '9', 'A', 'A', "HR" }, { '9', 'B', 'D', "IR" }, { '9', 'E', 'F', "ET" },
        { '9', 'G', 'G', "GH" }, { '9', 'H', 'H', "MT" }, { '9', 'I', 'J', "ZM" },
        { '9', 'K', 'K', "KW" }, { '9', 'L', 'L', "SL" }, { '9', 'M', 'M', "MY" },
        { '9', 'N', 'N', "NP" }, { '9', 'O', 'T', "CD" }, { '9', 'U', 'U', "BI" },
        { '9', 'V', 'V', "SG" }, { '9', 'W', 'W', "MY" }, { '9', 'X', 'X', "RW" },
        { '9', 'Y', 'Z', "TT" },
        /* A */
        { 'A', 'A', 'L', "US" }, { 'A', 'M', 'O', "ES" }, { 'A', 'P', 'S', "PK" },
        { 'A', 'T', 'W', "IN" }, { 'A', 'X', 'X', "AU" }, { 'A', 'Y', 'Z', "AR" },
        { 'A', '2', '2', "BW" }, { 'A', '3', '3', "TO" }, { 'A', '4', '4', "OM" },
        { 'A', '5', '5', "BT" }, { 'A', '6', '6', "AE" }, { 'A', '7', '7', "QA" },
        { 'A', '8', '8', "LR" }, { 'A', '9', '9', "BH" },
        /* B */
        { 'B', 'A', 'L', "CN" }, { 'B', 'M', 'Q', "TW" }, { 'B', 'R', 'T', "CN" },
        { 'B', 'U', 'X', "TW" }, { 'B', 'Y', 'Z', "CN" }, { 'B', '0', '9', "CN" },
        /* C */
        { 'C', 'A', 'E', "CL" }, { 'C', 'F', 'K', "CA" }, { 'C', 'L', 'M', "CU" },
        { 'C', 'N', 'N', "MA" }, { 'C', 'O', 'O', "CU" }, { 'C', 'P', 'P', "BO" },
        { 'C', 'Q', 'U', "PT" }, { 'C', 'V', 'X', "UY" }, { 'C', 'Y', 'Z', "CA" },
        { 'C', '2', '2', "NR" }, { 'C', '3', '3', "AD" }, { 'C', '4', '4', "CY" },
        { 'C', '5', '5', "GM" }, { 'C', '6', '6', "BS" }, { 'C', '8', '9', "MZ" },
        /* D */
        { 'D', 'A', 'R', "DE" }, { 'D', 'S', 'T', "KR" }, { 'D', 'U', 'Z', "PH" },
        { 'D', '2', '3', "AO" }, { 'D', '4', '4', "CV" }, { 'D', '6', '6', "KM" },
        { 'D', '7', '9', "KR" },
        /* E */
        { 'E', 'A', 'H', "ES" }, { 'E', 'I', 'J', "IE" }, { 'E', 'K', 'K', "AM" },
        { 'E', 'L', 'L', "LR" }, { 'E', 'M', 'O', "UA" }, { 'E', 'P', 'Q', "IR" },
        { 'E', 'R', 'R', "MD" }, { 'E', 'S', 'S', "EE" }, { 'E', 'T', 'T', "ET" },
        { 'E', 'U', 'W', "BY" }, { 'E', 'X', 'X', "KG" }, { 'E', 'Y', 'Y', "TJ" },
        { 'E', 'Z', 'Z', "TM" }, { 'E', '2', '2', "TH" }, { 'E', '3', '3', "ER" },
        { 'E', '4', '4', "PS" }, { 'E', '5', '5', "CK" }, { 'E', '6', '6', "NU" },
        { 'E', '7', '7', "BA" },
        /* H */
        { 'H', 'A', 'A', "HU" }, { 'H', 'B', 'B', "CH" }, { 'H', 'C', 'D', "EC" },
        { 'H', 'E', 'E', "CH" }, { 'H', 'F', 'F', "PL" }, { 'H', 'G', 'G', "HU" },
        { 'H', 'H', 'H', "HT" }, { 'H', 'I', 'I', "DO" }, { 'H', 'J', 'K', "CO" },
        { 'H', 'L', 'L', "KR" }, { 'H', 'M', 'M', "KP" }, { 'H', 'N', 'N', "IQ" },
        { 'H', 'O', 'P', "PA" }, { 'H', 'Q', 'R', "HN" }, { 'H', 'S', 'S', "TH" },
        { 'H', 'T', 'T', "NI" }, { 'H', 'U', 'U', "SV" }, { 'H', 'V', 'V', "VA" },
        { 'H', 'W', 'Y', "FR" }, { 'H', 'Z', 'Z', "SA" }, { 'H', '4', '4', "SB" },
        /* J */
        { 'J', 'A', 'S', "JP" }, { 'J', 'T', 'V', "MN" }, { 'J', 'W', 'X', "NO" },
        { 'J', 'Y', 'Y', "JO" }, { 'J', 'Z', 'Z', "ID" }, { 'J', '2', '2', "DJ" },
        { 'J', '3', '3', "GD" }, { 'J', '5', '5', "GW" }, { 'J', '6', '6', "LC" },
        { 'J', '7', '7', "DM" }, { 'J', '8', '8', "VC" },
        /* L */
        { 'L', 'A', 'N', "NO" }, { 'L', 'O', 'W', "AR" }, { 'L', 'X', 'X', "LU" },
        { 'L', 'Y', 'Y', "LT" }, { 'L', 'Z', 'Z', "BG" },
        /* O */
        { 'O', 'A', 'C', "PE" }, { 'O', 'D', 'D', "LB" }, { 'O', 'E', 'E', "AT" },
        { 'O', 'F', 'J', "FI" }, { 'O', 'K', 'L', "CZ" }, { 'O', 'M', 'M', "SK" },
        { 'O', 'N', 'T', "BE" }, { 'O', 'U', 'Z', "DK" },
        /* P */
        { 'P', 'A', 'I', "NL" }, { 'P', 'J', 'J', "CW" }, { 'P', 'K', 'O', "ID" },
        { 'P', 'P', 'Y', "BR" }, { 'P', 'Z', 'Z', "SR" }, { 'P', '2', '2', "PG" },
        { 'P', '3', '3', "CY" }, { 'P', '4', '4', "AW" }, { 'P', '5', '9', "KP" },
        /* S */
        { 'S', 'A', 'M', "SE" }, { 'S', 'N', 'R', "PL" }, { 'S', 'S', 'S', "EG" },
        { 'S', 'T', 'T', "SD" }, { 'S', 'U', 'U', "EG" }, { 'S', 'V', 'Z', "GR" },
        { 'S', '0', '0', "EH" }, { 'S', '2', '3', "BD" }, { 'S', '5', '5', "SI" },
        { 'S', '6', '6', "SG" }, { 'S', '7', '7', "SC" }, { 'S', '9', '9', "ST" },
        /* T */
        { 'T', 'A', 'C', "TR" }, { 'T', 'D', 'D', "GT" }, { 'T', 'E', 'E', "CR" },
        { 'T', 'F', 'F', "IS" }, { 'T', 'G', 'G', "GT" }, { 'T', 'H', 'H', "FR" },
        { 'T', 'I', 'I', "CR" }, { 'T', 'J', 'J', "CM" }, { 'T', 'K', 'K', "FR" },
        { 'T', 'L', 'L', "CF" }, { 'T', 'M', 'M', "FR" }, { 'T', 'N', 'N', "CG" },
        { 'T', 'O', 'Q', "FR" }, { 'T', 'R', 'R', "GA" }, { 'T', 'S', 'S', "TN" },
        { 'T', 'T', 'T', "TD" }, { 'T', 'U', 'U', "CI" }, { 'T', 'V', 'X', "FR" },
        { 'T', 'Y', 'Y', "BJ" }, { 'T', 'Z', 'Z', "ML" }, { 'T', '2', '2', "TV" },
        { 'T', '3', '3', "KI" }, { 'T', '5', '5', "SO" }, { 'T', '7', '7', "SM" },
        { 'T', '8', '8', "PW" },
        /* U */
        { 'U', 'A', 'I', "RU" }, { 'U', 'J', 'M', "UZ" }, { 'U', 'N', 'Q', "KZ" },
        { 'U', 'R', 'Z', "UA" },
        /* V */
        { 'V', 'A', 'G', "CA" }, { 'V', 'H', 'N', "AU" }, { 'V', 'O', 'O', "CA" },
        { 'V', 'P', 'Q', "GB" }, { 'V', 'R', 'R', "HK" }, { 'V', 'S', 'S', "GB" },
        { 'V', 'T', 'W', "IN" }, { 'V', 'X', 'Y', "CA" }, { 'V', 'Z', 'Z', "AU" },
        { 'V', '2', '2', "AG" }, { 'V', '3', '3', "BZ" }, { 'V', '4', '4', "KN" },
        { 'V', '5', '5', "NA" }, { 'V', '6', '6', "FM" }, { 'V', '7', '7', "MH" },
        { 'V', '8', '8', "BN" },
        /* X */
        { 'X', 'A', 'I', "MX" }, { 'X', 'J', 'O', "CA" }, { 'X', 'P', 'P', "DK" },
        { 'X', 'Q', 'R', "CL" }, { 'X', 'S', 'S', "CN" }, { 'X', 'T', 'T', "BF" },
        { 'X', 'U', 'U', "KH" }, { 'X', 'V', 'V', "VN" }, { 'X', 'W', 'W', "LA" },
        { 'X', 'X', 'X', "MO" }, { 'X', 'Y', 'Z', "MM" },
        /* Y */
        { 'Y', 'A', 'A', "AF" }, { 'Y', 'B', 'H', "ID" }, { 'Y', 'I', 'I', "IQ" },
        { 'Y', 'J', 'J', "VU" }, { 'Y', 'K', 'K', "SY" }, { 'Y', 'L', 'L', "LV" },
        { 'Y', 'M', 'M', "TR" }, { 'Y', 'N', 'N', "NI" }, { 'Y', 'O', 'R', "RO" },
        { 'Y', 'S', 'S', "SV" }, { 'Y', 'T', 'U', "RS" }, { 'Y', 'V', 'Y', "VE" },
        { 'Y', 'Z', 'Z', "RS" }, { 'Y', '2', '9', "DE" },
        /* Z */
        { 'Z', 'A', 'A', "AL" }, { 'Z', 'B', 'J', "GB" }, { 'Z', 'K', 'M', "NZ" },
        { 'Z', 'N', 'O', "GB" }, { 'Z', 'P', 'P', "PY" }, { 'Z', 'Q', 'Q', "GB" },
        { 'Z', 'R', 'U', "ZA" }, { 'Z', 'V', 'Z', "BR" }, { 'Z', '2', '2', "ZW" },
        { 'Z', '3', '3', "MK" }, { 'Z', '6', '6', "XK" }, { 'Z', '8', '8', "SS" },
    };

    for (unsigned i = 0u; i < sizeof(range_tbl) / sizeof(range_tbl[0]); ++i) {
        if (c0 == range_tbl[i].p0 && c1 >= range_tbl[i].lo && c1 <= range_tbl[i].hi) {
            out_cc[0] = range_tbl[i].cc[0];
            out_cc[1] = range_tbl[i].cc[1];
            out_cc[2] = '\0';
            return;
        }
    }
}

static uint32_t s_log_gen = 1u;
static uint16_t s_filt_idx[FT8_LOG_VIEW_CAP];
static uint16_t s_filt_count = 0u;
static uint8_t  s_filt_band = 0xFFu;
static uint32_t s_filt_gen = 0u;
static const struct ft8_app *s_filt_owner = NULL;

static void ensure_filtered_cache(uint8_t band_filter)
{
    if (!S || S->log_count == 0u) {
        s_filt_count = 0u;
        s_filt_band = band_filter;
        s_filt_gen = s_log_gen;
        s_filt_owner = S;
        return;
    }
    if (s_filt_owner == S && s_filt_band == band_filter && s_filt_gen == s_log_gen)
        return;
    uint16_t cnt = 0u;
    for (unsigned i = 0u; i < (unsigned)S->log_count; ++i) {
        unsigned pos = (S->log_head + FT8_LOG_VIEW_CAP - 1u - i) % FT8_LOG_VIEW_CAP;
        if (band_filter == 0u || S->log_entries[pos].band_id == band_filter)
            s_filt_idx[cnt++] = (uint16_t)pos;
    }
    s_filt_count = cnt;
    s_filt_band = band_filter;
    s_filt_gen = s_log_gen;
    s_filt_owner = S;
}

static void push_log_entry(const struct ft8_log_entry *e)
{
    if (!S || !e || !e->call[0])
        return;
    uint16_t idx = S->log_head % FT8_LOG_VIEW_CAP;
    S->log_entries[idx] = *e;
    S->log_head = (uint16_t)((idx + 1u) % FT8_LOG_VIEW_CAP);
    if (S->log_count < FT8_LOG_VIEW_CAP)
        S->log_count++;
    ++s_log_gen;
}

const char *ft8_log_band_name(uint8_t band_id)
{
    static const char *const nm[11] = {
        "ALL", "160M", "80M", "40M", "30M", "20M", "17M", "15M", "12M", "10M", "6M"
    };
    return (band_id <= 10u) ? nm[band_id] : "ALL";
}

unsigned ft8_log_filtered_count(uint8_t band_filter)
{
    if (!S || S->log_count == 0u)
        return 0u;
    if (band_filter == 0u)
        return (unsigned)S->log_count;
    ensure_filtered_cache(band_filter);
    return (unsigned)s_filt_count;
}

const struct ft8_log_entry *ft8_log_filtered_get(uint8_t band_filter, unsigned idx)
{
    if (!S || S->log_count == 0u)
        return NULL;
    if (band_filter == 0u) {
        if (idx >= (unsigned)S->log_count)
            return NULL;
        unsigned pos = (S->log_head + FT8_LOG_VIEW_CAP - 1u - idx) % FT8_LOG_VIEW_CAP;
        return &S->log_entries[pos];
    }
    ensure_filtered_cache(band_filter);
    if (idx >= (unsigned)s_filt_count)
        return NULL;
    return &S->log_entries[s_filt_idx[idx]];
}

void ft8_log_scroll_sel(int delta)
{
    if (!S)
        return;
    int total = (int)ft8_log_filtered_count(S->log_band_filter);
    if (total <= 0) {
        S->log_sel = 0;
        S->log_scroll = 0;
        return;
    }
    int sel = (int)S->log_sel + delta;
    if (sel < 0) sel = 0;
    if (sel >= total) sel = total - 1;
    S->log_sel = (int16_t)sel;
    if (sel < (int)S->log_scroll)
        S->log_scroll = (int16_t)sel;
    else if (sel >= (int)S->log_scroll + FT8_LOG_VIS_ROWS)
        S->log_scroll = (int16_t)(sel - FT8_LOG_VIS_ROWS + 1);
    int max_sc = total - FT8_LOG_VIS_ROWS;
    if (max_sc < 0) max_sc = 0;
    if (S->log_scroll > max_sc) S->log_scroll = (int16_t)max_sc;
    if (S->log_scroll < 0) S->log_scroll = 0;
    S->ui_dirty = 1u;
}

void ft8_log_cycle_band_filter(void)
{
    if (!S)
        return;
    for (uint8_t step = 1u; step <= 11u; ++step) {
        uint8_t cand = (uint8_t)((S->log_band_filter + step) % 11u);
        if (cand == 0u || ft8_log_filtered_count(cand) > 0u) {
            S->log_band_filter = cand;
            S->log_sel = 0;
            S->log_scroll = 0;
            S->ui_dirty = 1u;
            return;
        }
    }
}

static uint64_t parse_mhz_to_hz(const char *s)
{
    uint64_t ip = 0ull, fp = 0ull, div = 1ull;
    int dot = 0;
    while (*s) {
        char c = *s++;
        if (c == '.') { dot = 1; continue; }
        if (c < '0' || c > '9') break;
        if (!dot) {
            ip = ip * 10ull + (uint64_t)(c - '0');
        } else if (div < 1000000ull) {
            fp = fp * 10ull + (uint64_t)(c - '0');
            div *= 10ull;
        }
    }
    return ip * 1000000ull + (fp * 1000000ull) / div;
}

void ft8_log_refresh_recent(void)
{
    if (!K || !S)
        return;

    S->worked_count = 0u;
    S->worked_grid_count = 0u;
    S->log_head = 0u;
    S->log_count = 0u;
    S->total_logged = 0u;
    ++s_log_gen;
    S->log_sel = 0;
    S->log_scroll = 0;
    S->log_detail_open = 0u;

    if (!K->fs.open || !K->fs.read || !K->fs.close)
        return;
    if (K->fs.mounted && K->fs.mounted() == 0u)
        return;
    if (!file_exists_nonempty(FT8_LOG_PATH))
        return;

    fsx_v3_file_t f = K->fs.open(FT8_LOG_PATH, "rb");
    if (f == 0u)
        return;

    /* Streaming ADIF parser keeping tiny stack footprint */
    enum { P_TEXT = 0, P_TAG_NAME, P_TAG_LEN, P_TAG_TYPE, P_TAG_VAL } state = P_TEXT;
    char tag[20], val[48];
    uint8_t tag_len = 0u;
    int32_t val_rem = 0;
    uint8_t val_wr = 0u;

    struct ft8_log_entry cur;
    ft8_rt_memset(&cur, 0, sizeof(cur));
    cur.km = FT8_DISTANCE_UNKNOWN;
    uint8_t cur_bid = 0u;
    int ft4_submode = 0;
    uint32_t my_loc = ft8_loc_parse(S->cfg.my_grid);

    uint8_t buf[256];
    for (;;) {
        uint32_t got = 0u;
        if (K->fs.read(f, buf, (uint32_t)sizeof(buf), &got) != FSX_V3_OK || got == 0u)
            break;
        for (uint32_t i = 0u; i < got; ++i) {
            char ch = (char)buf[i];
            if (state == P_TAG_VAL) {
                if (val_wr + 1u < sizeof(val))
                    val[val_wr++] = ch;
                if (--val_rem > 0)
                    continue;
                val[val_wr] = '\0';
                if (ft8_rt_strcasecmp(tag, "CALL") == 0) {
                    upper_trim(cur.call, val, sizeof(cur.call));
                } else if (ft8_rt_strcasecmp(tag, "GRIDSQUARE") == 0) {
                    char g4[5];
                    if (norm_grid4(val, g4))
                        ft8_rt_memcpy(cur.grid, g4, 5u);
                } else if (ft8_rt_strcasecmp(tag, "QSO_DATE") == 0) {
                    upper_trim(cur.date, val, sizeof(cur.date));
                } else if (ft8_rt_strcasecmp(tag, "TIME_ON") == 0) {
                    upper_trim(cur.time, val, sizeof(cur.time));
                } else if (ft8_rt_strcasecmp(tag, "BAND") == 0) {
                    cur_bid = band_id_from_name(val);
                    if (cur.freq_hz == 0ull)
                        cur.freq_hz = approx_hz_from_band_id(cur_bid);
                } else if (ft8_rt_strcasecmp(tag, "FREQ") == 0) {
                    uint64_t fhz = parse_mhz_to_hz(val);
                    if (fhz > 0ull) {
                        cur.freq_hz = fhz;
                        cur_bid = band_id_from_hz(fhz);
                    }
                } else if (ft8_rt_strcasecmp(tag, "MODE") == 0) {
                    upper_trim(cur.mode, val, sizeof(cur.mode));
                } else if (ft8_rt_strcasecmp(tag, "SUBMODE") == 0) {
                    ft4_submode = ft8_rt_strcasecmp(val, "FT4") == 0;
                } else if (ft8_rt_strcasecmp(tag, "RST_SENT") == 0) {
                    upper_trim(cur.rst_s, val, sizeof(cur.rst_s));
                } else if (ft8_rt_strcasecmp(tag, "RST_RCVD") == 0) {
                    upper_trim(cur.rst_r, val, sizeof(cur.rst_r));
                }
                state = P_TEXT;
                continue;
            }

            if (state == P_TEXT) {
                if (ch == '<') {
                    tag_len = 0u;
                    val_rem = 0;
                    state = P_TAG_NAME;
                }
            } else if (state == P_TAG_NAME) {
                if (ch == ':') {
                    tag[tag_len] = '\0';
                    state = P_TAG_LEN;
                } else if (ch == '>') {
                    tag[tag_len] = '\0';
                    if (ft8_rt_strcasecmp(tag, "EOR") == 0) {
                        if (cur.call[0]) {
                            cur.band_id = cur_bid ? cur_bid : band_id_from_hz(cur.freq_hz);
                            if (cur.freq_hz == 0ull)
                                cur.freq_hz = approx_hz_from_band_id(cur.band_id);
                            if (ft4_submode || ft8_rt_strcmp(cur.mode, "FT4") == 0) {
                                ft8_rt_strlcpy(cur.mode, "FT4", sizeof(cur.mode));
                                if (S->mode == MODE_FT4)
                                    add_worked_entry(cur.call, cur.band_id);
                            } else {
                                if (!cur.mode[0])
                                    ft8_rt_strlcpy(cur.mode, ft8_modes[S->mode].name, sizeof(cur.mode));
                                if (S->mode == MODE_FT8 && ft8_rt_strcmp(cur.mode, "FT8") == 0)
                                    add_worked_entry(cur.call, cur.band_id);
                                else if (S->mode == MODE_JS8)
                                    add_worked_entry(cur.call, cur.band_id);
                            }
                            ft8_call_country(cur.call, cur.cc);
                            if (cur.grid[0]) {
                                add_worked_grid(cur.grid);
                                ft8_call_grid_remember(cur.call, cur.grid);
                                if (my_loc) {
                                    uint32_t rg = ft8_loc_parse(cur.grid);
                                    if (rg)
                                        cur.km = ft8_loc_distance_km(my_loc, rg);
                                }
                            }
                            push_log_entry(&cur);
                            S->total_logged++;
                        }
                        ft8_rt_memset(&cur, 0, sizeof(cur));
                        cur.km = FT8_DISTANCE_UNKNOWN;
                        cur_bid = 0u;
                        ft4_submode = 0;
                    }
                    state = P_TEXT;
                } else if (tag_len + 1u < sizeof(tag)) {
                    tag[tag_len++] = ch;
                }
            } else if (state == P_TAG_LEN) {
                if (ch >= '0' && ch <= '9') {
                    if (val_rem < 1000000)
                        val_rem = val_rem * 10 + (ch - '0');
                } else if (ch == ':') {
                    state = P_TAG_TYPE;
                } else if (ch == '>') {
                    val_wr = 0u;
                    state = (val_rem > 0) ? P_TAG_VAL : P_TEXT;
                } else {
                    state = P_TEXT;
                }
            } else if (state == P_TAG_TYPE) {
                if (ch == '>') {
                    val_wr = 0u;
                    state = (val_rem > 0) ? P_TAG_VAL : P_TEXT;
                }
            }
        }
    }
    (void)K->fs.close(f);
    if (S->log_band_filter != 0u && ft8_log_filtered_count(S->log_band_filter) == 0u)
        S->log_band_filter = 0u;
}

int ft8_log_is_worked(const char *call, uint64_t freq_hz)
{
    char norm[14];
    if (!S || S->mode == MODE_JS8 || !call || !call[0])
        return 0;
    upper_trim(norm, call, sizeof(norm));
    if (!norm[0] || ft8_rt_strcmp(norm, "CQ") == 0 || ft8_rt_strcmp(norm, "DE") == 0)
        return 0;
    uint8_t bid = band_id_from_hz(freq_hz);
    const struct ft8_worked_entry *entries = S->worked;
    for (uint16_t i = 0u; i < S->worked_count; ++i) {
        if (ft8_rt_strcmp(entries[i].call, norm) == 0 &&
            (bid == 0u || entries[i].band_id == 0u || entries[i].band_id == bid))
            return 1;
    }
    return 0;
}

void ft8_log_record_qso(const char *call, const char *grid, uint64_t freq_hz,
                        const char *rst_s, const char *rst_r, uint16_t pwr_dw, const char *my_grid)
{
    (void)pwr_dw;
    (void)my_grid;
    if (!K || !S || S->mode == MODE_JS8 || !call || !call[0])
        return;

    fsx_v3_time_sync_t ts;
    struct ft8_datetime dt;
    ft8_rt_memset(&ts, 0, sizeof(ts));
    ft8_rt_memset(&dt, 0, sizeof(dt));
    (void)ft8_app_get_utc_sync(&ts);
    ft8_utc_us_to_datetime(ts.utc_us, &dt);

    char call_u[16], grid_u[8], rst_s_u[8], rst_r_u[8];
    upper_trim(call_u, call, sizeof(call_u));
    if (!call_u[0])
        return;
    upper_trim(grid_u, grid, sizeof(grid_u));
    ft8_rt_strlcpy(rst_s_u, (rst_s && rst_s[0]) ? rst_s : "-10", sizeof(rst_s_u));
    ft8_rt_strlcpy(rst_r_u, (rst_r && rst_r[0]) ? rst_r : "-10", sizeof(rst_r_u));
    uint8_t bid = band_id_from_hz(freq_hz);

    if (K->fs.open && K->fs.write && K->fs.close &&
        (!K->fs.mounted || K->fs.mounted() != 0u)) {
        ensure_app_data_dirs();
        int need_hdr = !file_exists_nonempty(FT8_LOG_PATH);

        fsx_v3_file_t f = K->fs.open(FT8_LOG_PATH, "ab");
        if (f != 0u) {
            uint32_t wr = 0u;
            if (need_hdr) {
                static const char hdr[] = "<ADIF_VER:5>3.1.4 <EOH>\n";
                (void)K->fs.write(f, hdr, (uint32_t)(sizeof(hdr) - 1u), &wr);
            }

            char line[240];
            const char *bname = band_adif_name(bid);
            uint32_t mhz = (uint32_t)(freq_hz / 1000000ull);
            uint32_t hz_frac = (uint32_t)(freq_hz % 1000000ull);
            char fstr[16];
            if (hz_frac % 1000u != 0u)
                ft8_rt_snprintf(fstr, sizeof(fstr), "%u.%06u", (unsigned)mhz, (unsigned)hz_frac);
            else
                ft8_rt_snprintf(fstr, sizeof(fstr), "%u.%03u", (unsigned)mhz, (unsigned)(hz_frac / 1000u));

            int n = ft8_rt_snprintf(
                line, sizeof(line),
                "<CALL:%u>%s <QSO_DATE:8>%04u%02u%02u <TIME_ON:6>%02u%02u%02u "
                "<BAND:%u>%s <FREQ:%u>%s %s <RST_SENT:%u>%s <RST_RCVD:%u>%s",
                (unsigned)ft8_rt_strlen(call_u), call_u,
                (unsigned)dt.year, (unsigned)dt.month, (unsigned)dt.day,
                (unsigned)dt.hour, (unsigned)dt.min, (unsigned)dt.sec,
                (unsigned)ft8_rt_strlen(bname), bname,
                (unsigned)ft8_rt_strlen(fstr), fstr,
                S->mode == MODE_FT4 ? "<MODE:4>MFSK <SUBMODE:3>FT4" : "<MODE:3>FT8",
                (unsigned)ft8_rt_strlen(rst_s_u), rst_s_u,
                (unsigned)ft8_rt_strlen(rst_r_u), rst_r_u);
            if (n > 0 && (size_t)n < sizeof(line) && grid_u[0]) {
                int m = ft8_rt_snprintf(line + n, sizeof(line) - (size_t)n,
                                        " <GRIDSQUARE:%u>%s", (unsigned)ft8_rt_strlen(grid_u), grid_u);
                if (m > 0) n += m;
            }
            if (n > 0 && (size_t)n < sizeof(line)) {
                int m = ft8_rt_snprintf(line + n, sizeof(line) - (size_t)n, " <EOR>\n");
                if (m > 0) n += m;
            }
            if (n > 0) {
                uint32_t len = ((size_t)n >= sizeof(line)) ? (uint32_t)(sizeof(line) - 1u) : (uint32_t)n;
                (void)K->fs.write(f, line, len, &wr);
            }
            (void)K->fs.close(f);
        }
    }

    add_worked_entry(call_u, bid);
    struct ft8_log_entry e;
    ft8_rt_memset(&e, 0, sizeof(e));
    e.freq_hz = freq_hz;
    e.band_id = bid;
    e.km = FT8_DISTANCE_UNKNOWN;
    ft8_rt_strlcpy(e.call, call_u, sizeof(e.call));
    if (grid_u[0]) {
        char g4[5];
        if (norm_grid4(grid_u, g4))
            ft8_rt_memcpy(e.grid, g4, 5u);
        add_worked_grid(grid_u);
        ft8_call_grid_remember(call_u, grid_u);
        uint32_t my_loc = ft8_loc_parse(S->cfg.my_grid);
        uint32_t rg = ft8_loc_parse(e.grid);
        if (my_loc && rg)
            e.km = ft8_loc_distance_km(my_loc, rg);
    }
    ft8_call_country(e.call, e.cc);
    ft8_rt_strlcpy(e.mode, ft8_modes[S->mode].name, sizeof(e.mode));
    ft8_rt_snprintf(e.date, sizeof(e.date), "%04u%02u%02u",
                    (unsigned)dt.year, (unsigned)dt.month, (unsigned)dt.day);
    ft8_rt_snprintf(e.time, sizeof(e.time), "%02u%02u%02u",
                    (unsigned)dt.hour, (unsigned)dt.min, (unsigned)dt.sec);
    ft8_rt_strlcpy(e.rst_s, rst_s_u, sizeof(e.rst_s));
    ft8_rt_strlcpy(e.rst_r, rst_r_u, sizeof(e.rst_r));
    push_log_entry(&e);
    S->total_logged++;
    ft8_rt_strlcpy(S->last_logged_call, call_u, sizeof(S->last_logged_call));
    ft8_app_refresh_row_flags();
}

void ft8_log_record_perf(const struct ft8_perf_stats *p)
{
    if (!K || !p || !K->fs.open || !K->fs.write || !K->fs.close)
        return;
    if (K->fs.mounted && K->fs.mounted() == 0u)
        return;

    struct ft8_datetime dt;
    ft8_app_get_utc_adjusted(&dt, 0);

    ensure_app_data_dirs();
    int need_hdr = !file_exists_nonempty(FT8_PERF_LOG_PATH);

    fsx_v3_file_t f = K->fs.open(FT8_PERF_LOG_PATH, "ab");
    if (f == 0u)
        return;
    uint32_t wr = 0u;
    if (need_hdr) {
        static const char hdr[] =
            "utc,mode,par,deep,start_ms,end_ms,budget_ms,cut,first_ms,total_ms,"
            "quick_ms,p1_ms,refft_ms,p2_ms,a7_ms,begin_ms,cands_ms,acq_ms,bp_ms,osd_ms,sub_ms,"
            "quick_n,p1_n,p2_n,a7_n,tot_n,subs_n,cp1,cp2,acq_c,gate_c,bp_c,osd_c\n";
        (void)K->fs.write(f, hdr, (uint32_t)(sizeof(hdr) - 1u), &wr);
    }

    const char *mname = (p->mode < MODE_COUNT) ? ft8_modes[p->mode].name : "UNK";
    char line[256];
    int n = ft8_rt_snprintf(
        line, sizeof(line),
        "%04u-%02u-%02u %02u:%02u:%02u,%s,%u,%u,%u,%u,%u,%u,%u,%u,"
        "%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,"
        "%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u\n",
        (unsigned)dt.year, (unsigned)dt.month, (unsigned)dt.day,
        (unsigned)dt.hour, (unsigned)dt.min, (unsigned)dt.sec,
        mname, (unsigned)p->parity, (unsigned)p->deep,
        (unsigned)p->start_elapsed_ms, (unsigned)p->end_elapsed_ms,
        (unsigned)p->budget_ms, (unsigned)p->budget_hit,
        (unsigned)p->first_ms, (unsigned)p->total_ms,
        (unsigned)p->quick_ms, (unsigned)p->p1_ms, (unsigned)p->refft_ms,
        (unsigned)p->p2_ms, (unsigned)p->a7_ms,
        (unsigned)p->begin_ms, (unsigned)p->cands_ms, (unsigned)p->acq_ms,
        (unsigned)p->bp_ms, (unsigned)p->osd_ms, (unsigned)p->sub_ms,
        (unsigned)p->quick_n, (unsigned)p->p1_n, (unsigned)p->p2_n,
        (unsigned)p->a7_n, (unsigned)p->total_n, (unsigned)p->subs_n,
        (unsigned)p->cands_p1, (unsigned)p->cands_p2,
        (unsigned)p->acq_cnt, (unsigned)p->gate_cnt,
        (unsigned)p->bp_cnt, (unsigned)p->osd_cnt);
    if (n > 0) {
        uint32_t len = ((size_t)n >= sizeof(line)) ? (uint32_t)(sizeof(line) - 1u) : (uint32_t)n;
        (void)K->fs.write(f, line, len, &wr);
    }
    (void)K->fs.close(f);
}
