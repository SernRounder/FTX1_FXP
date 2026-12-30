# FTX-1 FSX USB 通道一键自测

## English

This utility checks the FSX file channel from a Windows PC through the radio's HRI USB serial port. It uses Python 3.10 or later and `pyserial`; it does not flash firmware or run a firmware update. Double-click `run-selftest.bat`, or run the Python commands below:

```powershell
python -m pip install pyserial
python .\fsx_selftest.py --port COM5
python .\fsx_selftest.py --port COM5 --bench
python .\fsx_selftest.py --port COM5 --bench 131072
```

`--bench` uploads a temporary DATA file, measures transfer time, average WRITE_DATA round-trip time, and KiB/s, then deletes the file. Its default size is 65536 bytes. WRITE_DATA is serial by default. `--window 2 --gap-ms 20` is an experimental option for platform v3.1.7 or newer: the stock MAIN receiver accepts exactly one frame per USB transfer, so frames written back to back can be merged and dropped. A concurrent BRIDGE BUSY restarts the write serially and is recorded without failing the run.

Without `--port`, the tool searches for the unique USB VID `0x26AA`, PID `0x0030` HRI port. Before the default test, leave the radio on the DISPLAY FSX desktop and connect USB. It runs HELLO, OPEN, CAPS, lists `FTX-1/APP`, reads a small file, and closes the session. It does not send a MAIN local-diagnostic request.

When HELLO reports no confirmation requirement, the tool also writes, reads, and deletes a fixed 64-byte test file at `FTX-1/APP/DATA/FSXTEST.TXT`. If that path already exists, the tool deletes it first and does not restore its previous contents. Upload, replacement, and deletion options also change SD-card contents; use them only with dedicated test files. See the Chinese section below for all options and confirmation behavior.

The offline replay test needs neither a radio nor `pyserial`:

```powershell
python .\test_fsx_selftest.py
```

## 中文

此工具在 Windows PC 上通过 Yaesu HRI USB 串口检查 FSX 文件通道。它只依赖 Python 标准库和 `pyserial`，不刷写固件，也不执行固件更新操作。

## 安装与启动

需要 Python 3.10 或更高版本。Windows 用户优先双击 `run-selftest.bat`。启动脚本会检查 Python、安装缺少的 `pyserial`，然后运行默认自测并将日志保存在工具目录。

需要指定串口端口时，可在 PowerShell 或命令提示符中进入工具目录并传入参数：

```powershell
.\run-selftest.bat --port COM5
```

也可以直接运行 Python 脚本。默认按 USB VID `0x26AA`、PID `0x0030` 自动查找唯一 HRI 端口；多个匹配设备时请指定端口：

```powershell
python -m pip install pyserial
python .\fsx_selftest.py --port COM5
python .\fsx_selftest.py --port COM5 --bench
python .\fsx_selftest.py --port COM5 --bench 131072
```

`--bench` 默认上传 65536 字节到 `FTX-1/APP/DATA/`，统计传输总耗时、平均每块 WRITE_DATA 往返时间和 KiB/s 吞吐，然后删除临时测试文件。可在 `--bench` 后指定字节数，范围为 1..4194304。结果保存在日志 JSON 的 `bench` 字段，并在终端用中文显示。终端另输出“节奏”统计：确认间隔中位数、停顿次数、停顿的平均时间间隔与字节间隔、BRIDGE BUSY 次数。卡上没有 `FTX-1/APP/DATA` 时，测速改用 App 暂存写入并在结束时丢弃，读写回环步骤跳过。即使没有小文件而跳过 `READ_SMALL_FILE`，只要握手和 APP 目录检查通过，仍会执行明确指定的基准测试。该测试会写入并删除电台 SD 卡中的临时 DATA 文件。

默认自测运行前请让电台进入 DISPLAY 的 FSX 桌面，并连接 USB。工具运行 HELLO、OPEN、CAPS、列举 `FTX-1/APP`、读取一个不超过 4096 字节的小文件并关闭会话，不发送 MAIN 本地诊断请求。

工具先尝试读取已存在且不超过 4096 字节的普通文件。HELLO 确认要求为 `0` 时，还会执行写读删回环：向 `FTX-1/APP/DATA/FSXTEST.TXT` 写入固定 64 字节，读回逐字节比较，删除后再用 LIST 确认文件消失。若该测试文件已存在，工具会先删除它且不会恢复旧内容。确认要求为 `1` 且没有可读小文件时，回环会跳过并注明原因。v3.1.6l 禁止访问平台 UI 与 `BUILD.ID`。需要指定读取文件时，可传允许读取的路径：

```powershell
python .\fsx_selftest.py --port COM7 --read-path FTX-1/APP/DATA/SMALL.TXT
python .\fsx_selftest.py --port COM7 --max-read-bytes 16384
```

完成后终端会输出 JSON 格式的 PASS/FAIL 汇总。完整结构化日志默认写入当前目录，文件名为 `fsx-selftest-<时间>.log`。每个 HRI 事务会记录请求帧、解析出的响应帧、耗时和对应协议状态；串口每次读到的原始字节也会逐段记录 hex 与接收时间，包括噪声、无法解析的数据和超时前收到的部分帧。零字节超时的 `raw_received` 为空，部分帧超时则保留已收到的字节。`bridge_status_summary` 按 BRIDGE 状态码汇总出现次数，并列出每次出现的接收时间、步骤和操作。

