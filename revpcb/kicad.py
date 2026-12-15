"""Bibliotecas de símbolos de KiCad (.kicad_sym): lectura, índice de búsqueda, símbolos y bloques genéricos.

Las bibliotecas oficiales de KiCad se distribuyen bajo CC-BY-SA 4.0 con una excepción que permite usarlas
libremente en diseños propios (https://www.kicad.org/libraries/license/).
"""
import copy
import glob
import json
import math
import os
import re
import sys
import zipfile
from collections import OrderedDict

# ====================================================================== S-expressions


class Q(str):
    """Texto que va entre comillas en el archivo."""


_TOK = re.compile(r'\(|\)|"((?:[^"\\]|\\.)*)"|[^\s()"]+')
_UNESC = re.compile(r"\\(.)")


def _unescape(s):
    return _UNESC.sub(lambda m: "\n" if m.group(1) == "n" else m.group(1), s)


def parse(text):
    """Primera expresión completa del texto, como listas anidadas (los textos entre comillas son Q)."""
    stack = [[]]
    for m in _TOK.finditer(text):
        t = m.group(0)
        if t == "(":
            stack.append([])
        elif t == ")":
            if len(stack) == 1:
                continue
            node = stack.pop()
            stack[-1].append(node)
            if len(stack) == 1:
                return node
        elif t[0] == '"':
            stack[-1].append(Q(_unescape(m.group(1))))
        else:
            stack[-1].append(t)
    return stack[0][0] if stack[0] else None


def num(v):
    s = f"{float(v):.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _atom(x):
    if isinstance(x, Q):
        return '"' + x.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    if isinstance(x, float):
        return num(x)
    return str(x)


def dump(node, ind=0):
    if not isinstance(node, list):
        return _atom(node)
    if not any(isinstance(x, list) for x in node):
        return "(" + " ".join(_atom(x) for x in node) + ")"
    i = 0
    while i < len(node) and not isinstance(node[i], list):
        i += 1
    s = "(" + " ".join(_atom(x) for x in node[:i])
    tab = "\t" * (ind + 1)
    for x in node[i:]:
        s += "\n" + tab + dump(x, ind + 1)
    return s + "\n" + "\t" * ind + ")"


def find(node, key):
    for x in node:
        if isinstance(x, list) and x and x[0] == key:
            return x
    return None


def findall(node, key):
    return [x for x in node if isinstance(x, list) and x and x[0] == key]


def is_hidden(node):
    """KiCad 8: átomo «hide»; KiCad 9/10: (hide yes)."""
    if node is None:
        return False
    if "hide" in node[1:]:
        return True
    h = find(node, "hide")
    return bool(h) and (len(h) == 1 or h[1] == "yes")


# ====================================================================== símbolos

class Pin:
    __slots__ = ("num", "name", "x", "y", "dx", "dy", "length", "etype", "shape", "hidden", "unit")

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


class Field:
    __slots__ = ("x", "y", "angle", "size", "justify", "hidden")

    def __init__(self, x=0.0, y=0.0, angle=0.0, size=1.27, justify="", hidden=False):
        self.x, self.y, self.angle, self.size, self.justify, self.hidden = x, y, angle, size, justify, hidden


def _effects(node):
    eff = find(node, "effects") if node else None
    size, justify = 1.27, ""
    if eff:
        f = find(eff, "font")
        s = find(f, "size") if f else None
        if s:
            size = float(s[1])
        j = find(eff, "justify")
        if j:
            justify = " ".join(str(x) for x in j[1:])
    return size, justify, is_hidden(eff)


