#include <stdint.h>
#include "fsx_api.h"
#include "fxa_render.h"

#define FXA_LANGUAGE_BITMAP FSX_LANG_BITMAP_BOTH
#define FXA_NAME_ZH "立体模型"
#define FXA_NAME_EN "CUBE3D"

enum {
    TXT_TITLE, TXT_VFP_DISABLED, TXT_POOL_FAILED, TXT_TORUS, TXT_ICO,
    TXT_GOURAUD, TXT_PHONG, TXT_NEON, TXT_AUTO_ON, TXT_PAUSED, TXT_BACK,
    TXT_FPS, TXT_TRI, TXT_PERF, TXT_UP, TXT_MSG, TXT_CANARY_OK, TXT_CANARY_ERR,
    TXT_APP_NAME, TXT_COUNT
};
static const char *const strings_zh[TXT_COUNT] = {
    "CUBE3D：立体模型演示", "VFP 未开启", "内存分配失败", "圆环面", "二十面体",
    "Gouraud", "Phong", "霓虹", "暂停", "继续", "返回",
    "帧率：", "三角形：", "毫秒 400×240→2倍", "运行：", "消息：", "CAN:正常", "CAN:错误", "立体模型"
};
static const char *const strings_en[TXT_COUNT] = {
    "CUBE3D: 3D model demo", "VFP is disabled", "Memory allocation failed", "Torus", "Icosahedron",
    "Gouraud", "Phong", "Neon", "Pause", "Resume", "Back",
    "FPS:", "TRI:", "ms 400x240->2x", "UP ", " | MSG:", "CAN:OK", "CAN:ERROR", "CUBE3D"
};
static uint32_t ui_language = FSX_LANG_EN;
#define UI_TEXT(id) (ui_language == FSX_LANG_ZH ? strings_zh[(id)] : strings_en[(id)])

#define W          800
#define H          480
#define RW         400
#define RH         240
#define STRIP_H    48
#define NUM_STRIPS 5

#define MAX_VERTS  360u
#define MAX_TRIS   680u
#define NUM_PARTS  48u

#define PI_F       3.14159265f
#define HALF_PI_F  1.57079633f
#define TWO_PI_F   6.28318530f

#define KEY_BACK   0x030Au
#define KEY_MODE   0x0304u
#define KEY_FUNC   0x0322u
#define KEY_POWER  0x031Fu

#define MODEL_TORUS 0u
#define MODEL_ICO   1u

#define SHADE_GOURAUD 0u
#define SHADE_PHONG   1u
#define SHADE_NEON    2u

typedef struct {
    float x, y, z;
    float nx, ny, nz;
} mvert_t;

typedef struct {
    int16_t sx, sy;
    uint16_t z16;
    int16_t nx_q10, ny_q10, nz_q10;
    uint8_t r, g, b, pad;
    uint8_t br, bg, bb, vis;
} xvert_t; /* 24 bytes */

typedef struct {
    uint16_t i0, i1, i2;
    int16_t min_y, max_y;
    uint16_t flat_col;
    uint8_t r, g, b, pad;
} stri_t; /* 16 bytes */

typedef struct {
    float x, y, z;
    float r_orb, spd, ang, phase;
    uint16_t col;
    uint16_t pad;
} part_t; /* 32 bytes */

typedef struct {
    int32_t sx, sy;
    uint16_t z16;
    uint16_t col;
} xpart_t;

static uint32_t u32_div(uint32_t num, uint32_t den)
{
    uint32_t q = 0u, bit = 1u;
    if (den == 0u) return 0u;
    while ((den << 1) > den && (den << 1) <= num) {
        den <<= 1;
        bit <<= 1;
    }
    while (bit != 0u) {
        if (num >= den) {
            num -= den;
            q |= bit;
        }
        den >>= 1;
        bit >>= 1;
    }
    return q;
}

static void append_ch(char *buf, uint32_t *n, uint32_t cap, char c)
{
    if (*n + 1u < cap)
        buf[(*n)++] = c;
    buf[*n] = '\0';
}

static void append_str(char *buf, uint32_t *n, uint32_t cap, const char *s)
{
    while (*s != '\0')
        append_ch(buf, n, cap, *s++);
}

static void append_u32(char *buf, uint32_t *n, uint32_t cap, uint32_t v)
{
    char d[10];
    uint32_t k = 0u;
    do {
        uint32_t q = u32_div(v, 10u);
        d[k++] = (char)('0' + (v - q * 10u));
        v = q;
    } while (v != 0u && k < 10u);
    while (k != 0u)
        append_ch(buf, n, cap, d[--k]);
}

static void append_2d(char *buf, uint32_t *n, uint32_t cap, uint32_t v)
{
    uint32_t t = u32_div(v, 10u);
    append_ch(buf, n, cap, (char)('0' + t));
    append_ch(buf, n, cap, (char)('0' + (v - t * 10u)));
}

static inline uint16_t safe_565(uint16_t c)
{
    return (c == 0u) ? 0x0841u : c;
}

