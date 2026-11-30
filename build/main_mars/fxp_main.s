	.file	"fxp_main.c"
	.section P,"ax"
	.type	_voice_state, @function
_voice_state:
	mov.L	#0x83b2c8, r14
	mov.L	[r14], r1
	add	#0x21b20, r1
	rts
	.size	_voice_state, .-_voice_state
	.type	_set_voice, @function
_set_voice:
	mov.B	r2, [r1]
	mov.B	r2, 610[r1]
	mov.B	r2, 541[r1]
	rts
	.size	_set_voice, .-_set_voice
	.type	_unkey, @function
_unkey:
	mov.L	#0x3f870, r14
	mov.B	#2, 12[r14]
	mov.L	#0x8013c5, r14
	mov.B	#0, [r14]
	bsr	_voice_state
	mov	#0, r2
	bra	_set_voice
	.size	_unkey, .-_unkey
	.section	.rodata.str1.1,"aMS",@progbits,1
.LC0:
	.string	"KY00;"
.LC1:
	.string	"TX0;"
	.section	.c2_text,"ax",@progbits
	.type	_cw_stop, @function
_cw_stop:
	mov.L	#.LC0, r1
	bsr	_stock_cat_ky
	mov	#1, r2
	mov.L	#.LC1, r1
	bsr	_stock_cat_tx
	mov.L	#0x3f88f, r14
	mov.W	#0, [r14]
	rts
	.size	_cw_stop, .-_cw_stop
	.type	_tx_hb_fuse, @function
_tx_hb_fuse:
	push.l	r7
	mov.L	#0x3f870, r7
	movu.B	12[r7], r14
	cmp	#1, r14
	bne	.L6
	bsr	_unkey
.L6:
	movu.B	31[r7], r7
	cmp	#0, r7
	beq	.L5
	pop	r7
	bra	_cw_stop
.L5:
	rtsd	#4, r7-r7
	.size	_tx_hb_fuse, .-_tx_hb_fuse
	.section	.rodata.str1.1
.LC2:
	.string	"FT0;"
	.section	.c2_text
	.type	_set_ui_mode, @function
_set_ui_mode:
	pushm	r7-r11
	mov.L	#0x3f870, r7
	mov.B	15[r7], r10
	mov.L	#6, r4
	movu.B	r1, r14
	and	r10, r4
	cmp	r4, r14
	mov.B	r1, r11
	beq	.L10
	cmp	#2, r14
	bne	.L11
	mov.L	#0x801328, r14
	mov.L	[r14], r14
	mov.L	#0, r1
	mov.L	r14, 24[r7]
	bsr	_stock_vfo_mode
	mov.L	[r7], r14
	mov.B	r1, 28[r7]
	mov.L	r14, 20[r7]
.L12:
	mov.L	#0x3f870, r7
	mov.B	#0, 32[r7]
	mov.B	#0, 29[r7]
.L10:
	add	#8, r10
	and	#0x78, r10
	or	r11, r10
	or	#-128, r10
	mov.L	#0x3f870, r7
	mov.B	r10, 15[r7]
	rtsd	#20, r7-r11
.L11:
	movu.B	12[r7], r14
	cmp	#1, r14
	bne	.L13
	bsr	_unkey
.L13:
	movu.B	31[r7], r7
	cmp	#0, r7
	beq	.L14
	bsr	_cw_stop
.L14:
	mov.L	#0x3f870, r7
	movu.B	30[r7], r14
	cmp	#0, r14
	beq	.L15
	mov	#1, r2
	mov.L	#.LC2, r1
	bsr	_stock_cat_set_split
	mov.B	#0, 30[r7]
.L15:
	mov.L	#0x84c6, r7
	movu.B	[r7], r7
	cmp	#0, r7
	beq	.L12
	bsr	_sq9pd_swr_exit
	bra	.L12
	.size	_set_ui_mode, .-_set_ui_mode
	.type	_apply_freq, @function
