#ifndef CW_V3_STRINGS_H
#define CW_V3_STRINGS_H

#include <stdint.h>
#include "../fsx_v3_api.h"

enum cw_str_id {
    /* App identity & onboarding */
    CW_STR_APP_TITLE = 0,
    CW_STR_WELCOME_TITLE,
    CW_STR_WELCOME_L1,
    CW_STR_WELCOME_L2,
    CW_STR_WELCOME_L3,
    CW_STR_WELCOME_L4,

    /* TopBar status & telemetry */
    CW_STR_RX,
    CW_STR_ARM,
    CW_STR_TX,
    CW_STR_TX_BANG,
    CW_STR_BADGE_CW_RX,
    CW_STR_BADGE_CW_SEND,
    CW_STR_BADGE_HW_CW_TX,
    CW_STR_BADGE_AF_CW_TX,
    CW_STR_BADGE_RADIO_TX,
    CW_STR_BADGE_HOLD,
    CW_STR_TX_INHIBITED,
    CW_STR_RX_ONLY,
    CW_STR_SETTINGS_BTN,

    /* Waterfall header pills */
    CW_STR_VIEW_DUAL,
    CW_STR_VIEW_RF,
    CW_STR_SNAP,
    CW_STR_GAIN_AUTO,
    CW_STR_CW_FFT,

    /* Channel cards & TX card */
    CW_STR_CH_IDLE,
    CW_STR_TAP_TO_ENTER,
    CW_STR_FOLLOW,
    CW_STR_FIXED,
    CW_STR_ON,
    CW_STR_OFF,

    /* SoftBar dock (6 keys) */
    CW_STR_SK_BACK,
    CW_STR_SK_QSY,
    CW_STR_SK_HOLD,
    CW_STR_SK_RESUME,
    CW_STR_SK_CLEAR,
    CW_STR_SK_SEND,
    CW_STR_SK_STOP_TX,
    CW_STR_SK_SAVE,

    /* Soft keyboard modal */
    CW_STR_KB_TITLE,
    CW_STR_KB_SPACE,
    CW_STR_KB_BKSP,
    CW_STR_KB_CLEAR,
    CW_STR_KB_CANCEL,
    CW_STR_KB_OK,
    CW_STR_KB_SEND,

    /* Radio quick-control modal */
    CW_STR_POP_RADIO_TITLE,
    CW_STR_POP_MODE,
    CW_STR_POP_TX_POWER,
    CW_STR_POP_PWR_DEC,
    CW_STR_POP_PWR_INC,
    CW_STR_POP_IF_WIDTH,
    CW_STR_POP_CLOSE,

    /* UTC clock modal */
    CW_STR_POP_CLOCK_TITLE,
    CW_STR_POP_FINE_SYNC,
    CW_STR_CLK_SRC_RTC,
    CW_STR_CLK_SRC_GPS,
    CW_STR_CLK_SRC_SYNC,
    CW_STR_CLK_SOURCE_LBL,

    /* CW Settings modal */
    CW_STR_SET_TITLE,
    CW_STR_SET_VIEW,
    CW_STR_SET_SPAN,
    CW_STR_SET_SNAP,
    CW_STR_SET_GAIN,
    CW_STR_SET_FILTER,
    CW_STR_SET_APF,
    CW_STR_SET_TX_WPM,
    CW_STR_SET_TX_FOLLOW,
    CW_STR_SET_TX_TONE,
    CW_STR_SET_SCREENSHOT,
    CW_STR_SET_SCREENSHOT_ACT,
    CW_STR_SET_HINT,

