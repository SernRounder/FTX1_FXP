# FTX-1 FSX USB 文件通道工具 / USB File Channel Tools (v3.1.6l)

本目录提供与 **v3.1.6a** 透明桥（MAIN `HRI Z <-> SCI1 E9`）和 DISPLAY `FSU1` 文件服务通信的本地工具，不依赖任何外部 CDN。

This directory provides offline host tools (zero external CDN dependencies) for the **v3.1.6a** MAIN transparent bridge (`HRI Z <-> SCI1 E9`) and DISPLAY `FSU1` file service.

## 包含文件 / Files

- `webserial.html`: 单文件中英双语 Web Serial 页面（使用 Chrome / Chromium 桌面端打开，或在本地 `http://localhost` 静态托管）。连接时按 `VID 0x26AA`、`PID 0x0030`（`YAESU HRI USB I/F`）过滤串口设备。
- `protocol.py`: `HRI Z` + `FSU1` 帧编解码与客户端路径白名单校验。
- `client.py`: Python 命令行客户端（需 `pyserial`，支持 `--port` 或 `--auto-port` 自动发现 `0x26AA:0x0030`）。
- `validate_webserial.py`: 提取 `webserial.html` 内嵌脚本并校验离线 DOM 钩子与双语资源。

## 使用说明 / Usage

1. 电台进入 **FSX 桌面**后，DISPLAY 自动向 MAIN 发送 `BRIDGE_CTL_ON` 并每 400 ms 发送心跳（无需在菜单单独开启 HRI MODE；退出 FSX、关机或超时 4 s 后桥门自动关闭）。
2. 在安全上下文（`https://`、`http://localhost` 或桌面端本地页面）使用 Chromium 打开 `webserial.html`，点击“连接 HRI / Connect HRI”，选择 **YAESU HRI USB I/F**。
3. **免电台确认 / No radio-screen confirmation**：网页侧直接执行写入、安装和删除，不再需要电台屏幕确认（2026-12-24 用户决定）。`HELLO` payload 偏移 10 的确认要求字段为 `0`。The web client directly performs writes, installs, and deletes without radio-screen confirmation; the `HELLO` confirmation-required field at payload offset 10 is `0`.
4. **路径与删除 / Paths and delete**：`DELETE`（opcode `10`）只允许删除 `FTX-1/APP/*.ftx1app` 与 `FTX-1/APP/DATA/**`。`APP/UI/`（包括真实路径 `FTX-1/APP/UI/BUILD.ID`）、`FSX.ftx1sys`、`FONT.FXF`、`SWAP.BIN`、`FSX.LOG` 及 `.PART` / `.TMP` 中间文件由白名单保护，不能经 FSU 读取、覆盖或删除；删除 App 包后桌面会重扫登记和图标缓存。同名上传仍返回 `BUSY`，不覆盖既有文件；App 运行时安装和删除返回 `BUSY`。单个 App 最大 `1 MiB`、单个 DATA 文件最大 `4 MiB`，每会话累计最大 `8 MiB`。
5. **会话超时 / Session idle timeout**：活动会话空闲 60 秒后旧请求返回 `FSU_BAD_SESSION(3)`，客户端应重新执行 `HELLO` + `OPEN`。An idle session expires after 60 seconds; old-session requests return `FSU_BAD_SESSION(3)`, so clients must issue `HELLO` and `OPEN` again.
6. **签名校验说明 / Signature Note (v3.1.6a)**：
   - 首版（v3.1.6a）对 `.ftx1app` 安装执行 **`FXV3` 包头校验 + 整包 SHA-256 校验**（回读临时文件验证 SHA-256 后再原子重命名）；`--key-id 0` 时无需单独提供 `.sig` 文件，客户端自动填充 `SHA-256 (32 B) + 0x00 (32 B)`。
   - **Ed25519 非对称公钥验签列为后续版本规划**（届时将使用非零 `key_id` 与 64 字节 `.sig` 分离签名）。
7. 若 MAIN 检测到桥 RAM 金丝雀改变，会永久关闭桥并报告错误 `5`（`BRIDGE_RAM_CORRUPT`）；DISPLAY 状态栏显示该故障。桥状态区选在扩展 RAM 高端，上线前必须先用独立 MAIN `RAM_PRECHECK` 变体完成实机检查。

### Python CLI 示例 / Python CLI Examples

```bash
# 列目录 / List directory
python3 client.py --auto-port --list FTX-1/APP

# 下载数据文件 / Download file
python3 client.py --auto-port --download FTX-1/APP/DATA/LOG.BIN --output LOG.BIN

# 上传数据或安装 .ftx1app / Upload data or install app
python3 client.py --auto-port --upload MYAPP.ftx1app --target FTX-1/APP/MYAPP.ftx1app
```
