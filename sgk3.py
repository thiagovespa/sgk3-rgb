#!/usr/bin/env python3
"""sgk3 - controle de iluminação do Sharkoon SKILLER MECH SGK3 no Linux.

Protocolo obtido por análise estática do software oficial para Windows
(SKILLER MECH SGK3.exe v1.01.04.10). Veja PROTOCOL.md.

Só usa a biblioteca padrão: fala com o teclado via /dev/hidrawN.
"""
from __future__ import annotations

import argparse
import errno
import glob
import json
import os
import select
import sys
import time

VID, PID = 0x0C45, 0x8513
USAGE_PAGE_MARK = bytes([0x06, 0x1C, 0xFF])  # Usage Page (Vendor 0xFF1C) no report descriptor

REPORT_ID = 0x04
PACKET = 64

CMD_BEGIN = 0x01
CMD_END = 0x02
CMD_READ_GLOBAL = 0x03
CMD_WRITE_GLOBAL = 0x04
CMD_READ_CONFIG = 0x05
CMD_WRITE_CONFIG = 0x06
CMD_READ_COLORS = 0x10
CMD_WRITE_COLORS = 0x11

GLOBAL_SIZE = 0x2C
GLOBAL_ACTIVE_PROFILE = 0x0A

PROFILE_SIZE = 0x2A
PROFILES = 3
CHUNK = 0x38  # o app lê cada perfil em blocos de até 0x38 bytes

# Campos dentro do bloco de 0x2a bytes de cada perfil
F_MODE = 0x00
F_BRIGHTNESS = 0x01
F_SPEED = 0x02
F_DIRECTION = 0x03
F_RANDOM = 0x04
F_COLOR = 0x05  # 3 bytes R,G,B
F_POLLING = 0x0F

COLORS_PER_PROFILE = 0x200  # deslocamento de cores por perfil (bytes)
LEDS = 126  # grade 6 x 21
LED_CHUNK = 18  # o app envia 18 LEDs (54 bytes) por pacote

MODES = {
    # id: (nome na CLI, nome no software oficial - seção [Mode2] do language.ini)
    0x01: ("wave", "Go with the stream"),
    0x02: ("clouds", "Clouds fly"),
    0x03: ("winding", "Winding paths"),
    0x04: ("spectrum", "The trial of light"),
    0x05: ("breathing", "Breathing"),
    0x06: ("static", "Normally on"),
    0x07: ("reactive", "Pass without trace"),
    0x08: ("ripple", "Ripple graff"),
    0x09: ("reactive-run", "Fast run without trace"),
    0x0A: ("snow", "Snow winter jasmine"),
    0x0B: ("flowers", "Flowers blooming"),
    0x0C: ("swift", "Swift action"),
    0x0D: ("hurricane", "Hurricane"),
    0x0E: ("accumulate", "Accumulate"),
    0x0F: ("digital", "Digital Times"),
    0x10: ("both-ways", "Both ways"),
    0x11: ("surmount", "Surmount"),
    0x12: ("fast-furious", "Fast and the Furious"),
    0x14: ("custom", "Coastal (per-key)"),
}
MODE_BY_NAME = {v[0]: k for k, v in MODES.items()}

GLOBAL_MODE_LIST = slice(0x10, 0x23)  # modos que o firmware anuncia


class DeviceError(RuntimeError):
    pass


# ---------------------------------------------------------------- transporte

def find_device() -> str:
    """Acha o /dev/hidrawN da interface de configuração (usage page 0xFF1C)."""
    want = f"0003:{VID:08X}:{PID:08X}"
    for node in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            with open(os.path.join(node, "device/uevent")) as f:
                if want not in f.read().upper():
                    continue
            with open(os.path.join(node, "device/report_descriptor"), "rb") as f:
                if USAGE_PAGE_MARK in f.read():
                    return "/dev/" + os.path.basename(node)
        except OSError:
            continue
    raise DeviceError("SGK3 (0c45:8513) não encontrado.")


def checksum(pkt: bytearray) -> None:
    s = sum(pkt[3:PACKET])
    pkt[1] = s & 0xFF
    pkt[2] = (s >> 8) & 0xFF


