#!/usr/bin/env python3
"""从 Yaesu 官方 MAIN/DISPLAY SFL 构建中文、英文 FSX v3 发布包。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INPUTS = ROOT / "release-inputs"
TASK_TMP = Path(os.environ.get("FSX_TASK_TMPDIR", os.environ.get("TMPDIR", ROOT.parent / "tmp"))).resolve()
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(INPUTS / "vendor" / "fxp" / "tools"))
sys.path.insert(0, str(INPUTS / "vendor" / "recipes" / "tools"))

import sq9pd_apply  # noqa: E402
import sfl_image  # noqa: E402
from sfl_tool import pack_sfl, unpack_sfl  # noqa: E402

OFFICIAL_MAIN_SHA256 = "de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c"
OFFICIAL_DISPLAY_SHA256 = "962fda27ae2f0a0deedb039b868a545ef0f6736b686c266e19f231dbe3973bba"
SQ9PD_DISPLAY_SHA256 = "82bee0eb41937819ec03be5a7528c595365850dad9cdf0582c9df7473849be7c"
ZH_DISPLAY_BASELINE_SHA256 = "f7edc06917483fcfefcf9519bd6f20863338600d21530e69a9d2fe27d794e9ac"
ZH_MAIN_RELEASE_SHA256 = "ba33eb7e189479853c9f5ebbc8004ef84c0bad79db6b2b3368aba154a53d74d1"
ZH_DISPLAY_RELEASE_SHA256 = "60ae7fefbf7cb2efb96fede3f9dc266bb964a2160f0dc450532f7fe9d582dd06"
EN_MAIN_RELEASE_SHA256 = "8bcafb368530cbc972fcbf0b6d9428b8af99ab08ab5880818c694195ecc02ad2"
EN_DISPLAY_RELEASE_SHA256 = "2b6a679163ea991cc26bb8368e9075d2afcd570d77e0cf106e342caf29941aed"
ZH_PARTIAL_RECONSTRUCTION_SHA256 = "701441ae9a3f91050f002eb35ea9f1aef51ac62bf03016dc4408b34b9e8d5ee9"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_info(path: Path) -> dict[str, object]:
    raw = path.read_bytes()
    payload, info = unpack_sfl(raw)
    if not info["crc_matches"]:
        raise ValueError(f"SFL CRC 不符：{path}")
    return {"path": str(path), "sha256": sha256(raw), "size": len(raw),
            "payload_sha256": sha256(payload), "tag": info["tag"],
            "crc": info["declared_crc"]}


def stage_line(name: str, info: dict[str, object]) -> None:
    print(json.dumps({"stage": name, **info}, ensure_ascii=False), flush=True)


def main_layer_rows(path: Path, language: str) -> list[dict[str, object]]:
    manifest_path = path.with_name(path.stem + ".manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rows = []
    for layer in manifest.get("layers", []):
        row = {
            "name": layer["name"],
            "input_sha256": layer["input"]["sha256"],
            "input_crc": layer["input"]["crc"],
            "output_sha256": layer["output"]["sha256"],
            "output_crc": layer["output"]["crc"],
            "changed_bytes": layer["changed_bytes"],
        }
        rows.append(row)
        stage_line(f"{language}_main:{row['name']}", row)
    return rows


def require_input(path: Path, tag: str, expected_sha: str, label: str) -> bytes:
    if not path.is_file():
        raise FileNotFoundError(f"缺少 {label}：{path}")
    raw = path.read_bytes()
    payload, info = unpack_sfl(raw)
    digest = sha256(raw)
    if not info["crc_matches"] or info["tag"] != tag:
        raise ValueError(f"{label} 类型或容器 CRC 错误：{info}")
    if digest != expected_sha:
        raise ValueError(f"{label} SHA-256 不符：{digest} != {expected_sha}")
    return raw


def run_step(name: str, argv: list[str], env: dict[str, str], logs: Path) -> str:
    env = env.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(argv, cwd=ROOT, env=env, text=True, capture_output=True)
    logs.mkdir(parents=True, exist_ok=True)
    (logs / f"{name}.stdout.txt").write_text(result.stdout, encoding="utf-8")
    (logs / f"{name}.stderr.txt").write_text(result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"构建步骤 {name} 失败（{result.returncode}）：\n{result.stderr[-4000:]}")
    return result.stdout.strip()


def locate_tool(value: str | None, env_name: str, executable: str) -> Path:
    candidate = value or os.environ.get(env_name)
    if candidate:
        path = Path(candidate).expanduser().resolve()
        if path.is_file():
            return path
        raise FileNotFoundError(path)
    found = shutil.which(executable)
    if not found:
        raise FileNotFoundError(f"{executable} 未找到；请设置 {env_name}")
    return Path(found).resolve()


def locate_rx(value: str | None) -> Path:
    candidate = value or os.environ.get("FXP_RX_TOOLCHAIN")
    if candidate:
        path = Path(candidate).expanduser().resolve()
    else:
        found = shutil.which("rx-elf-gcc")
        if not found:
            raise FileNotFoundError("rx-elf-gcc 未找到；请设置 FXP_RX_TOOLCHAIN")
        path = Path(found).resolve().parent
    if not (path / "rx-elf-gcc").is_file() or not (path / "rx-elf-objdump").is_file():
        raise FileNotFoundError(f"GNU-RX 工具链不完整：{path}")
    return path


def verify_inventory(fonts_dir: Path) -> dict:
    manifest = json.loads((INPUTS / "SHA256SUMS.json").read_text(encoding="utf-8"))
    for rel, row in manifest["files"].items():
        path = ROOT / rel
        if not path.is_file() or path.stat().st_size != row["size"] or sha256(path.read_bytes()) != row["sha256"]:
            raise ValueError(f"release-inputs 校验失败：{rel}")
    for filename, row in manifest.get("external_fonts", {}).items():
        path = fonts_dir / filename
        if not path.is_file():
            raise FileNotFoundError(
                f"缺少外置字体 {path}；下载地址：{row['download_url']}；"
                f"请放入 --fonts-dir 并确认 SHA-256 为 {row['sha256']}"
            )
        actual = sha256(path.read_bytes())
        if path.stat().st_size != row["size"] or actual != row["sha256"]:
            raise ValueError(
                f"外置字体校验失败：{path}；实际 SHA-256={actual}，"
                f"期望={row['sha256']}；下载地址：{row['download_url']}"
            )
    return manifest


def sq9pd_display(official: bytes, output: Path) -> dict[str, object]:
    payload, info = unpack_sfl(official)
    image = bytearray(payload)
    sq9pd_apply.apply_sq9pd_display(image)
    result = pack_sfl(official[:576], bytes(image), info["tag"])
    decoded, result_info = unpack_sfl(result)
    if not result_info["crc_matches"] or decoded != bytes(image):
        raise ValueError("SQ9PD DISPLAY V35 SFL 往返失败")
    digest = sha256(result)
    if digest != SQ9PD_DISPLAY_SHA256:
        raise ValueError(f"SQ9PD V35 DISPLAY 结果不符：{digest}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(result)
    return {"sha256": digest, "size": len(result), "crc": result_info["declared_crc"]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--official-main", required=True, type=Path)
    ap.add_argument("--official-display", required=True, type=Path)
    ap.add_argument("--out-dir", type=Path, default=ROOT / "out" / "release-s1")
    ap.add_argument("--rx-toolchain", type=str)
    ap.add_argument("--zig", type=str)
    ap.add_argument("--fxp-python", type=Path, default=Path(sys.executable))
    ap.add_argument("--recipe-python", type=Path, default=Path(sys.executable))
    ap.add_argument("--font-sfl", type=Path,
                    default=INPUTS / "fixtures" / "sq9pd-v35-font.SFL")
    ap.add_argument("--fonts-dir", type=Path, default=ROOT / "fonts",
                    help="外置字体目录；需包含 SHA256SUMS.json 所列字体（默认 ./fonts）")
    ap.add_argument("--verify-v17-control", action="store_true",
                    help="开发者选项：复现 v1.7 对照输出；须另行提供私有配方目录")
    ap.add_argument("--v17-recipes", type=Path,
                    help="私有配方根目录或 ft8-cw-rx 配方目录，仅供 --verify-v17-control 使用")
    ap.add_argument("--allow-display-hash-change", action="store_true",
                    help="允许跳过最终 SFL 回归哈希锁定（仅开发调试用）")
    args = ap.parse_args()

    if args.verify_v17_control and not args.v17_recipes:
        ap.error("--verify-v17-control 必须同时提供 --v17-recipes")
    if args.v17_recipes and not args.verify_v17_control:
        ap.error("--v17-recipes 仅可与 --verify-v17-control 一起使用")

    if not args.out_dir.is_absolute():
        args.out_dir = (ROOT / args.out_dir).resolve()
    else:
        args.out_dir = args.out_dir.resolve()
    if not args.fonts_dir.is_absolute():
        args.fonts_dir = (Path.cwd() / args.fonts_dir).resolve()
    else:
        args.fonts_dir = args.fonts_dir.resolve()
    if args.out_dir.exists():
        raise SystemExit(f"输出目录已存在，拒绝删除或覆盖：{args.out_dir}")
    for path in (args.fxp_python, args.recipe_python, args.font_sfl):
        if not path.is_file():
            raise FileNotFoundError(path)
    inventory = verify_inventory(args.fonts_dir)
    main_raw = require_input(args.official_main.resolve(), "MC", OFFICIAL_MAIN_SHA256,
                             "官方 MAIN V01-13 SFL")
    display_raw = require_input(args.official_display.resolve(), "PC", OFFICIAL_DISPLAY_SHA256,
                                "官方 DISPLAY V01-10 SFL")
    rx_toolchain = locate_rx(args.rx_toolchain)
    zig = locate_tool(args.zig, "FXP_ZIG", "zig")
    env = os.environ.copy()
    env["TMPDIR"] = str(TASK_TMP)
    env["FSX_TASK_TMPDIR"] = str(TASK_TMP)
    env["FSX_FONTS_DIR"] = str(args.fonts_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["FXP_RX_TOOLCHAIN"] = str(rx_toolchain)
    env["FXP_ZIG"] = str(zig)
    env["ZIG_LOCAL_CACHE_DIR"] = str(TASK_TMP / "zig-cache")
    env["SOURCE_DATE_EPOCH"] = "1796342400"  # 2026-12-04 UTC; stable package metadata
    for interpreter, check in ((args.fxp_python, "import elftools, capstone, PIL"),
                               (args.recipe_python, "import keystone, fontTools, PIL")):
        probe = subprocess.run([str(interpreter), "-c", check], env=env,
                               text=True, capture_output=True)
        if probe.returncode:
            raise SystemExit(f"Python 依赖缺失（{interpreter}）：{probe.stderr.strip()}")

    args.out_dir.mkdir(parents=True)
    work = args.out_dir / "work"
    work.mkdir()
    sq9pd_path = work / "display" / "sq9pd-v35" / "FTX-1_DISPLAY_V0110.SFL"
    sq9pd_info = sq9pd_display(display_raw, sq9pd_path)
    stage_line("sq9pd_v35_display", sq9pd_info)
    font_info = file_info(args.font_sfl)
    if font_info["sha256"] != inventory["provenance"]["font_fixture_sha256"]:
        raise ValueError("字体校验夹具不匹配 SHA256SUMS.json")

    outputs: dict[str, dict] = {}
    main_zh = work / "main-zh" / "FTX-1_MAIN_V0113.SFL"
    main_en = work / "main-en" / "FTX-1_MAIN_V0113.SFL"
    main_zh.parent.mkdir(parents=True)
    main_en.parent.mkdir(parents=True)
    common_main = ["--rx-toolchain", str(rx_toolchain), "--zig", str(zig),
                   "--recipe-python", str(args.recipe_python)]
    env_zh = env.copy()
    env_zh["FSX_RELEASE_TMP"] = str(work / "main-zh")
    main_zh_command = [str(args.fxp_python), str(ROOT / "tools" / "compose_main.py"),
                       "--base-main", str(args.official_main.resolve()),
                       "--display-base", str(sq9pd_path), "--font-sfl", str(args.font_sfl),
                       *common_main, "--out", str(main_zh)]
    if args.verify_v17_control:
        main_zh_command.extend(["--verify-v17-control", "--v17-recipes",
                                str(args.v17_recipes.resolve())])
    run_step("main-zh", main_zh_command, env_zh, work / "logs")
    zh_main_layers = main_layer_rows(main_zh, "zh")

    env_en = env.copy()
    env_en["FSX_RELEASE_TMP"] = str(work / "main-en")
    run_step("main-en", [str(args.fxp_python), str(ROOT / "tools" / "build_main_en.py"),
                          "--base-main", str(args.official_main.resolve()),
                          "--rx-toolchain", str(rx_toolchain), "--zig", str(zig),
                          "--recipe-python", str(args.recipe_python), "--out", str(main_en)],
             env_en, work / "logs")
    en_main_layers = main_layer_rows(main_en, "en")

    menu_root = INPUTS / "vendor" / "recipes" / "patches" / "DISPLAY" / "V0110" / "menu-cjk-text"
    menu_apply = menu_root / "src" / "apply_cjk_text.py"
    menu_sync = menu_root / "src" / "sync_match_consts.py"
    locator_script = INPUTS / "vendor" / "recipes" / "patches" / "DISPLAY" / "V0110" / "cjk-font-locator" / "src" / "cjk_font_locator.py"
    fixture_payload, fixture_container = unpack_sfl(args.font_sfl.read_bytes())
    package_offset = 0x2D0000
    package_header = fixture_payload[package_offset:package_offset + 16]
    if not fixture_container["crc_matches"] or package_header[:4] != b"CJKT":
        raise ValueError("字体夹具缺少有效 CJKT 包")
    font_size = int.from_bytes(package_header[8:12], "little")
    font_crc = int.from_bytes(package_header[12:16], "little")
    font_bytes = fixture_payload[package_offset + 16:package_offset + 16 + font_size]
    if len(font_bytes) != font_size or __import__("zlib").crc32(font_bytes) & 0xFFFFFFFF != font_crc:
        raise ValueError("字体夹具中的 CJKT 字体长度或 CRC 不符")
    font_path = work / "display" / "font-fixture" / "v16a.ttf"
    font_path.parent.mkdir(parents=True, exist_ok=True)
    font_path.write_bytes(font_bytes)
    font_payload_info = {"sha256": sha256(font_bytes), "size": len(font_bytes),
                         "crc32": f"{font_crc:08X}"}
    stage_line("cjk_font_v16a", font_payload_info)
    locator_dir = work / "display" / "zh-cjk-font-locator"
    env_recipe = env.copy()
    locator_stdout = run_step("zh-cjk-font-locator", [str(args.recipe_python), str(locator_script), "build",
                                                        "--sfl", str(sq9pd_path), "--font", str(font_path),
                                                        "--out", str(locator_dir)], env_recipe, work / "logs")
    locator_info = json.loads(locator_stdout)
    stage_line("zh_cjk_font_locator", locator_info)
    locator_sfl = locator_dir / "FTX-1_DISPLAY_V0110.SFL"
    main_pre_menu = work / "main-zh" / "04-aprs-path-select-1-4" / "FTX-1_MAIN_V0113.SFL"
    if not main_pre_menu.is_file():
        raise FileNotFoundError(f"缺少 menu-cjk-text 的 MAIN 前置底包：{main_pre_menu}")
    menu_dir = work / "display" / "zh-menu" / "cjk"
    menu_csv = menu_root / "inputs" / "MENU-CJK-TABLE.csv"
    menu_stdout = run_step("zh-display-menu-cjk", [str(args.recipe_python), str(menu_apply),
                                                    "--display-base", str(locator_sfl),
                                                    "--font-sfl", str(args.font_sfl),
                                                    "--main-base", str(main_pre_menu),
                                                    "--csv", str(menu_csv), "--out-dir", str(menu_dir),
                                                    "--skip-aprs-code"], env_recipe, work / "logs")
    menu_info = json.loads(menu_stdout)
    stage_line("zh_menu_cjk_display", menu_info["display"])
    stage_line("zh_menu_cjk_main", menu_info["main"])
    display_cjk = menu_dir / "FTX-1_DISPLAY_V0110.SFL"
    synced = work / "display" / "zh-menu" / "synced"
    match_stdout = run_step("zh-display-main-match", [str(args.recipe_python), str(menu_sync),
                                                      "--display-sfl", str(display_cjk), "--main-sfl", str(main_zh),
                                                      "--out-dir", str(synced)], env_recipe, work / "logs")
    match_info = json.loads(match_stdout)
    stage_line("zh_main_match_constants", {"sha256": match_info["output"],
                                            "main_sha256": match_info["main"],
                                            "writes": len(match_info["writes"])})
    synced_baseline = synced / "FTX-1_DISPLAY_V0110.SFL"
    synced_payload, synced_info = unpack_sfl(synced_baseline.read_bytes())
    app_gate_offset = 0x604C04D6 - 0x60400000
    app_gate_old = bytes.fromhex("09 2b")
    app_gate_new = bytes.fromhex("0e 2b")
    if synced_payload[app_gate_offset:app_gate_offset + len(app_gate_old)] != app_gate_old:
        raise ValueError("APP 按钮门控写入前字节不符；拒绝生成中文基线")
    gated_payload = bytearray(synced_payload)
    gated_payload[app_gate_offset:app_gate_offset + len(app_gate_new)] = app_gate_new
    gated_sfl = pack_sfl(synced_baseline.read_bytes()[:576], bytes(gated_payload), synced_info["tag"])
    partial_path = work / "display" / "zh-partial-baseline" / "FTX-1_DISPLAY_V0110.SFL"
    partial_path.parent.mkdir(parents=True, exist_ok=True)
    partial_path.write_bytes(gated_sfl)
    partial_info = file_info(partial_path)
    if partial_info["sha256"] != ZH_PARTIAL_RECONSTRUCTION_SHA256:
        raise ValueError(f"中文 DISPLAY 配方子集哈希变化：{partial_info['sha256']}")
    stage_line("zh_partial_reconstruction", partial_info)

    zh_baseline = INPUTS / "baselines" / "zh" / "FTX-1_DISPLAY_V0110.SFL"
    zh_base_info = file_info(zh_baseline)
    if zh_base_info["sha256"] != ZH_DISPLAY_BASELINE_SHA256:
        raise ValueError(f"打包的 baseline-v2-dev 哈希不符：{zh_base_info['sha256']}")
    stage_line("zh_baseline_v2_dev", zh_base_info)
    baseline_payload, _ = unpack_sfl(zh_baseline.read_bytes())
    candidate_payload = gated_payload
    overlap = min(len(candidate_payload), len(baseline_payload))
    mismatch_spans: list[dict[str, int]] = []
    i = 0
    while i < overlap:
        if candidate_payload[i] == baseline_payload[i]:
            i += 1
            continue
        start = i
        while i + 1 < overlap and candidate_payload[i + 1] != baseline_payload[i + 1]:
            i += 1
        mismatch_spans.append({"start": 0x60400000 + start,
                               "end_exclusive": 0x60400000 + i + 1})
        i += 1
    delta = {"candidate": partial_info, "reference": zh_base_info,
             "overlap_mismatch_bytes": sum(row["end_exclusive"] - row["start"] for row in mismatch_spans),
             "overlap_mismatch_spans": len(mismatch_spans),
             "candidate_missing_suffix_bytes": max(0, len(baseline_payload) - len(candidate_payload)),
             "candidate_extra_suffix_bytes": max(0, len(candidate_payload) - len(baseline_payload)),
             "same_payload": candidate_payload == baseline_payload,
             "mismatch_spans": mismatch_spans}
    (work / "display" / "zh-baseline-reconstruction-delta.json").write_text(
        json.dumps(delta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if delta["same_payload"]:
        raise ValueError("中文配方子集意外与完整 baseline-v2-dev 相同；需重新审阅新增步骤")

    main_srec = unpack_sfl(main_zh.read_bytes())[0]
    main_map: dict[int, int] = {}
    for line in main_srec.decode("ascii", "replace").split():
        if line.startswith("S3"):
            count = int(line[2:4], 16)
            addr = int(line[4:12], 16)
            for offset, value in enumerate(bytes.fromhex(line[12:12 + 2 * (count - 5)])):
                main_map[addr + offset] = value
    for disp_addr, length, main_addr in ((0x606BF60E, 20, 0xFFE864B8),
                                          (0x606BF623, 21, 0xFFE8D17D)):
        expected = bytes(main_map[main_addr + offset] for offset in range(length))
        actual = baseline_payload[disp_addr - 0x60400000:disp_addr - 0x60400000 + length]
        if actual != expected:
            raise ValueError(f"baseline-v2-dev 菜单常量与本次 MAIN 不匹配：{disp_addr:#x}")

    display_zh_dir = work / "display-zh"
    display_en_dir = work / "display-en"
    env_display = env.copy()
    env_display["FSX_STOCK_BASELINE_SFL"] = str(args.official_display.resolve())
    env_display["FSX_ZH_BASELINE_SFL"] = str(zh_baseline)
    env_display["FSX_EN_BASELINE_SFL"] = str(sq9pd_path)
    env_display["FSX_TMP_BUILD_ROOT"] = str(work / "display-build")
    display_zh_dir.mkdir(parents=True)
    run_step("display-zh", [str(args.recipe_python), str(ROOT / "impl" / "build_r9.py"),
                             "--lang", "zh", "--output-dir", str(display_zh_dir)],
             env_display, work / "logs")
    zh_display_work = display_zh_dir / "FTX-1_DISPLAY_V0110.SFL"

    display_en_dir.mkdir(parents=True)
    env_display_en = env_display.copy()
    env_display_en["FSX_TMP_BUILD_ROOT"] = str(work / "display-build-en")
    run_step("display-en", [str(args.recipe_python), str(ROOT / "impl" / "build_r9.py"),
                             "--lang", "en", "--output-dir", str(display_en_dir)],
             env_display_en, work / "logs")
    en_display_work = display_en_dir / "FTX-1_DISPLAY_V0110.SFL"

    variant_roots: dict[str, Path] = {}
    for language, main_work, display_work, display_root in (
        ("zh", main_zh, zh_display_work, display_zh_dir),
        ("en", main_en, en_display_work, display_en_dir),
    ):
        sd_ftx_root = display_root / "SD" / "FTX-1"
        if not sd_ftx_root.is_dir():
            raise ValueError(f"缺少 {language} SD/FTX-1 输出目录")
        variant_root = args.out_dir / language / "FTX-1"
        variant_root.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(sd_ftx_root, variant_root)
        shutil.copy2(main_work, variant_root / "FTX-1_MAIN_V0113.SFL")
        shutil.copy2(display_work, variant_root / "FTX-1_DISPLAY_V0110.SFL")
        variant_roots[language] = variant_root

    outputs["zh_main"] = file_info(variant_roots["zh"] / "FTX-1_MAIN_V0113.SFL")
    outputs["zh_display"] = file_info(variant_roots["zh"] / "FTX-1_DISPLAY_V0110.SFL")
    outputs["en_main"] = file_info(variant_roots["en"] / "FTX-1_MAIN_V0113.SFL")
    outputs["en_display"] = file_info(variant_roots["en"] / "FTX-1_DISPLAY_V0110.SFL")
    for name, key in (("zh_main_final", "zh_main"), ("zh_display_final", "zh_display"),
                      ("en_main_final", "en_main"), ("en_display_final", "en_display")):
        stage_line(name, outputs[key])

    sd_files = {}
    for language, display_dir in (("zh", display_zh_dir), ("en", display_en_dir)):
        sd_root = display_dir / "SD"
        if not sd_root.is_dir():
            raise ValueError(f"缺少 {language} SD 输出目录")
        for path in sorted(p for p in sd_root.rglob("*") if p.is_file()):
            rel = path.relative_to(sd_root).as_posix()
            sd_files[f"{language}/{rel}"] = {"sha256": sha256(path.read_bytes()),
                                             "size": path.stat().st_size}
    if not args.allow_display_hash_change:
        for key, expected_hash, label in (
            ("zh_main", ZH_MAIN_RELEASE_SHA256, "中文 MAIN"),
            ("zh_display", ZH_DISPLAY_RELEASE_SHA256, "中文 DISPLAY"),
            ("en_main", EN_MAIN_RELEASE_SHA256, "英文 MAIN"),
            ("en_display", EN_DISPLAY_RELEASE_SHA256, "英文 DISPLAY"),
        ):
            if outputs[key]["sha256"] != expected_hash:
                raise ValueError(
                    f"{label} 发布回归哈希不符：{outputs[key]['sha256']} != {expected_hash}"
                )

    manifest = {
        "schema": "ftx1-fxp-release-v2",
        "inputs": {"official_main": file_info(args.official_main.resolve()),
                   "official_display": file_info(args.official_display.resolve()),
                   "font_fixture": font_info},
        "release_inputs_manifest_sha256": sha256((INPUTS / "SHA256SUMS.json").read_bytes()),
        "stages": {"sq9pd_v35_display": sq9pd_info,
                   "cjk_font_fixture_sfl": font_info,
                   "cjk_font_v16a": font_payload_info,
                   "zh_cjk_font_locator": locator_info,
                   "zh_menu_cjk": {"display": menu_info["display"], "main": menu_info["main"],
                                   "counts": menu_info["counts"], "glyphs": menu_info["glyphs"]},
                   "zh_main_match_constants": match_info,
                   "zh_main_layers": zh_main_layers,
                   "en_main_layers": en_main_layers,
                   "zh_partial_reconstruction": partial_info,
                   "zh_baseline_reconstruction_delta": {key: value for key, value in delta.items()
                                                        if key != "mismatch_spans"},
                   "zh_baseline_v2_dev": zh_base_info},
        "outputs": outputs,
        "sd_files": sd_files,
        "release_tree_files": {
            path.relative_to(args.out_dir).as_posix(): {
                "sha256": sha256(path.read_bytes()), "size": path.stat().st_size,
            }
            for root in variant_roots.values()
            for path in sorted(root.rglob("*")) if path.is_file()
        },
        "v17_control": {"enabled": args.verify_v17_control},
    }
    manifest_path = args.out_dir / "release-manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    print(json.dumps({"out_dir": str(args.out_dir), "outputs": outputs,
                      "sd_file_count": len(sd_files),
                      "manifest": str(manifest_path)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