static inline uint16_t pack_565(int32_t r, int32_t g, int32_t b)
{
    if (r < 0) r = 0; else if (r > 255) r = 255;
    if (g < 0) g = 0; else if (g > 255) g = 255;
    if (b < 0) b = 0; else if (b > 255) b = 255;
    uint16_t c = (uint16_t)(((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3));
    return (c == 0u) ? 0x0841u : c;
}

static inline uint16_t blend_565(uint16_t dst, uint16_t src, uint8_t a)
{
    uint32_t inv = 255u - (uint32_t)a;
    uint32_t dr = (dst >> 11) & 0x1Fu, dg = (dst >> 5) & 0x3Fu, db = dst & 0x1Fu;
    uint32_t sr = (src >> 11) & 0x1Fu, sg = (src >> 5) & 0x3Fu, sb = src & 0x1Fu;
    uint32_t rr = (dr * inv + sr * (uint32_t)a + 128u) >> 8;
    uint32_t rg = (dg * inv + sg * (uint32_t)a + 128u) >> 8;
    uint32_t rb = (db * inv + sb * (uint32_t)a + 128u) >> 8;
    return safe_565((uint16_t)((rr << 11) | (rg << 5) | rb));
}

static inline float hw_sqrtf(float x)
{
    float r;
    if (x <= 0.0f) return 0.0f;
    __asm__("vsqrt.f32 %0, %1" : "=t"(r) : "t"(x));
    return r;
}

__attribute__((noinline))
static void draw_btn(const fsx_api_t *api, uint32_t fb, int32_t x, int32_t y,
                     int32_t w, int32_t h, int32_t r, uint16_t bg, const char *label, uint32_t sz_id)
{
    api->fill_rrect_aa(fb, x, y, w, h, r, bg, 255u);
    int32_t tw = (int32_t)api->measure_text_aa(label, sz_id);
    int32_t th_off = (sz_id == FXF_SIZE_MEDIUM) ? ((h - 20) / 2) : ((h - 14) / 2);
    api->draw_text_aa(fb, x + (w - tw) / 2, y + th_off, label, 0xFFFFu, sz_id);
}

__attribute__((noinline))
static float wrap_pi(float x)
{
    while (x > PI_F) x -= TWO_PI_F;
    while (x < -PI_F) x += TWO_PI_F;
    return x;
}

__attribute__((noinline))
static float f_sin(float x)
{
    x = wrap_pi(x);
    if (x > HALF_PI_F) x = PI_F - x;
    else if (x < -HALF_PI_F) x = -PI_F - x;
    float x2 = x * x;
    return x * (1.0f - x2 * (0.16666667f - x2 * (0.00833333f - x2 * 0.00019841f)));
}

static float f_cos(float x)
{
    return f_sin(x + HALF_PI_F);
}

static float f_pow16(float x)
{
    if (x <= 0.0f) return 0.0f;
    float x2 = x * x;
    float x4 = x2 * x2;
    float x8 = x4 * x4;
    return x8 * x8;
}

static void build_torus(mvert_t *mv, uint16_t *mi, uint32_t *nv_out, uint32_t *nt_out)
{
    const uint32_t nu = 24u, nv = 14u;
    const float r_maj = 1.08f, r_min = 0.44f;
    uint32_t idx = 0u;

    for (uint32_t i = 0u; i < nu; ++i) {
        float u = (float)i * (TWO_PI_F / (float)nu);
        float cu = f_cos(u), su = f_sin(u);
        for (uint32_t j = 0u; j < nv; ++j) {
            float v = (float)j * (TWO_PI_F / (float)nv);
            float cv = f_cos(v), sv = f_sin(v);
            float ring = r_maj + r_min * cv;
            mv[idx].x = ring * cu;
            mv[idx].y = ring * su;
            mv[idx].z = r_min * sv;
            mv[idx].nx = cv * cu;
            mv[idx].ny = cv * su;
            mv[idx].nz = sv;
            ++idx;
        }
    }

    uint32_t ti = 0u;
    for (uint32_t i = 0u; i < nu; ++i) {
        uint32_t in = (i + 1u < nu) ? (i + 1u) : 0u;
        for (uint32_t j = 0u; j < nv; ++j) {
            uint32_t jn = (j + 1u < nv) ? (j + 1u) : 0u;
            uint16_t a = (uint16_t)(i * nv + j);
            uint16_t b = (uint16_t)(in * nv + j);
            uint16_t c = (uint16_t)(in * nv + jn);
            uint16_t d = (uint16_t)(i * nv + jn);
            mi[ti++] = a; mi[ti++] = b; mi[ti++] = c;
            mi[ti++] = a; mi[ti++] = c; mi[ti++] = d;
        }
    }
    *nv_out = idx;
    *nt_out = ti / 3u;
}

static uint16_t add_ico_vert(mvert_t *mv, uint32_t *nv, float x, float y, float z, float rad)
{
    float len = hw_sqrtf(x * x + y * y + z * z);
    float inv = (len > 1e-6f) ? (1.0f / len) : 1.0f;
    float nx = x * inv, ny = y * inv, nz = z * inv;
    for (uint32_t i = 0u; i < *nv; ++i) {
        float dx = mv[i].nx - nx;
        float dy = mv[i].ny - ny;
        float dz = mv[i].nz - nz;
        if (dx * dx + dy * dy + dz * dz < 1e-5f)
            return (uint16_t)i;
    }
    uint32_t k = *nv;
    mv[k].nx = nx; mv[k].ny = ny; mv[k].nz = nz;
    mv[k].x = nx * rad; mv[k].y = ny * rad; mv[k].z = nz * rad;
    *nv = k + 1u;
    return (uint16_t)k;
}

static void build_icosahedron(mvert_t *mv, uint16_t *mi, uint32_t *nv_out, uint32_t *nt_out)
{
    static const int8_t iv[12][3] = {
        {-1,  1,  0}, { 1,  1,  0}, {-1, -1,  0}, { 1, -1,  0},
        { 0, -1,  1}, { 0,  1,  1}, { 0, -1, -1}, { 0,  1, -1},
        { 1,  0, -1}, { 1,  0,  1}, {-1,  0, -1}, {-1,  0,  1},
    };
    static const uint8_t faces[20][3] = {
        {0, 11, 5}, {0, 5, 1}, {0, 1, 7}, {0, 7, 10}, {0, 10, 11},
        {1, 5, 9}, {5, 11, 4}, {11, 10, 2}, {10, 7, 6}, {7, 1, 8},
        {3, 9, 4}, {3, 4, 2}, {3, 2, 6}, {3, 6, 8}, {3, 8, 9},
        {4, 9, 5}, {2, 4, 11}, {6, 2, 10}, {8, 6, 7}, {9, 8, 1},
    };
    const float phi = 1.61803399f;
    const float rad = 1.32f;
    uint32_t nv = 0u;

    for (uint32_t i = 0u; i < 12u; ++i) {
        float x = (iv[i][0] == 0) ? 0.0f : ((iv[i][0] > 0) ? 1.0f : -1.0f);
        float y = (iv[i][1] == 0) ? 0.0f : ((iv[i][1] > 0) ? 1.0f : -1.0f);
        float z = (iv[i][2] == 0) ? 0.0f : ((iv[i][2] > 0) ? 1.0f : -1.0f);
        /* Apply golden ratio to the cyclic coordinate pairs */
        if (i < 4u) y *= phi;
        else if (i < 8u) z *= phi;
        else x *= phi;
        (void)add_ico_vert(mv, &nv, x, y, z, rad);
    }

    uint16_t tmp[320 * 3];
    uint32_t nt = 20u;
    for (uint32_t f = 0u; f < 20u; ++f) {
        uint16_t a = faces[f][0], b = faces[f][1], c = faces[f][2];
        /* Ensure outward winding via centroid . cross(b-a, c-a) > 0 */
        float ux = mv[b].x - mv[a].x, uy = mv[b].y - mv[a].y, uz = mv[b].z - mv[a].z;
        float vx = mv[c].x - mv[a].x, vy = mv[c].y - mv[a].y, vz = mv[c].z - mv[a].z;
        float cx = uy * vz - uz * vy;
        float cy = uz * vx - ux * vz;
        float cz = ux * vy - uy * vx;
        float mx = mv[a].x + mv[b].x + mv[c].x;
        float my = mv[a].y + mv[b].y + mv[c].y;
        float mz = mv[a].z + mv[b].z + mv[c].z;
        if (cx * mx + cy * my + cz * mz < 0.0f) {
            uint16_t t = b; b = c; c = t;
        }
        mi[f * 3u + 0u] = a;
        mi[f * 3u + 1u] = b;
        mi[f * 3u + 2u] = c;
    }

    for (uint32_t sub = 0u; sub < 2u; ++sub) {
        uint32_t out_t = 0u;
        for (uint32_t f = 0u; f < nt; ++f) {
            uint16_t a = mi[f * 3u + 0u];
            uint16_t b = mi[f * 3u + 1u];
            uint16_t c = mi[f * 3u + 2u];
            uint16_t ab = add_ico_vert(mv, &nv, mv[a].nx + mv[b].nx, mv[a].ny + mv[b].ny, mv[a].nz + mv[b].nz, rad);
            uint16_t bc = add_ico_vert(mv, &nv, mv[b].nx + mv[c].nx, mv[b].ny + mv[c].ny, mv[b].nz + mv[c].nz, rad);
            uint16_t ca = add_ico_vert(mv, &nv, mv[c].nx + mv[a].nx, mv[c].ny + mv[a].ny, mv[c].nz + mv[a].nz, rad);
            tmp[out_t * 3u + 0u] = a;  tmp[out_t * 3u + 1u] = ab; tmp[out_t * 3u + 2u] = ca; ++out_t;
            tmp[out_t * 3u + 0u] = b;  tmp[out_t * 3u + 1u] = bc; tmp[out_t * 3u + 2u] = ab; ++out_t;
            tmp[out_t * 3u + 0u] = c;  tmp[out_t * 3u + 1u] = ca; tmp[out_t * 3u + 2u] = bc; ++out_t;
            tmp[out_t * 3u + 0u] = ab; tmp[out_t * 3u + 1u] = bc; tmp[out_t * 3u + 2u] = ca; ++out_t;
        }
        nt = out_t;
        for (uint32_t k = 0u; k < nt * 3u; ++k)
            mi[k] = tmp[k];
    }
    *nv_out = nv;
    *nt_out = nt;
}

static void init_particles(part_t *parts)
{
    static const uint16_t pcols[6] = {0x07FFu, 0xFFE0u, 0x5FFFu, 0xFC88u, 0x9FF0u, 0xF9FFu};
    for (uint32_t i = 0u; i < NUM_PARTS; ++i) {
        parts[i].r_orb = 1.68f + (float)(i % 7u) * 0.11f;
        parts[i].ang = (float)i * (TWO_PI_F / (float)NUM_PARTS);
        parts[i].spd = 0.018f + (float)(i % 5u) * 0.006f;
        parts[i].phase = (float)((i * 3u) % 11u) * 0.57f - 1.5f;
        parts[i].col = pcols[i % 6u];
    }
}

static void step_particles(part_t *parts, float yaw, float pitch, int32_t animate, xpart_t *xp)
{
    float cy = f_cos(yaw), sy = f_sin(yaw);
    float cp = f_cos(pitch), sp = f_sin(pitch);

    for (uint32_t i = 0u; i < NUM_PARTS; ++i) {
        if (animate != 0) {
            parts[i].ang = wrap_pi(parts[i].ang + parts[i].spd);
            parts[i].phase = wrap_pi(parts[i].phase + 0.025f);
        }
        float a = parts[i].ang;
        float ph = parts[i].phase;
        float ox = parts[i].r_orb * f_cos(a);
        float oy = 0.65f * f_sin(ph + a * 2.0f);
        float oz = parts[i].r_orb * f_sin(a);

        float x1 = ox * cy - oz * sy;
        float z1 = ox * sy + oz * cy;
        float y2 = oy * cp - z1 * sp;
        float z2 = oy * sp + z1 * cp;

        float zd = 3.6f - z2;
        if (zd < 0.8f) zd = 0.8f;
        float inv_z = 205.0f / zd;
        xp[i].sx = (int32_t)(200.0f + x1 * inv_z);
        xp[i].sy = (int32_t)(120.0f - y2 * inv_z);
        float zf = zd * 8000.0f;
        if (zf < 1.0f) zf = 1.0f;
        if (zf > 65534.0f) zf = 65534.0f;
        xp[i].z16 = (uint16_t)zf;
        xp[i].col = parts[i].col;
    }
}

__attribute__((noinline))
static void transform_mesh(const mvert_t *mv, uint32_t nv,
                           const uint16_t *mi, uint32_t nt,
                           float yaw, float pitch, uint32_t model_id,
                           uint32_t shade_mode, xvert_t *xv,
                           stri_t *tris, uint32_t *vis_tris_out)
{
    float cy = f_cos(yaw), sy = f_sin(yaw);
    float cp = f_cos(pitch), sp = f_sin(pitch);

    /* Key light (0.55, 0.70, 0.45), half vector (0.316, 0.403, 0.859), fill (-0.65, -0.35, 0.55) */
    const float lx = 0.551f, ly = 0.701f, lz = 0.451f;
    const float hx = 0.316f, hy = 0.403f, hz = 0.859f;
    const float fx = -0.701f, fy = -0.378f, fz = 0.594f;

    for (uint32_t i = 0u; i < nv; ++i) {
        float px = mv[i].x, py = mv[i].y, pz = mv[i].z;
        float nx = mv[i].nx, ny = mv[i].ny, nz = mv[i].nz;

        /* Object rotation: yaw around Y, pitch around X */
        float x1 = px * cy - pz * sy;
        float z1 = px * sy + pz * cy;
        float y2 = py * cp - z1 * sp;
        float z2 = py * sp + z1 * cp;

        float nx1 = nx * cy - nz * sy;
        float nz1 = nx * sy + nz * cy;
        float ny2 = ny * cp - nz1 * sp;
        float nz2 = ny * sp + nz1 * cp;

        float zd = 3.6f - z2;
        if (zd < 0.8f) zd = 0.8f;
        float inv_z = 205.0f / zd;
        xv[i].sx = (int16_t)(200.0f + x1 * inv_z);
        xv[i].sy = (int16_t)(120.0f - y2 * inv_z);
        float zf = zd * 8000.0f;
        if (zf < 1.0f) zf = 1.0f;
        if (zf > 65534.0f) zf = 65534.0f;
        xv[i].z16 = (uint16_t)zf;

        /* Surface base tint from object-space normal */
        float brf, bgf, bbf;
        if (model_id == MODEL_TORUS) {
            brf = 115.0f + 100.0f * (0.5f + 0.5f * nx);
            bgf = 140.0f +  95.0f * (0.5f + 0.5f * ny);
            bbf = 165.0f +  85.0f * (0.5f + 0.5f * nz);
        } else {
            brf = 140.0f + 105.0f * (0.5f + 0.5f * nz);
            bgf = 125.0f + 115.0f * (0.5f + 0.5f * ny);
            bbf = 110.0f + 125.0f * (0.5f - 0.5f * nx);
        }
        xv[i].br = (uint8_t)brf;
        xv[i].bg = (uint8_t)bgf;
        xv[i].bb = (uint8_t)bbf;

        int32_t nqx = (int32_t)(nx1 * 1024.0f);
        int32_t nqy = (int32_t)(ny2 * 1024.0f);
        int32_t nqz = (int32_t)(nz2 * 1024.0f);
        if (nqx < -1024) nqx = -1024; else if (nqx > 1024) nqx = 1024;
        if (nqy < -1024) nqy = -1024; else if (nqy > 1024) nqy = 1024;
        if (nqz < -1024) nqz = -1024; else if (nqz > 1024) nqz = 1024;
        xv[i].nx_q10 = (int16_t)nqx;
        xv[i].ny_q10 = (int16_t)nqy;
        xv[i].nz_q10 = (int16_t)nqz;

        float d1 = nx1 * lx + ny2 * ly + nz2 * lz;
        if (d1 < 0.0f) d1 = 0.0f;
        float d2 = nx1 * fx + ny2 * fy + nz2 * fz;
        if (d2 < 0.0f) d2 = 0.0f;
        float nh = nx1 * hx + ny2 * hy + nz2 * hz;
        float spc = f_pow16(nh);
        float rim = (nz2 < 0.0f) ? 1.0f : (1.0f - nz2);
        rim = rim * rim;

        float cr, cg, cb;
        if (shade_mode == SHADE_NEON) {
            cr = brf * (0.14f + 0.35f * d1) + 210.0f * rim * 0.7f + 180.0f * spc;
            cg = bgf * (0.16f + 0.35f * d1) + 245.0f * rim * 0.9f + 220.0f * spc;
            cb = bbf * (0.20f + 0.35f * d1) + 255.0f * rim + 245.0f * spc;
        } else {
            cr = brf * (0.16f + 0.78f * d1 + 0.14f * d2) + 210.0f * spc + 35.0f * rim;
            cg = bgf * (0.18f + 0.78f * d1 + 0.24f * d2) + 215.0f * spc + 95.0f * rim;
            cb = bbf * (0.22f + 0.72f * d1 + 0.38f * d2) + 230.0f * spc + 155.0f * rim;
        }
        int32_t ir = (int32_t)cr, ig = (int32_t)cg, ib = (int32_t)cb;
        if (ir > 255) ir = 255; else if (ir < 4) ir = 4;
        if (ig > 255) ig = 255; else if (ig < 4) ig = 4;
        if (ib > 255) ib = 255; else if (ib < 4) ib = 4;
        xv[i].r = (uint8_t)ir;
        xv[i].g = (uint8_t)ig;
        xv[i].b = (uint8_t)ib;
    }

    uint32_t vc = 0u;
    for (uint32_t t = 0u; t < nt; ++t) {
        uint16_t i0 = mi[t * 3u + 0u];
        uint16_t i1 = mi[t * 3u + 1u];
        uint16_t i2 = mi[t * 3u + 2u];
        int32_t x0 = xv[i0].sx, y0 = xv[i0].sy;
        int32_t x1 = xv[i1].sx, y1 = xv[i1].sy;
        int32_t x2 = xv[i2].sx, y2 = xv[i2].sy;
        int32_t area2 = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0);
        /* Screen Y is down, so front-facing CCW in 3D gives area2 < 0 */
        if (area2 >= 0)
            continue;

        int32_t miny = y0;
        if (y1 < miny) miny = y1;
        if (y2 < miny) miny = y2;
        int32_t maxy = y0;
        if (y1 > maxy) maxy = y1;
        if (y2 > maxy) maxy = y2;
        if (maxy < 0 || miny >= RH)
            continue;

        int32_t minx = x0;
        if (x1 < minx) minx = x1;
        if (x2 < minx) minx = x2;
        int32_t maxx = x0;
        if (x1 > maxx) maxx = x1;
        if (x2 > maxx) maxx = x2;
        if (maxx < 0 || minx >= RW)
            continue;

        if (miny < 0) miny = 0;
        if (maxy >= RH) maxy = RH - 1;
        tris[vc].i0 = i0;
        tris[vc].i1 = i1;
        tris[vc].i2 = i2;
        tris[vc].min_y = (int16_t)miny;
        tris[vc].max_y = (int16_t)maxy;
        uint32_t ar = ((uint32_t)xv[i0].r + xv[i1].r + xv[i2].r) / 3u;
        uint32_t ag = ((uint32_t)xv[i0].g + xv[i1].g + xv[i2].g) / 3u;
        uint32_t ab = ((uint32_t)xv[i0].b + xv[i1].b + xv[i2].b) / 3u;
        tris[vc].r = (uint8_t)ar;
        tris[vc].g = (uint8_t)ag;
        tris[vc].b = (uint8_t)ab;
        tris[vc].flat_col = pack_565((int32_t)ar, (int32_t)ag, (int32_t)ab);
        ++vc;
    }
    *vis_tris_out = vc;
}

