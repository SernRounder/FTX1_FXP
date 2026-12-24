ENTRY(_fxp_main_timer)

_stock_timer_tick         = 0xffea5030;
_stock_beep               = 0xffea65fd;
_stock_playback_jobs      = 0xfff576bd;
_stock_playback_other_jobs = 0xfff576c0;
_stock_e8                 = 0xffed6966;
_stock_tx_power           = 0xffec89f4;
_stock_tx_allowed         = 0xffec7edc;
_stock_select_vfo         = 0xffec6639;
_stock_vfo_mode           = 0xffec670f;
stock_e8_return           = 0xffed60f0;
stock_d2m_e9_cleanup       = 0xffed4ec2;
stock_d2m_e9_non_e9        = 0xfff0e4f8;
stock_20_builder           = 0xffee3fd6;
sq9pd_e9_legacy           = 0xffeb7b28;
_stock_swr_prepare        = 0xffeff418;

/* Stock MAIN CAT engine + DISPLAY-link enqueue (unified ASCII CAT RPC) */
_stock_cat_dispatch       = 0xffea9c5a;
_stock_disp_enqueue       = 0xffed52b9;
_stock_disp_send          = 0xffee44e8;
_stock_hri_usb_send       = 0xfff3da45;
_stock_e9_checksum        = 0xffee4544;
_stock_sci1_tend_ready    = 0xffea6d1e;
stock_m2d_handoff_success_return = 0xffed5252;
stock_hri_ret             = 0xfff48e9d;
stock_hri_nz              = 0xfff48e71;
stock_hri_copy            = 0xfff48e80;
stock_sci1_rx_err         = 0xffea27c4;
stock_sci1_rx_done        = 0xffea27dc;
stock_sci1_rx_f0          = 0xffea26f5;
stock_sci1_rx_e9_legacy   = 0xffeb7b17;
stock_m2d_len_miss        = 0xffed5775;
stock_m2d_len_cmp         = 0xffed577a;
stock_m2d_len_20          = 0xffed5675;
stock_d2m_rxlen_miss      = 0xffed5853;
stock_d2m_rxlen_cmp       = 0xffed5858;
stock_d2m_rxlen_f0        = 0xffed57f7;
stock_d2m_opset_miss      = 0xffed603b;
stock_d2m_opset_done      = 0xffed603e;
stock_d2m_opset_f0        = 0xffed5fe4;
stock_d2m_disp_f0         = 0xffed608e;
_stock_meter_alc          = 0xfff283d5;
_stock_meter_po           = 0xfff283e4;
_stock_meter_po_spa       = 0xfff3f15e;
_stock_meter_swr          = 0xfff2838c;
_stock_meter_swr_spa      = 0xfff3f19e;
_stock_meter_vdd          = 0xfff283b7;
_stock_meter_vdd_spa      = 0xfff3f17e;

/* sq9pd MAIN V01-13 dispatch, SWR & formatter targets */
_sq9pd_key_by_id_fb       = 0xfff0dc56;
_sq9pd_key_by_code_fb     = 0xfff0c816;
_sq9pd_softkey_enable     = 0xfff0e0b8;
_sq9pd_softkey_fmt_e9     = 0xfff0f6ca;
_sq9pd_softkey_fmt_fb     = 0xfff0e2ad;
_sq9pd_swr_can_open       = 0xfff0f556;
_sq9pd_swr_open_tail      = 0xfff0f5de;
_sq9pd_swr_start          = 0xfff84248;
_sq9pd_swr_stop           = 0xfff0d748;
_sq9pd_swr_exit           = 0xfff0e3f4;

MEMORY
{
  CODE (rx)    : ORIGIN = 0xfff87dc2, LENGTH = 0xfff88000 - 0xfff87dc2
  /* C4_CODE starts at 0xFFF7C880 (after mic-func-cjk 0xFFF7C600..0xFFF7C869) */
  C4_CODE (rx) : ORIGIN = 0xfff7c880, LENGTH = 0xfff7d4e4 - 0xfff7c880
  C2_CODE (rx) : ORIGIN = 0xfff68ba0, LENGTH = 0xfff69165 - 0xfff68ba0
}

SECTIONS
{
  .payload : {
    *(.text*)
    *(P P.*)
    . = ALIGN(2);
    *(.payload_tail*)
  } > CODE
  .c2 : {
    *(.c2_text*)
    *(.c2_rodata*)
    *(.rodata*)
    *(C C.*)
    . = ALIGN(4);
    *(.c2_tail*)
    . = ALIGN(4);
  } > C2_CODE
  .c4 : {
    *(.c4_text*)
    *(.c4_rodata*)
    /* Late hook glue must not shift existing C4 call targets in MAIN payload. */
    *(.c4_tail*)
    . = ALIGN(4);
    *(.c4_append*)
    . = ALIGN(4);
  } > C4_CODE
  .unexpected : { *(.data*) *(.bss*) *(COMMON) } > CODE
  ASSERT(SIZEOF(.unexpected) == 0, "MAIN payload has uninitialized storage")
  /DISCARD/ : { *(.comment) *(.note*) }
}