_apply_freq:
	add	#-16, r0
	add	#0x41, r1, r14
	mov.B	r14, 1[r0]
	mov.B	#0x46, [r0]
	add	#11, r0, r14
	add	#2, r0, r3
.L27:
	mov.L	r2, r4
	divu	#10, r4
	mov.L	#10, r5
	mul	r4, r5
	sub	r5, r2
	add	#48, r2
	mov.B	r2, [-r14]
	cmp	r3, r14
	mov.L	r4, r2
	bne	.L27
	add	#11, r0, r14
	add	#4, r1, r3
	mov	#1, r2
	mov.L	r0, r1
	mov.W	#59, [r14]
	bsr	_stock_cat_set_freq
	rtsd	#16
	.size	_apply_freq, .-_apply_freq
	.section P,"ax"
	.global	_fxp_custom_plugins_click
	.type	_fxp_custom_plugins_click, @function
_fxp_custom_plugins_click:
	cmp	#0, r1
	bne	.L30
	mov.L	#0x84c6, r14
	movu.B	[r14], r14
	cmp	#0, r14
	beq	.L32
	mov.L	#3, r1
.L33:
	bra	_stock_beep
.L32:
	mov.L	#0x3f870, r14
	mov.B	15[r14], r1
	and	#6, r1
	cmp	#2, r1
	scne.L	r1
	shll	#1, r1
	bsr	_set_ui_mode
	mov.L	#1, r1
	bra	.L33
.L30:
	rts
	.size	_fxp_custom_plugins_click, .-_fxp_custom_plugins_click
	.global	_fxp_main_tx_mode
	.type	_fxp_main_tx_mode, @function
_fxp_main_tx_mode:
	mov.L	#2, r1
	bsr	_stock_select_vfo
	bsr	_stock_vfo_mode
	mov.L	#0x3f870, r14
	mov.B	15[r14], r14
	and	#6, r14
	cmp	#2, r14
	bne	.L38
	cmp	#11, r1
	bgtu	.L38
	mov.L	#0xff3, r14
	shar	r1, r14
	and	#1, r14
	beq	.L38
	add	#1, r1
	rts
.L38:
	mov.L	#0, r1
	rts
	.size	_fxp_main_tx_mode, .-_fxp_main_tx_mode
	.section	.c2_text
	.type	_key, @function
_key:
	pushm	r7-r13
	shll	#2, r1
	mov.L	#0x3f870, r12
	mov.B	r1, 13[r12]
	mov.B	r2, r7
	mov.L	#0x801324, r11
	mov.L	4[r11], r13
	bsr	_voice_state
	mov.L	r1, r10
	bsr	_fxp_main_rf_state
	cmp	#0, r1
	bne	.L39
	bsr	_fxp_main_tx_mode
	mov.B	r1, 14[r12]
	cmp	#0, r1
	beq	.L39
	movu.B	161[r11], r14
	cmp	#0, r14
	bne	.L39
	movu.W	610[r10], r14
	cmp	#0, r14
	bne	.L39
	movu.B	541[r10], r14
	cmp	#0, r14
	bne	.L39
	movu.B	[r10], r14
	cmp	#0, r14
	bne	.L39
	mov.L	r13, r1
	bsr	_stock_tx_allowed
	cmp	#0, r1
	beq	.L39
	mov.L	[r12], r14
	movu.B	r7, r2
	mov.L	r14, 4[r12]
	cmp	#0, r2
	beq	.L42
	mul	#0x2710, r2
.L41:
	mov.L	#0x3f870, r7
	mov.L	r2, 16[r7]
	mov.L	r13, 8[r7]
	mov.B	#1, 12[r7]
	mov	#1, r2
	mov.L	r10, r1
	bsr	_set_voice
	mov.B	#1, 161[r11]
.L39:
	rtsd	#28, r7-r13