typedef struct {
    int32_t x, z, a, b, c;
    int32_t dx, dz, da, db, dc;
} edge_step_t;

static void setup_edge(edge_step_t *e, int32_t x0, int32_t y0, int32_t z0,
                       int32_t a0, int32_t b0, int32_t c0,
                       int32_t x1, int32_t y1, int32_t z1,
                       int32_t a1, int32_t b1, int32_t c1, int32_t y_start)
{
    int32_t dy = y1 - y0;
    if (dy <= 0) dy = 1;
    int32_t inv_dy = (int32_t)u32_div(65536u, (uint32_t)dy);
    e->dx = (x1 - x0) * inv_dy;
    e->dz = (z1 - z0) * inv_dy;
    e->da = (a1 - a0) * inv_dy;
    e->db = (b1 - b0) * inv_dy;
    e->dc = (c1 - c0) * inv_dy;
    int32_t sy = y_start - y0;
    e->x = (x0 << 16) + e->dx * sy + 32768;
    e->z = (z0 << 16) + e->dz * sy;
    e->a = (a0 << 16) + e->da * sy;
    e->b = (b0 << 16) + e->db * sy;
    e->c = (c0 << 16) + e->dc * sy;
}

static inline void step_edge(edge_step_t *e)
{
    e->x += e->dx;
    e->z += e->dz;
    e->a += e->da;
    e->b += e->db;
    e->c += e->dc;
}

