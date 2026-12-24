#ifndef FSX_STRINGS_H
#define FSX_STRINGS_H

#include <stdint.h>
#include "fsx_api.h"

typedef enum {
    FSX_UI_POWER_RELEASE = 0,
    FSX_UI_POWERING_OFF,
    FSX_UI_REBOOTING,
    FSX_UI_REJECT_PREFIX,
    FSX_UI_ERR_UNKNOWN,
    FSX_UI_ERR_MAGIC,
    FSX_UI_ERR_SD_UNMOUNTED,
    FSX_UI_SD_BUSY,
    FSX_UI_NO_APPS,
    FSX_UI_FILENAME_TOO_LONG,
    FSX_UI_SD_READY,
    FSX_UI_FILE_HEADER_SHORT,
    FSX_UI_FXA_HEADER,
    FSX_UI_READ_INCOMPLETE,
    FSX_UI_CRC_FAILED,
    FSX_UI_PLUGIN_RETURNED,
    FSX_UI_RETURN_RADIO,
    FSX_UI_SD_SHORT,
    FSX_UI_BUILTIN_SHORT,
    FSX_UI_ON,
    FSX_UI_OFF,
    FSX_UI_POOL_K,
    FSX_UI_FPS,
    FSX_UI_REFRESH,
    FSX_UI_EXIT_REBOOT,
    FSX_UI_MAIN,
    FSX_UI_S_METER,
    FSX_UI_TX,
    FSX_UI_RX,
    FSX_UI_PAGE_SINGLE_HELP,
    FSX_UI_PAGE_MULTI_HELP,
    FSX_UI_FONT_AA,
    FSX_UI_FONT_BUILTIN,
    FSX_UI_STACK,
    FSX_UI_STACK_OK,
    FSX_UI_STACK_OVERFLOW,
    FSX_UI_SWAP_SAVING,
    FSX_UI_SWAP_RESTORING,
    FSX_UI_CAPTURE_RECORDING,
    FSX_UI_CAPTURE_SD_MISSING,
    FSX_UI_CAPTURE_DIRECTORY,
    FSX_UI_CAPTURE_SCAN,
    FSX_UI_CAPTURE_FULL,
    FSX_UI_CAPTURE_OPEN,
    FSX_UI_CAPTURE_WRITE,
    FSX_UI_CAPTURED_PREFIX,
    FSX_UI_NO_SWAP,
    FSX_UI_V1_UNSUPPORTED,
    FSX_UI_ABOUT_LABEL,
    FSX_UI_ABOUT_PREVIOUS,
    FSX_UI_ABOUT_NEXT,
    FSX_UI_ABOUT_BACK,
    FSX_UI_ABOUT_LANG_OK,
    FSX_UI_ABOUT_LANG_MISMATCH,
    FSX_UI_ABOUT_LANG_UNKNOWN,
    FSX_UI_ABOUT_HASH_UNAVAILABLE,
    FSX_UI_V2_UNSUPPORTED,
    FSX_UI_SUPPLEMENT_FONT_LIMIT,
    FSX_UI_SUPPLEMENT_FONT_ERR,
    FSX_UI_IGNORED_PREFIX,
    FSX_UI_IGNORED_APP_SUFFIX,
    FSX_UI_IGNORED_APPS_SUFFIX,
    FSX_UI_RAM_PRECHECK_RUNNING,
    FSX_UI_RAM_PRECHECK_PASS,
    FSX_UI_RAM_PRECHECK_FAIL,
    FSX_UI_BRIDGE_RAM_CORRUPT,
    FSX_UI_USB_CHANNEL,
    FSX_UI_BRIDGE_CLOSED,
    FSX_UI_BRIDGE_READY,
    FSX_UI_BRIDGE_BUSY,
    FSX_UI_BRIDGE_ERROR_CODE,
    FSX_UI_COUNT
} fsx_ui_id_t;

static const char *const fsx_ui_strings[2][FSX_UI_COUNT] = {
    {
        "请松开电源键", "正在关机…", "正在重启…", "拒绝 ", "未知",
        "魔数无效", "SD未挂载", "SD 忙，请重试", "未找到应用", "文件名过长",
        "SD 就绪", "文件头不足", "FXA 头校验失败", "读取不完整", "CRC 校验失败",
        "插件已返回", "返回电台", "SD", "内置", "开",
        "关", "K", "FPS", "刷新", "退出(重启)",
        "MAIN ", " S=", " [TX]", " [RX]", " | SUB旋钮选/按启动 | 字体:",
        " | SUB旋钮选/按启动 | FUNC翻页 | 字体:", "AA", "内置", "STK:", "OK",
        "溢出!", "正在保存电台现场", "正在返回电台", "录音中，稍后截图", "截图失败: SD未挂载",
        "截图失败: 目录异常", "截图失败: 编号扫描失败", "截图失败: 编号已满", "截图失败: 打开失败", "截图失败: 写入错误",
        "已截图 ", "无有效SWAP，请用退出(重启)", "v1 应用已不再支持", "关于", "上页",
        "下页", "返回桌面", "一致", "编译与检测不一致，使用检测语言", "语言特征未知，使用英文",
        "不可用", "FXP V2 应用已不支持，请升级到 v3", "补充字库超出 12 KiB 上限", "补充字库挂载失败",
        "已忽略 ", " 个应用", " 个应用", "RAM 预检进行中", "RAM 预检通过",
        "RAM 预检失败", "BRIDGE_RAM_CORRUPT", "USB 文件通道", "关闭", "就绪", "忙", "错误码 "
    },
    {
        "Release the POWER key", "Powering off…", "Restarting…", "Rejected ", "Unknown",
        "Invalid magic", "SD not mounted", "SD busy, retry", "No apps found", "Filename too long",
        "SD ready", "Header too short", "Invalid FXA header", "Incomplete read", "CRC check failed",
        "App returned", "Return to Radio", "SD", "Built-in", "ON",
        "OFF", "K", "FPS", "Refresh", "Exit (Restart)",
        "MAIN ", " S=", " [TX]", " [RX]", " | SUB dial select/press | Font:",
        " | SUB dial/press | FUNC page | Font:", "AA", "Built-in", "STK:", "OK",
        "OVF!", "Saving radio state", "Restoring radio", "Recording; screenshot later", "Capture failed: SD not mounted",
        "Capture failed: directory error", "Capture failed: scan error", "Capture failed: ID limit", "Capture failed: open failed", "Capture failed: write error",
        "Captured ", "No valid SWAP; use Exit (Restart)", "v1 applications are no longer supported", "About", "Previous",
        "Next", "Back to Desktop", "OK", "Compiler and detection differ; detected language selected", "Language marker unknown; using English",
        "Unavailable", "FXP V2 is no longer supported; upgrade to v3", "Supplement font exceeds 12 KiB limit", "Supplement font mount failed",
        "Ignored ", " app", " apps", "RAM precheck running", "RAM precheck passed",
        "RAM precheck failed", "BRIDGE_RAM_CORRUPT", "USB channel", "Closed", "Ready", "Busy", "Error code "
    }
};

static const char *fsx_ui_string(uint32_t language, fsx_ui_id_t id)
{
    uint32_t lang_index = (language == FSX_LANG_ZH) ? 0u : 1u;
    if ((uint32_t)id >= FSX_UI_COUNT)
        return fsx_ui_strings[lang_index][FSX_UI_ERR_UNKNOWN];
    return fsx_ui_strings[lang_index][id];
}

#endif /* FSX_STRINGS_H */
