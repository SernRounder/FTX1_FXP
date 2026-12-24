#ifndef FTX1_FXP_LINK_H
#define FTX1_FXP_LINK_H

/*
 * Shared MAIN (RX651 V01-13) <-> DISPLAY (RZ/A1H V01-10) link protocol for FSX V3.0.1.
 * Follows the exact framing & checksum invariant as FTX-1 0xE8 / 0x20/0x60/0x62 frames.
 */
enum {
    FXP_LINK_COMMAND         = 0xe8u,
    FXP_LINK_MAGIC_B2        = 0xf8u,
    FXP_LINK_BYTES           = 9u,

    /* DISPLAY -> MAIN 0xE8 subcommands when pkt[2] == FXP_LINK_MAGIC_B2 */
    FXP_OP_TX_STOP           = 0x00u,
    FXP_OP_TX_START          = 0x01u,
    FXP_OP_MODE_CTRL         = 0x02u, /* arg3: 0=exit, 1=enter, 2=heartbeat, 3=desktop idle; value in pkt[4] */
    FXP_OP_SET_FREQ          = 0x03u, /* Legacy V3.0.0 freq setter */
    FXP_OP_SWR_CTRL          = 0x05u,
    FXP_OP_BEEP              = 0x06u,
    FXP_OP_TX_RENEW          = 0x07u, /* Refresh TX lease ticks without re-keying */
    FXP_OP_CW_CTRL           = 0x0bu, /* Legacy CW buffer: TEXT_CHUNK=2, TEXT_FLUSH=3, ABORT=4 */
    FXP_OP_CAT_REQ           = 0x0cu, /* Unified ASCII CAT RPC (0x0C avoids legacy 0x10..0x15) */

    /* Legacy 6-byte ASCII CAT setter opcodes (0x10..0x15), kept for backward compatibility:
     * pkt[3..8] carries up to 6 ASCII CAT chars; MAIN appends ";\0". */
    FXP_OP_SET_MODE          = 0x10u, /* "MD0X;\0" / "MD1X;\0" */
    FXP_OP_SET_FILTER        = 0x11u, /* "SH00xx" ("01".."23") */
    FXP_OP_SET_TX_POWER      = 0x12u, /* "PC1xxx" / "PC2xxx" */
    FXP_OP_SET_SPLIT         = 0x13u, /* "FT1;\0\0" / "FT0;\0\0" */
    FXP_OP_CW_WPM            = 0x14u, /* "KS0xx;" */
    FXP_OP_CW_KEY            = 0x15u, /* "TX1;\0\0" / "TX0;\0\0" */
    FXP_OP_BRIDGE_CTL        = 0x16u, /* W21 HRI Z <-> E9 bridge control */

    /* FXP_OP_BRIDGE_CTL arg3 sub-operations */
    FXP_BRIDGE_CTL_OFF       = 0u,
    FXP_BRIDGE_CTL_ON        = 1u,
    FXP_BRIDGE_CTL_HEARTBEAT = 2u,
    FXP_BRIDGE_CTL_CREDIT    = 3u,

    FXP_BRIDGE_E9_CMD        = 0xE9u,
    FXP_BRIDGE_RAW_MAX       = 266u,
    FXP_BRIDGE_LINK_BYTES    = 270u,
    FXP_BRIDGE_ERR_CLOSED    = 1u,
    FXP_BRIDGE_ERR_BUSY      = 2u,
    FXP_BRIDGE_ERR_TOO_LARGE = 3u,
    FXP_BRIDGE_ERR_RAM_CORRUPT = 5u,

    /* FXP_OP_CW_CTRL arg3 sub-operations */
    FXP_CW_SUB_TEXT_CHUNK    = 2u,    /* 1..4 ASCII chars in pkt[4..7], zero-padded */
    FXP_CW_SUB_TEXT_FLUSH    = 3u,    /* send KM1..; + KY01; */
    FXP_CW_SUB_ABORT         = 4u,    /* send KY00; + TX0; */

    /* Unified ASCII CAT RPC (all 105 stock primary CAT commands incl. EX menus).
     * DISPLAY -> MAIN: FXP_OP_CAT_REQ (0x0C) carries up to 5 ASCII bytes in pkt[4..8];
     * pkt[3] = flags | seq. MAIN -> DISPLAY replies on the stock 35-byte 0x43
     * slot (payload 33 + checksum) identified by a 2-byte magic. */
    FXP_CAT_FLAG_FIRST       = 0x80u, /* pkt[3]: first chunk of a new command */
    FXP_CAT_FLAG_EXEC        = 0x40u, /* pkt[3]: final chunk, execute now */
    FXP_CAT_FLAG_WANT_RESP   = 0x20u, /* pkt[3]: reply with a 0x43 response */
    FXP_CAT_SEQ_MASK         = 0x1Fu, /* pkt[3] bits[4:0]: 0..30, 31 = P0 abort */
    FXP_CAT_SEQ_ABORT        = 0x1Fu, /* Reserved P0 sequence for "KY00;" / "TX0;" */
    FXP_CAT_CHUNK_BYTES      = 5u,
    FXP_CAT_MAX_REQ          = 55u,   /* Max ASCII request length incl. ';' */