static void draw_line_strip_z(uint16_t *col_buf, uint16_t *z_buf, int32_t sy0,
                              int32_t x0, int32_t y0, int32_t z0,
                              int32_t x1, int32_t y1, int32_t z1, uint16_t col)
{
    int32_t dx = x1 - x0; if (dx < 0) dx = -dx;
    int32_t dy = y1 - y0; if (dy < 0) dy = -dy;
    int32_t steps = (dx > dy) ? dx : dy;
    if (steps == 0) return;
    int32_t inv_s = (int32_t)u32_div(65536u, (uint32_t)steps);
    int32_t sx = (x1 - x0) * inv_s, sy = (y1 - y0) * inv_s, sz = (z1 - z0) * inv_s;
    int32_t px = (x0 << 16) + 32768, py = (y0 << 16) + 32768, pz = (z0 << 16);
    for (int32_t s = 0; s <= steps; ++s) {
        int32_t ix = px >> 16, iy = py >> 16;
        if (ix >= 0 && ix < RW && iy >= sy0 && iy < sy0 + STRIP_H) {
            uint32_t off = (uint32_t)(iy - sy0) * RW + (uint32_t)ix;
            uint16_t zv = (uint16_t)((uint32_t)pz >> 16);
            if (zv <= (uint32_t)z_buf[off] + 64u) {
                z_buf[off] = zv;
                col_buf[off] = col;
            }
        }
        px += sx; py += sy; pz += sz;
    }
}

