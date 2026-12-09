#ifndef FSX_VFP_H
#define FSX_VFP_H

#include <stdint.h>

void vfp_fill_grad_v(uint32_t fb, uint32_t x, uint32_t y, uint32_t w, uint32_t h,
                     uint16_t top_c, uint16_t bot_c);
void vfp_fill_grad_v_slice(uint32_t fb, uint32_t x, uint32_t y, uint32_t w, uint32_t h,
                           uint16_t top_c, uint16_t bot_c, uint32_t gradient_h);

void vfp_fill_rrect_aa(uint32_t fb, int32_t x, int32_t y, int32_t w, int32_t h,
                       int32_t r, uint16_t color, uint8_t alpha);

void vfp_frosted_rrect(uint32_t fb, int32_t x, int32_t y, int32_t w, int32_t h,
                       int32_t r, uint16_t tint, uint8_t alpha);

void vfp_fill_circle_aa(uint32_t fb, int32_t cx_q8, int32_t cy_q8, int32_t r_q8,
                        uint16_t color, uint8_t alpha);

void vfp_blit_icon_scaled(uint32_t fb, int32_t dst_x, int32_t dst_y,
                          int32_t dst_w, int32_t dst_h,
                          const uint16_t *src_rgb565, const uint8_t *src_a8,
                          uint8_t global_alpha, int32_t corner_r, uint16_t brightness_q8);

void vfp_spring_step(int32_t *pos_q8, int32_t *vel_q8, int32_t target_q8,
                     int32_t stiffness_q8, int32_t damping_q8);

void vfp_ease_in_out_q16(uint32_t step, uint32_t total, uint32_t *out_q16);

void vfp_splash_dot_pos(uint32_t dot_idx, uint32_t num_dots,
                        uint32_t frame, uint32_t total_frames,
                        int32_t cx, int32_t cy, int32_t radius,
                        int32_t *out_x_q8, int32_t *out_y_q8, uint8_t *out_alpha);

#endif /* FSX_VFP_H */