class SGK3:
    def __init__(self, path: str | None = None, verbose: bool = False, timeout: float = 1.0):
        self.path = path or find_device()
        self.verbose = verbose
        self.timeout = timeout
        try:
            self.fd = os.open(self.path, os.O_RDWR)
        except PermissionError as e:
            raise DeviceError(
                f"sem permissão em {self.path}. Instale a regra udev (veja README) "
                f"ou rode com sudo."
            ) from e

    def close(self) -> None:
        os.close(self.fd)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def _drain(self) -> None:
        while select.select([self.fd], [], [], 0)[0]:
            os.read(self.fd, PACKET)

    def transfer(self, cmd: int, length: int = 0, offset: int = 0, data: bytes = b"") -> bytes:
        pkt = bytearray(PACKET)
        pkt[0] = REPORT_ID
        pkt[3] = cmd
        pkt[4] = length
        pkt[5] = offset & 0xFF
        pkt[6] = (offset >> 8) & 0xFF
        pkt[7] = 0
        pkt[8:8 + len(data)] = data
        checksum(pkt)
        for attempt in range(3):
            self._drain()
            if self.verbose:
                print(">>", pkt.hex(" "), file=sys.stderr)
            os.write(self.fd, bytes(pkt))
            deadline = time.monotonic() + self.timeout
            while True:
                left = deadline - time.monotonic()
                if left <= 0 or not select.select([self.fd], [], [], left)[0]:
                    break
                resp = os.read(self.fd, PACKET)
                if self.verbose:
                    print("<<", resp.hex(" "), file=sys.stderr)
                if len(resp) < 8 or resp[0] != REPORT_ID or resp[3] != cmd:
                    continue
                if resp[7] in (0xFF, 0xFE):
                    break  # teclado ocupado/erro: o app original tenta de novo
                return resp
            time.sleep(0.01)
        raise DeviceError(f"sem resposta válida ao comando 0x{cmd:02x}")

    # ------------------------------------------------------------ comandos

    def begin(self) -> None:
        self.transfer(CMD_BEGIN)

    def end(self) -> None:
        time.sleep(0.01)  # o app espera 10 ms antes do END
        self.transfer(CMD_END)

    def read_global(self) -> bytearray:
        r = self.transfer(CMD_READ_GLOBAL, GLOBAL_SIZE)
        return bytearray(r[8:8 + GLOBAL_SIZE])

    def write_global(self, data: bytes) -> None:
        assert len(data) == GLOBAL_SIZE
        self.transfer(CMD_WRITE_GLOBAL, GLOBAL_SIZE, 0, data)

    def read_config(self, offset: int, length: int) -> bytes:
        out = b""
        while length > 0:
            n = min(length, CHUNK)
            r = self.transfer(CMD_READ_CONFIG, n, offset)
            out += r[8:8 + n]
            offset += n
            length -= n
        return out

    def write_config(self, offset: int, data: bytes) -> None:
        while data:
            n = min(len(data), CHUNK)
            self.transfer(CMD_WRITE_CONFIG, n, offset, data[:n])
            offset += n
            data = data[n:]

    def read_profile(self, p: int) -> bytes:
        return self.read_config(p * PROFILE_SIZE, PROFILE_SIZE)

    def active_profile(self) -> int:
        return self.read_global()[GLOBAL_ACTIVE_PROFILE]

    def set_active_profile(self, p: int) -> None:
        g = self.read_global()
        g[GLOBAL_ACTIVE_PROFILE] = p
        self.write_global(bytes(g))

    def set_fields(self, p: int, fields: dict[int, bytes]) -> None:
        self.begin()
        try:
            for off, val in sorted(fields.items()):
                self.write_config(p * PROFILE_SIZE + off, val)
        finally:
            self.end()

    def write_colors(self, p: int, colors: list[tuple[int, int, int]]) -> None:
        """colors: LEDS tuplas (r,g,b) na ordem do índice de LED."""
        assert len(colors) == LEDS
        flat = bytes(c for rgb in colors for c in rgb)
        self.begin()
        try:
            for first in range(0, LEDS, LED_CHUNK):
                part = flat[first * 3:(first + LED_CHUNK) * 3]
                self.transfer(CMD_WRITE_COLORS, len(part),
                              p * COLORS_PER_PROFILE + first * 3, part)
        finally:
            self.end()