class Symbol:
    """Símbolo listo para dibujar. Coordenadas en mm con Y hacia abajo (como el esquemático)."""

    def __init__(self, lib_id, node):
        self.lib_id = lib_id
        self.node = node                     # S-expression aplanada (para exportar)
        self.name = str(node[1])
        self.power = find(node, "power") is not None
        pn = find(node, "pin_names")
        off = find(pn, "offset") if pn else None
        self.pin_names_offset = float(off[1]) if off else 0.508
        self.show_pin_names = not is_hidden(pn)
        self.show_pin_numbers = not is_hidden(find(node, "pin_numbers"))
        self.props, self.fields = {}, {}
        for p in findall(node, "property"):
            key, val = str(p[1]), str(p[2])
            self.props[key] = val
            at = find(p, "at")
            size, justify, hidden = _effects(p)
            if at:
                self.fields[key] = Field(float(at[1]), -float(at[2]), float(at[3]) if len(at) > 3 else 0.0,
                                         size, justify, hidden)
        self.value = self.props.get("Value", self.name)
        self.ref_prefix = self.props.get("Reference", "U").rstrip("?") or "U"
        self.description = self.props.get("Description", "")
        self.prims = {}
        self.pins = {}
        self.unit_names = {}
        for s in findall(node, "symbol"):
            m = re.match(r".*_(\d+)_(\d+)$", str(s[1]))
            if not m:
                continue
            u, style = int(m.group(1)), int(m.group(2))
            if style == 2:                  # forma alternativa (De Morgan): no se usa
                continue
            un = find(s, "unit_name")
            if un:
                self.unit_names[u] = str(un[1])
            prims = self.prims.setdefault(u, [])
            pins = self.pins.setdefault(u, [])
            for it in s[2:]:
                if isinstance(it, list) and it:
                    self._item(it, u, prims, pins)
        self.units = max([u for u in list(self.prims) + list(self.pins) if u > 0] or [1])
        self._bbox = {}

    @staticmethod
    def _stroke(it):
        st = find(it, "stroke")
        w = find(st, "width") if st else None
        return float(w[1]) if w else 0.0

    @staticmethod
    def _fill(it):
        f = find(it, "fill")
        t = find(f, "type") if f else None
        return str(t[1]) if t else "none"

    def _item(self, it, u, prims, pins):
        k = it[0]
        if k == "pin":
            at = find(it, "at")
            ang = math.radians(float(at[3]) if len(at) > 3 else 0.0)
            ln = find(it, "length")
            nm, nb = find(it, "name"), find(it, "number")
            pins.append(Pin(num=str(nb[1]) if nb else "", name=str(nm[1]) if nm else "",
                            x=float(at[1]), y=-float(at[2]),
                            dx=round(math.cos(ang), 6), dy=round(-math.sin(ang), 6),
                            length=float(ln[1]) if ln else 2.54, etype=str(it[1]), shape=str(it[2]),
                            hidden=is_hidden(it), unit=u))
        elif k == "rectangle":
            s, e = find(it, "start"), find(it, "end")
            prims.append(("rect", float(s[1]), -float(s[2]), float(e[1]), -float(e[2]),
                          self._stroke(it), self._fill(it)))
        elif k in ("polyline", "bezier"):
            pts = [(float(p[1]), -float(p[2])) for p in findall(find(it, "pts") or [], "xy")]
            if pts:
                prims.append(("poly" if k == "polyline" else "bezier", pts, self._stroke(it), self._fill(it)))
        elif k == "circle":
            c, r = find(it, "center"), find(it, "radius")
            prims.append(("circle", float(c[1]), -float(c[2]), float(r[1]), self._stroke(it), self._fill(it)))
        elif k == "arc":
            s, m, e = find(it, "start"), find(it, "mid"), find(it, "end")
            if s and m and e:
                prims.append(("arc", (float(s[1]), -float(s[2])), (float(m[1]), -float(m[2])),
                              (float(e[1]), -float(e[2])), self._stroke(it), self._fill(it)))
        elif k == "text":
            at = find(it, "at")
            size, justify, hidden = _effects(it)
            if not hidden:
                prims.append(("text", str(it[1]), float(at[1]), -float(at[2]),
                              float(at[3]) if len(at) > 3 else 0.0, size))

    # ---- consultas
    def unit_pins(self, unit):
        return self.pins.get(0, []) + self.pins.get(unit, [])

    def unit_prims(self, unit):
        return self.prims.get(0, []) + self.prims.get(unit, [])

    def all_pins(self):
        """Un pin por número (los apilados o repetidos en varias unidades cuentan una vez)."""
        seen, out = set(), []
        for u in sorted(self.pins):
            for p in self.pins[u]:
                if p.num not in seen:
                    seen.add(p.num)
                    out.append(p)
        return out

    def unit_letter(self, unit):
        return self.unit_names.get(unit) or (chr(ord("A") + unit - 1) if self.units > 1 else "")

    def bbox(self, unit):
        if unit in self._bbox:
            return self._bbox[unit]
        xs, ys = [], []
        for p in self.unit_prims(unit):
            k = p[0]
            if k == "rect":
                xs += [p[1], p[3]]; ys += [p[2], p[4]]
            elif k in ("poly", "bezier"):
                xs += [a for a, _ in p[1]]; ys += [b for _, b in p[1]]
            elif k == "circle":
                xs += [p[1] - p[3], p[1] + p[3]]; ys += [p[2] - p[3], p[2] + p[3]]
            elif k == "arc":
                for q in p[1:4]:
                    xs.append(q[0]); ys.append(q[1])
            elif k == "text":
                xs.append(p[2]); ys.append(p[3])
        for p in self.unit_pins(unit):
            xs += [p.x, p.x + p.dx * p.length]; ys += [p.y, p.y + p.dy * p.length]
        if not xs:
            xs, ys = [-2.54, 2.54], [-2.54, 2.54]
        b = (min(xs), min(ys), max(xs), max(ys))
        self._bbox[unit] = b
        return b

    def pin_count(self):
        return len(self.all_pins())


