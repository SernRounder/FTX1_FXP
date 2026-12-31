[简体中文](README.md) | **English**

# FSX: App Platform and Custom Firmware for the Yaesu FTX-1

FSX adds a desktop with installable apps to the Yaesu FTX-1, along with customizable keys, an SWR sweep, several bug fixes, and an optional Simplified Chinese interface. Apps live on the SD card and can also be installed over USB from a web browser. Developers can write their own apps in C with the included SDK.

**Current version: v3.1.10a** (released 2026-12-31, tested on a real radio) · [Download](https://github.com/SernRounder/FTX1_FXP/releases/latest) · [Release notes](RELEASE-NOTES_en.md) · [Web platform](https://s.dunklive.cn/) · [App market repository](https://github.com/iCassius/FTX1_FXP-apps)

![FSX desktop](docs/images/desktop-en.png)

> [!NOTE]
> **The platform is in early development, and updates may be frequent.** Developers are welcome to write apps that extend the radio. If your app needs something the platform does not provide yet, please [open an issue](https://github.com/SernRounder/FTX1_FXP/issues/new/choose).

> [!WARNING]
> This is unofficial firmware, not affiliated with Yaesu. Flashing carries risk and may affect your warranty. Back up your radio settings first, and keep the official MAIN and DISPLAY firmware for recovery. Test transmit features into a dummy load and follow your local regulations.

## Features

### Radio features

| Feature | Description | Author |
|---|---|---|
| Simplified Chinese | Chinese menus, channel names, and place names (Chinese package only) | BI7KGD |
| Microphone P1–P4 | Adds "repeat last action" and "open menu" on a short press (Chinese package only) | BI7KGD |
| Custom APRS paths | Selectable PATH1–PATH4, written from the web platform | BI7KGD |
| Custom bottom bar | 20 keys on 4 pages | SQ9PD |
| SWR sweep | Sweeps and plots an SWR curve; **transmits while sweeping** | SQ9PD |
| 98–99 MHz receive fix | Corrects the local oscillator setting for this range | BD7PPA |
| ATAS over CAT fix | Tuning over CAT could only move up; both directions now work | BI7KGD |

### App platform

- **Desktop**: icon-based, controlled by touch or knob, in English or Chinese.
- **USB installation**: install and remove apps and manage data files from a browser without taking out the SD card.
- **System file protection**: the USB channel can write only apps and app data. It cannot change system files or flash firmware.
- **App interface**: graphics, files, input, audio, spectrum, radio status, multitasking, and more. See the [API manual](docs/API-V3_en.md).
- **Open source**: the platform, SDK, tests, and build scripts are all in this repository.

### Apps

| App | Description | Where to get it | Status |
|---|---|---|---|
| CW Skimmer | Dual waterfall, decodes up to 4 channels | App market | Works; transmit not verified on a radio |
| FT8 / FT4 / JS8 | Digital modes | [Build it yourself](docs/BUILD_en.md#optional-plugins-cw--ft8--ft4--js8) | Transmit path not verified on a radio |
| FREQHUD | Large frequency display and S-meter | In the release package | Works |
| AUDIOCAP | Records receive audio, shows waveform and spectrum | In the release package | Works |
| SYSINFO | System, radio, and storage diagnostics | In the release package | Works |
| Touch Calibration, CUBE3D, benchmark, and others | Tools and examples | In the release package | Works |
| Bricks | A small game played with the knob | App market | Not verified on a radio |
| DMR Diagnostic | Early development tool | In the release package | For developers only; cannot receive DMR |

## Screenshots

| CW Skimmer | FREQHUD |
|---|---|
| ![CW Skimmer](docs/images/app-cw-en.png) | ![FREQHUD](docs/images/app-freqhud-en.png) |
| **AUDIOCAP** | **CUBE3D** |
| ![AUDIOCAP](docs/images/app-audiocap-en.png) | ![CUBE3D](docs/images/app-cube3d-en.png) |

Managing apps on the web platform:

![Web app platform](docs/images/web-apps-en.png)

These screenshots come from an emulator running the release firmware and apps, and the web page is connected to a simulated radio. Frequencies and other data are examples.

## Installation

**Base version**: official MAIN V01-13 and DISPLAY V01-10. The other modules stay on official firmware and do not need flashing.

1. Download the `en` (English) or `zh` (Chinese) package from [Releases](https://github.com/SernRounder/FTX1_FXP/releases/latest) and check its SHA-256.
2. Copy the `FTX-1` folder from the package to the root of the SD card and overwrite. Installed apps can stay.
3. With the radio off, hold `QMB`, `V/M`, and `M►V` while powering on to open `FIRMWARE UPDATE`. **Do not turn the `FUNC` knob; select by touching the screen.**
4. Flash the modules you need, and do not cut the power while flashing:

   | Coming from | Flash |
   |---|---|
   | Official firmware, or v3.1.6 and earlier | MAIN and DISPLAY |
   | v3.1.9 or v3.1.10 | DISPLAY only |

5. Restart the radio with the SD card inserted. Press `APP` on the bottom bar (or hold `FUNC`) to open the platform, then check that the About page shows v3.1.10a.

MAIN and DISPLAY must come from the same language package. Do not mix them.

### Installing apps from the web

1. Connect the radio over USB and open the FSX desktop. The title bar shows "USB Ready".
2. Open the [web platform](https://s.dunklive.cn/) in desktop Chrome or Edge, go to "APP Platform", and connect to the radio.
3. Click "Install on radio" in the community market, or choose a local `.ftx1app` file.

### Returning to official firmware

Put the official MAIN and DISPLAY SFL files in the `FTX-1` folder on the SD card, open the update page with the same three keys, and flash both modules back.

## FAQ

<details>
<summary>An app does not open, or is rejected</summary>

Check the message at the bottom of the screen. Usually the app needs a newer platform version or the file is damaged. Update the platform or reinstall the app.
</details>

<details>
<summary>The web page cannot find the radio</summary>

Use desktop Chrome or Edge, leave the radio on the FSX desktop, and choose the serial port with HRI in its name. Make sure no other program is using that port.
</details>

<details>
<summary>Do older apps still work?</summary>

Yes. The app interface (ABI `0x0301`) has not changed across v3. The `.FXP` plugins from v2 need to be [migrated](docs/MIGRATE-FXP-V2-TO-V3_en.md).
</details>

<details>
<summary>How do I report a problem?</summary>

Open a bug report in [Issues](https://github.com/SernRounder/FTX1_FXP/issues) with your version, the steps to reproduce, and `FTX-1/APP/FSX.LOG` from the SD card. Before uploading, check logs and screenshots for personal data such as callsigns or DMR IDs.
</details>

## Where the project is going

The platform is at an early stage and will change often, though existing app interfaces are kept compatible where possible. The focus is now on apps, and **more developers are especially welcome**. These are directions, not scheduled promises.

| Direction | Status |
|---|---|
| Verifying transmit on real radios (CW, digital modes) | Interface exists, verification needed; developers with test equipment are welcome |
| Completing FT8 / FT4 / JS8 and adding them to the app market | Source already migrated to v3 |
| SWR sweep app | To be migrated from v2; the radio's built-in sweep works |
| DMR receive | Research: checking whether the radio's internal audio can be decoded |
| Open submissions to the app market | Maintainers review and publish for now; pull requests are welcome |
| More wideband spectrum and radio status interfaces | Under investigation |

Have an idea? Open a [feature request](https://github.com/SernRounder/FTX1_FXP/issues/new/choose).

## Contributing

- **Write an app**: read the [app guide for agents and developers](AGENT-APP-GUIDE_en.md) first. It covers keys, dials, tuning, audio, PTT, and memory, and you can hand it straight to an AI agent. Then submit it to the [app market repository](https://github.com/iCassius/FTX1_FXP-apps).
- **Need a new platform capability?** If your app needs data or control the platform does not offer, open a [feature request](https://github.com/SernRounder/FTX1_FXP/issues/new/choose) with the use case, the data, and the rate and latency you need.
- **Build firmware in another language**: use the Chinese version as a reference; see the [localization guide](docs/LOCALIZATION_en.md).
- **Work on the platform**: read the [contributing guide](CONTRIBUTING_en.md), then [building from source](docs/BUILD_en.md) and [testing](docs/TESTING_en.md).
- **Test**: report results from real radios in different situations, especially transmit features and long sessions.
- **Translate**: improve the English and Chinese interface and documentation.

The smallest app is a single C file:

```sh
mkdir -p out tmp
TMPDIR="$PWD/tmp" python3 sdk/tools/build_app.py sdk/template/main.c \
  --out out/MyApp.ftx1app \
  --name-zh "我的应用" --name-en "My App" \
  --summary-zh "第一个 App" --summary-en "My first app"
```

## Documentation

| Topic | Documents |
|---|---|
| App development | [**Guide for agents and developers**](AGENT-APP-GUIDE_en.md) · [SDK](sdk/README_en.md) · [Detailed rules](docs/APP-DEVELOPMENT_en.md) · [API manual](docs/API-V3_en.md) · [API reference](docs/API-REFERENCE_en.md) · [Transmit API](docs/TX-API_en.md) · [Pitfalls](docs/PITFALLS_en.md) |
| Platform development | [Architecture](docs/ARCHITECTURE_en.md) · [Platform contract](docs/CONTRACT-V3_en.md) · [Memory map](docs/MEMORY-MAP_en.md) · [Building](docs/BUILD_en.md) · [Localization](docs/LOCALIZATION_en.md) · [Testing](docs/TESTING_en.md) |
| Firmware sources | [Composition](COMPOSITION_en.md) · [Data sources](docs/DATA-SOURCES_en.md) · [Third-party notices](THIRD_PARTY_NOTICES_en.md) |

## Authors and credits

| Contribution | Author |
|---|---|
| FSX platform (joint work) | BI7KGD ([iCassius](https://github.com/iCassius)) and BD8DIN ([SernRounder](https://github.com/SernRounder)) |
| Chinese support and translation, Chinese memory programming, microphone and APRS customization, ATAS fix | BI7KGD |
| CW Skimmer, FT8/FT4/JS8, the FXP v2 plugin platform | BD8DIN |
| Custom bottom bar, SWR sweep | SQ9PD ([Yaesu-FTX-1-mod](https://github.com/sq9pd/Yaesu-FTX-1-mod)) |
| 98–99 MHz receive fix | BD7PPA |

## License

The platform code, SDK, build tools, and documentation use the [MIT License](LICENSE). The license does **not** cover Yaesu's original firmware. SQ9PD's modifications and other third-party components keep their own terms; see [third-party notices](THIRD_PARTY_NOTICES_en.md). Yaesu and FTX-1 are trademarks of their owners.
