# Yaesu FTX-1 DISPLAY Developer Guide

## Platform scope

The current baseline is FSX v3.1.5c, platform version `0x00030105`, with application and module ABI `0x0301`. This guide describes repository entry points and documentation boundaries. The complete third-party app rules, resource limits, lifecycle, display guidance, and device-test steps are centralized in [`APP-DEVELOPMENT_en.md`](APP-DEVELOPMENT_en.md). Evidence: `RELEASE-NOTES_en.md:2-4`; `docs/API-V3_en.md:6-8`.

## SDK and build entry

Start with [`sdk/README_en.md`](../sdk/README_en.md) and [`sdk/template/main.c`](../sdk/template/main.c). The SDK template provides the `app_main` entry point, and `sdk/tools/build_app.py` compiles and packages `.ftx1app` files. See [`APP-DEVELOPMENT_en.md`](APP-DEVELOPMENT_en.md) for builder arguments, optional icons, capability bits, and minimum platform version. Evidence: `sdk/README_en.md:18-29`; `sdk/template/main.c:5-30`; `sdk/tools/build_app.py:29-58`.

## API, compatibility, and capabilities

Apps use the public SDK header for ABI `0x0301` and check the ABI, context and subtable `struct_size`, versions, and required capabilities at runtime. API tables, ROM-entry dependencies, and unmeasured limits are described in [`API-V3_en.md`](API-V3_en.md), [`API-REFERENCE_en.md`](API-REFERENCE_en.md), and [`APP-DEVELOPMENT_en.md`](APP-DEVELOPMENT_en.md). Evidence: `sdk/include/fsx_v3_api.h:466-495`; `docs/API-V3_en.md:6-8,81-100`.

Rules for reserved slots, capability bits, platform minor versions, tests, and releases are in [`CONTRIBUTING_en.md`](../CONTRIBUTING_en.md). A structure field documented by the SDK does not mean the current firmware exposes that capability; runtime capability and version checks remain the compatibility basis. Evidence: `impl/fsx_v3_module.c:193-234,3108-3110`; `docs/API-V3_en.md:81-100`.

## Display, resources, and data sources

Framebuffer mapping, SWAP bands, and exit restoration are documented in [`MEMORY-MAP_en.md`](MEMORY-MAP_en.md); display and cache pitfalls are in [`PITFALLS_en.md`](PITFALLS_en.md). Radio-state fields, audio, spectrum, and control-command sources and limits are in [`DATA-SOURCES_en.md`](DATA-SOURCES_en.md) and [`APP-DEVELOPMENT_en.md`](APP-DEVELOPMENT_en.md). Capacity figures are source limits or fixed-pool sizes, not measured throughput. Evidence: `docs/CONTRACT-V3_en.md:15-56,238-256`; `docs/API-V3_en.md:74-100`.

## Verification and device checks

The platform-wide pipeline, mutation tests, full-screen layer comparisons, and test tiers are in [`TESTING_en.md`](TESTING_en.md). App policy scans, host simulation, Unicorn loading tests, and the HIL checklist are in [`APP-DEVELOPMENT_en.md`](APP-DEVELOPMENT_en.md). Record offline and on-radio results separately. Evidence: `docs/TESTING_en.md:20-37,60-75`; `docs/CONTRACT-V3_en.md:4-7`.

## Related references

- [`DEPENDENCIES_en.md`](DEPENDENCIES_en.md): build inputs, hashes, environment variables, and ROM bindings.
- [`MEMORY-MAP_en.md`](MEMORY-MAP_en.md): DISPLAY RAM and save bands.
- [`PITFALLS_en.md`](PITFALLS_en.md): known limits, fix status, and regression notes.
- [`TESTING_en.md`](TESTING_en.md): platform verification pipeline and mutation checks.
- [`CONTRIBUTING_en.md`](../CONTRIBUTING_en.md): requirements, app and interface contributions, and review process.