# ====================================================================== bloque genérico

def generic_node(name, pins, style="dual", ref="U", value=""):
    """S-expression de un bloque rectangular con los pines dados [(número, nombre)]."""
    n = len(pins)
    if style == "sip" or n <= 1:
        left, right = list(pins), []
    else:
        h = (n + 1) // 2
        left, right = list(pins[:h]), list(reversed(pins[h:]))   # como un DIP: 1..h bajando, el resto subiendo
    m = max(len(left), len(right), 1)
    lw = max([len(nm or "") for _, nm in left] + [0])
    rw = max([len(nm or "") for _, nm in right] + [0])
    w = max(7.62, math.ceil(((lw + rw) * 0.95 + 3) * 1.27 / 2.54) * 2.54)
    w = math.ceil(w / 2.54) * 2.54
    h = (m + 1) * 2.54
    top = (m - 1) / 2 * 2.54
    top = round(top / 1.27) * 1.27
    x0 = w / 2
    body = ["symbol", Q(f"{name}_0_1"),
            ["rectangle", ["start", -x0, h / 2], ["end", x0, -h / 2],
             ["stroke", ["width", 0.254], ["type", "default"]], ["fill", ["type", "background"]]]]
    pin_nodes = ["symbol", Q(f"{name}_1_1")]

    def pin(numb, nm, x, y, ang):
        return ["pin", "passive", "line", ["at", x, y, ang], ["length", 2.54],
                ["name", Q(nm or "~"), ["effects", ["font", ["size", 1.27, 1.27]]]],
                ["number", Q(numb), ["effects", ["font", ["size", 1.27, 1.27]]]]]

    for i, (nb, nm) in enumerate(left):
        pin_nodes.append(pin(nb, nm, -x0 - 2.54, top - i * 2.54, 0))
    for i, (nb, nm) in enumerate(right):
        pin_nodes.append(pin(nb, nm, x0 + 2.54, top - i * 2.54, 180))

    def prop(key, val, x, y, hide=False, justify=None):
        eff = ["effects", ["font", ["size", 1.27, 1.27]]]
        if justify:
            eff.append(["justify", justify])
        if hide:
            eff.append(["hide", "yes"])
        return ["property", Q(key), Q(val), ["at", x, y, 0], eff]

    node = ["symbol", Q(name),
            ["pin_names", ["offset", 1.016]],
            ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"],
            prop("Reference", ref, -x0, h / 2 + 1.27, justify="left"),
            prop("Value", value or name, -x0, -h / 2 - 1.27, justify="left"),
            prop("Footprint", "", 0, 0, True),
            prop("Datasheet", "~", 0, 0, True),
            prop("Description", "Bloque genérico creado por RevPCB", 0, 0, True),
            body, pin_nodes]
    return node


