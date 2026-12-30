# Release Build Inputs

This directory contains public source, recipe data, font licenses, and the Chinese DISPLAY baseline used by the release build. `SHA256SUMS.json` records repository inputs and lists the externally supplied font files, their versions, sizes, and SHA-256 values. Font source files are not distributed with the repository; see the top-level `docs/BUILD_en.md` for download addresses and placement instructions.

Obtain official Yaesu MAIN V01-13 and DISPLAY V01-10 SFL files that match the radio. Official SFL files are not included here. The builder checks input type, container CRC, SHA-256, and patch preimage bytes, then records the results in the output manifest.