    /* Bilingual toasts (matching enum cw_toast_id) */
    CW_STR_TOAST_AF_ONLY,
    CW_STR_TOAST_VIEW_DUAL,
    CW_STR_TOAST_VIEW_RF,
    CW_STR_TOAST_RF_SPAN_PFX,
    CW_STR_TOAST_SNAP_ON,
    CW_STR_TOAST_SNAP_OFF,
    CW_STR_TOAST_FILTER_PFX,
    CW_STR_TOAST_APF_ON,
    CW_STR_TOAST_APF_OFF,
    CW_STR_TOAST_QSY_PFX,
    CW_STR_TOAST_NO_CH,
    CW_STR_TOAST_NO_LINK,
    CW_STR_TOAST_ENTER_MSG,
    CW_STR_TOAST_CW_BUSY,
    CW_STR_TOAST_HW_CW_TX,
    CW_STR_TOAST_AF_CW_TX,
    CW_STR_TOAST_TX_UNAVAIL,
    CW_STR_TOAST_TX_DENIED,
    CW_STR_TOAST_TX_ABORTED,
    CW_STR_TOAST_TX_DONE,
    CW_STR_TOAST_TX_TIMEOUT,
    CW_STR_TOAST_TX_FAULT_SWR,
    CW_STR_TOAST_TX_FAULT,
    CW_STR_TOAST_SAVED_LOG,
    CW_STR_TOAST_NO_TEXT,
    CW_STR_TOAST_SD_ERR,
    CW_STR_TOAST_SCREENSHOT_OK,
    CW_STR_TOAST_SCREENSHOT_ERR,
    CW_STR_TOAST_ZB_NO_SIG,

    CW_STR_COUNT
};

