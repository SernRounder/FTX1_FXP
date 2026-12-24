# Contributing

This guide covers contributions to FSX v3 platform APIs and apps. See [`docs/APP-DEVELOPMENT_en.md`](docs/APP-DEVELOPMENT_en.md) for app development and [`docs/TESTING_en.md`](docs/TESTING_en.md) for the full test workflow.

## Propose a requirement

Open an issue and describe:

- The feature's purpose and intended use case.
- The data to read or control to perform, including data sources and risks.
- Expected rate, maximum latency, and duration.
- Whether transmission is involved; if so, describe the workflow, default state, and user confirmation.

## Submit an app

Provide a reviewable app directory with source, build instructions, license, required capability bits, and host/device test evidence. Request only the capabilities the app needs. Do not include callsign or user-ID samples. Describe transmit-related features separately and leave them disabled by default.

## Submit a new interface

- Develop against v3.1.6a (platform version `0x00030106`) or later, and state the target platform version and ABI. This version has not been tested on-device. Evidence: `README_en.md:3-5`.
- Extend ABI `0x0301` only through a `reserved` slot at the end of the relevant subtable. Do not reorder existing fields or replace defined slots. Evidence: `sdk/include/fsx_v3_api.h:86-114,116-134`.
- Define a capability bit for the new interface and increment the platform minor version as required for compatibility. Evidence: `docs/API-V3_en.md:81-92`.
- Do not weaken existing assertions or margin gates. The resident region currently has no margin beyond its gate, so put new implementation code in the runtime module or an extension segment. Evidence: maintainer offline static-build review, grade A.
- Include positive tests, failure-path tests, and applicable mutation tests. Run the complete `verify_pipeline`. Evidence: `docs/TESTING_en.md:20-37,66-74`.
- Update Chinese and English documentation, `SHA256SUMS`, and the corresponding hash lock.
- Do not include copyrighted material other than official firmware binaries. Official firmware files are local build inputs and must not be included in public contributions. Do not include callsign or user-ID samples. Evidence: `README_en.md:28-30`.
- Describe transmit-related interfaces separately and leave them disabled by default.

## Review and release

Maintainers review interface compatibility, tests, documentation, and asset inventories. Changes affecting device behavior must pass HIL checks on the radio before merging into `main`. A pull request does not by itself mean that an interface or device behavior is supported; record any item that has not passed as blocked. See `docs/TESTING_en.md:60-75` for the test tiers.
