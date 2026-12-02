"""Parser/serializer for Gaijin/Dagor BLK text files (used by War Thunder missions).

Data model: a Block is a list of entries, preserving order and duplicates.
  ("v", name, type, raw)   a value, e.g. name:t="x"  -> ("v","name","t",'"x"')
  ("b", name, Block)       a nested block
Raw value text is kept verbatim so round-trips are exact apart from whitespace/comments.
"""
from __future__ import annotations

import re
from typing import Any, Iterator

Entry = tuple
Block = list


class BlkError(ValueError):
    pass


_IDENT_END = set(' \t\r\n:{}=;"')


def parse(text: str) -> Block:
    pos = 0
    n = len(text)

    def skip_ws() -> None:
        nonlocal pos
        while pos < n:
            c = text[pos]
            if c in " \t\r\n;,":
                pos += 1
            elif text.startswith("//", pos):
                while pos < n and text[pos] != "\n":
                    pos += 1
            elif text.startswith("/*", pos):
                end = text.find("*/", pos + 2)
                pos = n if end < 0 else end + 2
            else:
                break

    def read_value() -> str:
        nonlocal pos
        start = pos
        if text.startswith('"""', pos):
            end = text.find('"""', pos + 3)
            pos = n if end < 0 else end + 3
            return text[start:pos]
        depth = 0
        quote = ""
        while pos < n:
            c = text[pos]
            if quote:
                if c == quote:
                    quote = ""
            elif c in "\"'`" and depth == 0 and pos == start:
                quote = c
            elif c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
            elif depth <= 0 and c in "\r\n;}":
                break
            pos += 1
        return text[start:pos].strip()

    def parse_block(top: bool) -> Block:
        nonlocal pos
        entries: Block = []
        while True:
            skip_ws()
            if pos >= n:
                if top:
                    return entries
                raise BlkError("unexpected end of file inside a block")
            c = text[pos]
            if c == "}":
                if top:
                    raise BlkError(f"unmatched '}}' at offset {pos}")
                pos += 1
                return entries
            start = pos
            if c == '"':  # quoted name, e.g. "icon army":i=1
                end = text.find('"', pos + 1)
                if end < 0:
                    raise BlkError("unterminated quoted name")
                pos = end + 1
                name = text[start + 1:end]  # stored unquoted; serialize() re-quotes when needed
            else:
                while pos < n and text[pos] not in _IDENT_END and not text.startswith("//", pos):
                    pos += 1
                name = text[start:pos]
            if name == "include" and pos < n and text[pos] in " \t":
                while pos < n and text[pos] in " \t":
                    pos += 1
                entries.append(("v", "include", "include", read_value()))
                continue
            if not name:
                raise BlkError(f"unexpected character {text[pos]!r} at offset {pos} (line {text.count(chr(10), 0, pos) + 1})")
            while pos < n and text[pos] in " \t\r\n":
                pos += 1
            if pos >= n:
                raise BlkError(f"dangling name {name!r}")
            c = text[pos]
            if c == "{":
                pos += 1
                entries.append(("b", name, parse_block(False)))
            elif c == ":":
                pos += 1
                ts = pos
                while pos < n and text[pos] not in " \t=":
                    pos += 1
                vtype = text[ts:pos]
                while pos < n and text[pos] in " \t":
                    pos += 1
                if pos >= n or text[pos] != "=":
                    raise BlkError(f"expected '=' after {name}:{vtype} (line {text.count(chr(10), 0, pos) + 1})")
                pos += 1
                while pos < n and text[pos] in " \t":
                    pos += 1
                entries.append(("v", name, vtype, read_value()))
            else:
                raise BlkError(f"expected ':' or '{{' after {name!r} (line {text.count(chr(10), 0, pos) + 1})")

    return parse_block(True)


def _qname(name: str) -> str:
    """Names with spaces, slashes etc. (e.g. objective ids that are display text) must be quoted."""
    return name if re.fullmatch(r"[A-Za-z0-9_.\-]+", name) else '"' + name.replace('"', "'") + '"'


