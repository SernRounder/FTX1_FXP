# FSX v3 SDK

此 SDK 用于编写运行在 Yaesu FTX-1 DISPLAY 侧的 FSX v3 应用。它提供 C ABI 头文件、链接布局、FXV3 打包器、应用构建脚本和两个源码示例。

## 文件

- `include/fsx_v3_api.h`：应用接口（当前平台 v3.1.10，ABI `0x0301`，平台版本 `0x0003010A`；仅使用基础能力或 v3.0.1 能力的应用也可设 `--min-platform 0x00030001` 或 `0x00030000`）。
- `impl/fsx_v3_format.h`：应用与模块文件格式定义。
- `ld/app_v3.ld`：B0 应用链接脚本，加载地址 `0x607E8B40`，最大代码与 BSS 区间为 768 KiB。
- `tools/build_app.py`：用 Clang 和 LLD 编译 C 源文件，并打包成 `.ftx1app`。
- `tools/fsx_v3_pack.py`、`tools/elf32.py`：检查 ELF 布局并写入 v3 应用头、元数据和 CRC。
- `template/main.c`：最小双语应用。
- `examples/DEMO3.c`：画布、触摸截图、语言选择和受管 RTOS 任务示例。
- `examples/RADIOPAD.c`：按键、旋钮、调频、接收音频和安全退出的完整示例，说明见 [App 开发指南](../AGENT-APP-GUIDE.md)。
- `include/fsx_app_rt.h`：可选，提供整数除法和内存复制函数。
- `examples/CUBE3D.c`：纯整数定点线框立方体动画示例。

## 构建

需要 Python 3、Clang、LLD 和本机可执行权限。S1 在 Clang 21.1.8、LLD 21.1.8 下整理；其他版本可通过 `--clang` 和 `--ld-lld` 显式指定。

```sh
TMPDIR="$PWD/tmp" python3 sdk/tools/build_app.py sdk/template/main.c \
  --out out/MyApp.ftx1app \
  --name-zh "我的应用" --name-en "My App" \
  --summary-zh "FSX v3 应用模板" --summary-en "FSX v3 app template"
```

脚本拒绝覆盖已有输出。临时对象写入 `TMPDIR`；请将其设在工作区内。能力位默认是第一阶段安全子集（图形、文件、输入、时间、内存、任务、系统、截图、旋钮独占）。应用只能声明实际调用的能力；不要为了消除加载错误而申请发射或电台控制能力。

应用入口为 `int app_main(const fsx_v3_ctx *ctx)`。开始绘图前应检查 ABI、结构大小和所需函数指针；每帧取得画布、完成绘制、调用 `present`，并周期检查退出请求。通过 SDK 构建只验证 ELF 与 FXV3 文件格式，不代表硬件已加载或运行。

### 可选 USB 传输扩展

v3.1.6a 平台可选提供 `FSX_V3_CAP_USB_TRANSPORT` 能力位（bit 20）。应用可调用 `fsx_v3_get_fs_ext(ctx)`，从既有 `ctx->fs.reserved[0]` 获取版本化扩展；此项不改变 ABI `0x0301` 现有偏移。使用前调用 `transport_claim()`，每次读写最多传输 `FSX_V3_TRANSPORT_MAX`（266）字节，并在结束时调用 `transport_release()`。通道认领期间平台不会消费 E9 帧；未申请该能力的应用继续使用原文件 API。

## 接口与兼容

头文件内的结构按 v3 ABI 顺序固定，扩展只通过版本号和 `struct_size` 兼容。文件格式打包器会拒绝未知能力、超过平台版本的最低要求、错误入口地址、超出 B0 区域的代码/BSS，以及不完整的 ELF。`.ftx1app` 由 DISPLAY 固件从 SD 卡加载；MAIN 和 DISPLAY 固件版本必须配套。

示例源码及平台 ABI 由项目维护者提供。构建生成的应用应保留其源代码和所需图标/字体元数据，以便复核对应关系。
