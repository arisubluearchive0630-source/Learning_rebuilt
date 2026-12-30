"""只读校验 VoTeaching 讲稿、动作源和课程。课程同时交给项目的 Node 播放器校验。"""
import argparse
import difflib
import json
import math
from pathlib import Path
import re
import subprocess
import sys


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"重复字段 {key!r}，后一个值会覆盖前一个")
        result[key] = value
    return result


def finite_number(raw):
    if not math.isfinite(float(raw)):
        raise ValueError(f"无效 JSON 数值 {raw}")
    return float(raw)


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys,
                          parse_float=finite_number, parse_constant=finite_number)
    except (ValueError, OSError, RecursionError) as exc:
        raise ValueError(f"{path} 读取失败：{exc}") from exc


def nonblank(x):
    return isinstance(x, str) and bool(x.strip())


def index(x):
    return type(x) is int and 0 <= x <= 2**53 - 1


def clean(text):
    return re.sub(r"[^一-鿿a-zA-Z0-9]", "", text)


def require(ok, path, message):
    if not ok:
        raise ValueError(f"{path}：{message}")


def fields(obj, path, required, optional=""):
    require(isinstance(obj, dict), path, "应为对象")
    allowed = required.split() + optional.split()
    for key in obj:
        if key not in allowed:
            match = difflib.get_close_matches(key, allowed, 1)
            hint = f"，是否想写 {match[0]}？" if match else ""
            raise ValueError(f"{path}.{key}：不支持的字段{hint}")
    missing = [k for k in required.split() if k not in obj]
    require(not missing, path, "缺少 " + "、".join(missing))


def array(value, path, sizes=None):
    require(isinstance(value, list), path, "应为数组")
    if sizes:
        require(len(value) in sizes, path, f"元素数应为 {sizes}")
    return value


def check_frame(f, path, version, draft):
    required = "goal ms say hint labels laser strokes"
    optional = "clear formulas motion"
    if version == 2:
        required += " clear cues actions alignment"
        optional += " effects"
    else:
        optional += " cues entrances beats"
    fields(f, path, required, optional)
    if "clear" in f:
        require(type(f["clear"]) is bool, path + ".clear", "应为布尔值")
    if "motion" in f:
        require(f["motion"] == "arc", path + ".motion", "只支持 arc，直线请省略此字段")
    for key in ("labels", "laser", "strokes", "formulas", "cues", "beats", "entrances"):
        array(f.get(key, []), path + "." + key)
    for j, formula in enumerate(f.get("formulas", [])):
        p = f"{path}.formulas[{j}]"
        array(formula, p, (4,))
        require(nonblank(formula[2]), p + "[2]", "公式不能为空")
    cues = f.get("cues", [])
    if draft or version == 2:
        require(cues, path + ".cues", "有声课需要至少一句讲解")
    for j, cue in enumerate(cues):
        p = f"{path}.cues[{j}]"
        array(cue, p, (3,) if version == 2 else (2, 3))
        require(nonblank(cue[1]), p + "[1]", "讲稿不能为空")
    if version == 2:
        require(f["clear"] is True and not f["laser"] and not f["strokes"], path,
                "V2 需要 clear=true，laser 和 strokes 必须为空")
        rows = array(f["alignment"], path + ".alignment")
        require(len(rows) == len(cues), path + ".alignment", "与 cues 句数不一致")
        for j, row in enumerate(rows):
            p = f"{path}.alignment[{j}]"
            fields(row, p, "chars times ms", "sha256")
            require(nonblank(row["chars"]), p + ".chars", "缺少可对齐的字词")
            for k, pair in enumerate(array(row["times"], p + ".times")):
                array(pair, f"{p}.times[{k}]", (2,))
            if "sha256" in row:
                require(isinstance(row["sha256"], str) and re.fullmatch(r"[0-9a-fA-F]{64}", row["sha256"]),
                        p + ".sha256", "应为 64 位十六进制字符串")
    return [cue[1] for cue in cues]


def anchor(a, path, texts):
    n = a["cue"]
    require(index(n) and (texts is None or n < len(texts)), path + ".cue", "语句下标无效或越界")
    occurrence = a.get("occurrence", 1)
    require(index(occurrence) and occurrence > 0, path + ".occurrence", "应从 1 开始")
    for key in ("anchor", "through"):
        if key in a:
            require(nonblank(a[key]) and clean(a[key]), path + "." + key, "缺少可定位的短语")
    if texts is not None:
        text, word = clean(texts[n]), clean(a["anchor"])
        pos = -len(word)
        for _ in range(occurrence):
            pos = text.find(word, pos + len(word))
            require(pos >= 0, path + ".anchor", f"在第 {n+1} 句找不到指定次数的「{a['anchor']}」")
        if "through" in a:
            require(clean(a["through"]) in text[pos:], path + ".through", "结束短语未匹配")


