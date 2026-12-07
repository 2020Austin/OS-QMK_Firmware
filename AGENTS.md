# Agent instructions: Keychron Q3 firmware

This fork manages Austin's **regular wired Keychron Q3, ANSI layout, with knob**.
Use this guide to inspect, back up, edit, build, flash, and recover that keyboard.
Do not substitute firmware or definitions for a Q3 Pro, Max, HE, ISO, or non-knob model.

## Source of truth and Git

- Edit keymaps under `keyboards/keychron/q3/ansi_encoder/keymaps/`.
- The owner's most recently confirmed deployment is `deploy_20250922v3` (lowercase directory name). Confirm the intended keymap when a later request changes this.
- Root-level `custom*` mirrors were removed because they were identical duplicates. Do not recreate them. `scanTest` also lives under the Q3 keymaps directory now.
- Preserve older keymap versions unless asked to remove them. Directory names alone do not prove which version is installed.
- Read `git status` before editing; preserve unrelated work. Commit or push only when requested.
- Use the owner's Git identity. Do not add an assistant identity, `Co-authored-by` trailer, or other assistant attribution.

The keymap source defines **firmware defaults**. VIA edits are stored in the keyboard's emulated EEPROM and can differ from those defaults. Inspect/export live settings before replacing or resetting them. Do not silently reset legitimate VIA edits just to make a comparison pass.

## Verified hardware and working configuration

Confirmed on 2026-12-07:

| Item | Value |
| --- | --- |
| QMK keyboard | `keychron/q3/ansi_encoder` |
| Normal USB VID:PID | `3434:0121` |
| Normal product string | `keychron/q3/ansi_encoder` |
| MCU / flash | STM32L432 / 256 KiB internal flash |
| Bootloader | STM32 DFU in ROM; USB `0483:df11` |
| Application flash start | `0x08000000` |
| DFU internal-flash alternate setting | `0` |
| Matrix | 6 rows × 16 columns |
| VIA Raw HID usage page / usage | `0xff60` / `0x61` |
| Working deployment | `deploy_20250922v3`, VIA protocol 12, six layers |

The original deployment omitted `VIA_ENABLE`, so USB exposed ordinary keyboard/shared HID interfaces but no VIA interface. Loading a JSON definition could not fix that. The successful change was:

```make
# deploy_20250922v3/rules.mk
VIA_ENABLE = yes
```

```c
// deploy_20250922v3/config.h
#define DYNAMIC_KEYMAP_LAYER_COUNT 6
```

Keep `ENCODER_MAP_ENABLE = yes`. This keymap has six keymap layers and six encoder-map layers; VIA's default four-layer limit is insufficient. Other enabled features include Caps Word, Auto Shift, and mouse keys. `keymap.c` was left unchanged by the VIA fix.

Both configurations compiled. After flashing and reconnecting, read-only VIA queries verified all **576 matrix entries** (including unused positions) and **12 encoder directions** against the compiled image. The owner also confirmed that `usevia.app` worked. These checks do not substitute for testing physical keys after a future change.

## Workspace and tools on this Mac

Current layout:

```text
/Users/azang/ai/keyboard/
  repos/OS-QMK_Firmware/       # this Git checkout
  tools/qmk-venv/             # QMK Python environment, outside the checkout
  artifacts/                  # binaries, ELF files, logs, snapshots, and backups
```

Run repository commands from the checkout. Set up a task shell as follows; adjust paths if the workspace moves:

```sh
export Q3_WORKSPACE=/Users/azang/ai/keyboard
export Q3_REPO="$Q3_WORKSPACE/repos/OS-QMK_Firmware"
export Q3_KEYMAP=deploy_20250922v3
export PATH="$Q3_WORKSPACE/tools/qmk-venv/bin:/opt/homebrew/opt/arm-none-eabi-gcc@8/bin:/opt/homebrew/opt/arm-none-eabi-binutils/bin:/opt/homebrew/bin:$PATH"
export DYLD_LIBRARY_PATH="/opt/homebrew/lib${DYLD_LIBRARY_PATH:+:$DYLD_LIBRARY_PATH}"
cd "$Q3_REPO"
export Q3_RUN="$Q3_WORKSPACE/artifacts/$Q3_KEYMAP/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$Q3_RUN"
```