.L42:
	mov.L	#0x20f58, r2
	bra	.L41
	.size	_key, .-_key
	.section P,"ax"
	.global	_fxp_main_timer
	.type	_fxp_main_timer, @function
_fxp_main_timer:
	bsr	_stock_timer_tick
	mov.L	#0x3f870, r4
	mov.L	[r4], r14
	add	#1, r14
	mov.L	r14, [r4]
	rts
	.size	_fxp_main_timer, .-_fxp_main_timer
	.global	_fxp_main_service
	.type	_fxp_main_service, @function
_fxp_main_service:
	pushm	r7-r12
	mov.L	#0x3f870, r7
	movu.B	29[r7], r10
	cmp	#0, r10
	beq	.L52
	mov.L	[r7], r10
	sub	20[r7].L, r10
	cmp	#0x3a97, r10
	bleu	.L52
	bsr	_tx_hb_fuse
.L52:
	movu.B	12[r7], r10
	cmp	#1, r10
	beq	.L53
	bsr	_stock_playback_jobs
	cmp	#2, r10
	bne	.L51
	bsr	_fxp_main_rf_state
	cmp	#0, r1
	bne	.L51
	mov.B	#0, 12[r7]
.L51:
	rtsd	#24, r7-r12
.L53:
	bsr	_stock_playback_other_jobs
	mov.L	[r7], r11
	mov.L	4[r7], r12
	bsr	_fxp_main_rf_state
	mov.L	#0x84c6, r14
	movu.B	[r14], r14
	mov.L	#0x801324, r10
	cmp	#0, r14
	bne	.L55
	cmp	#3, r1
	beq	.L55
	cmp	#1, r1
	bne	.L57
	mov.L	16[r7], r7
.L56:
	sub	r12, r11
	cmp	r11, r7
	bleu	.L55
	movu.B	161[r10], r7
	cmp	#0, r7
	beq	.L55
	bsr	_voice_state
	movu.B	610[r1], r7
	cmp	#0, r7
	beq	.L55
	mov.L	4[r10], r10
	mov.L	#0x3f870, r7
	cmp	8[r7].L, r10
	bne	.L55
	bsr	_fxp_main_tx_mode
	cmp	14[r7].UB, r1
	beq	.L51
.L55:
	popm	r7-r12
	bra	_unkey
.L57:
	mov.L	#0xaf0, r7
	bra	.L56
	.size	_fxp_main_service, .-_fxp_main_service
	.section	.c2_text
	.global	_fxp_main_swr_open_hook
	.type	_fxp_main_swr_open_hook, @function
_fxp_main_swr_open_hook:
	bsr	_stock_swr_prepare
	mov	#0, r1
	bra	_set_ui_mode
	.size	_fxp_main_swr_open_hook, .-_fxp_main_swr_open_hook
	.section	.rodata.str1.1
.LC3:
	.string	"KY01;"
	.section	.c2_text
	.global	_fxp_main_command
	.type	_fxp_main_command, @function
_fxp_main_command:
	pushm	r6-r12
	movu.B	[r1], r10
	sub	#8, r0
	cmp	#0xe8, r10
	mov.L	r1, r7
	bne	.L73
	movu.B	2[r1], r10
	cmp	#0xf8, r10
	beq	.L74
.L73:
	add	#8, r0
	mov.L	r7, r1
	popm	r6-r12
	bra	_stock_e8
.L74:
	mov.B	1[r1], r4
	mov.L	#0x3f870, r14
	movu.B	r4, r11
	cmp	#2, r11
	mov.B	3[r1], r10
	mov.B	8[r7], r2
	mov.B	4[r1], r1
	mov.B	12[r14], r3
	bne	.L75
	movu.B	r10, r7
	cmp	#1, r7
	bgtu	.L76
	add	#8, r0
	shll	#1, r10, r1
	popm	r6-r12
	bra	_set_ui_mode
.L76:
	mov.L	[r14], r7
	mov.B	#1, 29[r14]
	mov.L	r7, 20[r14]