def check_write(a, path):
    if "latex" in a:
        require(nonblank(a["latex"]), path + ".latex", "公式不能为空")
    for i, mark in enumerate(array(a.get("marks", []), path + ".marks")):
        p = f"{path}.marks[{i}]"
        array(mark, p, (2, 3))
        require(nonblank(mark[0]) and nonblank(mark[1]) and
                (len(mark) == 2 or (index(mark[2]) and mark[2] > 0)), p, "应为 [字形, 短语, 可选序号]")
    if "parts" not in a:
        require("order" not in a, path + ".order", "自定义笔顺需要 parts")
        return
    size = 0
    for i, part in enumerate(array(a["parts"], path + ".parts")):
        p = f"{path}.parts[{i}]"
        array(part, p, (2, 3))
        require(nonblank(part[0]) and isinstance(part[1], str), p, "应为 [短语, 字形串, 可选模式]")
        if len(part) == 3:
            require(part[2] == "fraction", p + "[2]", "未知模式，只支持 fraction")
        size += len(part[1])
    require(size, path + ".parts", "没有可写字形")
    if "order" in a:
        order = array(a["order"], path + ".order")
        require(len(order) == size and all(index(x) for x in order) and sorted(order) == list(range(size)),
                path + ".order", "必须是全部字形下标的排列")


def check_actions(actions, effects, path, effect_path, texts, formulas):
    written = 0
    for j, a in enumerate(array(actions, path)):
        p = f"{path}[{j}]"
        kind = a.get("type") if isinstance(a, dict) else None
        require(kind in ("write", "point", "circle", "underline", "cancel", "arrow", "brace"),
                p + ".type", f"未知教师动作 {kind!r}")
        required, optional = "type cue target anchor", "occurrence through"
        if kind == "write":
            optional += " marks parts order latex"
        else:
            required += " range"
            optional += " symbol symbolIndex" + (" left" if kind == "arrow" else "")
        fields(a, p, required, optional)
        anchor(a, p, texts)
        target = a["target"]
        require(index(target), p + ".target", "应为非负整数")
        if kind == "write":
            require(target == written, p + ".target", f"按公式顺序书写，应为 {written}")
            check_write(a, p)
            written += 1
        else:
            require(target < written, p + ".target", "批注引用了尚未书写的公式")
            r = array(a["range"], p + ".range", (2,))
            require(all(type(x) in (int, float) for x in r) and 0 <= r[0] < r[1] <= 100,
                    p + ".range", "批注区间应在 0 到 100 之间递增")
            if "left" in a:
                require(type(a["left"]) is bool, p + ".left", "应为布尔值")
            if "symbol" in a or "symbolIndex" in a:
                require(nonblank(a.get("symbol")) and index(a.get("symbolIndex", 0)), p, "字形或序号无效")
    if formulas is not None:
        require(written == len(formulas), path, f"共 {len(formulas)} 条公式，检测到 {written} 个 write 动作，请逐式匹配")
    for j, e in enumerate(array(effects, effect_path)):
        p = f"{effect_path}[{j}]"
        kind = e.get("type") if isinstance(e, dict) else None
        require(kind in ("reduce", "cancel", "transpose", "substitute"), p + ".type", f"未知推导 {kind!r}")
        move = kind in ("transpose", "substitute")
        fields(e, p, "type cue anchor through source" + (" target label" if move else ""))
        anchor(e, p, texts)
        if move:
            require(nonblank(e["label"]), p + ".label", "移动项不能为空")
        for key in (("source", "target") if move else ("source",)):
            ref = array(e[key], p + "." + key, (2, 3))
            require(index(ref[0]) and ref[0] < written and nonblank(ref[1]) and
                    (len(ref) == 2 or (index(ref[2]) and ref[2] >= 1)), p + "." + key, "推导引用无效")
    return written > 0


def moves(points):
    array(points, "轨迹")
    for pt in points:
        array(pt, "轨迹点", (3, 4))
    return any(pt[1:3] != points[0][1:3] for pt in points[1:])


def player_check(path):
    script = Path(__file__).resolve().parents[3] / "检查课程.cjs"
    if not script.is_file():
        script = Path.cwd() / "检查课程.cjs"
    require(script.is_file(), str(script), "找不到播放器校验脚本，请在项目根目录运行")
    proc = subprocess.run(["node", str(script), str(path.resolve())], capture_output=True,
                          encoding="utf-8", errors="replace", timeout=60)
    require(proc.returncode == 0, "播放器或 KaTeX", proc.stderr.strip() or proc.stdout.strip())


def check_frame_audio(f, path):
    cursor = 0
    hashes = set()
    for j, (cue, row) in enumerate(zip(f["cues"], f["alignment"])):
        p = f"{path}.cues[{j}]"
        require(index(cue[0]) and cue[0] == cursor and index(cue[2]) and cue[2] > 0,
                p, "整帧语义分句应从 0 毫秒连续覆盖，不能重叠或漏掉停顿")
        cursor += cue[2]
        require("sha256" in row, p, "缺少整帧 WAV 哈希")
        hashes.add(row["sha256"])
    require(cursor == f["ms"], path + ".ms", "分句总时长与整帧时长不符")
    require(len(hashes) == 1, path + ".alignment", "所有语义分句必须引用同一份整帧 WAV")