Installed and used successfully: Homebrew ARM GCC **8.5.0_2**, ARM binutils **2.41**, `gmake` **4.4.1**, `dfu-util` **0.11**, `hidapi` **0.16.0**, and QMK CLI **1.1.8** with MILC **1.9.1** in the Python environment. Prefer these known-working tools for this branch. A toolchain upgrade is a separate change.

If the Python environment is missing, recreate it without modifying system Python:

```sh
uv venv "$Q3_WORKSPACE/tools/qmk-venv"
uv pip install --python "$Q3_WORKSPACE/tools/qmk-venv/bin/python" \
  'qmk==1.1.8' 'milc==1.9.1' -r requirements.txt
```

The relevant Homebrew packages are `osx-cross/arm/arm-none-eabi-gcc@8`, its `arm-none-eabi-binutils` dependency, `make`, `dfu-util`, and `hidapi`. Check installed versions before installing anything. Do not run a blanket Homebrew upgrade or change shell startup files for this task. Compiler/binutils are keg-only; the PATH above is sufficient.

Check the pinned libraries:

```sh
git submodule status lib/chibios lib/chibios-contrib lib/lufa lib/printf
```

If absent, initialize those libraries at the repository's recorded commits:

```sh
git submodule update --init --depth 1 lib/chibios lib/chibios-contrib lib/lufa lib/printf
```

An ARM build still needs LUFA's USB headers. `SKIP_GIT=yes` below prevents QMK from automatically fetching unrelated submodules; it does not make missing or mismatched required libraries acceptable.

## Inspect and snapshot before changing anything

```sh
git status --short
hidutil list --matching '{"VendorID":13364,"ProductID":289}'
ioreg -p IOUSB -w 0 | rg -i 'keychron|STM32'
dfu-util -d 0483:df11 -l
```

Normal mode and DFU mode have different USB IDs. No Raw HID interface in normal mode strongly suggests the installed firmware lacks VIA support. A keyboard definition cannot add firmware features. Verify the JSON's VID/PID and 6×16 matrix before loading one.

**USB access can be hidden by the execution sandbox.** In this setup, `dfu-util -l` initially printed only its banner even though `ioreg` showed the bootloader. Running the same command with the execution tool's approved unsandboxed USB access exposed it. Use the runner's supported permission mechanism when needed; do not mistake a sandbox visibility issue for a broken keyboard. Root/sudo was not needed.

Close other active VIA/Launcher sessions if they interfere with HID queries. The bundled helper sends only getter commands:

```sh
python util/q3_via.py --output "$Q3_RUN/before-via.json"
```

It records numeric keycodes for every layer, both knob directions, layout options, firmware/protocol versions, and the raw macro buffer. Its `q3-via-snapshot-v1` JSON is an **inspection/archive format**, not a file to upload through VIA's Save/Load UI. It does not snapshot RGB configuration. For convenient restoration of VIA edits, also use VIA's own layout/macro export while the keyboard still works normally. A full flash backup below preserves the emulated EEPROM if it has not already been reset.

The helper was verified against protocol 12. Review compatibility before adapting it to a future protocol. It never changes keycodes, resets EEPROM, enters the bootloader, or flashes firmware.

## Edit and build

Make the smallest change in the selected keymap's `keymap.c`, `rules.mk`, or `config.h`. Keep keymap/encoder layer counts consistent. Do not bypass QMK's layer-count or EEPROM capacity assertions to force a build through.

```sh
gmake "keychron/q3/ansi_encoder:$Q3_KEYMAP" SKIP_GIT=yes -j4 \
  > "$Q3_RUN/build.log" 2>&1
```

Check the exit code and build log before copying outputs. A failed build can leave an older binary behind. After a successful build:

```sh
cp "keychron_q3_ansi_encoder_${Q3_KEYMAP}.bin" "$Q3_RUN/firmware.bin"
cp ".build/keychron_q3_ansi_encoder_${Q3_KEYMAP}.elf" "$Q3_RUN/firmware.elf"
git rev-parse HEAD > "$Q3_RUN/source-commit.txt"
git diff --binary > "$Q3_RUN/source-working-tree.patch"
shasum -a 256 "$Q3_RUN/firmware.bin" "$Q3_RUN/firmware.elf"
git diff --check
```

Keep the matching `.bin` and `.elf` together; the helper uses ELF symbols to locate the compiled defaults inside the binary. Inspect build flags for `-DVIA_ENABLE`, `-DRAW_ENABLE`, and `-DENCODER_MAP_ENABLE` when diagnosing VIA. `arm-none-eabi-nm` should find `RawReport`, `raw_hid_receive`, `via_init`, and `dynamic_keymap_get_layer_count` in this non-LTO build.

Editing or compiling is not a request to reflash the attached keyboard. If the current request authorizes flashing, prepare the concrete image and backup, then proceed once the necessary physical bootloader step is complete; do not repeatedly ask for authorization already given.

## Enter DFU and back up installed flash

Ask the owner to perform the physical step; an agent cannot press the PCB button remotely. Keep another keyboard or another way to interact with the computer available.

- **For recovery or preserving current EEPROM:** unplug the Q3, remove the spacebar keycap, hold the small PCB button **left of the spacebar switch**, reconnect USB, then release the button. This uses the hardware bootloader entry and does not depend on a working QMK keymap.
- **Convenient entry with working QMK firmware:** hold Esc while reconnecting, then release Esc. This is Bootmagic and **also resets saved EEPROM settings**. Export VIA settings first. Do not use this method if the goal is to capture untouched runtime settings.

```sh
dfu-util -d 0483:df11 -l
```

Identify the actual device and set `Q3_DFU_SERIAL` from the listing. The serial seen during the successful session was `208339A14834`; do not assume it identifies every future attached device. The tested internal-flash descriptor was `@Internal Flash /0x08000000/0128*0002Kg`: 128 × 2 KiB = 262144 bytes. Confirm capacity before using that length on another device/revision.

```sh
export Q3_DFU_SERIAL=208339A14834  # replace with the serial just observed
test ! -e "$Q3_RUN/pre-flash-full.bin" && \
  dfu-util -d 0483:df11 -S "$Q3_DFU_SERIAL" -a 0 \
    -s 0x08000000:262144 -U "$Q3_RUN/pre-flash-full.bin"
wc -c "$Q3_RUN/pre-flash-full.bin"
shasum -a 256 "$Q3_RUN/pre-flash-full.bin"
```

Require a successful upload and exactly 262144 bytes for this device. Keep the readback, size, checksum, device identity, and provenance. A source rebuild is a fallback, **not an exact installed-image backup**. If upload is blocked by read protection, report that limitation and retain existing fallbacks. Do not use `read-unprotect` to obtain a backup: it can erase flash.

## Flash and verify

Use **alternate setting 0 (internal flash)** and bind the command to the observed serial:

```sh
dfu-util -d 0483:df11 -S "$Q3_DFU_SERIAL" -a 0 \
  -s 0x08000000:leave -D "$Q3_RUN/firmware.bin"
```

This is the command pattern used by QMK's STM32 DFU target. Never substitute alternate settings 1 (option bytes), 2 (OTP), or 3 (device features), or change read protection/boot options as part of routine flashing. Do not add mass-erase/unprotect options. Keep USB connected until the write completes, and wait for the flashing process to exit before probing the device.

Require `File downloaded successfully` and successful exit. That confirms transfer, not working keyboard behavior. The successful session required unplugging/reconnecting **normally, without holding keys**, before macOS created the keyboard and VIA HID interfaces. If only the USB product name appears, try that reconnect before concluding the firmware failed.

```sh
python util/q3_via.py --output "$Q3_RUN/after-via.json" \
  --firmware "$Q3_RUN/firmware.bin" --elf "$Q3_RUN/firmware.elf"
```

