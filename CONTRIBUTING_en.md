[简体中文](CONTRIBUTING.md) | **English**

# Contributing guide

Apps, platform changes, test results, documentation, and translations are all welcome. Start in the right place:

| What you want to do | Where |
|---|---|
| Report a problem or suggest a feature | [Issues](https://github.com/SernRounder/FTX1_FXP/issues/new/choose) in this repository |
| Publish an app | [App market repository](https://github.com/iCassius/FTX1_FXP-apps) |
| Change the platform, interfaces, SDK, or documentation | A pull request to `main` in this repository |

For larger changes, open an issue first so work is not duplicated.

## Privacy

Do not submit personal data such as callsigns, DMR IDs, or device serial numbers. Check logs, recordings, and screenshots before uploading them.

## Reporting a problem

Include the firmware version (shown on the About page), the language, the steps, what you expected, and what happened. Attach `FTX-1/APP/FSX.LOG` from the SD card.

## Submitting an app

1. Follow the [app development guide](docs/APP-DEVELOPMENT_en.md) and request only the capabilities the app uses.
2. Provide names and summaries in Chinese and English, the source code, a license, and build instructions.
3. State which platform version you tested on a real radio. If you have not tested it, say so.
4. An app that can transmit must not do so by default. It starts only after clear confirmation from the user, and shows the frequency, mode, and power on screen.

## Changing the platform

- Work from the latest `main`. See [building from source](docs/BUILD_en.md) and [testing](docs/TESTING_en.md).
- The app ABI stays at `0x0301`. Extend an interface only through the `reserved` slots at the end of its table; do not reorder or overwrite existing fields.
- A new interface needs a capability bit and a higher platform minor version. See the [platform contract](docs/CONTRACT-V3_en.md).
- Do not relax assertions or space margins to make a test pass. Resident space is limited, so put new code in the runtime module or an extension section where possible.
- Cover both the normal and the failure path of new features. Run the full `impl/verify_pipeline.py` before submitting. If you lack the required official firmware or toolchains, list the tests you did run in the pull request.
- Update the Chinese and English documentation together. If files are added or removed, update `RELEASE-FILE-LIST.txt`.
- Do not submit original official SFL files, or third-party code and fonts without permission.

## Review and release

Maintainers check compatibility, tests, documentation, and licensing. Changes that affect radio behavior must pass testing on a real radio before they reach `main` and a release. Contributions are published under this repository's [MIT License](LICENSE); state the source and license of any third-party code.
