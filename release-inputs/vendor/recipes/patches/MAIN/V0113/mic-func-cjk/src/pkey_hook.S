; MIC P1..P4 值 22..24 的分派钩子（MAIN V0113，C2 0xFFF69010，90 B）。
;
; 唯一调用点 0xFFEED0DA 的 bsr.a 改为指向本函数。手咪 P1..P4 是键码 859..862，
; 事件经 0xFFEED090 → 0xFFF02E41 → 0xFFF02918 → 0xFFF03F88 → 0xFFF040A2 取键码后分派；
; 0xFFF040A2 的上界是 21，值 22..24 返回 0xFFFF 使 0xFFF02918 立即返回，这就是旧补丁
; 在实机上 P 键无反应的原因。本钩子在调用 0xFFF02E41 之前读存储值，只接管 22..24。
; 证据：modules/MAIN/V0113/topics/mic-func/REPORT.md §20。
;
; 入口 r1 = 键码（835..862），r2 = 0 点按（松手时派发）/ 1 长按（按住超过定时器）。
; r0 必须原样交还；调用点 0xFFEED0DE 起不再使用 r1/r2，r14 在调用者内是暂存。
;
; 用 rx-elf-as 汇编时以 HOOK_BASE 为基址计算 bsr.a 的 24 位位移；
; 构建脚本按本文件汇编出的字节写入，测试重新汇编后逐字节比对。

	.text
	.set	HOOK_BASE, 0xFFF69010
	.set	D_FUNC, 0xFFEFDF89 - HOOK_BASE
	.set	D_ORIG, 0xFFF02E41 - HOOK_BASE

	.global	mic_pkey_hook
mic_pkey_hook:
	sub	#8, r0
	mov.w	r1, 4[r0]		; 键码
	mov.b	r2, 3[r0]		; 0 点按 / 1 长按
	movu.w	4[r0], r1
	cmp	#859, r1
	bltu	.Lorig			; 859..862 以外原样回调
	cmp	#863, r1
	bgeu	.Lorig
	mov.l	#0x4B1B-859, r14	; P1 存储字节 = 0x4B1B + (码-859)，与 0xFFEFFE25 同址
	add	r1, r14
	movu.b	[r14], r1
	cmp	#22, r1
	beq	.Lv22
	cmp	#23, r1
	beq	.Lv23
	cmp	#24, r1
	beq	.Lv24
	bra	.Lorig
.Lv22:					; 22 短按上一次：只在点按生效
	movu.b	3[r0], r2
	cmp	#0, r2
	bne	.Lorig
	mov.l	#0, r1
	bra	.Lfunc
.Lv23:					; 23 短按菜单：只在点按生效
	movu.b	3[r0], r2
	cmp	#0, r2
	bne	.Lorig
	bra	.Lfunc1
.Lv24:					; 24 长按菜单：只在长按生效
	movu.b	3[r0], r2
	cmp	#1, r2
	bne	.Lorig
.Lfunc1:
	mov.l	#1, r1
	bra	.Lfunc
.Lfunc:
	add	#8, r0
	bsr.a	D_FUNC			; 面板 FUNC 处理函数 0xFFEFDF89（r1 = 0 松手 / 1 长按）
	rts
.Lorig:
	movu.w	4[r0], r1
	movu.b	3[r0], r2
	add	#8, r0
	bsr.a	D_ORIG			; 原分派 0xFFF02E41
	rts
