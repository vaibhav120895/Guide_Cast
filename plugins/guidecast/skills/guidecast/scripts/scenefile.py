"""Load a GuideCast scene file as *data*.

The scene file looks like Python, but it is never executed. It is parsed with
`ast` and only a small grammar is accepted:

    top level : comments, one docstring, NAME = value
    value     : str | int | float | bool | None | tuple | list | {...} dict
              | dict(k=v, ...) | -number | NAME assigned earlier in the file

Anything else (imports, other calls, attribute access, arithmetic, f-strings,
`**` unpacking, comprehensions, ...) raises SceneFileError with file:line.
Files may start with a UTF-8 BOM.
"""
from __future__ import annotations

import ast
from pathlib import Path

CARD_KINDS = {"title", "value", "note", "section", "recap", "outro"}
PACE_DEFAULTS = dict(read_wps=3.5, bullet_min=1.8, bullet_pad=0.6, max_speed=3.0,
                     card_wps=4.5, card_min=3.5, lead=0.8)
# Per-language defaults: Hindi words carry more syllables, so viewers read fewer per second,
# and the Hindi neural voices are brisk enough at +0 %.
LANG_DEFAULTS = {
    "en": dict(voice="edge:en-US-AvaNeural", rate="+15%", pace={}),
    "hi": dict(voice="edge:hi-IN-SwaraNeural", rate="+0%", pace=dict(read_wps=3.0, card_wps=4.0)),
}


class SceneFileError(Exception):
    pass


def _err(path, node, msg):
    line = getattr(node, "lineno", "?")
    return SceneFileError(f"{path}:{line}: {msg}")


def _eval(node, env, path):
    if isinstance(node, ast.Constant):
        v = node.value
        if v is None or isinstance(v, (str, int, float, bool)):
            return v
        raise _err(path, node, f"unsupported constant {type(v).__name__}")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        inner = node.operand
        if isinstance(inner, ast.Constant) and isinstance(inner.value, (int, float)) \
                and not isinstance(inner.value, bool):
            return -inner.value if isinstance(node.op, ast.USub) else inner.value
        raise _err(path, node, "only numeric literals may carry a sign")
    if isinstance(node, ast.Tuple):
        return tuple(_eval(e, env, path) for e in node.elts)
    if isinstance(node, ast.List):
        return [_eval(e, env, path) for e in node.elts]
    if isinstance(node, ast.Dict):
        out = {}
        for k, v in zip(node.keys, node.values):
            if k is None:
                raise _err(path, node, "`**` unpacking is not allowed in a scene file")
            key = _eval(k, env, path)
            if not isinstance(key, (str, int, float, bool, tuple)) and key is not None:
                raise _err(path, k, "dict keys must be literals")
            out[key] = _eval(v, env, path)
        return out
    if isinstance(node, ast.Call):
        if not (isinstance(node.func, ast.Name) and node.func.id == "dict"):
            what = ast.unparse(node.func) if hasattr(ast, "unparse") else "?"
            raise _err(path, node, f"call to {what}() is not allowed; only dict(k=v) is")
        if node.args:
            raise _err(path, node, "dict() takes keyword arguments only in a scene file")
        out = {}
        for kw in node.keywords:
            if kw.arg is None:
                raise _err(path, node, "`**` unpacking is not allowed in a scene file")
            out[kw.arg] = _eval(kw.value, env, path)
        return out
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        raise _err(path, node, f"name {node.id!r} is not defined earlier in the file")
    kind = type(node).__name__
    raise _err(path, node, f"{kind} is not allowed in a scene file (data only)")


def load(path) -> dict:
    path = Path(path)
    try:
        src = path.read_text(encoding="utf-8-sig")
    except OSError as e:
        raise SceneFileError(f"{path}: cannot read: {e}") from None
    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError as e:
        raise SceneFileError(f"{path}:{e.lineno}: syntax error: {e.msg}") from None

    env: dict = {}
    for i, node in enumerate(tree.body):
        if (i == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)):
            continue  # module docstring
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            env[node.targets[0].id] = _eval(node.value, env, path)
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            raise _err(path, node, "imports are not allowed in a scene file")
        raise _err(path, node, f"only `NAME = value` assignments are allowed at top level "
                               f"(found {type(node).__name__})")

    if "SCENES" not in env:
        raise SceneFileError(f"{path}: the scene file must define SCENES = [...]")
    if not isinstance(env["SCENES"], list):
        raise SceneFileError(f"{path}: SCENES must be a list")
    validate(env, path)
    return env