static const char *const CW_STR_ZH[CW_STR_COUNT] = {
    /* App identity & onboarding */
    [CW_STR_APP_TITLE]          = "CW 译码",
    [CW_STR_WELCOME_TITLE]      = "CW 译码器 V3.0",
    [CW_STR_WELCOME_L1]         = "双瀑布 RF+AF | 最多 4 通道译码",
    [CW_STR_WELCOME_L2]         = "点击射频瀑布快速调谐 | 跨度 5k-100k",
    [CW_STR_WELCOME_L3]         = "副旋钮切换焦点 | 按下确认操作",
    [CW_STR_WELCOME_L4]         = "点击下方发报框输入摩尔斯报文",

    /* TopBar status & telemetry */
    [CW_STR_RX]                 = "接收",
    [CW_STR_ARM]                = "待发",
    [CW_STR_TX]                 = "发射",
    [CW_STR_TX_BANG]            = "发射!",
    [CW_STR_BADGE_CW_RX]        = "CW 接收",
    [CW_STR_BADGE_CW_SEND]      = "准备发射",
    [CW_STR_BADGE_HW_CW_TX]     = "硬件发报",
    [CW_STR_BADGE_AF_CW_TX]     = "音频发报",
    [CW_STR_BADGE_RADIO_TX]     = "电台发射",
    [CW_STR_BADGE_HOLD]         = "暂停",
    [CW_STR_TX_INHIBITED]       = "禁止发射",
    [CW_STR_RX_ONLY]            = "只读模式",
    [CW_STR_SETTINGS_BTN]       = "设置",

    /* Waterfall header pills */
    [CW_STR_VIEW_DUAL]          = "双图",
    [CW_STR_VIEW_RF]            = "射频",
    [CW_STR_SNAP]               = "吸附",
    [CW_STR_GAIN_AUTO]          = "自动",
    [CW_STR_CW_FFT]             = "音频瀑布",

    /* Channel cards & TX card */
    [CW_STR_CH_IDLE]            = "空闲",
    [CW_STR_TAP_TO_ENTER]       = "点击输入发报内容",
    [CW_STR_FOLLOW]             = "跟随",
    [CW_STR_FIXED]              = "固定",
    [CW_STR_ON]                 = "开",
    [CW_STR_OFF]                = "关",

    /* SoftBar dock (6 keys) */
    [CW_STR_SK_BACK]            = "返回",
    [CW_STR_SK_QSY]             = "调谐",
    [CW_STR_SK_HOLD]            = "暂停",
    [CW_STR_SK_RESUME]          = "继续",
    [CW_STR_SK_CLEAR]           = "清空",
    [CW_STR_SK_SEND]            = "发射",
    [CW_STR_SK_STOP_TX]         = "停止发射",
    [CW_STR_SK_SAVE]            = "保存日志",

    /* Soft keyboard modal */
    [CW_STR_KB_TITLE]           = "CW 发报文本（最多 44 字符）",
    [CW_STR_KB_SPACE]           = "空格",
    [CW_STR_KB_BKSP]            = "退格",
    [CW_STR_KB_CLEAR]           = "清空",
    [CW_STR_KB_CANCEL]          = "取消",
    [CW_STR_KB_OK]              = "确定",
    [CW_STR_KB_SEND]            = "发射",

    /* Radio quick-control modal */
    [CW_STR_POP_RADIO_TITLE]    = "电台快捷控制",
    [CW_STR_POP_MODE]           = "工作模式",
    [CW_STR_POP_TX_POWER]       = "发射功率",
    [CW_STR_POP_PWR_DEC]        = "- 功率",
    [CW_STR_POP_PWR_INC]        = "+ 功率",
    [CW_STR_POP_IF_WIDTH]       = "中频带宽",
    [CW_STR_POP_CLOSE]          = "关闭",

    /* UTC clock modal */
    [CW_STR_POP_CLOCK_TITLE]    = "UTC 时钟与微调",
    [CW_STR_POP_FINE_SYNC]      = "UTC 微调同步（±100ms）",
    [CW_STR_CLK_SRC_RTC]        = "本地时钟",
    [CW_STR_CLK_SRC_GPS]        = "卫星授时",
    [CW_STR_CLK_SRC_SYNC]       = "网络同步",
    [CW_STR_CLK_SOURCE_LBL]     = "时钟源",

    /* CW Settings modal */
    [CW_STR_SET_TITLE]          = "CW 译码器设置",
    [CW_STR_SET_VIEW]           = "瀑布图模式",
    [CW_STR_SET_SPAN]           = "射频跨度",
    [CW_STR_SET_SNAP]           = "峰值吸附",
    [CW_STR_SET_GAIN]           = "瀑布图增益",
    [CW_STR_SET_FILTER]         = "中频滤波器",
    [CW_STR_SET_APF]            = "音频峰值滤波 APF",
    [CW_STR_SET_TX_WPM]         = "发报码速",
    [CW_STR_SET_TX_FOLLOW]      = "发报音调跟随",
    [CW_STR_SET_TX_TONE]        = "发报音调频率",
    [CW_STR_SET_SCREENSHOT]     = "屏幕截图",
    [CW_STR_SET_SCREENSHOT_ACT] = "立即截图",
    [CW_STR_SET_HINT]           = "点击条目切换或调整 | 按 BACK 关闭",

    /* Bilingual toasts */
    [CW_STR_TOAST_AF_ONLY]      = "仅音频（无射频频谱）",
    [CW_STR_TOAST_VIEW_DUAL]    = "视图：双瀑布 RF+AF",
    [CW_STR_TOAST_VIEW_RF]      = "视图：全宽射频频谱",
    [CW_STR_TOAST_RF_SPAN_PFX]  = "射频跨度 ",
    [CW_STR_TOAST_SNAP_ON]      = "峰值吸附：开",
    [CW_STR_TOAST_SNAP_OFF]     = "峰值吸附：关",
    [CW_STR_TOAST_FILTER_PFX]   = "中频带宽 ",
    [CW_STR_TOAST_APF_ON]       = "音频峰值滤波：开",
    [CW_STR_TOAST_APF_OFF]      = "音频峰值滤波：关",
    [CW_STR_TOAST_QSY_PFX]      = "已调谐 ",
    [CW_STR_TOAST_NO_CH]        = "请先选择有效通道",
    [CW_STR_TOAST_NO_LINK]      = "主机链路未就绪（只读）",
    [CW_STR_TOAST_ENTER_MSG]    = "请先输入发报内容",
    [CW_STR_TOAST_CW_BUSY]      = "硬件发报忙",
    [CW_STR_TOAST_HW_CW_TX]     = "硬件键控发报中",
    [CW_STR_TOAST_AF_CW_TX]     = "音频发报中",
    [CW_STR_TOAST_TX_UNAVAIL]   = "当前模式不支持发射",
    [CW_STR_TOAST_TX_DENIED]    = "发射请求被拒绝",
    [CW_STR_TOAST_TX_ABORTED]   = "发报已中止",
    [CW_STR_TOAST_TX_DONE]      = "发报完成",
    [CW_STR_TOAST_TX_TIMEOUT]   = "发报超时",
    [CW_STR_TOAST_TX_FAULT_SWR] = "发射故障：驻波过高",
    [CW_STR_TOAST_TX_FAULT]     = "发射故障",
    [CW_STR_TOAST_SAVED_LOG]    = "已保存至 CW_LOG.TXT",
    [CW_STR_TOAST_NO_TEXT]      = "当前无译码文本",
    [CW_STR_TOAST_SD_ERR]       = "SD 卡写入错误",
    [CW_STR_TOAST_SCREENSHOT_OK]  = "已请求保存截图",
    [CW_STR_TOAST_SCREENSHOT_ERR] = "截图请求失败",
    [CW_STR_TOAST_ZB_NO_SIG]    = "未检测到零拍信号",
};