__attribute__((noinline))
static void rasterize_tri_strip(uint16_t *col_buf, uint16_t *z_buf, int32_t strip_y0,
                                const xvert_t *xv, const stri_t *tri, uint32_t shade_mode)
{
    const xvert_t *v0 = &xv[tri->i0];
    const xvert_t *v1 = &xv[tri->i1];
    const xvert_t *v2 = &xv[tri->i2];
    const xvert_t *tmp;
    if (v1->sy < v0->sy) { tmp = v0; v0 = v1; v1 = tmp; }
    if (v2->sy < v0->sy) { tmp = v0; v0 = v2; v2 = tmp; }
    if (v2->sy < v1->sy) { tmp = v1; v1 = v2; v2 = tmp; }

    int32_t y0 = v0->sy, y1 = v1->sy, y2 = v2->sy;
    if (y2 == y0) return;

    int32_t strip_y1 = strip_y0 + STRIP_H;
    int32_t yb = (y0 < strip_y0) ? strip_y0 : y0;
    int32_t ye = (y2 >= strip_y1) ? (strip_y1 - 1) : y2;
    if (yb > ye) return;

    int32_t a0, b0, c0, a1, b1, c1, a2, b2, c2;
    if (shade_mode == SHADE_PHONG) {
        a0 = v0->nx_q10; b0 = v0->ny_q10; c0 = v0->nz_q10;
        a1 = v1->nx_q10; b1 = v1->ny_q10; c1 = v1->nz_q10;
        a2 = v2->nx_q10; b2 = v2->ny_q10; c2 = v2->nz_q10;
    } else {
        a0 = v0->r; b0 = v0->g; c0 = v0->b;
        a1 = v1->r; b1 = v1->g; c1 = v1->b;
        a2 = v2->r; b2 = v2->g; c2 = v2->b;
    }

    edge_step_t long_e, short_e;
    setup_edge(&long_e, v0->sx, y0, (int32_t)v0->z16, a0, b0, c0,
               v2->sx, y2, (int32_t)v2->z16, a2, b2, c2, yb);

    uint32_t in_lower = (yb >= y1) ? 1u : 0u;
    if (!in_lower && y1 > y0) {
        setup_edge(&short_e, v0->sx, y0, (int32_t)v0->z16, a0, b0, c0,
                   v1->sx, y1, (int32_t)v1->z16, a1, b1, c1, yb);
    } else {
        in_lower = 1u;
        setup_edge(&short_e, v1->sx, y1, (int32_t)v1->z16, a1, b1, c1,
                   v2->sx, y2, (int32_t)v2->z16, a2, b2, c2, yb);
    }

    for (int32_t y = yb; y <= ye; ++y) {
        if (!in_lower && y >= y1) {
            in_lower = 1u;
            setup_edge(&short_e, v1->sx, y1, (int32_t)v1->z16, a1, b1, c1,
                       v2->sx, y2, (int32_t)v2->z16, a2, b2, c2, y);
        }

        const edge_step_t *L = (long_e.x <= short_e.x) ? &long_e : &short_e;
        const edge_step_t *R = (long_e.x <= short_e.x) ? &short_e : &long_e;
        int32_t xl = L->x >> 16;
        int32_t xr = R->x >> 16;
        if (xr > xl && xr >= 0 && xl < RW) {
            int32_t span = xr - xl;
            int32_t inv_span = (int32_t)u32_div(65536u, (uint32_t)span);
            int32_t dz_dx = ((R->z - L->z) >> 16) * inv_span;
            int32_t da_dx = ((R->a - L->a) >> 16) * inv_span;
            int32_t db_dx = ((R->b - L->b) >> 16) * inv_span;
            int32_t dc_dx = ((R->c - L->c) >> 16) * inv_span;

            int32_t z_cur = L->z;
            int32_t a_cur = L->a, b_cur = L->b, c_cur = L->c;
            if (xl < 0) {
                int32_t skip = -xl;
                z_cur += dz_dx * skip;
                a_cur += da_dx * skip;
                b_cur += db_dx * skip;
                c_cur += dc_dx * skip;
                xl = 0;
            }
            if (xr >= RW) xr = RW - 1;

            uint32_t row_off = (uint32_t)(y - strip_y0) * RW;
            uint16_t *crow = col_buf + row_off;
            uint16_t *zrow = z_buf + row_off;

            if (shade_mode == SHADE_PHONG) {
                int32_t br = tri->r, bg = tri->g, bb = tri->b;
                for (int32_t x = xl; x <= xr; ++x) {
                    uint16_t zv = (uint16_t)((uint32_t)z_cur >> 16);
                    if (zv < zrow[x]) {
                        int32_t nx = a_cur >> 16;
                        int32_t ny = b_cur >> 16;
                        int32_t nz = c_cur >> 16;
                        int32_t len2 = nx * nx + ny * ny + nz * nz;
                        int32_t inv_q10 = (len2 < 2097152) ? ((3145728 - len2) >> 11) : 1024;
                        int32_t nxl = (nx * inv_q10) >> 10;
                        int32_t nyl = (ny * inv_q10) >> 10;
                        int32_t nzl = (nz * inv_q10) >> 10;

                        int32_t d1 = (nxl * 564 + nyl * 718 + nzl * 462) >> 10;
                        if (d1 < 0) d1 = 0;
                        int32_t nh = (nxl * 324 + nyl * 413 + nzl * 879) >> 10;
                        int32_t spc = 0;
                        if (nh > 0) {
                            int32_t s2 = (nh * nh) >> 10;
                            int32_t s4 = (s2 * s2) >> 10;
                            int32_t s8 = (s4 * s4) >> 10;
                            spc = (s8 * s8) >> 10;
                        }
                        int32_t pr = ((br * (180 + d1)) >> 10) + ((240 * spc) >> 10);
                        int32_t pg = ((bg * (190 + d1)) >> 10) + ((245 * spc) >> 10);
                        int32_t pb = ((bb * (210 + d1)) >> 10) + ((255 * spc) >> 10);
                        zrow[x] = zv;
                        crow[x] = pack_565(pr, pg, pb);
                    }
                    z_cur += dz_dx; a_cur += da_dx; b_cur += db_dx; c_cur += dc_dx;
                }
            } else {
                for (int32_t x = xl; x <= xr; ++x) {
                    uint16_t zv = (uint16_t)((uint32_t)z_cur >> 16);
                    if (zv < zrow[x]) {
                        zrow[x] = zv;
                        int32_t rr = a_cur >> 19; if (rr < 0) rr = 0; else if (rr > 31) rr = 31;
                        int32_t gg = b_cur >> 18; if (gg < 0) gg = 0; else if (gg > 63) gg = 63;
                        int32_t bb = c_cur >> 19; if (bb < 0) bb = 0; else if (bb > 31) bb = 31;
                        uint16_t col = (uint16_t)((rr << 11) | (gg << 5) | bb);
                        crow[x] = (col == 0u) ? 0x0841u : col;
                    }
                    z_cur += dz_dx; a_cur += da_dx; b_cur += db_dx; c_cur += dc_dx;
                }
            }
        }
        step_edge(&long_e);
        step_edge(&short_e);
    }

    if (shade_mode == SHADE_NEON) {
        draw_line_strip_z(col_buf, z_buf, strip_y0, v0->sx, v0->sy, v0->z16, v1->sx, v1->sy, v1->z16, 0x07FFu);
        draw_line_strip_z(col_buf, z_buf, strip_y0, v1->sx, v1->sy, v1->z16, v2->sx, v2->sy, v2->z16, 0x07FFu);
    }
}