def generic_symbol(key, pins, style="dual", ref="U", value=""):
    name = re.sub(r"[^A-Za-z0-9_+\-.]", "_", key) or "BLOQUE"
    return Symbol(f"RevPCB:{name}", generic_node(name, pins, style, ref, value))


# ====================================================================== bibliotecas

def _data_dir():
    """Carpeta de caché: %LOCALAPPDATA%\\RevPCB (Windows), ~/Library/Caches/RevPCB (macOS) o
    $XDG_CACHE_HOME/revpcb · ~/.cache/revpcb (Linux)."""
    if sys.platform == "win32":
        d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "RevPCB")
    elif sys.platform == "darwin":
        d = os.path.join(os.path.expanduser("~/Library/Caches"), "RevPCB")
    else:
        d = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "revpcb")
    os.makedirs(d, exist_ok=True)
    return d


def resource(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(base, "revpcb", name)
    return p if os.path.exists(p) else os.path.join(os.path.dirname(os.path.abspath(__file__)), name)


def detect_kicad_dirs():
    """Carpetas de símbolos de las instalaciones de KiCad (registro de Windows, variables y rutas típicas)."""
    found = []
    if os.environ.get("REVPCB_SIN_KICAD"):      # pruebas: usar solo las bibliotecas incluidas
        return []
    for k, v in os.environ.items():
        if re.match(r"KICAD\d*_SYMBOL_DIR$", k) and os.path.isdir(v):
            found.append(v)
    try:
        import winreg
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for sub in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
                        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
                try:
                    key = winreg.OpenKey(root, sub)
                except OSError:
                    continue
                for i in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        sk = winreg.OpenKey(key, winreg.EnumKey(key, i))
                        name = str(winreg.QueryValueEx(sk, "DisplayName")[0])
                        if not name.lower().startswith("kicad"):
                            continue
                        loc = ""
                        for val in ("InstallLocation", "UninstallString", "DisplayIcon"):
                            try:
                                loc = str(winreg.QueryValueEx(sk, val)[0]).strip('"')
                                break
                            except OSError:
                                pass
                        if loc and not os.path.isdir(loc):
                            loc = os.path.dirname(loc)
                        for cand in (loc, os.path.dirname(loc)):
                            d = os.path.join(cand, "share", "kicad", "symbols")
                            if os.path.isdir(d):
                                found.append(d)
                                break
                    except OSError:
                        pass
    except ImportError:
        pass
    home = os.path.expanduser("~")
    for pat in (r"C:\Program Files\KiCad\*\share\kicad\symbols", r"C:\Program Files (x86)\KiCad\*\share\kicad\symbols",
                # Linux: paquetes de la distribución, compilado a mano, Flatpak y Snap
                "/usr/share/kicad/symbols", "/usr/share/kicad-*/symbols", "/usr/local/share/kicad/symbols",
                "/var/lib/flatpak/app/org.kicad.KiCad/current/active/files/share/kicad/symbols",
                home + "/.local/share/flatpak/app/org.kicad.KiCad/current/active/files/share/kicad/symbols",
                "/snap/kicad/current/usr/share/kicad/symbols",
                # macOS
                "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols",
                "/Applications/KiCad*/KiCad.app/Contents/SharedSupport/symbols"):
        found += sorted(glob.glob(pat), reverse=True)
    out = []
    for d in found:
        d = os.path.normpath(d)
        if d not in out:
            out.append(d)
    return out


_TOP = re.compile(r'\n(?:\t|  )\(symbol "((?:[^"\\]|\\.)*)"')
_DESC = re.compile(r'\(property "Description" "((?:[^"\\]|\\.)*)"')
_KW = re.compile(r'\(property "ki_keywords" "((?:[^"\\]|\\.)*)"')
_EXT = re.compile(r'\(extends "((?:[^"\\]|\\.)*)"')
_PIN = re.compile(r"\(pin \w+ \w+")


class Library:
    def __init__(self, name, path=None, zpath=None, member=None):
        self.name, self.path, self.zpath, self.member = name, path, zpath, member
        self.origin = path or f"{zpath}!{member}"

    def stamp(self):
        p = self.path or self.zpath
        st = os.stat(p)
        return f"{self.origin}|{st.st_size}|{int(st.st_mtime)}"

    def read(self):
        if self.path:
            with open(self.path, encoding="utf-8") as f:
                return f.read()
        with zipfile.ZipFile(self.zpath) as z:
            return z.read(self.member).decode("utf-8")


class Libraries:
    """Todas las bibliotecas disponibles: carpetas de KiCad (instalado o elegidas) y las que trae RevPCB."""

    def __init__(self):
        self.extra_dirs = []
        self.libs = OrderedDict()
        self._texts = OrderedDict()          # caché de textos (pocas bibliotecas a la vez)
        self._offsets = {}                   # biblioteca → {símbolo: (inicio, fin)}
        self._symbols = {}
        self._index = None
        self.configured = False

    # ---- configuración
    def configure(self, extra_dirs=()):
        self.extra_dirs = [d for d in extra_dirs if d]
        self.libs = OrderedDict()
        dirs = self.extra_dirs + detect_kicad_dirs()
        self.dirs = []
        for d in dirs:
            files = sorted(glob.glob(os.path.join(d, "*.kicad_sym")))
            if files:
                self.dirs.append(d)
            for f in files:
                name = os.path.splitext(os.path.basename(f))[0]
                self.libs.setdefault(name, Library(name, path=f))
        z = resource("kicad_symbols.zip")
        self.bundled = 0
        if os.path.exists(z):
            with zipfile.ZipFile(z) as zf:
                for m in zf.namelist():
                    if m.endswith(".kicad_sym"):
                        name = os.path.splitext(os.path.basename(m))[0]
                        if name not in self.libs:
                            self.libs[name] = Library(name, zpath=z, member=m)
                            self.bundled += 1
        self._texts.clear()
        self._offsets.clear()
        self._symbols.clear()
        self._index = None
        self.configured = True

    def ensure(self):
        if not self.configured:
            self.configure()

    def describe(self):
        self.ensure()
        n = len(self.libs)
        src = "; ".join(self.dirs) if self.dirs else "no se encontró KiCad instalado"
        return f"{n} bibliotecas ({self.bundled} incluidas en RevPCB). KiCad: {src}"

    # ---- lectura
    def _text(self, lib):
        if lib in self._texts:
            self._texts.move_to_end(lib)
            return self._texts[lib]
        t = self.libs[lib].read()
        self._texts[lib] = t
        while len(self._texts) > 8:
            self._texts.popitem(last=False)
        return t

    def _offs(self, lib):
        if lib not in self._offsets:
            t = self._text(lib)
            starts = [(m.start(), _unescape(m.group(1))) for m in _TOP.finditer(t)]
            offs = {}
            for i, (s, name) in enumerate(starts):
                e = starts[i + 1][0] if i + 1 < len(starts) else len(t)
                offs[name] = (s, e)
            self._offsets[lib] = offs
        return self._offsets[lib]

    def node(self, lib, name, depth=0):
        """S-expression aplanada (con «extends» resuelto) o None."""
        self.ensure()
        if lib not in self.libs or depth > 5:
            return None
        o = self._offs(lib).get(name)
        if not o:
            return None
        node = parse(self._text(lib)[o[0]:o[1]])
        ext = find(node, "extends")
        if ext:
            parent = self.node(lib, str(ext[1]), depth + 1)
            if parent is None:
                return None
            flat = copy.deepcopy(parent)
            flat[1] = Q(name)
            pname = str(parent[1])
            child_props = findall(node, "property")
            out = []
            props_done = False
            for x in flat:
                if isinstance(x, list) and x and x[0] == "property":
                    if not props_done:
                        out.extend(child_props)
                        props_done = True
                    continue
                if isinstance(x, list) and x and x[0] == "symbol" and str(x[1]).startswith(pname + "_"):
                    x = list(x)
                    x[1] = Q(name + str(x[1])[len(pname):])
                out.append(x)
            if not props_done:
                out.extend(child_props)
            node = out
        return node

    def symbol(self, lib_id):
        """Símbolo «Biblioteca:Nombre» o None si no está."""
        if lib_id in self._symbols:
            return self._symbols[lib_id]
        sym = None
        if lib_id and ":" in lib_id:
            lib, name = lib_id.split(":", 1)
            try:
                node = self.node(lib, name)
                if node is not None:
                    sym = Symbol(lib_id, node)
            except Exception:  # noqa — un símbolo dañado no tiene que romper el programa
                sym = None
        self._symbols[lib_id] = sym
        return sym

    def has(self, lib_id):
        return self.symbol(lib_id) is not None

    # ---- índice de búsqueda
    def index(self):
        """[(lib_id, descripción, palabras clave, cantidad de pines)] de todas las bibliotecas (con caché en disco)."""
        if self._index is not None:
            return self._index
        self.ensure()
        cache_file = os.path.join(_data_dir(), "kicad_index.json")
        try:
            with open(cache_file, encoding="utf-8") as f:
                cache = json.load(f)
        except (OSError, ValueError):
            cache = {}
        new_cache, out = {}, []
        for name, lib in self.libs.items():
            try:
                stamp = lib.stamp()
            except OSError:
                continue
            entries = cache.get(stamp)
            if entries is None:
                t = lib.read()
                starts = [(m.start(), _unescape(m.group(1))) for m in _TOP.finditer(t)]
                entries, pins = [], {}
                for i, (s, sname) in enumerate(starts):
                    e = starts[i + 1][0] if i + 1 < len(starts) else len(t)
                    chunk = t[s:e]
                    d, k, x = _DESC.search(chunk), _KW.search(chunk), _EXT.search(chunk)
                    npins = len(_PIN.findall(chunk))
                    entries.append([sname, _unescape(d.group(1)) if d else "", _unescape(k.group(1)) if k else "",
                                    npins, _unescape(x.group(1)) if x else ""])
                    pins[sname] = npins
                for en in entries:            # los derivados tienen los pines del padre
                    if en[4] and not en[3]:
                        en[3] = pins.get(en[4], 0)
            new_cache[stamp] = entries
            out += [(f"{name}:{e[0]}", e[1], e[2], e[3]) for e in entries]
        try:
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(new_cache, f)
        except OSError:
            pass
        self._index = out
        return out

    def search(self, text, pins=0, limit=400):
        idx = self.index()
        words = [w for w in text.lower().split() if w]
        res = []
        for lib_id, desc, kw, n in idx:
            hay = f"{lib_id} {desc} {kw}".lower()
            if all(w in hay for w in words):
                name = lib_id.split(":", 1)[1].lower()
                score = 0
                if words:
                    if name == words[0]:
                        score -= 100
                    elif name.startswith(words[0]):
                        score -= 50
                    elif words[0] in name:
                        score -= 20
                if pins and n == pins:
                    score -= 30
                res.append((score, len(lib_id), lib_id, desc, n))
        res.sort()
        return [(r[2], r[3], r[4]) for r in res[:limit]]


LIBS = Libraries()

# las bibliotecas que trae RevPCB adentro (las más usadas en electrónica general)
BUNDLED = ["Device", "power", "Connector", "Connector_Generic", "Diode", "Diode_Bridge", "LED", "Transistor_BJT",
           "Transistor_FET", "Transistor_Array", "Amplifier_Operational", "Comparator", "Regulator_Linear",
           "Reference_Voltage", "Timer", "Switch", "Relay", "Isolator", "Triac_Thyristor", "Display_Character",
           "Memory_EEPROM", "74xx", "4xxx", "MCU_Microchip_PIC12", "MCU_Microchip_PIC16", "MCU_Microchip_PIC18",
           "MCU_Microchip_ATmega", "Interface_UART", "Interface_CAN_LIN", "Driver_Motor", "Sensor_Temperature",
           "Motor", "Jumper", "Oscillator", "Transformer"]