## 可选上传、替换与删除

如需验证应用包上传，请使用一个专用测试 `.ftx1app` 文件。默认不覆盖同名文件：

```powershell
python .\fsx_selftest.py --port COM7 --upload .\FSX_TEST.ftx1app --target FTX-1/APP/FSX_TEST.ftx1app
```

省略 `--target` 时，目标默认为 `FTX-1/APP/<本地文件名>.ftx1app`。工具会检查 `.ftx1app` 扩展名、`FXV3` 包头和文件大小。若明确要替换同名 App，可增加 `--replace`：

```powershell
python .\fsx_selftest.py --port COM7 --upload .\FSX_TEST.ftx1app --replace
```

替换会先删除电台中的旧 App，再上传新包；若上传失败，旧 App 不会自动恢复。删除普通文件或顶层 App 可用 `--delete`，仅允许 `FTX-1/APP/<name>.ftx1app` 和 `FTX-1/APP/DATA/<path>`：

```powershell
python .\fsx_selftest.py --port COM7 --delete FTX-1/APP/DATA/SMALL.TXT
python .\fsx_selftest.py --port COM7 --delete FTX-1/APP/FSX_TEST.ftx1app
```

服务拒绝删除 `FTX-1/APP` 和 DATA 根目录，并禁止客户端访问平台 UI 与 `BUILD.ID`；OTA 中间文件、`.PART` 和 `.TMP` 不允许删除或覆盖。工具根据 HELLO 的确认要求字段选择等待策略：`0` 时写入、安装和删除不等待触屏，也不输出电台确认提示；`1` 时为需确认操作保留旧版本等待，最长时间由 `--confirm-timeout` 设置。

首版 `key-id` 为 0 时会按现有协议附带 SHA-256 校验数据。使用非零密钥编号时，需传入 64 字节签名文件：

```powershell
python .\fsx_selftest.py --port COM7 --upload .\FSX_TEST.ftx1app --key-id 1 --signature .\FSX_TEST.sig
```

上传、替换和删除会更改电台 SD 卡内容，因此只对明确用于测试的文件使用这些选项。日志按要求保存每个原始请求帧的 hex，上传模式下这些帧包含测试包内容；分享日志前请确认可公开这些数据。

## BUSY 与超时

普通请求默认等待 0.75 秒并重试 4 次。BRIDGE BUSY 与 FSU BUSY 分别记录其状态码和对应原因，并按网站客户端的 200、400、800、1600、2000 毫秒退避序列重试；首个 BRIDGE BUSY 会留在日志中，但成功重试后不判为失败。应用上传默认逐帧发送。`--window 2 --gap-ms 20` 是实验选项，仅对 v3.1.7 及更新平台生效：MAIN 原厂接收代码要求一次 USB 传输恰好一帧，连续写入的两帧可能被合并后整体丢弃，因此需要拉开发送间隔。工具还会避开整帧为 64 字节整倍数的请求，因为 MAIN 收不到短包就不会完成接收。并发出现 BRIDGE BUSY 时，工具会中止并重开当前临时写入，再以窗口 1 完成上传，日志记录降级原因。WRITE_DATA 超时会用原序号、原偏移和原数据重试，后续 ACK 的累计偏移也可确认较早数据块已写入。会话请求返回 FSU `BAD_SESSION(3)` 时，工具会重新执行 HELLO、OPEN，并将原请求重试一次。可用 `--timeout`、`--retries` 和 `--busy-retries` 调整请求等待时间。

- BRIDGE BUSY 表示 MAIN 桥接收队列繁忙。每个 BRIDGE 状态码回复都会记录状态码、原因和接收时间，并在 `bridge_status_summary` 中统计次数。
- FSU BUSY 表示 DISPLAY 平台繁忙或目标文件已存在；常见原因包括第三方 App 正在运行、SD 卡繁忙或上传目标发生并发冲突。
- 超时表示期限内没有形成可解析响应；查看日志中的 `raw_received` 可区分完全未收到字节与只收到部分帧或噪声。请检查端口、USB 连接和电台是否停留在 FSX 桌面。
- 坏 HRI checksum 或坏 FSU CRC32 会报告为协议校验错误，并保留收到的原始帧。

## 回放测试

离线模拟器不连接电台，也不需要 `pyserial`。它覆盖 HELLO 确认要求为 0/1、64 字节写读删回环、确认要求为 1 时跳过回环、无确认上传与删除、同名替换及不覆盖、窗口 2 乱序回复、WRITE_DATA 同序超时重试、丢失早期 ACK 的累计偏移确认、BRIDGE BUSY 降级、旧版串行上传、基准统计与清理、运行 App 场景 BUSY、会话过期后重新握手，以及既有超时、部分帧和校验错误场景。测试逐字节核对共享夹具的 18 个请求帧，并比较 22 个响应帧的解析结果，包括免确认 HELLO、DELETE、SPACE、DATA 写读删回环和 BUSY 响应。夹具保存在 `fsx_protocol_golden.json`，本次没有修改共享黄金帧，运行回放无需 Node：

```powershell
python .\test_fsx_selftest.py
```

## 把日志发回

请将生成的 `fsx-selftest-<时间>.log` 作为附件发回任务负责人或原测试对话，并在消息中说明电台是否停在 FSX 桌面、使用的端口名及是否启用了上传。无需复制整份 hex 日志到消息正文。上传模式的日志包含测试包原始数据，请先检查是否适合分享。
