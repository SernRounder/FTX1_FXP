#ifndef SYSINFO_STRINGS_H
#define SYSINFO_STRINGS_H

#include <stdint.h>
#include "fsx_api.h"

static const char *const sysinfo_strings_zh[] = {
    "松开", "按下", "长按", "未知", "2.内存", "3.系统", "4.外设", "5.电台", "6.键/钮", "7.SD测速",
    "系统信息与硬件测试 (只读)", "返回", "退出(重启)", "页 ", "/7 | 运行:", "t) | 金丝雀:", "完好", "损坏!", " | 绝不写外设寄存器",
    "CPU 架构与识别寄存器 (只读 CP15 mrc / VFP vmrs)", "VFP状态: ", ") | 来源: api->vfp_fpsid & vmrs fpsid/mvfr0/mvfr1", "OFF (未开启, 跳过 vmrs)",
    "缓存配置 [只读 CP15 mrc，未写 CSSELR]", "I+D分立", "统一", "仅I", "仅D", "无", " [p15,2,c0,c0,0] -> 当前选择: L", "路 x ", "组 x ",
    "PMU 周期计数与主频估测 [api->pmccntr_read + delay_ticks(10)]", "PMCCNTR当前 = 0x", "10t(100ms)增量=", "估算CPU主频 = ", " MHz (按PMCR.D=", "未计数 (dt=0)", "重测主频",
    "FSX 内存池区域、私有栈与金丝雀 [get_fsx_mem_info / pool_avail / check_canary]", "私有栈: 基址=0x", "  大小=", "B  高水位=", "总池占用=", "B  可用=", "B  图标=", "个  金丝雀=", "完好(1)", "损坏(0)",
    "区域名称", "基址", "大小", "缓存", "用途与当前状态", "B0 插件/离屏", "B1 图标/字库", "B1 私有栈", "FB2 (GR0底)", "WB是", "SO否",
    "FXA<=18K, B0离屏0x", " 可用", "FXA>18K: 查找≥768KB缓存区/Pool", "图标192K(", "个) + FONT.FXF 112K", "Pool seg[0] (总池已用 ", "FSX/FAT/FXA 栈 (HW=", "Pool seg[1] + 0x609FFFF0 金丝雀", "Pool seg[2] / 音频采集可用", "无显示缓冲时安全退出", "原厂GR0底层 (只读保护，禁写)", "来源: get_fsx_mem_info / pool_avail / check_canary / get_offscreen_fb / get_gr2_back_fb", "  B0离屏=0x", "  实际离屏=0x",
    "当前任务ID=", " [0x608BFE10]  活跃TCB=", "/64  运行=", "Boot串 [0x606BF477]: ", "更新串 [0x604446B0]: ", "DISP槽[0x608BF7C8]=", "直启", "有效 len=", "空(0x", "空", "MAIN版本: 不可得（见菜单 SOFT VERSION） | DISP NOR槽头仅含magic/len/~crc", "名称", "TCB地址", "栈底 (+大小)", "入口地址",
    "只读扫描 0x608BF828[0..63] (非固定步长) | 页 ", " (共", "项)", "上一页", "下一页", "SD挂载 [sd_is_mounted / 0x607C0078]: ", "已挂载", "未挂载", "  |  剩余空间: 不可得 (MiSPO FAT无此接口)", "触摸 [get_touch_diag]: ", "有效", "空闲", "  校准坐标=(", ")  原始=(", "最近按键码 [pop_key_event / 0x607C01DE]: ", "  实时槽=[", "VDC50 三层只读寄存器摘要 (绝不写任何外设寄存器)", "层 (基址)", "  使能=", "显示开关(AB1)=", "色键(AB7.0)=", "色键色=0x", "影子指针: GR1[0x60939E80]=0x",
    "电台解析状态 [get_radio_state] valid=", "  状态=", "  消息数=", "  MHz  模式=", ")  S表=", "原始状态页源: 0x608AE9E0 (SNAPSHOT 0x313B) / 0x60935BB4 (RADIO_INIT 0x13AB)", "十六进制视图 0x", " (页 ", "切换源",
    "5路旋钮实时监测 [api->poll_encoder(0..4) <- 0x60414EB0]", "旋钮名称", "累计值", "最近增量", "事件次数", "方向指示", "按键事件历史 [pop_key_event <- 0x604128B0]  实时槽0x607C01DE=[", "暂无按键事件 (请按任意按键或旋转旋钮，0=松开 / 1=按下 / 2=长按)", "注: 电源键0x031F由系统监听; 其余按键均被FSX安全拦截记录", "清零",
    "1 MiB 顺序写", "1 MiB 顺序读", "4 MiB 顺序写", "4 MiB 顺序读", "SD 顺序读写基准 (1 MiB & 4 MiB)  文件: I:\\FTX-1\\APP\\SDBENCH.TMP", "SD状态=", "  [sd_is_mounted] | 基准时钟= ", "状态: ", "开始 1M+4M 测速", "测试项目", "传输字节", "耗时 (ms)", "速度 (MB/s)", "校验 / 状态", "未运行", "日志 [I:\\FTX-1\\APP\\SDBENCH.LOG]: ", "块大小=", " B (pool_alloc) | 校验: 32位伪随机递增匹配 | 来源: sd_fopen/fread/fwrite/fclose",
    "正在执行 1 MiB 顺序写...", "正在执行 1 MiB 顺序读...", "正在执行 4 MiB 顺序写...", "正在执行 4 MiB 顺序读...", "等待", "SD 未挂载，无法测速", "未写 (SD未挂载)", "内存池不足，无法分配块缓冲", "运行中", "打开失败", "打开 SDBENCH.TMP 失败", "同时打开的文件过多", "文件过多", "写入失败", "读取失败", "SD 写入失败或空间不足", "SD 读取不完整", "校验失败", "完成", "校验OK", "打开 SDBENCH.LOG 失败", "已写入 ", "写入 SDBENCH.LOG 失败", "基准完成", "就绪 (点击开始 1M+4M 测速)", "未写", "区域 ", "单层 GR2 绘制目标", "平台公布的可用区域", "属性", " B  高水位=", " B  可用=", " B  图标=", "  金丝雀=", "  显示开关(AB1)=", "  色键(AB7.0)=", "  色键色=0x", " MHz  模式=", " [sd_is_mounted] | 基准时钟= ", "系统信息"
};

