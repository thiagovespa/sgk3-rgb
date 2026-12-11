# Sharkoon SKILLER MECH SGK3 — USB lighting protocol

Obtained by static analysis of the official Windows software
(`SKILLER MECH SGK3.exe`, package `SKILLER SGK3 BPT 1.01.04.10`) for
interoperability, then verified on a real keyboard (ABNT2 layout). No vendor
code or assets are included in this repository.

The controller is a SONiX chip using what OpenRGB calls the "EVision" protocol
family, so other `0c45:xxxx` keyboards may behave similarly.

## Device

| | |
|---|---|
| VID:PID | `0c45:8513` ("SONiX USB DEVICE") |
| Interface | 1 (interface 0 is the boot keyboard) |
| Usage page / usage | `0xFF1C` / `0x92` |
| Report | ID `0x04`, 63 bytes out + 63 bytes in (64 with the ID) |

On Linux this is the `hidraw` node whose report descriptor contains
`06 1C FF`. Write 64 bytes (report ID first); the reply arrives as an input
report with the same layout.

## Packet

```
offset  0     1    2    3    4     5    6    7       8 .. 63
        04  chkL chkH  cmd  len  offL offH  status  data
```

* `chk` = 16-bit little-endian sum of bytes `3..63`.
* `status` is `0` in requests. In replies, `0x01` = OK; `0xFF`/`0xFE` = busy or
  error (the official app retries up to 3 times, 10 ms apart).
* The reply echoes bytes `0..6`; read data starts at byte 8.

## Commands

| cmd | name | len | offset | notes |
|---|---|---|---|---|
| `01` | begin | – | – | sent before a batch of writes |
| `02` | end | – | – | sent after the writes; the app waits 10 ms first. Applies the change |
| `03` | read global | `2c` | – | |
| `04` | write global | `2c` | – | read-modify-write of the 44-byte block |
| `05` | read config | ≤`38` | byte offset | profile area, see below |
| `06` | write config | ≤`38` | byte offset | |
| `10` | read colors | ≤`36` | byte offset | per-key RGB area (unused by the app) |
| `11` | write colors | ≤`36` | byte offset | per-key RGB area |
| `07` | read keymap | ≤`38` | `profile*0x17a + n` | see "Keymap" below |
| `08` | write keymap | ≤`38` | `profile*0x17a + n` | |
| `09` | read macros | ≤`38` | byte offset | see "Macros" below |
| `0a` | write macros | ≤`38` | byte offset | |
| `0b`–`0e`, `0f` | – | | | not used for lighting or macros; not documented |

Reads (`03`, `05`) are standalone. The app wraps writes as
`01`, one or more of `06` or `11`, then `02`.

## Global block (cmd 03/04, 44 bytes)

| offset | meaning |
|---|---|
| `00..01` | `aa 55` signature |
| `0a` | active profile (0–2) |
| `0b` | macro memory size (the app uses `value << 7`) |
| `10..22` | list of lighting modes the firmware supports |

Observed on an SGK3:

```
aa 55 02 15 00 00 00 00 00 00 00 50 00 00 00 00
01 02 03 04 05 06 07 08 09 0a 0b 0c 0d 0e 0f 00 10 12 14 00 ...
```

Mode `0x11` is missing from the list.

## Profile config (cmd 05/06)

There are 3 profiles of `0x2a` bytes each, at offset `profile * 0x2a`.