def validate(env: dict, path="scene file") -> None:
    """Light structural checks with friendly messages."""
    def bad(msg):
        raise SceneFileError(f"{path}: {msg}")

    lang = env.setdefault("LANG", "en")
    if lang not in LANG_DEFAULTS:
        bad(f"LANG must be one of {', '.join(LANG_DEFAULTS)}, got {lang!r}")
    ld = LANG_DEFAULTS[lang]
    pace = dict(PACE_DEFAULTS)
    pace.update(ld["pace"])
    pace.update(env.get("PACE") or {})
    for k in env.get("PACE") or {}:
        if k not in PACE_DEFAULTS:
            bad(f"PACE has unknown key {k!r}; known: {', '.join(PACE_DEFAULTS)}")
    env["PACE"] = pace
    env.setdefault("VOICE", ld["voice"])
    env.setdefault("RATE", ld["rate"])
    env.setdefault("SPOKEN_TO_WRITTEN", {})
    env.setdefault("BRAND", {})
    if not isinstance(env["SPOKEN_TO_WRITTEN"], dict):
        bad("SPOKEN_TO_WRITTEN must be a dict")
    if not isinstance(env["BRAND"], dict):
        bad("BRAND must be a dict")

    seen = set()
    for n, sc in enumerate(env["SCENES"]):
        if not isinstance(sc, dict):
            bad(f"SCENES[{n}] is not a dict")
        sid = sc.get("id")
        if not isinstance(sid, str) or not sid:
            bad(f"SCENES[{n}] needs a string id")
        if sid in seen:
            bad(f"duplicate scene id {sid!r}")
        seen.add(sid)
        kind = sc.get("kind")
        if kind == "clip":
            src = sc.get("src")
            if not (isinstance(src, (tuple, list)) and len(src) == 2
                    and all(isinstance(x, (int, float)) for x in src) and src[1] > src[0]):
                bad(f"scene {sid}: src must be (t0, t1) with t1 > t0")
            step = sc.get("step")
            if step is not None and not (isinstance(step, (tuple, list)) and len(step) in (2, 3)
                                         and isinstance(step[0], int) and isinstance(step[1], str)):
                bad(f"scene {sid}: step must be (n, 'Title') or (n, 'Title', 'EYEBROW')")
            for b in sc.get("bullets", []):
                if isinstance(b, str):
                    continue
                if not (isinstance(b, (tuple, list)) and 1 <= len(b) <= 2 and isinstance(b[0], str)):
                    bad(f"scene {sid}: bullets are 'text' or ('text', anchor_time)")
            for z in sc.get("zoom", []):
                if not (isinstance(z, (tuple, list)) and len(z) == 4):
                    bad(f"scene {sid}: zoom keyframes are (t, cx, cy, z)")
            for sp in sc.get("spots", []):
                if not (isinstance(sp, dict) and len(sp.get("rect", ())) == 4 and len(sp.get("t", ())) == 2):
                    bad(f"scene {sid}: spots are dict(rect=(x0,y0,x1,y1), t=(t0,t1), label='...')")
            for c in sc.get("clicks", []):
                if not (isinstance(c, (tuple, list)) and len(c) == 2 and len(c[0]) == 2):
                    bad(f"scene {sid}: clicks are ((x, y), t)")
            pr = sc.get("prompt")
            if pr is not None and not (isinstance(pr, (tuple, list)) and len(pr) == 3 and isinstance(pr[0], str)):
                bad(f"scene {sid}: prompt is ('typed text', t0, t1)")
        elif kind == "card":
            card = sc.get("card")
            if card not in CARD_KINDS:
                bad(f"scene {sid}: card must be one of {', '.join(sorted(CARD_KINDS))}")
        else:
            bad(f"scene {sid}: kind must be 'clip' or 'card'")
        vo = sc.get("vo")
        if vo is not None and not isinstance(vo, str):
            bad(f"scene {sid}: vo must be a string")


if __name__ == "__main__":
    import json
    import sys
    try:
        env = load(sys.argv[1])
    except SceneFileError as e:
        print("SceneFileError:", e)
        sys.exit(1)
    print(json.dumps({k: v for k, v in env.items() if k != "SCENES"}, indent=1, default=str))
    print(f"{len(env['SCENES'])} scenes:", ", ".join(s["id"] for s in env["SCENES"]))