static const char *const sysinfo_strings_en[] = {
    "Released", "Pressed", "Long press", "Unknown", "2.Memory", "3.System", "4.Peripherals", "5.Radio", "6.Keys/Dials", "7.SD benchmark",
    "System information and hardware tests (read-only)", "Back", "Exit (reboot)", "Page ", "/7 | Runtime:", "ticks) | Canary:", "OK", "DAMAGED!", " | Peripheral registers are never written",
    "CPU architecture and identification registers (read-only CP15 mrc / VFP vmrs)", "VFP status: ", ") | Source: api->vfp_fpsid & vmrs fpsid/mvfr0/mvfr1", "OFF (disabled; vmrs skipped)",
    "Cache configuration (read-only CP15 mrc; CSSELR unchanged)", "Separate I+D", "Unified", "I only", "D only", "None", " [p15,2,c0,c0,0] -> Selected: L", "ways x ", "sets x ",
    "PMU cycle counter and clock estimate [api->pmccntr_read + delay_ticks(10)]", "PMCCNTR now = 0x", "10 ticks (100 ms) delta=", "Estimated CPU clock = ", " MHz (PMCR.D=", "Not counted (dt=0)", "Measure again",
    "FSX memory pools, private stack, and canary [get_fsx_mem_info / pool_avail / check_canary]", "Private stack: base=0x", "  size=", "B  high-water=", "Total pool used=", "B  available=", "B  icons=", "  canary=", "OK (1)", "DAMAGED (0)",
    "Region", "Base", "Size", "Cache", "Purpose and current state", "B0 plugin/off-screen", "B1 icons/font", "B1 private stack", "FB2 (GR0 base)", "WB=yes", "SO=no",
    "FXA<=18K, B0 off-screen 0x", " available", "FXA>18K: cacheable area ≥768KB/Pool", "Icons 192K(", ") + FONT.FXF 112K", "Pool seg[0] (pool used ", "FSX/FAT/FXA stack (HW=", "Pool seg[1] + 0x609FFFF0 canary", "Pool seg[2] / audio capture available", "Safe exit if no render buffer", "Stock GR0 base (read-only, do not write)", "Source: get_fsx_mem_info / pool_avail / check_canary / get_offscreen_fb / get_gr2_back_fb", "  B0 off-screen=0x", "  actual off-screen=0x",
    "Current task ID=", " [0x608BFE10]  Active TCB=", "/64  Runtime=", "Boot string [0x606BF477]: ", "Update string [0x604446B0]: ", "DISPLAY slot[0x608BF7C8]=", "Direct boot", "Valid len=", "Empty (0x", "Empty", "MAIN version: unavailable (see SOFT VERSION menu) | DISPLAY slot header has magic/len/~crc only", "Name", "TCB address", "Stack bottom (+size)", "Entry address",
    "Read-only scan 0x608BF828[0..63] (non-fixed stride) | Page ", " (of ", "items)", "Previous", "Next", "SD mount [sd_is_mounted / 0x607C0078]: ", "Mounted", "Not mounted", "  |  Free space: unavailable (MiSPO FAT has no API)", "Touch [get_touch_diag]: ", "Valid", "Idle", "  Calibrated=(", ")  Raw=(", "Recent key code [pop_key_event / 0x607C01DE]: ", "  Live slot=[", "VDC50 three-layer read-only register summary (no peripheral writes)", "Layer (base)", "  Enabled=", "Display switch (AB1)=", "Color key (AB7.0)=", "Color key=0x", "Shadow pointer: GR1[0x60939E80]=0x",
    "Radio parser state [get_radio_state] valid=", "  Status=", "  Messages=", "  MHz  Mode=", ")  S meter=", "Raw status sources: 0x608AE9E0 (SNAPSHOT 0x313B) / 0x60935BB4 (RADIO_INIT 0x13AB)", "Hex view 0x", " (Page ", "Switch source",
    "5-encoder live monitor [api->poll_encoder(0..4) <- 0x60414EB0]", "Encoder", "Total", "Last delta", "Events", "Direction", "Key event history [pop_key_event <- 0x604128B0]  Live slot 0x607C01DE=[", "No key events (press a key or rotate a dial; 0=release / 1=press / 2=long press)", "Note: Power key 0x031F is handled by the system; other keys are recorded and blocked by FSX", "Clear",
    "1 MiB sequential write", "1 MiB sequential read", "4 MiB sequential write", "4 MiB sequential read", "SD sequential I/O benchmark (1 MiB & 4 MiB)  File: I:\\FTX-1\\APP\\SDBENCH.TMP", "SD status=", "  [sd_is_mounted] | Reference clock= ", "Status: ", "Start 1M+4M benchmark", "Test", "Bytes", "Time (ms)", "Speed (MB/s)", "Check / status", "Not run", "Log [I:\\FTX-1\\APP\\SDBENCH.LOG]: ", "Block size=", " B (pool_alloc) | Check: 32-bit pseudorandom sequence match | Source: sd_fopen/fread/fwrite/fclose",
    "Writing 1 MiB sequentially...", "Reading 1 MiB sequentially...", "Writing 4 MiB sequentially...", "Reading 4 MiB sequentially...", "Waiting", "SD not mounted; benchmark unavailable", "Not written (SD not mounted)", "Insufficient pool memory for block buffer", "Running", "Open failed", "Could not open SDBENCH.TMP", "Too many open files", "Too many", "Write failed", "Read failed", "SD write failed or storage full", "Incomplete SD read", "Verification failed", "Complete", "Verified", "Could not open SDBENCH.LOG", "Written ", "Could not write SDBENCH.LOG", "Benchmark complete", "Ready (tap to start 1M+4M benchmark)", "Not written", "Region ", "Single-layer GR2 drawing target", "Platform-exposed available region", "Attributes", " B high-water=", " B available=", " B icons=", "  Canary=", "  Display switch (AB1)=", "  Color key (AB7.0)=", "  Color key=0x", " MHz  Mode=", " [sd_is_mounted] | Reference clock= ", "SYSINFO"
};

typedef char sysinfo_language_tables_must_match[
    (sizeof(sysinfo_strings_zh) / sizeof(sysinfo_strings_zh[0]) ==
     sizeof(sysinfo_strings_en) / sizeof(sysinfo_strings_en[0])) ? 1 : -1];

static uint32_t sysinfo_language = FSX_LANG_EN;

static uint32_t sysinfo_string_equal(const char *a, const char *b)
{
    while (*a != '\0' && *b != '\0') {
        if (*a++ != *b++) return 0u;
    }
    return (*a == '\0' && *b == '\0') ? 1u : 0u;
}

static const char *sysinfo_text(const char *text)
{
    uint32_t count = (uint32_t)(sizeof(sysinfo_strings_zh) / sizeof(sysinfo_strings_zh[0]));
    for (uint32_t i = 0u; i < count; ++i) {
        if (sysinfo_string_equal(text, sysinfo_strings_zh[i]) ||
            sysinfo_string_equal(text, sysinfo_strings_en[i]))
            return sysinfo_language == FSX_LANG_ZH ? sysinfo_strings_zh[i] : sysinfo_strings_en[i];
    }
    return text;
}

#endif /* SYSINFO_STRINGS_H */