def serialize(block: Block, indent: int = 0) -> str:
    pad = "  " * indent
    out: list[str] = []
    prev_block = False
    for e in block:
        if e[0] == "v":
            if prev_block:
                out.append("")
            if e[2] == "include":
                out.append(f"{pad}include {e[3]}")
            else:
                out.append(f"{pad}{_qname(e[1])}:{e[2]}={e[3]}")
            prev_block = False
        else:
            if out and indent <= 2:
                out.append("")
            out.append(f"{pad}{_qname(e[1])}{{")
            inner = serialize(e[2], indent + 1)
            if inner:
                out.append(inner)
            out.append(f"{pad}}}")
            prev_block = True
    return "\n".join(out)


# ---- value conversion -------------------------------------------------------

def _unquote(raw: str) -> str:
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'`":
        return raw[1:-1]
    return raw


def to_py(vtype: str, raw: str) -> Any:
    try:
        if vtype == "t":
            return _unquote(raw)
        if vtype == "i":
            return int(raw)
        if vtype == "r":
            return float(raw)
        if vtype == "b":
            return raw.strip().lower() in ("yes", "true", "1")
        if vtype in ("p2", "p3", "p4", "ip2", "ip3", "c"):
            return [float(x) if "." in x or vtype.startswith("p") else int(x) for x in re.split(r"[,\s]+", raw.strip()) if x]
        if vtype == "m":
            return [[float(x) for x in re.findall(r"-?[\d.]+(?:e-?\d+)?", row)] for row in re.findall(r"\[([^\[\]]*)\]", raw)]
    except ValueError:
        pass
    return raw


def to_raw(vtype: str, value: Any) -> str:
    if vtype == "t":
        return '"' + str(value).replace('"', "'") + '"'
    if vtype == "b":
        if isinstance(value, str):
            value = value.strip().lower() in ("yes", "true", "1")
        return "yes" if value else "no"
    if vtype == "i":
        return str(int(value))
    if vtype == "r":
        return repr(float(value)).rstrip("0").rstrip(".") if isinstance(value, float) else str(value)
    if vtype in ("p2", "p3", "p4", "ip2", "ip3", "c"):
        return ", ".join(str(x) for x in value) if isinstance(value, (list, tuple)) else str(value)
    if vtype == "m":
        if isinstance(value, str):
            return value
        return "[" + " ".join("[" + ", ".join(str(x) for x in row) + "]" for row in value) + "]"
    return str(value)


def to_json(block: Block) -> list:
    """JSON-friendly form: list of {name,type,value} / {name,block:[...]}."""
    out = []
    for e in block:
        if e[0] == "v":
            out.append({"name": e[1], "type": e[2], "value": to_py(e[2], e[3])})
        else:
            out.append({"name": e[1], "block": to_json(e[2])})
    return out


def from_json(items: list) -> Block:
    out: Block = []
    for it in items:
        if "block" in it:
            out.append(("b", it["name"], from_json(it["block"])))
        else:
            out.append(("v", it["name"], it["type"], to_raw(it["type"], it["value"])))
    return out


# ---- navigation -------------------------------------------------------------

def find_block(block: Block, path: str) -> Block | None:
    """Dotted path to a nested block, e.g. 'mission_settings.mission'. '' = root. First match wins."""
    cur = block
    if not path:
        return cur
    for part in path.split("."):
        nxt = next((e[2] for e in cur if e[0] == "b" and e[1] == part), None)
        if nxt is None:
            # units are stored as `armada{ name:t="x" ... }`: allow lookup by their `name` value
            nxt = next((e[2] for e in cur if e[0] == "b" and get(e[2], "name") == part), None)
        if nxt is None:
            return None
        cur = nxt
    return cur


def get(block: Block, name: str, default: Any = None) -> Any:
    for e in block:
        if e[0] == "v" and e[1] == name:
            return to_py(e[2], e[3])
    return default


def child_blocks(block: Block, name: str | None = None) -> Iterator[tuple[str, Block]]:
    for e in block:
        if e[0] == "b" and (name is None or e[1] == name):
            yield e[1], e[2]


def set_value(block: Block, name: str, vtype: str, value: Any) -> None:
    raw = to_raw(vtype, value)
    for i, e in enumerate(block):
        if e[0] == "v" and e[1] == name:
            block[i] = ("v", name, vtype, raw)
            return
    block.append(("v", name, vtype, raw))
