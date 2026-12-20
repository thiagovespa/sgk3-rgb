#!/usr/bin/env python3
"""sgk3 - controle de iluminação do Sharkoon SKILLER MECH SGK3 no Linux.

Protocolo obtido por análise estática do software oficial para Windows
(SKILLER MECH SGK3.exe v1.01.04.10). Veja PROTOCOL.md.

Só usa a biblioteca padrão: fala com o teclado via /dev/hidrawN.
"""
from __future__ import annotations

__version__ = "0.1.6"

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
CMD_READ_KEYMAP = 0x07
CMD_WRITE_KEYMAP = 0x08
CMD_READ_MACROS = 0x09
CMD_WRITE_MACROS = 0x0A
CMD_READ_COLORS = 0x10
CMD_WRITE_COLORS = 0x11

GLOBAL_SIZE = 0x2C
GLOBAL_ACTIVE_PROFILE = 0x0A
GLOBAL_MACRO_SIZE = 0x0B  # capacidade da memória de macros = valor << 7

KEYMAP_SIZE = 0x17A  # 126 posições de matriz x 3 bytes, por perfil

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


def other_users(path: str) -> list[str]:
    """Outros processos (do mesmo usuário) com o hidraw aberto, ex.: OpenRGB."""
    me = os.getpid()
    found = []
    for fd_dir in glob.glob("/proc/[0-9]*/fd"):
        pid = int(fd_dir.split("/")[2])
        if pid == me:
            continue
        try:
            for fd in os.listdir(fd_dir):
                if os.readlink(os.path.join(fd_dir, fd)) == path:
                    with open(f"/proc/{pid}/comm") as f:
                        found.append(f"{f.read().strip()} (pid {pid})")
                    break
        except OSError:
            continue
    return found


def checksum(pkt: bytearray) -> None:
    s = sum(pkt[3:PACKET])
    pkt[1] = s & 0xFF
    pkt[2] = (s >> 8) & 0xFF


class SGK3:
    def __init__(self, path: str | None = None, verbose: bool = False, timeout: float = 1.0):
        self.path = path or find_device()
        busy = other_users(self.path)
        if busy:
            raise DeviceError(
                f"outro programa está usando o teclado: {', '.join(busy)}. Feche-o antes - "
                "comandos de dois programas ao mesmo tempo fazem o firmware reiniciar.")
        self.verbose = verbose
        self.timeout = timeout
        try:
            self.fd = os.open(self.path, os.O_RDWR)
        except FileNotFoundError as e:
            raise DeviceError(f"{self.path} não existe (teclado desconectado?)") from e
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

    def _read_area(self, cmd: int, offset: int, length: int) -> bytes:
        out = b""
        while length > 0:
            n = min(length, CHUNK)
            r = self.transfer(cmd, n, offset)
            out += r[8:8 + n]
            offset += n
            length -= n
        return out

    def _write_area(self, cmd: int, offset: int, data: bytes) -> None:
        while data:
            n = min(len(data), CHUNK)
            self.transfer(cmd, n, offset, data[:n])
            offset += n
            data = data[n:]

    def read_keymap(self, p: int) -> bytearray:
        return bytearray(self._read_area(CMD_READ_KEYMAP, p * KEYMAP_SIZE, KEYMAP_SIZE))

    def write_keymap(self, p: int, data: bytes) -> None:
        assert len(data) == KEYMAP_SIZE
        self._write_area(CMD_WRITE_KEYMAP, p * KEYMAP_SIZE, heal_keymap(data))

    def macro_capacity(self) -> int:
        return self.read_global()[GLOBAL_MACRO_SIZE] << 7

    def read_macros(self) -> bytes:
        """Lê só o trecho usado da memória de macros (o cabeçalho diz o tamanho)."""
        head = self._read_area(CMD_READ_MACROS, 0, CHUNK)
        if head[:2] != MACRO_MAGIC:
            return head  # vazia
        total = int.from_bytes(head[2:4], "little")
        cap = self.macro_capacity()
        if total <= len(head) or total > cap:
            return head[:max(total, MACRO_HEADER)] if total <= len(head) else head
        return head + self._read_area(CMD_READ_MACROS, CHUNK, total - CHUNK)

    def write_macros(self, blob: bytes) -> None:
        self._write_area(CMD_WRITE_MACROS, 0, blob)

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

    def read_colors(self, p: int) -> list[tuple[int, int, int]]:
        flat = self._read_area(CMD_READ_COLORS, p * COLORS_PER_PROFILE, LEDS * 3)
        return [tuple(flat[i * 3:i * 3 + 3]) for i in range(LEDS)]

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