static void draw_particles_strip(uint16_t *col_buf, const uint16_t *z_buf,
                                 int32_t sy0, const xpart_t *xp)
{
    for (uint32_t i = 0u; i < NUM_PARTS; ++i) {
        int32_t px = xp[i].sx;
        int32_t py = xp[i].sy;
        if (py < 27 || py >= RH - 25 || py + 1 < sy0 || py - 1 >= sy0 + STRIP_H || px < 1 || px >= RW - 1)
            continue;
        uint16_t zv = xp[i].z16;
        uint16_t c = safe_565(xp[i].col);
        for (int32_t dy = -1; dy <= 1; ++dy) {
            int32_t yy = py + dy;
            if (yy < sy0 || yy >= sy0 + STRIP_H) continue;
            uint32_t roff = (uint32_t)(yy - sy0) * RW;
            for (int32_t dx = -1; dx <= 1; ++dx) {
                int32_t xx = px + dx;
                uint32_t off = roff + (uint32_t)xx;
                if (zv >= z_buf[off]) continue;
                uint8_t a = (dx == 0 && dy == 0) ? 255u : ((dx == 0 || dy == 0) ? 160u : 80u);
                col_buf[off] = (a == 255u) ? c : blend_565(col_buf[off], c, a);
            }
        }
    }
}

static void upscale_strip_2x(uint32_t fb, int32_t sy0, const uint16_t *col_buf)
{
    uint32_t *dst_base = (uint32_t *)(uintptr_t)fb;
    for (int32_t y = 0; y < STRIP_H; ++y) {
        const uint16_t *src = col_buf + y * RW;
        uint32_t *d0 = dst_base + ((uint32_t)(sy0 + y) * 2u) * (W / 2);
        uint32_t *d1 = d0 + (W / 2);
        for (int32_t x = 0; x < RW; ++x) {
            uint32_t c = src[x];
            uint32_t pair = c | (c << 16);
            d0[x] = pair;
            d1[x] = pair;
        }
    }
}

__attribute__((noinline))
static void draw_soak_badge(const fsx_api_t *api, uint32_t fb)
{
    char buf[48];
    uint32_t n = 0u;
    uint32_t ticks = api->get_uptime_ticks();
    uint32_t sec_tot = u32_div(ticks, 100u);
    uint32_t hh = u32_div(sec_tot, 3600u);
    uint32_t rem = sec_tot - hh * 3600u;
    uint32_t mm = u32_div(rem, 60u);
    uint32_t ss = rem - mm * 60u;
    uint32_t can_ok = api->check_canary();
    uint32_t msg_cnt = api->get_main_msg_count();

    api->fill_rrect_aa(fb, 466, 434, 324, 38, 11, 0x1927u, 230u);
    buf[0] = '\0';
    append_str(buf, &n, sizeof(buf), UI_TEXT(TXT_UP));
    append_2d(buf, &n, sizeof(buf), hh % 100u);
    append_ch(buf, &n, sizeof(buf), ':');
    append_2d(buf, &n, sizeof(buf), mm);
    append_ch(buf, &n, sizeof(buf), ':');
    append_2d(buf, &n, sizeof(buf), ss);
    append_str(buf, &n, sizeof(buf), UI_TEXT(TXT_MSG));
    append_u32(buf, &n, sizeof(buf), msg_cnt);
    api->draw_text_aa(fb, 478, 446, buf, 0xFFFFu, FXF_SIZE_SMALL);

    draw_btn(api, fb, 706, 439, 76, 28, 8, can_ok ? 0x0546u : 0xC000u,
             can_ok ? UI_TEXT(TXT_CANARY_OK) : UI_TEXT(TXT_CANARY_ERR), FXF_SIZE_SMALL);
}