# ------------------------------------------------------------ mapa de teclas
# Índice do LED = linha * 21 + coluna (grade 6 x 21). Tabela extraída do
# software oficial; a fileira de baixo foi conferida no teclado real (ABNT2).
# Os nomes seguem a posição física no padrão US/ISO; veja ABNT2_ALIASES.
KEYMAP = {
    "esc": 0, "f1": 1, "f2": 2, "f3": 3, "f4": 4, "f5": 5, "f6": 6, "f7": 7,
    "f8": 8, "f9": 9, "f10": 10, "f11": 11, "f12": 12,
    "prtsc": 14, "scrlk": 15, "pause": 16,
    "grave": 21, "1": 22, "2": 23, "3": 24, "4": 25, "5": 26, "6": 27, "7": 28,
    "8": 29, "9": 30, "0": 31, "minus": 32, "equal": 33, "backspace": 34,
    "ins": 35, "home": 36, "pgup": 37,
    "numlock": 38, "kp/": 39, "kp*": 40, "kp-": 41,
    "tab": 42, "q": 43, "w": 44, "e": 45, "r": 46, "t": 47, "y": 48, "u": 49,
    "i": 50, "o": 51, "p": 52, "lbracket": 53, "rbracket": 54, "iso_hash": 55,
    "del": 56, "end": 57, "pgdn": 58, "kp7": 59, "kp8": 60, "kp9": 61, "kp+": 62,
    "caps": 63, "a": 64, "s": 65, "d": 66, "f": 67, "g": 68, "h": 69, "j": 70,
    "k": 71, "l": 72, "semicolon": 73, "quote": 74, "enter": 76,
    "kp4": 80, "kp5": 81, "kp6": 82,
    "lshift": 84, "iso_backslash": 85, "z": 86, "x": 87, "c": 88, "v": 89,
    "b": 90, "n": 91, "m": 92, "comma": 93, "dot": 94, "slash": 95,
    "rshift": 97, "up": 99,
    "kp1": 101, "kp2": 102, "kp3": 103, "kpenter": 104,
    "lctrl": 105, "lwin": 106, "lalt": 107, "space": 108, "ralt": 109,
    "menu": 111, "rctrl": 113, "left": 119, "down": 120, "right": 121,
    "kp0": 123, "kp.": 124,
}
# Índice 112 existe na tabela do software, mas não acendeu nenhuma tecla no
# teste (provavelmente o Fn, que não tem LED).

# Nomes das teclas no layout ABNT2 (mesma posição física).
ABNT2_ALIASES = {
    "acento": "lbracket",      # ´ `
    "abre_colchete": "rbracket",  # [ { ª
    "fecha_colchete": "iso_hash",  # ] } º
    "cedilha": "semicolon",    # ç
    "til": "quote",            # ~ ^
    "barra_invertida": "iso_backslash",  # \ |
    "ponto_e_virgula": "slash",  # ; :
    "altgr": "ralt",
    "aspas": "grave",          # ' "
}
for _alias, _key in ABNT2_ALIASES.items():
    KEYMAP[_alias] = KEYMAP[_key]


# ------------------------------------------------------------------ CLI

def parse_color(s: str) -> tuple[int, int, int]:
    s = s.lstrip("#")
    if len(s) != 6:
        raise argparse.ArgumentTypeError(f"cor inválida: {s} (use RRGGBB)")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def describe_profile(i: int, b: bytes) -> str:
    mode = MODES.get(b[F_MODE], (f"0x{b[F_MODE]:02x}", "?"))
    r, g, bl = b[F_COLOR:F_COLOR + 3]
    return (f"perfil {i}: modo={mode[0]} ({mode[1]}) brilho={b[F_BRIGHTNESS]} "
            f"velocidade={b[F_SPEED]} direção={b[F_DIRECTION]} "
            f"cor_aleatória={'sim' if b[F_RANDOM] else 'não'} cor=#{r:02x}{g:02x}{bl:02x} "
            f"polling(bruto)={b[F_POLLING]}")