# ------------------------------------------------------- teclas e macros
# Mapa de teclas de fábrica (perfil 0 de um SGK3 ABNT2), 126 posições de
# matriz (coluna*6 + linha) x 3 bytes. Entradas:
#   02 02 uu  tecla HID (usage uu)      02 01 mm  modificador (máscara mm)
#   03 lo hi  multimídia (consumer)     05 01 nn  executa a macro nn
#   05 02 xx  Fn                        02 00 00  posição vazia
FACTORY_KEYMAP = bytes.fromhex(
    "02022902023502022b02023902010202010102023a02021e0202140202040202"
    "6402010802023b02021f02021a02021602021d02010402023c02022002020802"
    "020702021b02022c02023d02022102021502020902020602014002023e020222"
    "02021702020a02021905020202023f02022302021c02020b0202050202650202"
    "4002022402021802020d02021102018002024102022502020c02020e02021002"
    "011002024202022602021202020f020236020000020243020227020213020233"
    "02023702000002024402022d02022f02023402023802000002024502022e0202"
    "3002000002028702000002000002022a02023102022802012002000002024602"
    "024902024c02000002000002025002024702024a02024d020000020252020251"
    "02024802024b02024e02000002000002024f03ea0002025302025f02025c0202"
    "5902000003830102025402026002025d02025a02026203cd0002025502026102"
    "025e02025b02026303e900020256020257020285020258020000"
)
assert len(FACTORY_KEYMAP) == KEYMAP_SIZE

MODIFIERS = {"lctrl": 0x01, "lshift": 0x02, "lalt": 0x04, "lwin": 0x08,
             "rctrl": 0x10, "rshift": 0x20, "ralt": 0x40, "rwin": 0x80}
MOD_ALIASES = {"ctrl": "lctrl", "shift": "lshift", "alt": "lalt", "win": "lwin",
               "super": "lwin", "altgr": "ralt"}

HID = {"enter": 0x28, "esc": 0x29, "backspace": 0x2A, "tab": 0x2B, "space": 0x2C,
       "minus": 0x2D, "equal": 0x2E, "lbracket": 0x2F, "rbracket": 0x30,
       "iso_hash": 0x32, "semicolon": 0x33, "quote": 0x34, "grave": 0x35,
       "comma": 0x36, "dot": 0x37, "slash": 0x38, "caps": 0x39,
       "prtsc": 0x46, "scrlk": 0x47, "pause": 0x48, "ins": 0x49, "home": 0x4A,
       "pgup": 0x4B, "del": 0x4C, "end": 0x4D, "pgdn": 0x4E, "right": 0x4F,
       "left": 0x50, "down": 0x51, "up": 0x52, "numlock": 0x53, "kp/": 0x54,
       "kp*": 0x55, "kp-": 0x56, "kp+": 0x57, "kpenter": 0x58, "kp0": 0x62,
       "kp.": 0x63, "iso_backslash": 0x64, "menu": 0x65,
       "abnt_slash": 0x87, "kp,": 0x85}
HID.update({chr(ord("a") + i): 0x04 + i for i in range(26)})
HID.update({str((i + 1) % 10): 0x1E + i for i in range(10)})
HID.update({f"f{i}": 0x3A + i - 1 for i in range(1, 13)})
HID.update({f"kp{i}": 0x59 + i - 1 for i in range(1, 10)})
for _alias, _key in ABNT2_ALIASES.items():
    if _key in HID:
        HID[_alias] = HID[_key]

# Caracteres digitáveis por --text no layout ABNT2: char -> (tecla, shift)
ABNT2_TEXT = {c: (c, False) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}
ABNT2_TEXT.update({c.upper(): (c, True) for c in "abcdefghijklmnopqrstuvwxyz"})
ABNT2_TEXT.update({
    " ": ("space", False), "\n": ("enter", False), "\t": ("tab", False),
    "-": ("minus", False), "_": ("minus", True), "=": ("equal", False),
    "+": ("equal", True), ",": ("comma", False), "<": ("comma", True),
    ".": ("dot", False), ">": ("dot", True), ";": ("slash", False),
    ":": ("slash", True), "'": ("grave", False), '"': ("grave", True),
    "[": ("rbracket", False), "{": ("rbracket", True),
    "]": ("iso_hash", False), "}": ("iso_hash", True),
    "\\": ("iso_backslash", False), "|": ("iso_backslash", True),
    "/": ("abnt_slash", False), "?": ("abnt_slash", True),
    "ç": ("semicolon", False), "Ç": ("semicolon", True),
    "!": ("1", True), "@": ("2", True), "#": ("3", True), "$": ("4", True),
    "%": ("5", True), "&": ("7", True), "*": ("8", True), "(": ("9", True),
    ")": ("0", True),
})