__attribute__((noinline))
static void run_cube3d(const fsx_api_t *api, uint32_t fb, uint32_t use_off)
{
    uint16_t *color_strip = (uint16_t *)api->pool_alloc(RW * STRIP_H * 2u, 16u);
    xvert_t  *xverts      = (xvert_t *)api->pool_alloc(MAX_VERTS * sizeof(xvert_t), 16u);
    uint16_t *zbuf_strip  = (uint16_t *)api->pool_alloc(RW * STRIP_H * 2u, 16u);
    mvert_t  *mesh_v      = (mvert_t *)api->pool_alloc(MAX_VERTS * sizeof(mvert_t), 16u);
    uint16_t *mesh_i      = (uint16_t *)api->pool_alloc(MAX_TRIS * 3u * sizeof(uint16_t), 16u);
    stri_t   *tris        = (stri_t *)api->pool_alloc(MAX_TRIS * sizeof(stri_t), 16u);
    part_t   *parts       = (part_t *)api->pool_alloc(NUM_PARTS * sizeof(part_t), 16u);
    xpart_t  *xparts      = (xpart_t *)api->pool_alloc(NUM_PARTS * sizeof(xpart_t), 16u);

    if (!color_strip || !xverts || !zbuf_strip || !mesh_v || !mesh_i || !tris || !parts || !xparts) {
        api->fill_grad_v(fb, 0u, 0u, W, H, 0x0843u, 0x10A5u);
        api->draw_text_aa(fb, 260, 220, UI_TEXT(TXT_POOL_FAILED), 0xF800u, FXF_SIZE_MEDIUM);
        if (use_off) api->blit_rect(fxa_get_display_fb(api), (const uint16_t *)(uintptr_t)fb, 0u, 0u, W, H, W);
        api->flip();
        for (;;) {
            int32_t tx, ty;
            if (api->back_pending != 0 && api->back_pending() != 0u) return;
            if (api->poll_touch(&tx, &ty)) return;
            api->delay_ticks(5);
        }
    }

    uint32_t model_id = MODEL_TORUS;
    uint32_t shade_mode = SHADE_GOURAUD;
    uint32_t auto_spin = 1u;
    uint32_t nv = 0u, nt = 0u;
    build_torus(mesh_v, mesh_i, &nv, &nt);
    init_particles(parts);

    float yaw = 0.4f, pitch = 0.52f;
    int32_t was_down = 0;
    uint32_t last_ticks = 0u, vis_tris = 0u;
    uint32_t last_sec = 0xFFFFFFFFu;
    uint32_t need_redraw = 1u;

    for (;;) {
        uint32_t cur_sec = u32_div(api->get_uptime_ticks(), 100u);
        int32_t spinning = (auto_spin != 0u);

        if (spinning || cur_sec != last_sec)
            need_redraw = 1u;

        if (need_redraw) {
            last_sec = cur_sec;
            need_redraw = 0u;

            uint32_t t0 = api->pmccntr_read();
            if (auto_spin != 0u) {
                yaw = wrap_pi(yaw + 0.032f);
                pitch = wrap_pi(pitch + 0.013f);
            }

            transform_mesh(mesh_v, nv, mesh_i, nt, yaw, pitch, model_id, shade_mode, xverts, tris, &vis_tris);
            step_particles(parts, yaw, pitch, spinning, xparts);

            uint32_t dst_fb = fb;
            for (int32_t s = 0; s < NUM_STRIPS; ++s) {
                int32_t sy0 = s * STRIP_H;
                int32_t sy1 = sy0 + STRIP_H;
                for (int32_t row = 0; row < STRIP_H; ++row) {
                    uint32_t gy = (uint32_t)(sy0 + row);
                    uint32_t c_bg = (uint32_t)(0x0843u + (u32_div(gy, 48u) << 5) + u32_div(gy, 60u));
                    uint32_t p32 = c_bg | (c_bg << 16);
                    uint32_t *cp = (uint32_t *)(color_strip + row * RW);
                    uint32_t *zp = (uint32_t *)(zbuf_strip + row * RW);
                    for (int32_t x = 0; x < RW / 2; ++x) {
                        cp[x] = p32;
                        zp[x] = 0xFFFFFFFFu;
                    }
                }
                for (uint32_t t = 0u; t < vis_tris; ++t) {
                    if (tris[t].max_y >= sy0 && tris[t].min_y < sy1)
                        rasterize_tri_strip(color_strip, zbuf_strip, sy0, xverts, &tris[t], shade_mode);
                }
                draw_particles_strip(color_strip, zbuf_strip, sy0, xparts);
                upscale_strip_2x(dst_fb, sy0, color_strip);
            }

            /* Large tap targets replace the former drag controls. */
            api->fill_rrect_aa(dst_fb, 10, 6, 780, 42, 12, 0x1927u, 230u);
            api->draw_text_aa(dst_fb, 22, 16, UI_TEXT(TXT_TITLE), 0x7FFFu, FXF_SIZE_MEDIUM);

            draw_btn(api, dst_fb, 376, 12, 96, 32, 8, 0x04B6u,
                     (model_id == MODEL_TORUS) ? UI_TEXT(TXT_TORUS) : UI_TEXT(TXT_ICO), FXF_SIZE_MEDIUM);
            const char *sname = (shade_mode == SHADE_GOURAUD) ? UI_TEXT(TXT_GOURAUD) :
                                ((shade_mode == SHADE_PHONG) ? UI_TEXT(TXT_PHONG) : UI_TEXT(TXT_NEON));
            draw_btn(api, dst_fb, 480, 12, 96, 32, 8, 0x4A14u, sname, FXF_SIZE_MEDIUM);
            draw_btn(api, dst_fb, 584, 12, 96, 32, 8, auto_spin ? 0x0547u : 0x31A7u,
                     auto_spin ? UI_TEXT(TXT_AUTO_ON) : UI_TEXT(TXT_PAUSED), FXF_SIZE_MEDIUM);
            draw_btn(api, dst_fb, 688, 12, 96, 32, 8, 0xE224u, UI_TEXT(TXT_BACK), FXF_SIZE_MEDIUM);

            /* Bottom-left performance HUD */
            uint32_t us = u32_div(last_ticks * 1000u, 5879u);
            uint32_t ms_i = u32_div(us, 1000u);
            uint32_t ms_d = u32_div(us - ms_i * 1000u, 100u);
            uint32_t fps = (last_ticks > 0u) ? u32_div(5879110u, last_ticks) : 0u;
            char hud[64];
            uint32_t hn = 0u;
            hud[0] = '\0';
            append_str(hud, &hn, sizeof(hud), UI_TEXT(TXT_FPS));
            append_u32(hud, &hn, sizeof(hud), fps);
            append_str(hud, &hn, sizeof(hud), UI_TEXT(TXT_TRI));
            append_u32(hud, &hn, sizeof(hud), nt);
            append_ch(hud, &hn, sizeof(hud), '(');
            append_u32(hud, &hn, sizeof(hud), vis_tris);
            append_str(hud, &hn, sizeof(hud), ") | ");
            append_u32(hud, &hn, sizeof(hud), ms_i);
            append_ch(hud, &hn, sizeof(hud), '.');
            append_u32(hud, &hn, sizeof(hud), ms_d);
            append_str(hud, &hn, sizeof(hud), UI_TEXT(TXT_PERF));
            api->fill_rrect_aa(dst_fb, 10, 434, 446, 38, 11, 0x1927u, 230u);
            api->draw_text_aa(dst_fb, 22, 446, hud, 0xFFE0u, FXF_SIZE_SMALL);

            /* Bottom-right T8-3 soak badge */
            draw_soak_badge(api, dst_fb);

            if (use_off)
                api->blit_rect(fxa_get_display_fb(api), (const uint16_t *)(uintptr_t)dst_fb, 0u, 0u, W, H, W);
            last_ticks = api->pmccntr_read() - t0;
            api->flip();
        }

        /* Discrete taps select large controls; encoders rotate the model. */
        int32_t tx = 0, ty = 0;
        int32_t down = (api->poll_touch(&tx, &ty) != 0u) ? 1 : 0;
        if (down != 0 && was_down == 0 && ty >= 4 && ty < 52) {
            if (tx >= 688 && tx < 784) return;
            if (tx >= 376 && tx < 472) {
                model_id = (model_id == MODEL_TORUS) ? MODEL_ICO : MODEL_TORUS;
                if (model_id == MODEL_TORUS) build_torus(mesh_v, mesh_i, &nv, &nt);
                else build_icosahedron(mesh_v, mesh_i, &nv, &nt);
                need_redraw = 1u;
            } else if (tx >= 480 && tx < 576) {
                shade_mode = (shade_mode + 1u) % 3u;
                need_redraw = 1u;
            } else if (tx >= 584 && tx < 680) {
                auto_spin ^= 1u;
                need_redraw = 1u;
            }
        }
        was_down = down;

        int32_t enc0 = api->poll_encoder(FSX_ENC_MAIN_DIAL);
        int32_t enc1 = api->poll_encoder(FSX_ENC_SUB_DIAL);
        if (enc0 != 0) {
            yaw = wrap_pi(yaw + (float)enc0 * 0.045f);
            auto_spin = 0u;
            need_redraw = 1u;
        }
        if (enc1 != 0) {
            pitch += (float)enc1 * 0.045f;
            if (pitch > 1.48f) pitch = 1.48f;
            if (pitch < -1.48f) pitch = -1.48f;
            auto_spin = 0u;
            need_redraw = 1u;
        }

        if (api->back_pending != 0 && api->back_pending() != 0u)
            return;

        uint16_t kcode = 0u;
        uint8_t ksub = 0u;
        while (api->pop_key_event(&kcode, &ksub) != 0u) {
            if (kcode == KEY_POWER) continue;
            if (kcode == KEY_BACK && ksub == FSX_KEY_PRESS) return;
            if (kcode == KEY_MODE && ksub == FSX_KEY_PRESS) {
                model_id = (model_id == MODEL_TORUS) ? MODEL_ICO : MODEL_TORUS;
                if (model_id == MODEL_TORUS) build_torus(mesh_v, mesh_i, &nv, &nt);
                else build_icosahedron(mesh_v, mesh_i, &nv, &nt);
                need_redraw = 1u;
            } else if (kcode == KEY_FUNC && ksub == FSX_KEY_PRESS) {
                auto_spin ^= 1u;
                need_redraw = 1u;
            }
        }
        (void)api->poll_keys(&kcode);

        api->delay_ticks(spinning ? 1 : 5);
    }
}