def cmd_info(kb: SGK3, a) -> None:
    g = kb.read_global()
    print(f"dispositivo: {kb.path}")
    print(f"perfil ativo: {g[GLOBAL_ACTIVE_PROFILE]}")
    for p in range(PROFILES):
        b = kb.read_profile(p)
        print(describe_profile(p, b))
        if a.raw:
            print("   ", b.hex(" "))
    if a.raw:
        print("global:", g.hex(" "))


def cmd_backup(kb: SGK3, a) -> None:
    dump = {
        "device": f"{VID:04x}:{PID:04x}",
        "global": kb.read_global().hex(),
        "config": kb.read_config(0, PROFILE_SIZE * PROFILES).hex(),
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    with open(a.file, "w") as f:
        json.dump(dump, f, indent=2)
    print(f"backup salvo em {a.file}")


def cmd_restore(kb: SGK3, a) -> None:
    with open(a.file) as f:
        dump = json.load(f)
    cfg = bytes.fromhex(dump["config"])
    kb.begin()
    try:
        kb.write_config(0, cfg)
    finally:
        kb.end()
    kb.write_global(bytes.fromhex(dump["global"]))
    print("configuração restaurada")


def target_profile(kb: SGK3, a) -> int:
    return kb.active_profile() if a.profile is None else a.profile


def cmd_mode(kb: SGK3, a) -> None:
    p = target_profile(kb, a)
    mid = MODE_BY_NAME[a.name]
    if mid not in kb.read_global()[GLOBAL_MODE_LIST]:
        print(f"aviso: o firmware não anuncia o modo 0x{mid:02x}; enviando mesmo assim",
              file=sys.stderr)
    fields = {F_MODE: bytes([mid])}
    if a.color:
        fields[F_COLOR] = bytes(a.color)
        fields[F_RANDOM] = b"\x00"
    if a.random:
        fields[F_RANDOM] = b"\x01"
    if a.brightness is not None:
        fields[F_BRIGHTNESS] = bytes([a.brightness])
    if a.speed is not None:
        fields[F_SPEED] = bytes([a.speed])
    if a.direction is not None:
        fields[F_DIRECTION] = b"\x00" if a.direction == "left" else b"\xff"
    kb.set_fields(p, fields)
    print(describe_profile(p, kb.read_profile(p)))


def cmd_set(kb: SGK3, a) -> None:
    p = target_profile(kb, a)
    fields = {}
    if a.brightness is not None:
        fields[F_BRIGHTNESS] = bytes([a.brightness])
    if a.speed is not None:
        fields[F_SPEED] = bytes([a.speed])
    if a.color:
        fields[F_COLOR] = bytes(a.color)
        fields[F_RANDOM] = b"\x00"
    if not fields:
        sys.exit("nada para alterar")
    kb.set_fields(p, fields)
    print(describe_profile(p, kb.read_profile(p)))


def cmd_profile(kb: SGK3, a) -> None:
    kb.set_active_profile(a.n)
    print(f"perfil ativo: {kb.active_profile()}")


def build_colors(a) -> list[tuple[int, int, int]]:
    base = a.fill or (0, 0, 0)
    colors = [base] * LEDS
    for spec in a.keys or []:
        k, _, c = spec.partition("=")
        rgb = parse_color(c)
        if k.isdigit():
            colors[int(k)] = rgb
        elif k.lower() in KEYMAP:
            colors[KEYMAP[k.lower()]] = rgb
        else:
            sys.exit(f"tecla desconhecida: {k} (use 'sgk3 keys' para listar)")
    return colors


def cmd_colors(kb: SGK3, a) -> None:
    p = target_profile(kb, a)
    kb.write_colors(p, build_colors(a))
    if not a.no_mode:
        kb.set_fields(p, {F_MODE: bytes([MODE_BY_NAME["custom"]])})
    print(f"cores por tecla gravadas no perfil {p}")


def cmd_keys(_kb, _a) -> None:
    names: dict[int, list[str]] = {}
    for k, v in KEYMAP.items():
        names.setdefault(v, []).append(k)
    for v in sorted(names):
        print(f"{v:4d}  {', '.join(names[v])}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sgk3", description=__doc__.splitlines()[0])
    ap.add_argument("--device", help="caminho do hidraw (padrão: autodetectar)")
    ap.add_argument("-v", "--verbose", action="store_true", help="mostra os pacotes")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("info", help="mostra perfil ativo e config dos 3 perfis (só leitura)")
    s.add_argument("--raw", action="store_true")
    s.set_defaults(fn=cmd_info)

    s = sub.add_parser("backup", help="salva a config atual do teclado em JSON (só leitura)")
    s.add_argument("file")
    s.set_defaults(fn=cmd_backup)

    s = sub.add_parser("restore", help="regrava uma config salva por 'backup'")
    s.add_argument("file")
    s.set_defaults(fn=cmd_restore)

    s = sub.add_parser("mode", help="troca o efeito de iluminação")
    s.add_argument("name", choices=sorted(MODE_BY_NAME))
    s.add_argument("-c", "--color", type=parse_color, help="cor RRGGBB")
    s.add_argument("-r", "--random", action="store_true", help="cores aleatórias/arco-íris")
    s.add_argument("-b", "--brightness", type=int, choices=range(6), metavar="0-5",
                   help="0 = apagado, 5 = máximo (padrão de fábrica)")
    s.add_argument("-s", "--speed", type=int, choices=range(256), metavar="0-255",
                   help="0 = mais rápido; cada nível soma ~2,5 s ao ciclo (respiração)")
    s.add_argument("-d", "--direction", choices=["left", "right"])
    s.add_argument("-p", "--profile", type=int, choices=range(PROFILES))
    s.set_defaults(fn=cmd_mode)

    s = sub.add_parser("set", help="ajusta brilho/velocidade/cor sem trocar o modo")
    s.add_argument("-c", "--color", type=parse_color)
    s.add_argument("-b", "--brightness", type=int, choices=range(6), metavar="0-5",
                   help="0 = apagado, 5 = máximo (padrão de fábrica)")
    s.add_argument("-s", "--speed", type=int, choices=range(256), metavar="0-255",
                   help="0 = mais rápido; cada nível soma ~2,5 s ao ciclo (respiração)")
    s.add_argument("-p", "--profile", type=int, choices=range(PROFILES))
    s.set_defaults(fn=cmd_set)

    s = sub.add_parser("profile", help="ativa o perfil 0, 1 ou 2")
    s.add_argument("n", type=int, choices=range(PROFILES))
    s.set_defaults(fn=cmd_profile)

    s = sub.add_parser("colors", help="cores por tecla (modo custom)")
    s.add_argument("--fill", type=parse_color, help="cor de fundo para todas as teclas")
    s.add_argument("keys", nargs="*", metavar="TECLA=RRGGBB",
                   help="ex.: esc=ff0000 w=00ff00 42=0000ff (nome ou índice de LED)")
    s.add_argument("-p", "--profile", type=int, choices=range(PROFILES))
    s.add_argument("--no-mode", action="store_true", help="não muda o modo para custom")
    s.set_defaults(fn=cmd_colors)

    s = sub.add_parser("keys", help="lista nomes de tecla e índices de LED")
    s.set_defaults(fn=cmd_keys, nodev=True)

    a = ap.parse_args(argv)
    try:
        if getattr(a, "nodev", False):
            a.fn(None, a)
            return 0
        with SGK3(a.device, a.verbose) as kb:
            a.fn(kb, a)
    except DeviceError as e:
        print(f"erro: {e}", file=sys.stderr)
        return 1
    except OSError as e:
        if e.errno in (errno.ENODEV, errno.EIO):
            print("erro: teclado desconectado", file=sys.stderr)
            return 1
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