ACT_KEY, ACT_CONSUMER, ACT_MOUSE = 0x2000, 0x3000, 0x4000
ACT_PRESS = 0x8000  # conferido no teclado: sem este bit a ação é "soltar"
MACRO_MAGIC = b"\xaa\x55"
MACRO_HEADER = 0x10


def heal_keymap(km: bytes) -> bytes:
    """Troca entradas com ff (área nunca gravada) pela tecla de fábrica.

    Conferido no teclado: ff ff ff NÃO é "use o padrão" - a tecla fica morta.
    Perfis 2 e 3 de fábrica vieram com trechos assim (Backspace, Enter, setas...).
    """
    out = bytearray(km)
    for i in range(KEYMAP_SIZE // 3):
        if 0xFF in out[i * 3:i * 3 + 3]:
            out[i * 3:i * 3 + 3] = FACTORY_KEYMAP[i * 3:i * 3 + 3]
    return bytes(out)


def resolve_key(name: str) -> tuple[int, int]:
    """nome -> (tipo, valor): (1, máscara) para modificador, (2, usage) para tecla."""
    n = name.lower()
    n = MOD_ALIASES.get(n, n)
    if n in MODIFIERS:
        return 1, MODIFIERS[n]
    if n in HID:
        return 2, HID[n]
    raise ValueError(f"tecla desconhecida: {name}")


def matrix_position(name: str) -> int:
    """Posição na matriz da tecla física `name`, pelo mapa de fábrica."""
    kind, val = resolve_key(name)
    entry = bytes([0x02, kind, val])
    for pos in range(KEYMAP_SIZE // 3):
        if FACTORY_KEYMAP[pos * 3:pos * 3 + 3] == entry:
            return pos
    raise ValueError(f"tecla {name} não encontrada no mapa de fábrica")


def key_events(name: str, delay: int) -> list[tuple[int, int, int]]:
    """Ações (tipo|flags, delay_ms, valor) para apertar e soltar uma tecla."""
    kind, val = resolve_key(name)
    w1 = (kind) | (val << 8)
    return [(ACT_KEY | ACT_PRESS, delay, w1), (ACT_KEY, delay, w1)]


def parse_combo(combo: str, delay: int) -> list[tuple[int, int, int]]:
    """'ctrl+shift+t' -> aperta ctrl, shift, t e solta na ordem inversa."""
    keys = combo.split("+")
    acts = []
    for k in keys:
        kind, val = resolve_key(k)
        acts.append((ACT_KEY | ACT_PRESS, delay, kind | (val << 8)))
    for k in reversed(keys):
        kind, val = resolve_key(k)
        acts.append((ACT_KEY, delay, kind | (val << 8)))
    return acts


def text_events(text: str, delay: int) -> list[tuple[int, int, int]]:
    acts = []
    for ch in text:
        if ch not in ABNT2_TEXT:
            raise ValueError(f"caractere sem mapeamento ABNT2: {ch!r}")
        key, shift = ABNT2_TEXT[ch]
        acts += parse_combo(f"lshift+{key}" if shift else key, delay)
    return acts


def build_macro_blob(macros: list[dict]) -> bytes:
    """macros: [{'repeat': n, 'actions': [(flags, delay_ms, w1), ...]}]"""
    n = len(macros)
    body = bytearray()
    offsets = []
    base = MACRO_HEADER + 2 * n
    for m in macros:
        offsets.append(base + len(body))
        acts = m["actions"]
        body += len(acts).to_bytes(2, "little") + bytes([m["repeat"] & 0xFF, 0])
        for flags, delay, w1 in acts:
            w0 = flags | (min(delay // 10, 0xFFF))
            body += w0.to_bytes(2, "little") + w1.to_bytes(2, "little")
    total = base + len(body)
    head = bytearray(MACRO_HEADER)
    head[0:2] = MACRO_MAGIC
    head[2:4] = total.to_bytes(2, "little")
    head[4:6] = n.to_bytes(2, "little")
    head[6:8] = (0).to_bytes(2, "little")  # sem nomes
    return bytes(head) + b"".join(o.to_bytes(2, "little") for o in offsets) + bytes(body)


def parse_macro_blob(blob: bytes) -> list[dict]:
    if blob[:2] != MACRO_MAGIC:
        return []  # memória vazia (ff ff ...)
    n = int.from_bytes(blob[4:6], "little")
    has_names = int.from_bytes(blob[6:8], "little")
    out = []
    for i in range(n):
        off = int.from_bytes(blob[MACRO_HEADER + 2 * i:MACRO_HEADER + 2 * i + 2], "little")
        cnt = int.from_bytes(blob[off:off + 2], "little")
        rep, name_len = blob[off + 2], blob[off + 3]
        acts = []
        p = off + 4
        for _ in range(cnt):
            w0 = int.from_bytes(blob[p:p + 2], "little")
            w1 = int.from_bytes(blob[p + 2:p + 4], "little")
            acts.append((w0 & 0xF000, (w0 & 0xFFF) * 10, w1))
            p += 4
        name = blob[p:p + 2 * name_len].decode("utf-16-le") if has_names else ""
        out.append({"repeat": rep, "actions": acts, "name": name})
    return out


def describe_action(flags: int, delay: int, w1: int) -> str:
    up = "aperta" if flags & ACT_PRESS else "solta"
    t = flags & 0x7000
    if t == ACT_KEY:
        kind, val = w1 & 0xFF, w1 >> 8
        table = MODIFIERS if kind == 1 else {k: v for k, v in HID.items()
                                             if k not in ABNT2_ALIASES}
        name = next((k for k, v in table.items() if v == val), f"0x{val:02x}")
        return f"{up} {name} ({delay} ms)"
    if t == ACT_CONSUMER:
        return f"{up} multimídia 0x{w1:04x} ({delay} ms)"
    if t == ACT_MOUSE:
        return f"{up} mouse 0x{w1:04x} ({delay} ms)"
    return f"? {flags:04x} {w1:04x}"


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


def _macro_users(keymaps: list[bytearray]) -> dict[int, list[tuple[int, int]]]:
    users: dict[int, list[tuple[int, int]]] = {}
    for p, km in enumerate(keymaps):
        for pos in range(KEYMAP_SIZE // 3):
            if km[pos * 3] == 0x05 and km[pos * 3 + 1] == 0x01:
                users.setdefault(km[pos * 3 + 2], []).append((p, pos))
    return users


def _pos_name(pos: int) -> str:
    entry = FACTORY_KEYMAP[pos * 3:pos * 3 + 3]
    if entry[0] == 0x02 and entry[1] in (1, 2):
        table = MODIFIERS if entry[1] == 1 else HID
        for k, v in table.items():
            if v == entry[2] and k not in ABNT2_ALIASES:
                return k
    return f"pos{pos}"


def _is_macro(e) -> bool:
    return e[0] == 0x05 and e[1] == 0x01


# --- API usada pela CLI e pela interface gráfica (erros viram ValueError) ---

def list_macros(kb: SGK3) -> list[dict]:
    """Macros gravadas, cada uma com 'keys': [(perfil, nome_da_tecla), ...]."""
    macros = parse_macro_blob(kb.read_macros())
    users = _macro_users([kb.read_keymap(p) for p in range(PROFILES)])
    for i, m in enumerate(macros):
        m["keys"] = [(p, _pos_name(pos)) for p, pos in users.get(i, [])]
    return macros


def macro_set(kb: SGK3, p: int, key: str, acts: list, repeat: int = 1) -> int:
    """Grava (ou substitui) a macro da tecla `key` no perfil p. Devolve o índice."""
    if not acts:
        raise ValueError("a macro não tem ações")
    pos = matrix_position(key)
    macros = parse_macro_blob(kb.read_macros())
    km = kb.read_keymap(p)
    cur = km[pos * 3:pos * 3 + 3]
    entry = {"repeat": repeat, "actions": acts, "name": ""}
    if _is_macro(cur) and cur[2] < len(macros):
        idx = cur[2]
        macros[idx] = entry
    else:
        idx = len(macros)
        macros.append(entry)
    blob = build_macro_blob(macros)
    cap = kb.macro_capacity()
    if len(blob) > cap:
        raise ValueError(f"as macros ocupariam {len(blob)} bytes; a memória tem {cap}")
    km[pos * 3:pos * 3 + 3] = bytes([0x05, 0x01, idx])
    # Ordem importa: a macro é gravada antes de a tecla passar a apontar para ela.
    kb.begin()
    try:
        kb.write_macros(blob)
        kb.write_keymap(p, bytes(km))
    finally:
        kb.end()
    return idx


def macro_clear(kb: SGK3, p: int, key: str) -> None:
    """Tira a macro da tecla; remove a macro órfã e reindexa as outras."""
    pos = matrix_position(key)
    keymaps = [kb.read_keymap(q) for q in range(PROFILES)]
    if not _is_macro(keymaps[p][pos * 3:pos * 3 + 3]):
        raise ValueError(f"a tecla {key} não tem macro no perfil {p}")
    keymaps[p][pos * 3:pos * 3 + 3] = FACTORY_KEYMAP[pos * 3:pos * 3 + 3]
    macros = parse_macro_blob(kb.read_macros())
    users = _macro_users(keymaps)
    keep = [i for i in range(len(macros)) if i in users]
    new_index = {old: new for new, old in enumerate(keep)}
    for old, uses in users.items():
        for q, ps in uses:
            keymaps[q][ps * 3 + 2] = new_index[old]
    # Ordem importa: primeiro o mapa (a tecla deixa de apontar para a macro),
    # depois a memória de macros. Se o teclado reiniciar no meio, sobra no
    # máximo uma macro órfã, que é inofensiva - nunca uma tecla apontando para
    # uma macro que não existe.
    kb.begin()
    try:
        for q in range(PROFILES):
            kb.write_keymap(q, bytes(keymaps[q]))
        kb.write_macros(build_macro_blob([macros[i] for i in keep]))
    finally:
        kb.end()


CONSUMER = {"volup": 0x00E9, "voldown": 0x00EA, "mute": 0x00E2,
            "playpause": 0x00CD, "next": 0x00B5, "prev": 0x00B6, "stop": 0x00B7,
            "mediaplayer": 0x0183, "mail": 0x018A, "calc": 0x0192,
            "mypc": 0x0194, "www": 0x0223, "search": 0x0221}


def target_entry(name: str) -> bytes:
    n = name.lower()
    if n in ("none", "off", "disable"):
        return b"\x02\x00\x00"
    if n in CONSUMER:
        return bytes([0x03]) + CONSUMER[n].to_bytes(2, "little")
    kind, val = resolve_key(n)
    return bytes([0x02, kind, val])


def describe_entry(e: bytes) -> str:
    if 0xFF in e:
        return "morta (nunca gravada)"
    if e == b"\x02\x00\x00":
        return "desativada"
    if e[0] == 0x02 and e[1] in (1, 2):
        table = MODIFIERS if e[1] == 1 else HID
        return next((k for k, v in table.items() if v == e[2] and k not in ABNT2_ALIASES),
                    f"usage 0x{e[2]:02x}")
    if e[0] == 0x03:
        u = int.from_bytes(e[1:3], "little")
        return next((k for k, v in CONSUMER.items() if v == u), f"multimídia 0x{u:04x}")
    if _is_macro(e):
        return f"macro {e[2]}"
    if e[0] == 0x05 and e[1] == 0x02:
        return "Fn"
    return e.hex(" ")


def remap_diffs(kb: SGK3, p: int) -> list[tuple[str, str]]:
    """[(tecla, descrição do que ela faz)] para as teclas diferentes da fábrica."""
    km = kb.read_keymap(p)
    out = []
    for pos in range(KEYMAP_SIZE // 3):
        cur, fac = bytes(km[pos * 3:pos * 3 + 3]), FACTORY_KEYMAP[pos * 3:pos * 3 + 3]
        if 0xFF in cur and fac[1] != 0:
            out.append((_pos_name(pos), "MORTA (área nunca gravada; 'remap reset' conserta)"))
        elif cur != fac and 0xFF not in cur:
            out.append((_pos_name(pos), describe_entry(cur)))
    return out


def remap_set(kb: SGK3, p: int, key: str, target: str) -> str:
    pos = matrix_position(key)
    entry = target_entry(target)
    km = kb.read_keymap(p)
    cur = bytes(km[pos * 3:pos * 3 + 3])
    if _is_macro(cur):
        raise ValueError(f"a tecla {key} tem a macro {cur[2]}; tire a macro antes")
    km[pos * 3:pos * 3 + 3] = entry
    kb.begin()
    try:
        kb.write_keymap(p, bytes(km))
    finally:
        kb.end()
    return describe_entry(entry)


def remap_reset(kb: SGK3, p: int, key: str | None = None) -> None:
    """Volta `key` (ou o mapa inteiro, se key=None) ao padrão de fábrica."""
    km = kb.read_keymap(p)
    if key is None:
        if any(_is_macro(km[i * 3:i * 3 + 3]) for i in range(KEYMAP_SIZE // 3)):
            raise ValueError("o perfil tem macros em teclas; tire-as antes")
        new = FACTORY_KEYMAP
    else:
        pos = matrix_position(key)
        if _is_macro(km[pos * 3:pos * 3 + 3]):
            raise ValueError(f"a tecla {key} tem macro; tire a macro antes")
        km[pos * 3:pos * 3 + 3] = FACTORY_KEYMAP[pos * 3:pos * 3 + 3]
        new = bytes(km)
    kb.begin()
    try:
        kb.write_keymap(p, new)
    finally:
        kb.end()


# --- modo gamer ---

GAMER_PROFILE = 2  # "Perfil 3" na interface
GAMER_HIGHLIGHT = ["w", "a", "s", "d", "up", "down", "left", "right"]
GAMER_ACTION = ["q", "e", "r", "f", "g", "z", "x", "c", "v", "tab", "lshift", "lctrl",
                "lalt", "space", "1", "2", "3", "4", "5", "esc"]
GAMER_DISABLE = ["lwin", "menu"]


def _chat(msg: str, delay: int = 30) -> list:
    return parse_combo("enter", delay) + text_events(msg, delay) + parse_combo("enter", delay)


# nome: (tecla, descrição, ações, repetições)
GAMER_MACROS = {
    "gg": ("f9", "Enter, gg, Enter (mensagem no chat)", _chat("gg"), 1),
    "glhf": ("f10", "Enter, glhf, Enter (mensagem no chat)", _chat("glhf"), 1),
    "spam-e": ("f11", "aperta E 10 vezes (interagir/coletar)", parse_combo("e", 50), 10),
}


def gamer_apply(kb: SGK3, p: int = GAMER_PROFILE,
                highlight=(255, 0, 0), action=(255, 80, 0), rest=(0, 255, 0),
                disable=tuple(GAMER_DISABLE), macros=()) -> None:
    """Configura o perfil p para jogar: cores, teclas desativadas e macros escolhidas."""
    colors = [rest] * LEDS
    for k in GAMER_ACTION:
        colors[KEYMAP[k]] = action
    for k in GAMER_HIGHLIGHT:
        colors[KEYMAP[k]] = highlight
    kb.write_colors(p, colors)
    kb.set_fields(p, {F_MODE: bytes([MODE_BY_NAME["custom"]]), F_BRIGHTNESS: b"\x05",
                      F_RANDOM: b"\x00"})
    keymap = kb.read_keymap(p)
    for k in GAMER_DISABLE:  # reabilita as que deixaram de ser desativadas
        pos = matrix_position(k)
        if k not in disable and bytes(keymap[pos * 3:pos * 3 + 3]) == b"\x02\x00\x00":
            remap_reset(kb, p, k)
    for name, (key, *_r) in GAMER_MACROS.items():  # tira as sugeridas desmarcadas
        pos = matrix_position(key)
        if name not in macros and _is_macro(keymap[pos * 3:pos * 3 + 3]):
            macro_clear(kb, p, key)
    for k in disable:
        remap_set(kb, p, k, "none")
    for name in macros:
        key, _desc, acts, rep = GAMER_MACROS[name]
        macro_set(kb, p, key, acts, rep)


def gamer_undo(kb: SGK3, p: int = GAMER_PROFILE) -> None:
    """Desfaz as teclas e macros do modo gamer (a iluminação fica)."""
    keymap = kb.read_keymap(p)
    for name, (key, *_r) in GAMER_MACROS.items():
        pos = matrix_position(key)
        if _is_macro(keymap[pos * 3:pos * 3 + 3]):
            macro_clear(kb, p, key)
    for k in GAMER_DISABLE:
        remap_reset(kb, p, k)


# --- comandos da CLI ---

def cmd_macro_list(kb: SGK3, a) -> None:
    macros = list_macros(kb)
    if not macros:
        print("nenhuma macro gravada")
    for i, m in enumerate(macros):
        keys = ", ".join(f"{k} (perfil {p})" for p, k in m["keys"])
        print(f"macro {i}: repetições={m['repeat']} teclas=[{keys or 'nenhuma'}]"
              + (f" nome={m['name']!r}" if m["name"] else ""))
        for act in m["actions"]:
            print("   ", describe_action(*act))


def cmd_macro_set(kb: SGK3, a) -> None:
    p = target_profile(kb, a)
    if a.text is not None:
        acts = text_events(a.text, a.delay)
    else:
        acts = [act for combo in a.keys for act in parse_combo(combo, a.delay)]
    idx = macro_set(kb, p, a.key, acts, a.repeat)
    print(f"macro {idx} ({len(acts)} ações) gravada na tecla {a.key}, perfil {p}")


def cmd_macro_clear(kb: SGK3, a) -> None:
    p = target_profile(kb, a)
    macro_clear(kb, p, a.key)
    print(f"tecla {a.key} voltou ao padrão no perfil {p}")


def cmd_remap_list(kb: SGK3, a) -> None:
    profiles = [a.profile] if a.profile is not None else range(PROFILES)
    for p in profiles:
        diffs = remap_diffs(kb, p)
        print(f"perfil {p}: " + ("igual à fábrica" if not diffs else ""))
        for k, d in diffs:
            print(f"  {k} -> {d}")


def cmd_remap_set(kb: SGK3, a) -> None:
    p = target_profile(kb, a)
    print(f"perfil {p}: {a.key} -> {remap_set(kb, p, a.key, a.target)}")


def cmd_remap_reset(kb: SGK3, a) -> None:
    p = target_profile(kb, a)
    if not a.all and not a.key:
        raise ValueError("informe a tecla ou --all")
    remap_reset(kb, p, None if a.all else a.key)
    print(f"perfil {p}: " + ("mapa inteiro de fábrica" if a.all else f"{a.key} de volta ao padrão"))


def cmd_gamer_setup(kb: SGK3, a) -> None:
    disable = [k for k, keep in (("lwin", a.keep_win), ("menu", a.keep_menu)) if not keep]
    gamer_apply(kb, a.profile, disable=disable, macros=a.macro)
    print(f"perfil {a.profile} configurado para jogar"
          + (f"; desativadas: {', '.join(disable)}" if disable else "")
          + (f"; macros: {', '.join(a.macro)}" if a.macro else ""))
    print(f"use 'gamer on' para ativá-lo e 'gamer off' para voltar")


def _hhmm(text: str):
    import datetime
    try:
        h, m = text.split(":")
        return datetime.time(int(h), int(m))
    except ValueError:
        raise argparse.ArgumentTypeError(f"horário inválido: {text} (use HH:MM)")


def auto_profile(now, morning, evening, day: int, night: int) -> int:
    """Perfil que deve estar ativo no horário `now`."""
    if morning <= evening:
        is_day = morning <= now < evening
    else:  # dia atravessando a meia-noite (incomum, mas aceito)
        is_day = now >= morning or now < evening
    return day if is_day else night


def cmd_auto(kb: SGK3, a) -> None:
    import datetime
    want = auto_profile(datetime.datetime.now().time(), a.morning, a.evening, a.day, a.night)
    cur = kb.active_profile()
    if cur not in (a.day, a.night):
        print(f"perfil ativo é {cur} (nem o de dia nem o de noite); não mexi")
        return
    if cur == want:
        print(f"perfil {cur} já é o certo para agora")
        return
    kb.set_active_profile(want)
    print(f"perfil ativo: {cur} -> {want}")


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
    ap.add_argument("--version", action="version", version=f"sgk3 {__version__}")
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

    s = sub.add_parser("macro", help="macros gravadas no teclado")
    msub = s.add_subparsers(dest="macro_cmd", required=True)
    m = msub.add_parser("list", help="lista as macros e as teclas que as disparam")
    m.set_defaults(fn=cmd_macro_list)
    m = msub.add_parser("set", help="grava uma macro numa tecla")
    m.add_argument("key", help="tecla que dispara (ex.: pause, f12, kp0)")
    g = m.add_mutually_exclusive_group(required=True)
    g.add_argument("--text", help="texto a digitar (layout ABNT2)")
    g.add_argument("--keys", nargs="+", metavar="COMBO",
                   help="sequência de combinações, ex.: ctrl+c ctrl+v enter")
    m.add_argument("--repeat", type=int, default=1, choices=range(1, 256), metavar="1-255")
    m.add_argument("--delay", type=int, default=10, metavar="MS",
                   help="atraso de cada ação, múltiplo de 10 ms (padrão 10)")
    m.add_argument("-p", "--profile", type=int, choices=range(PROFILES))
    m.set_defaults(fn=cmd_macro_set)
    m = msub.add_parser("clear", help="tira a macro de uma tecla")
    m.add_argument("key")
    m.add_argument("-p", "--profile", type=int, choices=range(PROFILES))
    m.set_defaults(fn=cmd_macro_clear)

    s = sub.add_parser("remap", help="troca a função de teclas (gravado no teclado)")
    rsub = s.add_subparsers(dest="remap_cmd", required=True)
    m = rsub.add_parser("list", help="mostra as teclas diferentes da fábrica")
    m.add_argument("-p", "--profile", type=int, choices=range(PROFILES))
    m.set_defaults(fn=cmd_remap_list)
    m = rsub.add_parser("set", help="faz TECLA agir como ALVO")
    m.add_argument("key", help="tecla física (nome como em 'keys')")
    m.add_argument("target", help="outra tecla, modificador, multimídia ("
                   + ", ".join(CONSUMER) + ") ou none")
    m.add_argument("-p", "--profile", type=int, choices=range(PROFILES))
    m.set_defaults(fn=cmd_remap_set)
    m = rsub.add_parser("reset", help="volta uma tecla (ou --all) ao padrão de fábrica")
    m.add_argument("key", nargs="?")
    m.add_argument("--all", action="store_true")
    m.add_argument("-p", "--profile", type=int, choices=range(PROFILES))
    m.set_defaults(fn=cmd_remap_reset)

    s = sub.add_parser("gamer", help="modo gamer: configura um perfil para jogar")
    gsub = s.add_subparsers(dest="gamer_cmd", required=True)
    m = gsub.add_parser("setup", help="configura o perfil (padrão: perfil 3 = -p 2)")
    m.add_argument("-p", "--profile", type=int, choices=range(PROFILES), default=GAMER_PROFILE)
    m.add_argument("--keep-win", action="store_true", help="não desativa a tecla Windows")
    m.add_argument("--keep-menu", action="store_true", help="não desativa a tecla Menu")
    m.add_argument("--macro", action="append", default=[], choices=sorted(GAMER_MACROS),
                   help="macro sugerida a incluir (pode repetir)")
    m.set_defaults(fn=cmd_gamer_setup)
    m = gsub.add_parser("on", help="ativa o perfil gamer")
    m.add_argument("-p", "--profile", type=int, choices=range(PROFILES), default=GAMER_PROFILE)
    m.set_defaults(fn=lambda kb, a: (kb.set_active_profile(a.profile),
                                     print(f"perfil ativo: {a.profile}")))
    m = gsub.add_parser("off", help="volta ao perfil 0 (o de uso diário)")
    m.add_argument("--to", type=int, choices=range(PROFILES), default=0)
    m.set_defaults(fn=lambda kb, a: (kb.set_active_profile(a.to), print(f"perfil ativo: {a.to}")))
    m = gsub.add_parser("undo", help="tira teclas desativadas e macros do modo gamer do perfil")
    m.add_argument("-p", "--profile", type=int, choices=range(PROFILES), default=GAMER_PROFILE)
    m.set_defaults(fn=lambda kb, a: (gamer_undo(kb, a.profile), print("modo gamer desfeito")))

    s = sub.add_parser("auto", help="ativa o perfil de dia ou de noite conforme a hora "
                                    "(para rodar por timer; não mexe se outro perfil estiver ativo)")
    s.add_argument("--day", type=int, choices=range(PROFILES), default=0,
                   help="perfil de dia (padrão 0)")
    s.add_argument("--night", type=int, choices=range(PROFILES), default=1,
                   help="perfil de noite (padrão 1)")
    s.add_argument("--morning", type=_hhmm, default=_hhmm("07:00"),
                   help="início do dia, HH:MM (padrão 07:00)")
    s.add_argument("--evening", type=_hhmm, default=_hhmm("18:00"),
                   help="início da noite, HH:MM (padrão 18:00)")
    s.add_argument("--wait", type=int, default=0, metavar="SEGUNDOS",
                   help="se o teclado ainda não estiver acessível (ex.: logo após o login), "
                        "tenta de novo por até SEGUNDOS")
    s.set_defaults(fn=cmd_auto)

    s = sub.add_parser("keys", help="lista nomes de tecla e índices de LED")
    s.set_defaults(fn=cmd_keys, nodev=True)

    a = ap.parse_args(argv)
    try:
        if getattr(a, "nodev", False):
            a.fn(None, a)
            return 0
        # --wait (sgk3 auto): logo após o login a permissão do hidraw (uaccess)
        # pode ainda não ter sido aplicada; tenta de novo até o prazo.
        deadline = time.monotonic() + getattr(a, "wait", 0)
        warned = False
        while True:
            try:
                kb = SGK3(a.device, a.verbose)
                break
            except DeviceError as e:
                if time.monotonic() >= deadline:
                    raise
                if not warned:  # uma linha só, para o log mostrar o que está havendo
                    print(f"aguardando acesso ao teclado: {e} "
                          f"(tentando de novo por até {a.wait} s)", file=sys.stderr)
                    warned = True
                time.sleep(2)
        with kb:
            a.fn(kb, a)
    except (DeviceError, ValueError) as e:
        print(f"erro: {e}", file=sys.stderr)
        return 1
    except OSError as e:
        if e.errno in (errno.ENODEV, errno.EIO):
            print("erro: o teclado se desconectou (ou reiniciou) durante a operação; "
                  "confira o estado com 'info', 'macro list' e 'remap list'", file=sys.stderr)
            return 1
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