.L72:
	rtsd	#36, r6-r12
.L75:
	cmp	#6, r11
	bne	.L78
	movu.B	r10, r10
	cmp	#3, r10
	mov.L	#3, r1
	stnz	#1, r1
.L116:
	add	#8, r0
	popm	r6-r12
	bra	_stock_beep
.L78:
	and	#7, r1
	cmp	#0, r11
	movu.B	r3, r3
	bne	.L80
	cmp	#1, r3
	bne	.L72
	movu.B	13[r14], r7
	shll	#2, r1
	cmp	r1, r7
	bne	.L72
	add	#8, r0
	popm	r6-r12
	bra	_unkey
.L80:
	mov.B	15[r14], r5
	mov.L	#6, r14
	and	r5, r14
	cmp	#2, r14
	bne	.L72
	mov.L	#0x84c6, r14
	mov.B	[r14], r14
	cmp	#7, r11
	beq	.L81
	cmp	#1, r11
	bne	.L82
.L81:
	movu.B	r14, r14
	cmp	#0, r14
	bne	.L72
	movu.B	r2, r7
	cmp	#0xb4, r7
	bgtu	.L72
	cmp	#0, r7
	beq	.L83
	cmp	#1, r3
	bne	.L83
	mov.L	#0x3f870, r14
	movu.B	13[r14], r6
	shll	#2, r1, r4
	cmp	r4, r6
	bne	.L83
	mov.L	[r14], r10
	mul	#0x2710, r7
	mov.L	r10, 4[r14]
	mov.L	r7, 16[r14]
	bra	.L72
.L83:
	cmp	#1, r11
	bne	.L72
	cmp	#0, r3
	bne	.L72
	and	#0xfe, r10
	movu.B	r5, r5
	cmp	r5, r10
	bne	.L72
	add	#8, r0
	popm	r6-r12
	bra	_key
.L82:
	cmp	#11, r11
	bne	.L84
	movu.B	r10, r10
	cmp	#2, r10
	bne	.L85
	add	#4, r7, r14
	mov.L	#0x3f870, r4
	add	#8, r7
.L86:
	movu.B	[r14+], r10
	cmp	#0, r10
	beq	.L72
	mov.B	32[r4], r11
	movu.B	r11, r10
	cmp	#45, r10
	bgtu	.L72
	add	#1, r11
	mov.B	r11, 32[r4]
	add	#-1, r14, r11
	mov.B	[r11], r11
	add	#0x3f870, r10
	mov.B	r11, 36[r10]
	cmp	r7, r14
	bne	.L86
	bra	.L72
.L85:
	cmp	#3, r10
	bne	.L88
	mov.L	#0x3f870, r7
	movu.B	32[r7], r3
	cmp	#0, r3
	beq	.L72
	mov.B	#0x4b, 33[r7]
	mov.W	#0x314d, 34[r7]
	add	#0x3f873, r3, r7
	mov.B	#59, 33[r7]
	add	#0x3f874, r3, r7
	mov.B	#0, 33[r7]
	add	#4, r3
	mov	#1, r2
	mov.L	#0x3f891, r1
	bsr	_stock_cat_km
	mov.L	#.LC3, r1
	mov.L	#0x3f88f, r7
	bsr	_stock_cat_ky
	mov.W	#1, [r7]
	bra	.L72
.L88:
	cmp	#4, r10
	bne	.L72
	add	#8, r0
	popm	r6-r12
	bra	_cw_stop
.L84:
	cmp	#5, r11
	bne	.L89
	cmp	#0, r3
	bne	.L72
	movu.B	r14, r14
	cmp	#0, r14
	beq	.L90
	movu.B	r10, r11
	cmp	#3, r11
	bne	.L91
	add	#8, r0
	popm	r6-r12
	bra	_sq9pd_swr_stop
.L91:
	cmp	#0, r11
	bne	.L90
	add	#8, r0
	popm	r6-r12
	bra	_sq9pd_swr_exit
