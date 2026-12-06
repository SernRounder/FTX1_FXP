#ifndef FT8_V3_COMPAT_LIBC_H
#define FT8_V3_COMPAT_LIBC_H

#include <stddef.h>
#include <stdint.h>
#include "../ft8_v3_dsp.h"

void  *ft8_rt_memset(void *dst, int val, size_t n);
void  *ft8_rt_memcpy(void *dst, const void *src, size_t n);
void  *ft8_rt_memmove(void *dst, const void *src, size_t n);
int    ft8_rt_memcmp(const void *a, const void *b, size_t n);
size_t ft8_rt_strlen(const char *s);
size_t ft8_rt_strnlen(const char *s, size_t max_len);
char  *ft8_rt_strcpy(char *dst, const char *src);
char  *ft8_rt_stpcpy(char *dst, const char *src);
char  *ft8_rt_strncpy(char *dst, const char *src, size_t n);
int    ft8_rt_strcmp(const char *a, const char *b);
int    ft8_rt_strncmp(const char *a, const char *b, size_t n);
char  *ft8_rt_strchr(const char *s, int c);
char  *ft8_rt_strstr(const char *hay, const char *needle);
int    ft8_rt_snprintf(char *buf, size_t cap, const char *fmt, ...);

#ifndef bool
typedef _Bool bool;
#define true 1
#define false 0
#endif

#define memset   ft8_rt_memset
#define memcpy   ft8_rt_memcpy
#define memmove  ft8_rt_memmove
#define memcmp   ft8_rt_memcmp
#define strlen   ft8_rt_strlen
#define strnlen  ft8_rt_strnlen
#define strcpy   ft8_rt_strcpy
#define stpcpy   ft8_rt_stpcpy
#define strncpy  ft8_rt_strncpy
#define strcmp   ft8_rt_strcmp
#define strncmp  ft8_rt_strncmp
#define strchr   ft8_rt_strchr
#define strstr   ft8_rt_strstr
#define snprintf ft8_rt_snprintf

#define fabsf    ft8_dsp_fabsf
#define sqrtf    ft8_dsp_sqrtf
#define floorf   ft8_dsp_floorf
#define ceilf    ft8_dsp_ceilf
#define roundf   ft8_dsp_roundf
#define sinf     ft8_dsp_fast_sinf
#define cosf     ft8_dsp_fast_cosf
#define log10f   ft8_dsp_fast_log10f
#define atan2f   ft8_dsp_fast_atan2f

#ifndef __FLT_EPSILON__
#define FLT_EPSILON 1.19209290e-7f
#else
#define FLT_EPSILON __FLT_EPSILON__
#endif

#ifndef INT_MAX
#define INT_MAX 0x7FFFFFFF
#endif

#endif /* FT8_V3_COMPAT_LIBC_H */
