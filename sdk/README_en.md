# FSX v3 SDK

This SDK is for applications running on the Yaesu FTX-1 DISPLAY side under FSX v3. It includes the C ABI header, link layout, FXV3 packer, app build script, and two source examples.

## Contents

- `include/fsx_v3_api.h`: application API (platform v3.1.10, ABI `0x0301`, platform version `0x0003010A`; apps targeting v3.0.1 or v3.0 base APIs may specify `--min-platform 0x00030001` or `0x00030000`).
- `impl/fsx_v3_format.h`: app and module file-format definitions.
- `ld/app_v3.ld`: B0 linker script at `0x607E8B40`, with a 768 KiB code-plus-BSS limit.
- `tools/build_app.py`: compile C with Clang and LLD, then package a `.ftx1app`.
- `tools/fsx_v3_pack.py`, `tools/elf32.py`: validate the ELF layout and write the v3 header, metadata, and CRCs.
- `template/main.c`: minimal bilingual app.
- `examples/DEMO3.c`: canvas, touch screenshot, language selection, and managed RTOS task example.
- `examples/RADIOPAD.c`: complete example of keys, dials, tuning, receive audio, and clean exit; see the [app guide](../AGENT-APP-GUIDE_en.md).
- `include/fsx_app_rt.h`: optional integer division and memory copy functions.
- `examples/CUBE3D.c`: integer fixed-point wireframe cube animation.

## Build

Requirements: Python 3, Clang, LLD, and permission to execute those tools. S1 was assembled with Clang 21.1.8 and LLD 21.1.8. Select another installed version with `--clang` and `--ld-lld`.

```sh
TMPDIR="$PWD/tmp" python3 sdk/tools/build_app.py sdk/template/main.c \
  --out out/MyApp.ftx1app \
  --name-zh "我的应用" --name-en "My App" \
  --summary-zh "FSX v3 应用模板" --summary-en "FSX v3 app template"
```

The builder refuses to overwrite an existing output. Temporary objects go under `TMPDIR`; set it to a directory inside your workspace. The default capability mask is the stage-one subset (graphics, files, input, time, memory, tasks, system, screenshots, and exclusive encoder access). Apps should request only capabilities they use. Do not request transmit or radio-control capabilities to work around a load error.

The entry point is `int app_main(const fsx_v3_ctx *ctx)`. Check the ABI, structure size, and required function pointers before drawing. Each frame should acquire the canvas, draw, call `present`, and periodically check the exit request. A successful SDK build verifies the ELF and FXV3 package format; it does not show that the app has loaded or run on hardware.

### Optional USB transport extension

Platform v3.1.6a advertises the optional `FSX_V3_CAP_USB_TRANSPORT` capability (bit 20). Apps can retrieve the versioned extension with `fsx_v3_get_fs_ext(ctx)`, which reads the existing `ctx->fs.reserved[0]` slot without changing ABI `0x0301` offsets. Call `transport_claim()` before using the channel, exchange up to `FSX_V3_TRANSPORT_MAX` bytes per read or write, and call `transport_release()` when finished. While claimed, the platform does not consume E9 frames. Apps that do not request this capability keep the existing filesystem API behavior.

## ABI and compatibility

Structure order in the header is fixed for v3; extensions use version and `struct_size` checks. The packer rejects unknown capabilities, a minimum platform version above the platform version, an invalid entry address, code/BSS beyond the B0 region, and malformed ELF images. The DISPLAY firmware loads `.ftx1app` from the SD card. MAIN and DISPLAY firmware versions must be a compatible pair.

The project maintainers provide the example sources and platform ABI. Keep app source and any icon/font metadata with each built app so reviewers can relate the packaged bytes to their source.
