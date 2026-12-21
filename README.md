# sgk3-rgb

Lighting, macros and key remapping on Linux for the **Sharkoon SKILLER MECH
SGK3** keyboard (USB `0c45:8513`). Sharkoon only ships a Windows tool, and it
doesn't run under Wine. sgk3-rgb replaces it with a command-line tool and a
GTK 4 interface that talk to the keyboard through `hidraw`.

![The SGK3 lit up](docs/images/keyboard.jpg)

* Switch between the 19 built-in effects, with colour, brightness, speed and
  direction.
* Paint per-key colours on a drawing of the keyboard.
* Store macros in the keyboard: text or key sequences, with repeat and delay.
* Remap or disable keys.
* Use the three profiles, with a one-click gamer profile and an automatic
  day/night switch.
* Back up and restore the keyboard's stored configuration.

![Per-key colours of the gamer profile in sgk3-gui](docs/images/gui-per-key.png)

Everything is stored in the keyboard's own memory, so settings persist after a
reboot and on other computers. The command-line tool needs only the Python
standard library.

The protocol is documented in [PROTOCOL.md](https://github.com/thiagovespa/sgk3-rgb/blob/master/PROTOCOL.md).

**OpenRGB:** the lighting protocol is OpenRGB's existing "EVision" driver; only
the PID was missing. It was added in
[OpenRGB !3957](https://gitlab.com/CalcProgrammer1/OpenRGB/-/merge_requests/3957),
merged on 2026-12-12 and labelled for release 1.2; until then, use a build from
`master`. Macros and remapping are only in this tool.

## Install

**Gentoo**, from the [vespa overlay](https://github.com/thiagovespa/vespa-overlay):

```sh
sudo eselect repository enable vespa && sudo emaint sync -r vespa
sudo emerge app-misc/sgk3-rgb        # USE=gui (default) adds the graphical interface
```

The package installs the `sgk3` and `sgk3-gui` commands, the menu entry and the
udev rule.

**Debian 13+ / Ubuntu 24.04+ and Fedora 44/45:** download the `.deb` or `.rpm` from
the [latest release](https://github.com/thiagovespa/sgk3-rgb/releases/latest):

```sh
sudo apt install ./sgk3-rgb_*_all.deb             # Debian, Ubuntu
sudo dnf install ./sgk3-rgb-*.fc45.noarch.rpm      # Fedora (pick fc44 or fc45)
```

These packages also install the udev rule and the menu entry.

**Any distribution, with pipx:** `pipx install sgk3-rgb-*.tar.gz` (from the
release). You then need to install the udev rule by hand, as in *From source*
below. The GUI needs PyGObject, GTK 4 and libadwaita from your distribution;
with pipx, use `pipx install --system-site-packages`.

**From source:**

```sh
git clone https://github.com/thiagovespa/sgk3-rgb && cd sgk3-rgb
sudo cp 70-sgk3.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw
```

The udev rule grants the logged-in user access **only to the configuration
interface**. The interface that carries your keystrokes stays root-only.
Without the rule, run the script with `sudo`.

## Graphical interface

```sh
./sgk3_gui.py
```

The interface needs GTK 4, libadwaita 1.5+ and PyGObject, which most desktops
already have. It has five tabs:

| Tab | What it does |
|---|---|
| Lighting | Effect, colour, brightness and speed for the profile you are editing |
| Per-key colours | Paint the ABNT2 keyboard drawing |
| Macros | Record, list and remove macros |
| Keys | Remap or disable keys |
| Gamer | Set up and switch to the gaming profile |

The profile selector is in the header bar. Nothing is written to the keyboard
until you click *Apply*.

## Day and night profiles

`sgk3 auto` activates one profile during the day and another at night. A
systemd user timer can run it at 07:00 and 18:00, and also at login:

```sh
mkdir -p ~/.config/systemd/user
cp data/systemd/sgk3-auto.service data/systemd/sgk3-auto.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now sgk3-auto.timer
```

Adjust the hours in both files. If another profile is active, such as the gamer
profile, `sgk3 auto` leaves it alone. Each switch writes only one byte to the
keyboard.

## Gamer mode

Profile 3 becomes the gaming profile:

* WASD and the arrow keys are red, the nearby action keys are orange, and the
  remaining keys are green. You can change all three colours.
* The Windows and Menu keys are disabled, in that profile only.
* Optional suggested macros: F9 types `gg` in chat, F10 types `glhf`, and F11
  presses E ten times.

```sh
./sgk3.py gamer setup --macro gg --macro glhf   # configure profile 3
./sgk3.py gamer on                              # switch to it
./sgk3.py gamer off                             # back to profile 1
./sgk3.py gamer undo                            # remove its disabled keys and macros
```

## Built-in Fn shortcuts

These shortcuts are handled by the keyboard firmware itself, so they work
without this tool and on any computer. The **Fn** key is the one with the
Skiller dragon logo, between AltGr and Menu. This list comes from the official
Sharkoon manual.

**Media (Fn + F1–F12)**

| Shortcut | Action | Shortcut | Action |
|---|---|---|---|
| Fn + F1 | Media player | Fn + F7 | Play/Pause |
| Fn + F2 | Volume down | Fn + F8 | Next track |
| Fn + F3 | Volume up | Fn + F9 | E-mail |
| Fn + F4 | Mute | Fn + F10 | Web browser |
| Fn + F5 | Stop | Fn + F11 | Calculator |
| Fn + F6 | Previous track | Fn + F12 | Search |

**Lighting**

| Shortcut | Action |
|---|---|
| Fn + `` ` `` (key left of 1) | Custom (per-key) lighting |
| Fn + `-` / Fn + `=` | Effect speed down / up |
| Fn + Insert / Home / PgUp | Effects 1–3 / 4–6 / 7–9 (each press steps to the next) |
| Fn + Delete / End / PgDn | Effects 10–12 / 13–15 / 16–17 |
| Fn + ↑ / Fn + ↓ | Brightness up / down |
| Fn + ← | Change the effect direction |
| Fn + → | Switch between rainbow and single colour |

**Other**

| Shortcut | Action |
|---|---|
| Fn + Windows | Lock / unlock the Windows key |
| Fn + W | Swap WASD and the arrow keys |
| Fn + Pause | Switch between N-key and 6-key rollover |

Things to know:

* **Fn + Windows locks the Windows key on every profile.** If the key stops
  working outside the gamer profile, press Fn + Windows again.
* **Fn + W swaps WASD and the arrows** until you press it again.
* **The lighting shortcuts change the active profile directly in the
  keyboard.** `sgk3 auto` and the day/night timer only switch which profile is
  active, so they do not undo these changes; use `sgk3 info` to see them.
* The manual lists no Fn shortcut for switching profiles.

## Usage

```sh
./sgk3.py backup original.json          # do this first
./sgk3.py info                          # active profile + settings of the 3 profiles
./sgk3.py mode static -c ff0000         # solid red
./sgk3.py mode breathing -r             # breathing, random colours
./sgk3.py mode wave -s 2 -d left        # wave, speed 2, leftwards
./sgk3.py set -b 3                      # brightness only
./sgk3.py profile 1                     # switch to profile 1
./sgk3.py colors --fill 000030 esc=ff0000 w=00ff00 a=00ff00 s=00ff00 d=00ff00
./sgk3.py keys                          # key names / LED indices
./sgk3.py macro set pause --text 'Oi!'               # Pause types "Oi!" (ABNT2)
./sgk3.py macro set scrlk --keys ctrl+c ctrl+v enter # key sequence
./sgk3.py macro set f12 --text ab --repeat 3 --delay 300
./sgk3.py macro list
./sgk3.py macro clear pause
./sgk3.py remap set caps lctrl                       # Caps Lock acts as Ctrl
./sgk3.py remap set scrlk mute                       # media key (volup, voldown, playpause, …)
./sgk3.py remap set pause none                       # disable a key
./sgk3.py remap list
./sgk3.py remap reset caps                           # or: remap reset --all
./sgk3.py restore original.json
```

> **Close OpenRGB (or any other RGB tool) first.** If two programs send
> commands at the same time, the firmware resets in the middle of a write. The
> tool refuses to run while another process has the keyboard open.
>
> **Every write goes to the keyboard's flash memory.** The firmware has no
> "direct" (volatile) mode, so a script that calls `colors` or `mode` in a loop
> to animate effects wears the flash out and briefly interrupts typing. Set a
> look once and let the keyboard's built-in effects do the animation.

Commands act on the active profile unless you pass `-p N`. Add `-v` to print
the raw packets.

Effects: `wave clouds winding spectrum breathing static reactive ripple
reactive-run snow flowers swift hurricane accumulate digital both-ways
surmount fast-furious custom`.

## Status

Tested on one SGK3 with the ABNT2 (Brazilian) layout.

**Working:**
* read and write of the profile settings
* static colour
* per-key colours
* the bottom-row LED map
* macros: text, key combos, repeat and delay (stored in the keyboard)
* key remapping: to another key, a modifier or a media key, or disabled

**Ranges:**
* Brightness: `0` (off) to `5` (maximum, the factory default). Values above 5
  are accepted but come out dimmer, so the tool rejects them.
* Speed: `0` is the fastest, and each level is slower by a fixed step. In
  Breathing mode one cycle took 1.64 s at 0, 11.4 s at 4, 14.0 s at 5,
  16.6 s at 6 and 26.5 s at 10 (≈ 1.6 s + 2.5 s per level), with no cap seen.

**Not supported:**
* USB polling rate: the app has a setting, but on this keyboard it changes
  nothing measurable (see PROTOCOL.md).

**Not done yet:**
* `--text` only knows the ABNT2 layout.

Reports from other layouts (US, DE, …) are welcome. Open an issue with the
output of `./sgk3.py -v info --raw`.

## How it was made

The protocol was recovered by static analysis of the official software
(v1.01.04.10) and then checked against the real device. No vendor code,
binaries or assets are in this repository. Not affiliated with Sharkoon.

## Em português

Iluminação, macros e remapeamento de teclas do Sharkoon SKILLER MECH SGK3 no
Linux, com linha de comando e interface gráfica. Instale a regra
udev como acima e use `./sgk3.py`. Os nomes de tecla do ABNT2 também funcionam:
`cedilha`, `til`, `acento`, `abre_colchete`, `fecha_colchete`,
`barra_invertida`, `altgr`.

Os atalhos do próprio teclado (Fn = tecla do dragão) estão na seção
*Built-in Fn shortcuts*. Atenção a dois deles: **Fn + Windows** trava a tecla
Windows e **Fn + W** troca WASD com as setas; apertar de novo desfaz.

## License

MIT