__attribute__((section(".text.fxa_entry"), used))
void fxa_entry(const fsx_api_t *api)
{
    if (!api || api->api_version < 6u || api->lang == 0)
        return;
    ui_language = api->lang();
    if (ui_language != FSX_LANG_ZH && ui_language != FSX_LANG_EN)
        ui_language = FSX_LANG_EN;
    if (api->enc_claim != 0)
        api->enc_claim((1u << FSX_ENC_MAIN_DIAL) | (1u << FSX_ENC_SUB_DIAL));

    uint32_t back = fxa_get_display_fb(api);
    uint32_t fb = (api->get_offscreen_fb != 0u) ? api->get_offscreen_fb() : 0u;
    /* CUBE3D's package footprint is checked against FXA_OFFSCREEN_B0_MAX by
     * test_01; keep its high-rate rasterizer on the cacheable B0 canvas. */
    if (fb == 0u) fb = FXA_OFFSCREEN_B0_ADDR;
    if (back == 0u)
        return;
    if (fb == 0u) {
        api->fill_grad_v(back, 0u, 0u, W, H, 0x0843u, 0x10A5u);
        api->draw_text_aa(back, 250, 220, UI_TEXT(TXT_POOL_FAILED), 0xF800u, FXF_SIZE_MEDIUM);
        api->flip();
        return;
    }

    if (api->vfp_enabled == 0u) {
        api->fill_grad_v(fb, 0u, 0u, W, H, 0x0843u, 0x10A5u);
        api->draw_text_aa(fb, 250, 220, UI_TEXT(TXT_VFP_DISABLED), 0xF800u, FXF_SIZE_MEDIUM);
        fxa_present(api, back, fb);
        for (;;) {
            int32_t tx, ty;
            if (api->back_pending != 0 && api->back_pending() != 0u) return;
            if (api->poll_touch(&tx, &ty)) return;
            api->delay_ticks(5);
        }
    }

    /* The v3 present callback copies the cacheable B0 canvas once. */
    run_cube3d(api, fb, 0u);
}