def validate(path, draft, source):
    data = load(path)
    require(isinstance(data, dict), "$", "根节点应为对象")
    plan = "version" not in data and "name" in data
    version = data.get("version")
    if plan:
        fields(data, "$", "name frames", "effects segments")
        require(nonblank(data["name"]), "$.name", "动作源名称不能为空")
    else:
        fields(data, "$", "version title frames", "objective audio captionHoldMs audioMode")
        require(data.get("audioMode", "cue") in ("cue", "frame"), "$.audioMode", "只支持 frame 或 cue")
        if data.get("audioMode") == "frame":
            require(nonblank(data.get("audio")), "$.audio", "缺少整帧音频目录")
        require(index(version) and version in (1, 2), "$.version", "仅支持 1 或 2")
        require(nonblank(data["title"]), "$.title", "课程名不能为空")
        for key in ("objective", "audio"):
            if key in data:
                require(isinstance(data[key], str), "$." + key, "应为字符串")
    require(not draft or version == 1, "--draft", "只有配音前的 V1 讲稿可以跳过动画检查")
    frames = array(data["frames"], "$.frames")
    require(frames, "$.frames", "至少需要一帧")
    if "segments" in data:
        require(len(array(data["segments"], "$.segments")) == len(frames), "$.segments", "与动作帧数不一致")
    effects = data.get("effects", {})
    require(isinstance(effects, dict), "$.effects", "动作源推导应按帧号分组")
    for key in effects:
        require(key.isascii() and key.isdigit() and str(int(key)) == key and 1 <= int(key) <= len(frames),
                "$.effects." + key, "帧号应从 1 开始且不可越界")
    refs = None
    if source:
        original = load(source)
        require(isinstance(original, dict) and original.get("version") == 1, "--source", "需要原版 V1 课程")
        refs = array(original.get("frames"), "V1.frames")
        if plan and "segments" in data:
            require(original.get("audioMode") == "frame", "$.segments", "语义分句需要整帧录音")
        if not plan:
            require(data.get("audioMode", "cue") == original.get("audioMode", "cue"),
                    "$.audioMode", "音频模式与原课不符")
        require(len(refs) == len(frames), "$.frames", f"当前有 {len(frames)} 帧，原课有 {len(refs)} 帧")

    still, errors = [], []
    for i, f in enumerate(frames):
        p = f"$.frames[{i}]"
        try:
            texts = formulas = None
            if refs is not None:
                texts = check_frame(refs[i], f"V1.frames[{i}]", 1, True)
                formulas = refs[i].get("formulas", [])
            if plan:
                if "segments" in data:
                    s = f"$.segments[{i}]"
                    parts = array(data["segments"][i], s)
                    require(parts and all(nonblank(t) and clean(t) for t in parts), s, "每段必须有可对齐的字词")
                    if texts is not None:
                        require("".join(parts) == "".join(t.strip() for t in texts), s, "分句拼接与整帧原文不一致")
                    texts = parts
                animated = check_actions(f, effects.get(str(i+1), []), p, f'$.effects["{i+1}"]', texts, formulas)
            else:
                current = check_frame(f, p, version, draft)
                whole = data.get("audioMode") == "frame"
                if refs is not None:
                    match = "".join(current) == "".join(t.strip() for t in texts) if whole else current == texts
                    require(match, p + ".cues", "句序或讲稿与原课不符")
                    require(len(f.get("formulas", [])) == len(formulas), p + ".formulas", "公式数与原课不符")
                if version == 2:
                    if whole:
                        check_frame_audio(f, p)
                    animated = check_actions(f["actions"], f.get("effects", []), p + ".actions", p + ".effects",
                                             current, f.get("formulas", []))
                else:
                    # V1 公式省略 entrances 时播放器仍会自动书写。
                    animated = bool(f.get("formulas")) or moves(f["laser"]) or any(map(moves, f["strokes"]))
            if not animated:
                still.append(i+1)
        except ValueError as exc:
            errors.append(f"第 {i+1} 帧 {exc}")
    if errors:
        raise ValueError("\n".join(errors))
    if not plan:
        player_check(path)
    if not draft:
        require(len(still) < len(frames), "$.frames", "整课未包含任何动画内容，静态文字和讲稿不计入动画")
    if still and not draft:
        print(f"提醒：第 {', '.join(map(str, still))} 帧无动画，请确认是否为有意停笔")
    kind = "动作源" if plan else ("V1 讲稿" if draft else f"V{version} 课程")
    print(f"通过：{path}，{kind}，共 {len(frames)} 帧，有动画 {len(frames)-len(still)} 帧")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="V1、V2 课程或动作源 JSON")
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--draft", action="store_true", help="允许配音前的 V1 讲稿没有动画")
    flags.add_argument("--source", type=Path, help="对照原版 V1 检查整课覆盖范围")
    args = parser.parse_args()
    try:
        validate(args.file, args.draft, args.source)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"校验失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
