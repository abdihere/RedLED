"""Minimal KiCad s-expression reader/writer and symbol-library access."""
import copy
import os
import re

SYM_DIR = os.environ.get("KICAD_SYMBOL_DIR", "/usr/share/kicad/symbols")


class Q(str):
    """A quoted string atom."""


_TOK = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))')


def parse(text):
    stack, cur = [], []
    pos = 0
    n = len(text)
    while pos < n:
        m = _TOK.match(text, pos)
        if not m:
            if text[pos:].strip() == "":
                break
            raise ValueError("bad s-expression at %d" % pos)
        pos = m.end()
        if m.group(1):
            stack.append(cur)
            cur = []
        elif m.group(2):
            done = cur
            cur = stack.pop()
            cur.append(done)
        elif m.group(3) is not None:
            cur.append(Q(m.group(3).replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\")))
        else:
            cur.append(m.group(4))
    return cur


def dump(node, indent=0):
    """Serialise, keeping the element order (KiCad's parser cares)."""
    if isinstance(node, list):
        if all(not isinstance(x, list) for x in node):
            return "(" + " ".join(dump(x) for x in node) + ")"
        out = "("
        for i, x in enumerate(node):
            if isinstance(x, list):
                out += "\n" + "  " * (indent + 1) + dump(x, indent + 1)
            else:
                out += (" " if i else "") + dump(x)
        return out + ")"
    if isinstance(node, Q):
        return '"' + node.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    if isinstance(node, float):
        s = ("%.4f" % node).rstrip("0").rstrip(".")
        return s if s not in ("-0", "") else "0"
    return str(node)


def find(node, key):
    return [x for x in node if isinstance(x, list) and x and x[0] == key]


def first(node, key):
    r = find(node, key)
    return r[0] if r else None


_libs = {}


def _lib(name):
    if name not in _libs:
        with open(os.path.join(SYM_DIR, name + ".kicad_sym")) as f:
            root = parse(f.read())[0]
        _libs[name] = {x[1]: x for x in find(root, "symbol")}
    return _libs[name]


def symbol(lib_id):
    """Flattened symbol node named 'Lib:Name', ready to embed in a schematic."""
    lib, name = lib_id.split(":")
    node = copy.deepcopy(_lib(lib)[name])
    ext = first(node, "extends")
    if ext:
        base = symbol(lib + ":" + ext[1])
        base_name = ext[1]
        props = {p[1]: p for p in find(node, "property")}
        out = [base[0], Q(lib_id)]
        for x in base[2:]:
            if isinstance(x, list) and x[0] == "property" and x[1] in props:
                out.append(props.pop(x[1]))
            elif isinstance(x, list) and x[0] == "symbol":
                sub = copy.deepcopy(x)
                sub[1] = Q(sub[1].replace(base_name, name, 1))
                out.append(sub)
            else:
                out.append(x)
        # derived-only properties go before the unit symbols
        extra = list(props.values())
        idx = next(i for i, x in enumerate(out) if isinstance(x, list) and x[0] == "symbol")
        out[idx:idx] = extra
        return out
    node[1] = Q(lib_id)
    return node


def pins(lib_id):
    """[(name, number, x, y, angle, unit)] of a symbol (connection points, symbol coords)."""
    node = symbol(lib_id)
    res = []
    for sub in find(node, "symbol"):
        m = re.search(r"_(\d+)_(\d+)$", sub[1])
        unit, style = int(m.group(1)), int(m.group(2))
        if style == 2:
            continue
        for p in find(sub, "pin"):
            at = first(p, "at")
            res.append((first(p, "name")[1], first(p, "number")[1], float(at[1]), float(at[2]),
                        float(at[3]) if len(at) > 3 else 0.0, unit))
    return res


def is_power_symbol(lib_id):
    return first(symbol(lib_id), "power") is not None


def resolve(lib_id, mapping):
    """Pin name-or-number -> net  becomes  pin number -> net. Names matching
    several pins (GND, VCC) apply to all of them."""
    ps = pins(lib_id)
    out = {}
    for key, net in mapping.items():
        hit = [p[1] for p in ps if p[1] == key] or [p[1] for p in ps if p[0] == key]
        if not hit:
            hit = [key]               # a footprint-only pad (e.g. a 3rd jack pad)
        for num in hit:
            out[num] = net
    return out