    /* MAIN -> DISPLAY CAT response frame (0x43, total 35 bytes) */
    FXP_CAT_RESP_CMD         = 0x43u,
    FXP_CAT_RESP_BYTES       = 35u,   /* opcode(1) + payload(33) + checksum(1) */
    FXP_CAT_RESP_MAGIC0      = 0xF8u,
    FXP_CAT_RESP_MAGIC1      = 0xCAu,
    FXP_CAT_RESP_CHUNK_MAX   = 29u,   /* ASCII bytes per response frame */
    FXP_CAT_MAX_RESP         = 60u,   /* Max ASCII response buffered on MAIN */
    FXP_CAT_RFLAG_ERR        = 0x80u,
    FXP_CAT_RFLAG_MORE       = 0x40u,
    FXP_CAT_RLEN_MASK        = 0x3Fu,

    FXP_LINK_LEASE_OFFSET    = 8u,
    FXP_LINK_MAX_LEASE_S     = 180u,

    /* MAIN -> DISPLAY status piggyback byte offsets inside 0x20 / 0x60 / 0x62.
     * Offset 34 is actively overwritten by MAIN stock code (0xffedad91); only
     * offsets 9, 32, and 33 are reserved zero in stock firmware. */
    FXP_LINK_STATUS_OFFSET     = 9u,
    FXP_LINK_POWER_OFFSET      = 32u,
    FXP_LINK_MODE_FLAGS_OFFSET = 33u,

    /* Byte 32 telemetry multiplex encoding:
     *   0..100     : TX power setting (Field 0..10W in 0.1W steps or SPA-1 watts)
     *   101..126   : Live TX PO meter (26 levels -> 0..255 fallback when stock meter != PO)
     *   bit 7 == 1 : telemetry channel bits[6:5], 5-bit scaled value bits[4:0] (0..31) */
    FXP_TELEM_PO_BASE        = 101u,
    FXP_TELEM_PO_MAX         = 126u,
    FXP_TELEM_EXT_BIT        = 0x80u,
    FXP_TELEM_CH_SHIFT       = 5u,
    FXP_TELEM_CH_MASK        = 0x03u,
    FXP_TELEM_VAL_MASK       = 0x1Fu,
    FXP_TELEM_CH_ALC         = 0u, /* val5 * 100 / 31 -> alc_percent */
    FXP_TELEM_CH_SWR         = 1u, /* 100 + val5 * 15 -> swr_x100 (1.00..5.65) */
    FXP_TELEM_CH_CW_WPM      = 2u, /* val5 * 2 -> cw_wpm (0..62) */
    FXP_TELEM_CH_VDD         = 3u, /* 70 + val5 * 3 -> vdd_deci_volts (7.0V..16.3V) */

    FXP_LINK_SPA             = 1u,
    FXP_LINK_MODE_TAG        = 0x80u,
    FXP_LINK_MODE_REVISION   = 0x78u,
    FXP_LINK_MODE_STEP       = 8u,
    FXP_LINK_MODE_SHIFT      = 1u,
    FXP_LINK_MODE_MASK       = (3u << FXP_LINK_MODE_SHIFT),
    FXP_LINK_MODE_NONE       = 0u,
    FXP_LINK_MODE_FXP        = (1u << FXP_LINK_MODE_SHIFT),
    FXP_LINK_MODE_PRECHECK   = (3u << FXP_LINK_MODE_SHIFT),
    FXP_LINK_BRIDGE_RAM_FAULT = 0x01u,

    FXP_LINK_STATUS_MASK     = 0xc0u,
    FXP_LINK_STATUS_TAG      = 0x80u,
    FXP_LINK_DIAG_PTT        = 0x40u,
    FXP_LINK_DIAG_RF         = 0xc0u,
    FXP_LINK_HEARTBEAT       = 0x20u,
    FXP_LINK_TOKEN_SHIFT     = 2u,
    FXP_LINK_TOKEN_MASK      = 0x07u,
    FXP_LINK_RF_STATE_MASK   = 0x03u,
    FXP_LINK_STATE_SHIFT     = 4u,
    FXP_LINK_STATE_MASK      = 0x01u,

    FXP_LINK_IDLE            = 0u,
    FXP_LINK_KEYED           = 1u,
    FXP_LINK_PENDING         = 2u,
    FXP_LINK_BUSY            = 3u,

    /* Single custom FUNC menu button ID for PLUGINS */
    FXP_CUSTOM_KEY_ID        = 0xeeu,
};

static inline int fxp_link_status_frame(unsigned type, unsigned length)
{
    return (type == 0x20u && length == 0x13cu) ||
           (type == 0x60u && length == 0x14du) ||
           (type == 0x62u && length == 0x23bu);
}

static inline void fxp_link_restore_status(unsigned char *packet, unsigned length)
{
    packet[length - 1u] = (unsigned char)(packet[length - 1u] - (
        packet[FXP_LINK_STATUS_OFFSET] +
        packet[FXP_LINK_POWER_OFFSET] +
        packet[FXP_LINK_MODE_FLAGS_OFFSET]));
    packet[FXP_LINK_STATUS_OFFSET] = 0u;
    packet[FXP_LINK_POWER_OFFSET] = 0u;
    packet[FXP_LINK_MODE_FLAGS_OFFSET] = 0u;
}

#endif