| offset | field | values |
|---|---|---|
| `00` | mode | see table below |
| `01` | brightness | `0` (off) to `5` (max, factory default). The firmware accepts 6–8, but they come out dimmer than 5 |
| `02` | speed | `0` = fastest. Linear: in Breathing mode, one cycle ≈ 1.6 s + 2.5 s × speed (measured 0, 4, 5, 6, 10; no cap seen) |
| `03` | direction | `00` / `ff` |
| `04` | random/rainbow colour | `00` = use colour below, `01` = random |
| `05..07` | colour | R, G, B |
| `09..0b` | 3 bytes written along with per-key colours | unknown |
| `0f` | USB polling rate (per the app's UI, 4 options) | **No measurable effect on this SGK3.** With `0` and `3` (after replugging), `bInterval` stayed at 1 (1000 Hz), and key reports stayed quantised at ~5.7 ms in both cases. The ~5.7 ms is probably the matrix scan. Factory value: `0` |
| `11` | flag (0/1) | unknown |
| `12`, `13` | mode-7 specific flags | |
| `19..1b`, `1c` | secondary colour + enable flag | |
| `1e..20`, `21` | secondary colour + enable flag | |

### Modes

IDs and names as in the official software (`language.ini`, section `[Mode2]`):

| id | name | | id | name |
|---|---|---|---|---|
| `01` | Go with the stream | | `0b` | Flowers blooming |
| `02` | Clouds fly | | `0c` | Swift action |
| `03` | Winding paths | | `0d` | Hurricane |
| `04` | The trial of light | | `0e` | Accumulate |
| `05` | Breathing | | `0f` | Digital Times |
| `06` | Normally on (static) | | `10` | Both ways |
| `07` | Pass without trace (reactive) | | `11` | Surmount (not advertised by SGK3) |
| `08` | Ripple graff | | `12` | Fast and the Furious |
| `09` | Fast run without trace | | `14` | Custom per-key |
| `0a` | Snow winter jasmine | | | |

## Per-key colours (cmd 11)

* Offset is `profile * 0x200 + led * 3`; the data is `R G B` per LED.
* The app sends 18 LEDs (54 bytes) per packet, 8 packets per profile.
* Set mode `0x14` to display these colours.

LED index = `row * 21 + column` on a 6×21 grid:

```
  0   1   2   3   4   5   6   7   8   9  10  11  12   .  14  15  16   .   .   .   .
 21  22  23  24  25  26  27  28  29  30  31  32  33  34  35  36  37  38  39  40  41
 42  43  44  45  46  47  48  49  50  51  52  53  54  55  56  57  58  59  60  61  62
 63  64  65  66  67  68  69  70  71  72  73  74   .  76   .   .   .  80  81  82   .
 84  85  86  87  88  89  90  91  92  93  94  95   .  97   .  99   . 101 102 103 104
105 106 107 108 109   . 111 112 113   .   .   .   .   . 119 120 121   . 123 124   .
```

The bottom row was verified on hardware:

| LED | key |
|---|---|
| 108 | Space |
| 109 | AltGr |
| 111 | Menu |
| 113 | Right Ctrl |
| 112 | lit nothing (probably Fn) |

Other verified LEDs:

| LED | key |
|---|---|
| 55 | the ISO `#` position (`] } º` on ABNT2) |
| 85 | the ISO `\` position |
| 76 | Enter |
| 97 | Right Shift |

`sgk3.py keys` prints the full map.

## Keymap (cmd 07/08)

Each profile has `0x17a` bytes: 126 matrix positions × 3 bytes, at offset
`profile * 0x17a`. A position is `column * 6 + row` of the switch matrix. This
is **not** the LED index.

| entry | meaning |
|---|---|
| `02 02 uu` | HID keyboard usage `uu` |
| `02 01 mm` | modifier, mask `mm` (`01` LCtrl, `02` LShift, `04` LAlt, `08` LGUI, `10` RCtrl, `20` RShift, `40` RAlt, `80` RGUI) |
| `03 lo hi` | consumer usage (`e9 00` Vol+, `ea 00` Vol−, `cd 00` Play/Pause, `83 01` Media player) |
| `05 01 nn` | run macro `nn` |
| `05 02 xx` | Fn |
| `02 00 00` | unused matrix position |
| `ff ff ff` | never written. **The key is dead**: the firmware does not fall back to the default. Profiles 2 and 3 came from the factory with such ranges (Backspace, Enter, arrows, numpad on profile 2; Esc, Tab, Caps on profile 3). Tools must write the factory entry there. |

The factory keymap of an ABNT2 unit is embedded in `sgk3.py` (`FACTORY_KEYMAP`).

Verified on hardware: a key remapped to a key (`02 02`), to a modifier
(`02 01`), to a consumer usage (`03`), and disabled (`02 00 00`). Writing the
keymap alone, inside `01` … `02`, takes effect immediately.

## Macros (cmd 09/0a)

There is a single macro area shared by all profiles. Its size is
`global[0x0b] << 7` (`0x50 << 7` = 10240 bytes on this unit). An empty area
reads as `ff`. The app writes the area and the keymap inside one `01` … `02`
batch.

```
0x00  aa 55            magic
0x02  u16 total size   (header + offset table + macros)
0x04  u16 N            number of macros
0x06  u16 names flag   1 = each macro ends with a UTF-16 name
0x08  8 bytes          zero
0x10  u16 offset[N]    absolute offset of each macro
...   macro:
        u16 action count
        u8  repeat count
        u8  name length (UTF-16 chars, 0 without names)
        action[count], 4 bytes each:
          u16 w0 = delay/10 ms (bits 0-11)
                 | 0x2000 keyboard / 0x3000 consumer / 0x4000 mouse
                 | 0x8000 = PRESS (without it the action is a release)
          u16 w1 = keyboard: byte 01 + modifier mask, or byte 02 + HID usage
                   consumer: usage
        name (optional)
```

Verified on hardware: text with Shift, `repeat`, 300 ms delays, two macros at
once, and removing a macro, which re-indexes the others.
