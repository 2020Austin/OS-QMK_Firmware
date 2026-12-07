#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Read Q3 VIA settings and optionally compare them with compiled defaults.

This tool sends getter commands only. Its JSON is an inspection/archive format,
not a VIA Save/Load layout file. See AGENTS.md for setup and flashing procedures.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys


VID, PID = 0x3434, 0x0121
ROWS, COLS = 6, 16
FLASH_BASE = 0x08000000
READ_COMMANDS = {0x01, 0x02, 0x0C, 0x0D, 0x0E, 0x11, 0x12, 0x14}


def read_settings():
    import hid

    devices = hid.enumerate(VID, PID)
    candidates = [d for d in devices if d['usage_page'] == 0xFF60 and d['usage'] == 0x61]
    if len(candidates) != 1:
        usages = [(d['usage_page'], d['usage']) for d in devices]
        raise RuntimeError(f'Expected one Q3 VIA interface; found {len(candidates)}. HID usages: {usages}. Check USB mode, reconnect normally, and close other configurators.')

    info = candidates[0]
    with hid.Device(path=info['path']) as device:
        def query(command, *args):
            if command not in READ_COMMANDS or (command == 0x02 and args not in [(0x02,), (0x04,)]):
                raise ValueError('Only non-mutating VIA getters are allowed')
            packet = bytes([command, *args])
            if len(packet) > 32:
                raise ValueError('VIA packet exceeds 32 bytes')
            device.write(b'\0' + packet.ljust(32, b'\0'))
            response = device.read(32, timeout=2000)
            if len(response) != 32 or response[0] != command:
                raise RuntimeError(f'Invalid response to {command:#x}: {response.hex()}. Close VIA/Launcher and retry.')
            return response

        def buffer(command, length):
            data = bytearray()
            for offset in range(0, length, 28):
                size = min(28, length - offset)
                response = query(command, offset >> 8, offset & 255, size)
                if response[1:4] != bytes([offset >> 8, offset & 255, size]):
                    raise RuntimeError('VIA buffer response does not match the requested offset/size')
                data.extend(response[4:4 + size])
            return bytes(data)

        protocol = int.from_bytes(query(0x01)[1:3], 'big')
        if protocol != 12:
            raise RuntimeError(f'This helper was verified with VIA protocol 12; device reports {protocol}. Review protocol compatibility before updating the helper.')
        layers = query(0x11)[1]
        if not 1 <= layers <= 32:
            raise RuntimeError(f'Invalid VIA layer count: {layers}')
        raw_keys = buffer(0x12, layers * ROWS * COLS * 2)
        keycodes = struct.unpack('>' + 'H' * (len(raw_keys) // 2), raw_keys)
        encoders = []
        for layer in range(layers):
            encoders.append({
                'clockwise': int.from_bytes(query(0x14, layer, 0, 1)[4:6], 'big'),
                'counterclockwise': int.from_bytes(query(0x14, layer, 0, 0)[4:6], 'big'),
            })
        macro_count = query(0x0C)[1]
        macro_bytes = int.from_bytes(query(0x0D)[1:3], 'big')
        return {
            'format': 'q3-via-snapshot-v1',
            'captured_at': datetime.now(timezone.utc).isoformat(),
            'device': {key: info.get(key) for key in ['vendor_id', 'product_id', 'product_string', 'manufacturer_string', 'serial_number', 'release_number']},
            'via_protocol': protocol,
            'matrix': {'rows': ROWS, 'cols': COLS},
            'layer_count': layers,
            'keymaps': [list(keycodes[start:start + ROWS * COLS]) for start in range(0, len(keycodes), ROWS * COLS)],
            'encoders': encoders,
            'layout_options': int.from_bytes(query(0x02, 0x02)[2:6], 'big'),
            'firmware_version': int.from_bytes(query(0x02, 0x04)[2:6], 'big'),
            'macro_count': macro_count,
            'macro_buffer_hex': buffer(0x0E, macro_bytes).hex(),
        }


def compare_defaults(snapshot, firmware_path, elf_path, nm):
    firmware = firmware_path.read_bytes()
    output = subprocess.check_output([nm, '-S', str(elf_path)], text=True)
    symbols = {}
    for line in output.splitlines():
        fields = line.split()
        if len(fields) == 4 and fields[3] in ['keymaps', 'encoder_map']:
            symbols[fields[3]] = (int(fields[0], 16) - FLASH_BASE, int(fields[1], 16))

    def values(name, count):
        if name not in symbols:
            raise RuntimeError(f'ELF is missing {name}; use the matching non-stripped Q3 ELF')
        offset, size = symbols[name]
        if size != count * 2 or offset < 0 or offset + size > len(firmware):
            raise RuntimeError(f'Unexpected size/address for {name}; check the matching firmware, ELF, and layer count')
        return struct.unpack('<' + 'H' * count, firmware[offset:offset + size])

    live_keys = [code for layer in snapshot['keymaps'] for code in layer]
    expected_keys = values('keymaps', len(live_keys))
    live_encoders = [encoder[direction] for encoder in snapshot['encoders'] for direction in ['clockwise', 'counterclockwise']]
    expected_encoders = values('encoder_map', len(live_encoders))
    return {
        'firmware_sha256': hashlib.sha256(firmware).hexdigest(),
        'elf_sha256': hashlib.sha256(elf_path.read_bytes()).hexdigest(),
        'matrix_entries_compared': len(live_keys),
        'encoder_entries_compared': len(live_encoders),
        'keymaps_match': tuple(live_keys) == expected_keys,
        'encoders_match': tuple(live_encoders) == expected_encoders,
        'keymap_differences': [
            {'layer': i // (ROWS * COLS), 'row': (i % (ROWS * COLS)) // COLS, 'col': i % COLS, 'live': live, 'compiled': expected}
            for i, (live, expected) in enumerate(zip(live_keys, expected_keys)) if live != expected
        ],
        'encoder_differences': [
            {'layer': i // 2, 'direction': 'clockwise' if i % 2 == 0 else 'counterclockwise', 'live': live, 'compiled': expected}
            for i, (live, expected) in enumerate(zip(live_encoders, expected_encoders)) if live != expected
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Save a new snapshot file; existing files are never overwritten')
    parser.add_argument('--firmware', type=Path, help='Compare live settings with defaults in this Q3 binary')
    parser.add_argument('--elf', type=Path, help='Matching ELF containing keymaps/encoder_map symbols')
    parser.add_argument('--nm', default=shutil.which('arm-none-eabi-nm') or '/opt/homebrew/opt/arm-none-eabi-binutils/bin/arm-none-eabi-nm')
    args = parser.parse_args()
    if bool(args.firmware) != bool(args.elf):
        parser.error('--firmware and --elf must be supplied together')
    if args.output and args.output.exists():
        parser.error(f'Refusing to overwrite {args.output}')
    snapshot = read_settings()
    if args.firmware:
        snapshot['comparison'] = compare_defaults(snapshot, args.firmware, args.elf, args.nm)
    encoded = json.dumps(snapshot, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x') as output:
            output.write(encoded)
        print(json.dumps({'snapshot': str(args.output), 'via_protocol': snapshot['via_protocol'], 'layers': snapshot['layer_count'], 'comparison': snapshot.get('comparison')}, indent=2))
    else:
        print(encoded, end='')
    comparison = snapshot.get('comparison')
    return 2 if comparison and not (comparison['keymaps_match'] and comparison['encoders_match']) else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as error:
        print(f'q3_via: {error}', file=sys.stderr)
        sys.exit(1)