For the six-layer deployment, expect protocol 12, six layers, 576 matching matrix entries, and 12 matching encoder directions. Comparison mismatch exits with code 2 but saves the snapshot; it may indicate intentional persistent VIA edits. Review the differences before any reset. Exit code 1 indicates a tool/communication error. An existing output path is never overwritten.

Finally, test physical typing/knob behavior and open [usevia.app](https://usevia.app/) in Chrome or another WebHID-capable Chromium browser. Authorize the Q3. The keyboard should be recognized automatically; the matching Q3 ANSI knob V3 definition is available as a fallback in the artifacts noted below. Do not import a Q3 Pro definition. VIA's JSON definition version and firmware protocol number are different things.

If browser control is unavailable, give the owner these steps and ask them to verify the UI. Report direct protocol verification separately from a successful web UI test; record the owner's confirmation when received. Do not claim to have tested typing or the UI from a successful flash alone.

VIA's EEPROM validity marker in this branch includes the firmware build date. Reflashing may preserve runtime maps or initialize source defaults depending on EEPROM validity. A same-day rebuild is not a reliable reset mechanism. Export first and make an explicit plan for preserving live edits versus intentionally resetting to changed source defaults.

## Recovery and known artifacts

If normal typing or Esc boot entry fails, use the physical PCB button under the spacebar to re-enter DFU. Reflash the captured full internal-flash image with the same serial-bound, alternate-0 command above, substituting the backup path for `firmware.bin`. A full readback restore also restores its captured EEPROM state. A ROM bootloader normally remains available after an ordinary bad application flash.

Existing fallbacks outside Git, verified during the 2026-12-07 session:

- `$Q3_WORKSPACE/artifacts/recovery/q3-pre-flash-2026-12-07.bin`: successful **262144-byte full readback**, captured before our first firmware write. Bootmagic had already been used to enter DFU, so do not describe it as a backup of untouched pre-Bootmagic settings. Matching metadata/checksum is in the adjacent `.json`.
- `$Q3_WORKSPACE/artifacts/deploy_20250922v3/deploy_20250922v3-original.bin`: rebuilt unmodified deployment, without VIA; not a device readback.
- `$Q3_WORKSPACE/artifacts/deploy_20250922v3/deploy_20250922v3-via.bin` and matching `.elf`: successfully flashed VIA-enabled deployment.
- `$Q3_WORKSPACE/artifacts/recovery/q3-ansi-knob-keychron-v1.7.bin`: official Keychron Q3 ANSI knob stock firmware; restores the stock layout. Provenance/checksum is in `keychron-stock-recovery.json`.
- `$Q3_WORKSPACE/artifacts/deploy_20250922v3/`: build logs, `build.json`, direct `live-verification.json`, and `q3-ansi-knob.via.json`.

These files may not exist on another checkout/computer; check before relying on them. Keep backups and generated artifacts outside the repository, and do not overwrite the only known-good image. Record each new run's hashes, source commit/patch, device identity, backup location, transfer result, live verification, and UI confirmation. Update this guide's current-deployment information when the owner confirms a new deployment.

References:

- [Keychron Q3 hardware reset and flashing procedure](https://keychronsupport.zendesk.com/hc/en-us/articles/8914576001943-How-to-Factory-Reset-or-Flash-Firmware-for-Your-Keychron-Q3-keyboard)
- [Current Keychron firmware and JSON downloads](https://www.keychron.com/pages/firmware-and-json-files-of-the-keychron-qmk-keyboards) — the older support article's v1.5 firmware link returned 404; the current page supplied v1.7.
- [QMK STM32 DFU instructions](https://docs.qmk.fm/flashing#stm32-apm32-dfu)
- [VIA firmware configuration](https://www.caniusevia.com/docs/configuring_qmk/)
- Local implementation: `platforms/chibios/bootloader.mk`, `quantum/via.c`, `quantum/via.h`, `quantum/dynamic_keymap.c`, and `quantum/keymap_introspection.c`.