.L90:
	add	#-1, r10, r11
	movu.B	r11, r11
	cmp	#1, r11
	bgtu	.L72
	cmp	#0, r14
	bne	.L92
	bsr	_sq9pd_swr_can_open
	cmp	#1, r1
	mov.L	r1, r11
	beq	.L93
	mov.L	#3, r1
	bra	.L116
.L93:
	bsr	_stock_swr_prepare
	mov.L	#0x84c6, r14
	mov.B	r11, [r14]
	mov.B	4[r7], r11
	mov.L	#0x84c7, r14
	and	#3, r11
	mov.B	r11, [r14]
	bsr	_sq9pd_swr_open_tail
.L92:
	movu.B	r10, r10
	cmp	#2, r10
	bne	.L72
	mov.L	#0x84dc, r10
	movu.B	[r10], r10
	cmp	#0, r10
	bne	.L72
	mov.B	4[r7], r10
	mov.L	#0x84c7, r7
	and	#3, r10
	mov.B	r10, [r7]
	add	#8, r0
	popm	r6-r12
	bra	_sq9pd_swr_start
.L89:
	movu.B	r14, r14
	cmp	#0, r14
	bne	.L72
	cmp	#3, r11
	bne	.L94
	mov.L	#1, r1
	add	#8, r0
	mov.L	4[r7], r2
	and	r10, r1
	popm	r6-r12
	bra	_apply_freq
.L94:
	add	#-16, r4
	movu.B	r4, r4
	cmp	#5, r4
	bgtu	.L72
	add	#3, r7, r10
	mov.L	r0, r6
	add	#9, r7
.L95:
	mov.B	[r10+], r12
	mov.B	r12, [r6+]
	cmp	r7, r10
	bne	.L95
	add	#-16, r11, r10
	mov.L	#_fxp_cat_tbl, r7
	mov.L	[r10,r7], r7
	mov.W	#59, 6[r0]
	mov	#1, r2
	mov.L	r0, r1
	jsr	r7
	cmp	#19, r11
	bne	.L96
	movu.B	2[r0], r7
	mov.L	#0x3f870, r10
	cmp	#49, r7
	sceq.L	r7
	mov.B	r7, 30[r10]
	bra	.L72
.L96:
	cmp	#21, r11
	bne	.L72
	movu.B	2[r0], r7
	mov.L	#0x3f870, r10
	cmp	#49, r7
	sceq.L	r7
	mov.B	r7, 31[r10]
	bra	.L72
	.size	_fxp_main_command, .-_fxp_main_command
	.global	_fxp_custom_key_plugins
	.section	.c2_rodata,"a"
	.balign 4
	.type	_fxp_custom_key_plugins, @object
	.size	_fxp_custom_key_plugins, 12
_fxp_custom_key_plugins:
	.short	0x596
	.byte	0
	.byte	0
	.long	0xee
	.long	_fxp_custom_plugins_click
	.global	_fxp_custom_btn_table
	.type	_fxp_custom_btn_table, @object
	.size	_fxp_custom_btn_table, 71
_fxp_custom_btn_table:
	.string	""
	.ascii	"\001\002\003\004\005HBE6D\b\t\202+IJA-\016\007\nG\013\f\017\020"
	.ascii	"\021\022\023\024KL\026\030\027\177lbcmn^ef\203\204\200hgij\210"
	.ascii	"\201U]YZS\340\341\342\343\344\345\346\347\350d\351\356"
	.balign 4
	.type	_fxp_cat_tbl, @object
	.size	_fxp_cat_tbl, 24
_fxp_cat_tbl:
	.long	_stock_cat_set_mode
	.long	_stock_cat_set_width
	.long	_stock_cat_set_power
	.long	_stock_cat_set_split
	.long	_stock_cat_set_ks
	.long	_stock_cat_tx
	.ident	"GCC: (Built by ckormanyos/real-time-cpp) 13.2.0"