static const char *const CW_STR_EN[CW_STR_COUNT] = {
    /* App identity & onboarding */
    [CW_STR_APP_TITLE]          = "CW SKIMMER",
    [CW_STR_WELCOME_TITLE]      = "CW SKIMMER V3.0",
    [CW_STR_WELCOME_L1]         = "DUAL RF+AF | 4-CH CW DECODE",
    [CW_STR_WELCOME_L2]         = "TAP RF TO QSY | SPAN: 5k-100k",
    [CW_STR_WELCOME_L3]         = "SUB DIAL: SELECT | PRESS: CLICK",
    [CW_STR_WELCOME_L4]         = "TAP TX BOX BELOW TO ENTER CW TX",

    /* TopBar status & telemetry */
    [CW_STR_RX]                 = "RX",
    [CW_STR_ARM]                = "ARM",
    [CW_STR_TX]                 = "TX",
    [CW_STR_TX_BANG]            = "TX!",
    [CW_STR_BADGE_CW_RX]        = "CW RX",
    [CW_STR_BADGE_CW_SEND]      = "CW SEND",
    [CW_STR_BADGE_HW_CW_TX]     = "HW CW TX",
    [CW_STR_BADGE_AF_CW_TX]     = "AF CW TX",
    [CW_STR_BADGE_RADIO_TX]     = "RADIO TX",
    [CW_STR_BADGE_HOLD]         = "HOLD",
    [CW_STR_TX_INHIBITED]       = "TX INHIBITED",
    [CW_STR_RX_ONLY]            = "RX ONLY",
    [CW_STR_SETTINGS_BTN]       = "SET",

    /* Waterfall header pills */
    [CW_STR_VIEW_DUAL]          = "DUAL",
    [CW_STR_VIEW_RF]            = "RF",
    [CW_STR_SNAP]               = "SNAP",
    [CW_STR_GAIN_AUTO]          = "AUTO",
    [CW_STR_CW_FFT]             = "CW FFT",

    /* Channel cards & TX card */
    [CW_STR_CH_IDLE]            = "IDLE",
    [CW_STR_TAP_TO_ENTER]       = "TAP TO ENTER CW TX",
    [CW_STR_FOLLOW]             = "TRK",
    [CW_STR_FIXED]              = "FIX",
    [CW_STR_ON]                 = "ON",
    [CW_STR_OFF]                = "OFF",

    /* SoftBar dock (6 keys) */
    [CW_STR_SK_BACK]            = "BACK",
    [CW_STR_SK_QSY]             = "QSY",
    [CW_STR_SK_HOLD]            = "HOLD",
    [CW_STR_SK_RESUME]          = "RESUME",
    [CW_STR_SK_CLEAR]           = "CLEAR",
    [CW_STR_SK_SEND]            = "SEND",
    [CW_STR_SK_STOP_TX]         = "STOP TX",
    [CW_STR_SK_SAVE]            = "SAVE TXT",

    /* Soft keyboard modal */
    [CW_STR_KB_TITLE]           = "CW TX TEXT (MAX 44)",
    [CW_STR_KB_SPACE]           = "SPACE",
    [CW_STR_KB_BKSP]            = "BKSP",
    [CW_STR_KB_CLEAR]           = "CLEAR",
    [CW_STR_KB_CANCEL]          = "CANCEL",
    [CW_STR_KB_OK]              = "OK",
    [CW_STR_KB_SEND]            = "SEND",

    /* Radio quick-control modal */
    [CW_STR_POP_RADIO_TITLE]    = "RADIO QUICK CONTROL",
    [CW_STR_POP_MODE]           = "MODE",
    [CW_STR_POP_TX_POWER]       = "TX POWER",
    [CW_STR_POP_PWR_DEC]        = "- PWR",
    [CW_STR_POP_PWR_INC]        = "+ PWR",
    [CW_STR_POP_IF_WIDTH]       = "IF FILTER WIDTH",
    [CW_STR_POP_CLOSE]          = "CLOSE",

    /* UTC clock modal */
    [CW_STR_POP_CLOCK_TITLE]    = "UTC CLOCK & SYNC",
    [CW_STR_POP_FINE_SYNC]      = "FINE UTC SYNC (+/-100ms)",
    [CW_STR_CLK_SRC_RTC]        = "RTC",
    [CW_STR_CLK_SRC_GPS]        = "GPS",
    [CW_STR_CLK_SRC_SYNC]       = "SYNC",
    [CW_STR_CLK_SOURCE_LBL]     = "SOURCE",

    /* CW Settings modal */
    [CW_STR_SET_TITLE]          = "CW SKIMMER SETTINGS",
    [CW_STR_SET_VIEW]           = "Waterfall View",
    [CW_STR_SET_SPAN]           = "RF Span",
    [CW_STR_SET_SNAP]           = "Peak Snap",
    [CW_STR_SET_GAIN]           = "Display Gain",
    [CW_STR_SET_FILTER]         = "IF Filter Width",
    [CW_STR_SET_APF]            = "Audio Peak Filter",
    [CW_STR_SET_TX_WPM]         = "TX Keying Speed",
    [CW_STR_SET_TX_FOLLOW]      = "TX Tone Follow CH",
    [CW_STR_SET_TX_TONE]        = "TX Tone Pitch",
    [CW_STR_SET_SCREENSHOT]     = "Screenshot",
    [CW_STR_SET_SCREENSHOT_ACT] = "CAPTURE",
    [CW_STR_SET_HINT]           = "Tap item to adjust | Press BACK to close",

    /* Bilingual toasts */
    [CW_STR_TOAST_AF_ONLY]      = "AF ONLY (NO SCOPE)",
    [CW_STR_TOAST_VIEW_DUAL]    = "VIEW: DUAL RF+AF",
    [CW_STR_TOAST_VIEW_RF]      = "VIEW: RF SCOPE",
    [CW_STR_TOAST_RF_SPAN_PFX]  = "RF SPAN ",
    [CW_STR_TOAST_SNAP_ON]      = "PEAK SNAP ON",
    [CW_STR_TOAST_SNAP_OFF]     = "PEAK SNAP OFF",
    [CW_STR_TOAST_FILTER_PFX]   = "IF BW ",
    [CW_STR_TOAST_APF_ON]       = "APF ON",
    [CW_STR_TOAST_APF_OFF]      = "APF OFF",
    [CW_STR_TOAST_QSY_PFX]      = "QSY ",
    [CW_STR_TOAST_NO_CH]        = "NO ACTIVE CH",
    [CW_STR_TOAST_NO_LINK]      = "MAIN OFFLINE (RX ONLY)",
    [CW_STR_TOAST_ENTER_MSG]    = "ENTER CW MESSAGE",
    [CW_STR_TOAST_CW_BUSY]      = "CW BUSY",
    [CW_STR_TOAST_HW_CW_TX]     = "HW CW TX",
    [CW_STR_TOAST_AF_CW_TX]     = "CW AUDIO TX",
    [CW_STR_TOAST_TX_UNAVAIL]   = "TX UNAVAILABLE",
    [CW_STR_TOAST_TX_DENIED]    = "TX DENIED",
    [CW_STR_TOAST_TX_ABORTED]   = "CW TX ABORTED",
    [CW_STR_TOAST_TX_DONE]      = "CW TX DONE",
    [CW_STR_TOAST_TX_TIMEOUT]   = "CW TX TIMEOUT",
    [CW_STR_TOAST_TX_FAULT_SWR] = "TX FAULT: HIGH SWR",
    [CW_STR_TOAST_TX_FAULT]     = "TX FAULT",
    [CW_STR_TOAST_SAVED_LOG]    = "SAVED CW_LOG.TXT",
    [CW_STR_TOAST_NO_TEXT]      = "NO DECODED TEXT",
    [CW_STR_TOAST_SD_ERR]       = "SD WRITE ERROR",
    [CW_STR_TOAST_SCREENSHOT_OK]  = "SCREENSHOT REQUESTED",
    [CW_STR_TOAST_SCREENSHOT_ERR] = "SCREENSHOT FAILED",
    [CW_STR_TOAST_ZB_NO_SIG]    = "NO ZERO-BEAT SIGNAL",
};

static inline const char *cw_str(uint32_t lang, uint32_t id)
{
    if (id >= (uint32_t)CW_STR_COUNT)
        return "";
    return (lang == FSX_V3_LANG_ZH) ? CW_STR_ZH[id] : CW_STR_EN[id];
}

#endif /* CW_V3_STRINGS_H */
