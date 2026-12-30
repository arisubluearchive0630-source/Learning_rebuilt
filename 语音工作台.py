import argparse
import ctypes
import hashlib
import json
import math
import os
import random
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path

EXP_ROOT = Path(__file__).resolve().parent
INDEXTTS_ROOT = EXP_ROOT / "IndexTTS2"
CHECKPOINTS = INDEXTTS_ROOT / "checkpoints_2"
SAMPLES = INDEXTTS_ROOT / "试音"
_defaults_file = SAMPLES / "defaults.local.json"
_defaults = json.loads(_defaults_file.read_text("utf-8-sig")) if _defaults_file.is_file() else {}
DEFAULT_VOICE = SAMPLES / _defaults.get("voice", "voice.wav")
DEFAULT_STYLE = SAMPLES / _defaults.get("style", "style.wav")
DEFAULT_OUT_ROOT = EXP_ROOT / "配音输出"


@contextmanager
def guard_console_output():
    """Prevent classic conhost mouse selection from blocking synchronous progress writes."""
    if os.name != "nt":
        yield
        return

    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetStdHandle.restype = wintypes.HANDLE
    handle = wintypes.HANDLE(kernel.GetStdHandle(-10))  # STD_INPUT_HANDLE
    quick_edit, extended = 0x0040, 0x0080
    original = wintypes.DWORD()
    # Redirected input or an unsupported console must not prevent synthesis.
    changed = (kernel.GetConsoleMode(handle, ctypes.byref(original))
               and original.value & quick_edit
               and kernel.SetConsoleMode(handle, (original.value | extended) & ~quick_edit))
    try:
        yield
    finally:
        if changed:
            current = wintypes.DWORD()
            if kernel.GetConsoleMode(handle, ctypes.byref(current)):
                kernel.SetConsoleMode(handle, current.value | extended | quick_edit)


def set_console_title(title: str) -> None:
    if os.name == "nt":
        try:
            ctypes.windll.kernel32.SetConsoleTitleW(title)
        except Exception:
            pass


def fmt_mmss(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    m, s = divmod(seconds, 60)
    return f"{m:02d}:{s:02d}"


def render_bar(done: int, total: int, width: int = 30) -> str:
    if total <= 0:
        return "[" + "░" * width + "]   0.0%"
    ratio = min(1.0, max(0.0, done / total))
    filled = int(round(width * ratio))
    bar = "█" * filled + "░" * (width - filled)
    return f"[{bar}] {ratio * 100:5.1f}%"


def clean_spoken_text(text: str) -> str:
    t = text.strip()
    t = re.sub(r"\s+", " ", t)
    return t


def load_items_from_course(course_path: Path, by_cue=False):
    data = json.loads(course_path.read_text(encoding="utf-8-sig"))
    if data.get("version") == 2:
        raise ValueError("V2 样课引用原课程音频。请先对原课程配音，再运行语音对齐.py 和编译课程.py。")
    title = data.get("title") or course_path.stem
    items = []
    for f_idx, frame in enumerate(data.get("frames", []), start=1):
        goal = frame.get("goal", f"第 {f_idx} 步")
        cues = frame.get("cues") or []
        if not by_cue:
            lines = [clean_spoken_text(c[1]) for c in cues] or [clean_spoken_text(frame.get("say", ""))]
            if not all(lines):
                raise ValueError(f"第 {f_idx} 帧讲稿为空")
            items.append({"id": f"f{f_idx:02d}", "frame": f_idx, "goal": goal,
                          "text": "".join(lines)})
            continue
        if cues:
            for c_idx, cue in enumerate(cues, start=1):
                text = clean_spoken_text(str(cue[1]))
                if text:
                    items.append({
                        "id": f"f{f_idx:02d}_c{c_idx:02d}",
                        "frame": f_idx,
                        "cue": c_idx,
                        "goal": goal,
                        "text": text,
                    })
        else:
            say = clean_spoken_text(str(frame.get("say", "")))
            if say:
                items.append({
                    "id": f"f{f_idx:02d}_c01",
                    "frame": f_idx,
                    "cue": 1,
                    "goal": goal,
                    "text": say,
                })
    return title, items


def load_items_from_script(script_path: Path):
    title = script_path.stem
    items = []
    idx = 0
    for raw in script_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        idx += 1
        items.append({
            "id": f"s{idx:03d}",
            "frame": 1,
            "cue": idx,
            "goal": title,
            "text": clean_spoken_text(line),
        })
    return title, items


def write_status(status_path: Path, payload: dict) -> None:
    status_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def print_dashboard(
    task_name: str,
    stage: str,
    done: int,
    total: int,
    started_at: float,
    current_item: dict | None,
    recent_logs: list[str],
    vram_text: str,
    voice_name: str,
    style_name: str,
    out_dir: Path,
) -> None:
    elapsed = time.time() - started_at
    if done > 0 and done < total:
        eta = (elapsed / done) * (total - done)
        eta_str = fmt_mmss(eta)
    elif done >= total and total > 0:
        eta_str = "00:00"
    else:
        eta_str = "计算中..."

    os.system("cls" if os.name == "nt" else "clear")
    print("=" * 72)
    print(f"  IndexTTS2 讲课语音工作台  |  任务：{task_name}")
    print("=" * 72)
    print(f"  当前阶段：{stage}")
    print(f"  整体进度：{render_bar(done, total)}  ({done}/{total})")
    print(f"  时间统计：已用 {fmt_mmss(elapsed)}  |  预计剩余 {eta_str}  |  显存：{vram_text}")
    print(f"  音色参考：{voice_name}    语气参考：{style_name}")
    print(f"  输出目录：{out_dir}")
    print("-" * 72)
    if current_item:
        print(f"  正在处理：[{current_item['id']}] {current_item['goal']}")
        print(f"  当前讲稿：{current_item['text']}")
    else:
        print("  正在处理：-")
    print("-" * 72)
    print("  最近记录：")
    if recent_logs:
        for line in recent_logs[-8:]:
            print(f"    {line}")
    else:
        print("    (等待开始...)")
    print("=" * 72)
    sys.stdout.flush()


def get_vram_text(torch_mod, device: str) -> str:
    if device.startswith("cuda") and torch_mod.cuda.is_available():
        alloc = torch_mod.cuda.memory_allocated() / (1024 ** 2)
        resv = torch_mod.cuda.memory_reserved() / (1024 ** 2)
        total = torch_mod.cuda.get_device_properties(0).total_memory / (1024 ** 2)
        return f"{alloc:.0f} MiB (预留 {resv:.0f} / {total:.0f} MiB)"
    return "CPU 模式"


def setup_offline_env() -> None:
    os.environ["PYTHONIOENCODING"] = "utf-8"
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HOME"] = str(INDEXTTS_ROOT / ".hf-cache")
    if str(INDEXTTS_ROOT) not in sys.path:
        sys.path.insert(0, str(INDEXTTS_ROOT))
    os.chdir(INDEXTTS_ROOT)


def build_fast_caches(voice_path: Path, style_path: Path | None, device: str) -> int:
    setup_offline_env()
    import safetensors.torch
    import torch
    from omegaconf import OmegaConf
    from indextts.gpt.model_v2 import UnifiedVoice
    from indextts.s2mel.modules.commons import load_checkpoint2, MyModel
    from indextts.utils.checkpoint import load_checkpoint
    from indextts.infer_v2 import IndexTTS2

    local_checkpoints = CHECKPOINTS.relative_to(INDEXTTS_ROOT)
    cfg = OmegaConf.load(str(local_checkpoints / "config.yaml"))

    fp16_st = CHECKPOINTS / "gpt_fp16.safetensors"
    if not fp16_st.is_file():
        t0 = time.time()
        print("[1/3] 正在将 gpt.pth (3.48 GB FP32) 转换为快速加载版 gpt_fp16.safetensors ...")
        gpt = UnifiedVoice(**cfg.gpt, use_accel=False)
        load_checkpoint(gpt, str(CHECKPOINTS / cfg.gpt_checkpoint))
        gpt.eval().half()
        sd = {k: v.detach().half().contiguous().clone() for k, v in gpt.state_dict().items()}
        safetensors.torch.save_file(sd, str(fp16_st))
        del gpt, sd
        print(f"      完成：{fp16_st.name} ({fp16_st.stat().st_size / (1024**3):.2f} GB, 耗时 {time.time()-t0:.1f}s)")
    else:
        print(f"[1/3] 已存在 {fp16_st.name}，跳过。")

    s2mel_st = CHECKPOINTS / "s2mel.safetensors"
    if not s2mel_st.is_file():
        t0 = time.time()
        print("[2/3] 正在将 s2mel.pth 转换为快速加载版 s2mel.safetensors ...")
        s2mel = MyModel(cfg.s2mel, use_gpt_latent=True)
        s2mel, _, _, _ = load_checkpoint2(
            s2mel, None, str(CHECKPOINTS / cfg.s2mel_checkpoint),
            load_only_params=True, ignore_modules=[], is_distributed=False,
        )
        s2mel.eval()
        sd = {k: v.detach().contiguous().clone() for k, v in s2mel.state_dict().items()}
        safetensors.torch.save_file(sd, str(s2mel_st))
        del s2mel, sd
        print(f"      完成：{s2mel_st.name} ({s2mel_st.stat().st_size / (1024**3):.2f} GB, 耗时 {time.time()-t0:.1f}s)")
    else:
        print(f"[2/3] 已存在 {s2mel_st.name}，跳过。")

    t0 = time.time()
    print("[3/3] 正在预生成默认男声参考音频特征缓存 (.prompt_cache) ...")
    model = IndexTTS2(
        cfg_path=str(local_checkpoints / "config.yaml"),
        model_dir=str(local_checkpoints),
        device=device,
        use_fp16=(device == "cuda:0"),
        use_cuda_kernel=False,
        use_qwen_emo=False,
        low_vram=(device == "cuda:0"),
    )
    opts = {"emo_audio_prompt": str(style_path), "emo_alpha": 0.65} if style_path else {}
    model.infer(
        spk_audio_prompt=str(voice_path),
        text="好。",
        output_path=None,
        use_random=False,
        verbose=False,
        **opts,
    )
    if device.startswith("cuda") and torch.cuda.is_available():
        torch.cuda.empty_cache()
    cache_files = list((CHECKPOINTS / ".prompt_cache").glob("*.pt"))
    print(f"      完成：共缓存 {len(cache_files)} 份参考音特征，耗时 {time.time()-t0:.1f}s")
    return 0


def sync_course_timings_to_audio(
    course_data: dict,
    manifest_segments: list[dict],
    cue_pad_ms: int = 850,
    end_pad_ms: int = 1300,
) -> int:
    """Stretch each frame's cues, ms, entrances, laser, and strokes in JSON to ensure every audio clip finishes completely before advancing."""
    by_frame: dict[int, list[dict]] = {}
    for seg in manifest_segments:
        by_frame.setdefault(int(seg["frame"]), []).append(seg)

    updated_frames = 0
    for f_idx, frame in enumerate(course_data.get("frames", []), start=1):
        segs = sorted(by_frame.get(f_idx, []), key=lambda s: int(s["cue"]))
        if not segs:
            continue
        old_ms = int(frame["ms"])
        cues = frame.get("cues")
        if cues and len(cues) == len(segs):
            old_knots = []
            new_knots = []
            if int(cues[0][0]) > 0:
                old_knots.append(0)
                new_knots.append(0)
            new_cursor = int(cues[0][0])
            for k, cue in enumerate(cues):
                old_a = int(cue[0])
                old_b = int(cues[k + 1][0]) if k + 1 < len(cues) else old_ms
                old_len = max(1, old_b - old_a)
                audio_ms = int(math.ceil(float(segs[k]["duration_sec"]) * 1000.0))
                pad = end_pad_ms if k + 1 == len(cues) else cue_pad_ms
                new_len = max(old_len, audio_ms + pad)
                old_knots.append(old_a)
                new_knots.append(new_cursor)
                new_cursor += new_len
            old_knots.append(old_ms)
            new_knots.append(new_cursor)
            new_ms = new_cursor

            def map_t(t_val: float) -> int:
                t = float(t_val)
                if t <= old_knots[0]:
                    return new_knots[0]
                if t >= old_knots[-1]:
                    return new_knots[-1]
                for idx_k in range(len(old_knots) - 1):
                    oa, ob = old_knots[idx_k], old_knots[idx_k + 1]
                    if t <= ob:
                        na, nb = new_knots[idx_k], new_knots[idx_k + 1]
                        if ob <= oa:
                            return na
                        ratio = (t - oa) / (ob - oa)
                        return int(round(na + ratio * (nb - na)))
                return new_knots[-1]

            new_cues = []
            for k, cue in enumerate(cues):
                c_start = new_knots[k + (1 if int(cues[0][0]) > 0 else 0)]
                c_end = new_knots[k + 1 + (1 if int(cues[0][0]) > 0 else 0)]
                if "beats" in frame:
                    new_cues.append([c_start, cue[1], max(1, round(segs[k]["duration_sec"] * 1000))])
                elif len(cue) == 3:
                    c_dur = min(int(cue[2]), max(1, c_end - c_start))
                    new_cues.append([c_start, cue[1], c_dur])
                else:
                    new_cues.append([c_start, cue[1]])
            frame["cues"] = new_cues
        else:
            audio_ms = int(math.ceil(sum(float(s["duration_sec"]) for s in segs) * 1000.0))
            new_ms = max(old_ms, audio_ms + end_pad_ms)
            scale = new_ms / max(1, old_ms)
            map_t = lambda t_val, sc=scale: int(round(float(t_val) * sc))

        if isinstance(frame.get("laser"), list) and frame["laser"]:
            new_laser = []
            prev_t = -1
            for pt in frame["laser"]:
                nt = max(0, map_t(pt[0]))
                if nt <= prev_t:
                    nt = prev_t + 1
                prev_t = nt
                new_laser.append([nt, *pt[1:]])
            if prev_t > new_ms:
                new_ms = prev_t
            frame["laser"] = new_laser

        if isinstance(frame.get("strokes"), list) and frame["strokes"]:
            new_strokes = []
            for stroke in frame["strokes"]:
                ns_pts = []
                prev_t = -1
                for pt in stroke:
                    nt = max(0, map_t(pt[0]))
                    if nt <= prev_t:
                        nt = prev_t + 1
                    prev_t = nt
                    ns_pts.append([nt, *pt[1:]])
                if prev_t > new_ms:
                    new_ms = prev_t
                new_strokes.append(ns_pts)
            frame["strokes"] = new_strokes

        if isinstance(frame.get("entrances"), list) and frame["entrances"]:
            new_entrances = []
            for ent in frame["entrances"]:
                ns = max(0, map_t(ent[1]))
                dur = max(1, int(round(ent[2])))
                if ns + dur > new_ms:
                    new_ms = ns + dur
                new_entrances.append([ent[0], ns, dur, *ent[3:]])
            frame["entrances"] = new_entrances

        frame["ms"] = int(new_ms)
        updated_frames += 1
    return updated_frames


def run_single_job(
    job: dict,
    model,
    args,
    voice_path: Path,
    style_path: Path | None,
    preload_log: str,
    np_mod,
    sf_mod,
    torch_mod,
) -> int:
    course_path: Path | None = job["course_path"]
    items: list[dict] = job["items"]
    task_name: str = job["task_name"]
    source_desc: str = job["source_desc"]

    safe_name = re.sub(r'[\\/:*?"<>|]+', "_", task_name).strip() or "未命名课程"
    frame_mode = bool(course_path and not args.by_cue)
    unit = "帧" if frame_mode else "句"
    if args.out_dir and not job.get("multi"):
        out_dir = args.out_dir.resolve()
    elif course_path:
        out_dir = course_path.parent / "audio_hide" / (safe_name + ("_整帧" if frame_mode else ""))
    else:
        out_dir = DEFAULT_OUT_ROOT / safe_name
    seg_dir = out_dir
    seg_dir.mkdir(parents=True, exist_ok=True)
    status_path = out_dir / "status.json"

    total = len(items)
    recent_logs = [preload_log] if preload_log else []
    voice_name = voice_path.name
    style_name = style_path.name if style_path else "关闭"
    manifest_segments = []
    if frame_mode:
        # Only reuse a complete frame with matching speech inputs and file contents.
        def digest(file):
            return hashlib.sha256(file.read_bytes()).hexdigest()

        reference = [digest(voice_path), digest(style_path) if style_path else None, args.emo_alpha]
        cache_path = out_dir / "frame-cache.json"
        cache = json.loads(cache_path.read_text("utf8")) if cache_path.exists() else {}
    sample_rate_ref = None
    synth_start = time.time()

    for idx, item in enumerate(items, start=1):
        seg_path = seg_dir / f"{item['id']}.wav"
        set_console_title(f"IndexTTS2 讲课语音工作台 - {task_name} [{idx}/{total}]")
        vram_text = get_vram_text(torch_mod, args.device)
        print_dashboard(
            task_name, f"正在合成第 {idx}/{total} {unit}", idx - 1, total,
            synth_start, item, recent_logs, vram_text, voice_name, style_name, out_dir
        )
        write_status(status_path, {
            "task": task_name, "source": source_desc, "state": "synthesizing",
            "done": idx - 1, "total": total, "current": item, "updated_at": time.time(),
        })

        t0 = time.perf_counter()
        cost = None
        reuse = seg_path.is_file() and not args.force
        if frame_mode:
            inputs = [item["text"], args.seed + idx, reference]
            reuse = reuse and cache.get(item["id"]) == [inputs, digest(seg_path)]
        if reuse:
            pcm, sr = sf_mod.read(seg_path, dtype="int16")
            if pcm.ndim > 1:
                pcm = pcm[:, 0]
            dur = len(pcm) / sr
            recent_logs.append(f"[跳过复用] {item['id']} ({dur:.2f}s) {item['text'][:24]}")
        else:
            random.seed(args.seed + idx)
            np_mod.random.seed(args.seed + idx)
            torch_mod.manual_seed(args.seed + idx)
            options = {}
            if style_path:
                options = {"emo_audio_prompt": str(style_path), "emo_alpha": args.emo_alpha}
            sr, pcm = model.infer(
                spk_audio_prompt=str(voice_path),
                text=item["text"],
                output_path=None,
                use_random=False,
                verbose=False,
                **options,
            )
            if not len(pcm):
                raise ValueError(f"{item['id']} 合成结果为空")
            staging = seg_path.with_suffix(".tmp.wav")
            sf_mod.write(staging, pcm, sr, subtype="PCM_16")
            staging.replace(seg_path)
            if frame_mode:
                cache[item["id"]] = [inputs, digest(seg_path)]
                tmp = cache_path.with_suffix(".tmp")
                tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf8")
                tmp.replace(cache_path)
            pcm_arr, sr = sf_mod.read(seg_path, dtype="int16")
            if pcm_arr.ndim > 1:
                pcm_arr = pcm_arr[:, 0]
            dur = len(pcm_arr) / sr
            cost = time.perf_counter() - t0
            recent_logs.append(f"[完成 {cost:4.1f}s] {item['id']} ({dur:.2f}s) {item['text'][:24]}")

        sample_rate_ref = sr
        manifest_segments.append({
            **item,
            "file": seg_path.name,
            "wav": str(seg_path),
            "duration_sec": round(dur, 3),
            "synthesis_sec": round(cost, 4) if cost is not None else None,
            "rtf": round(cost / dur, 4) if cost is not None and dur else None,
            "sample_rate": sr,
        })

    set_console_title(f"IndexTTS2 讲课语音工作台 - {task_name} [拼接音频]")
    print_dashboard(
        task_name, "正在拼接完整讲课音频与时间轴...", total, total,
        synth_start, None, recent_logs, get_vram_text(torch_mod, args.device), voice_name, style_name, out_dir
    )

    pieces = []
    cursor_sec = 0.0
    for i, seg in enumerate(manifest_segments):
        pcm, sr = sf_mod.read(seg["wav"], dtype="int16")
        if pcm.ndim > 1:
            pcm = pcm[:, 0]
        seg["start_sec"] = round(cursor_sec, 3)
        seg["end_sec"] = round(cursor_sec + len(pcm) / sr, 3)
        pieces.append(pcm)
        cursor_sec += len(pcm) / sr
        if i + 1 < len(manifest_segments):
            next_seg = manifest_segments[i + 1]
            pause = args.pause_frame if next_seg["frame"] != seg["frame"] else args.pause_cue
            pieces.append(np_mod.zeros(int(round(pause * sr)), dtype=np_mod.int16))
            cursor_sec += pause

    full_wav_path = out_dir / f"{safe_name}_完整讲课.wav"
    full_pcm = np_mod.concatenate(pieces) if pieces else np_mod.zeros(0, dtype=np_mod.int16)
    sf_mod.write(full_wav_path, full_pcm, sample_rate_ref, subtype="PCM_16")
    total_audio_sec = len(full_pcm) / sample_rate_ref

    manifest = {
        "audioMode": "frame" if frame_mode else "cue",
        "task": task_name,
        "source": source_desc,
        "voice": str(voice_path),
        "style": str(style_path) if style_path else None,
        "emo_alpha": args.emo_alpha if style_path else None,
        "sample_rate": sample_rate_ref,
        "total_audio_sec": round(total_audio_sec, 3),
        "full_wav": str(full_wav_path),
        "segments": manifest_segments,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if course_path and not args.no_bind:
        try:
            rel_audio = os.path.relpath(out_dir, course_path.parent).replace("\\", "/")
            course_data = json.loads(course_path.read_text(encoding="utf-8-sig"))
            changed = False
            if course_data.get("audio") != rel_audio:
                course_data["audio"] = rel_audio
                changed = True
            if frame_mode:
                course_data["audioMode"] = "frame"
                changed = True
                for frame, seg in zip(course_data["frames"], manifest_segments, strict=True):
                    if not frame.get("cues"):
                        frame["cues"] = [[0, seg["text"]]]
                    if not args.no_sync_time:
                        # Keep the draft's text groupings. Compilation replaces provisional times.
                        frame["ms"] = max(frame["ms"], round(seg["duration_sec"] * 1000))
            elif course_data.pop("audioMode", None) is not None:
                changed = True
            if not frame_mode and not args.no_sync_time:
                n_synced = sync_course_timings_to_audio(course_data, manifest_segments)
                if n_synced > 0:
                    changed = True
                    recent_logs.append(f"已按实测语音时长对齐 {n_synced} 页时间轴（确保播完再翻页）")
            if changed:
                course_path.write_text(json.dumps(course_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                recent_logs.append(f"已写回课程 JSON：{course_path.name}")
        except Exception as exc:
            raise RuntimeError(f"写回课程 JSON 失败：{exc}") from exc

    recent_logs.append(f"完整音频已生成：{full_wav_path.name}（总长 {fmt_mmss(total_audio_sec)}）")
    set_console_title(f"IndexTTS2 讲课语音工作台 - {task_name} [已完成]")
    print_dashboard(
        task_name, f"全部完成！完整讲课音频总长 {total_audio_sec:.1f} 秒", total, total,
        synth_start, None, recent_logs, get_vram_text(torch_mod, args.device), voice_name, style_name, out_dir
    )
    print(f"  完整音频：{full_wav_path}")
    print(f"  时间清单：{manifest_path}")
    print("=" * 72)

    write_status(status_path, {
        "task": task_name, "source": source_desc, "state": "done",
        "done": total, "total": total, "full_wav": str(full_wav_path),
        "manifest": str(manifest_path), "total_audio_sec": round(total_audio_sec, 3),
        "updated_at": time.time(),
    })
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="IndexTTS2 黑框终端讲课语音合成工作台")
    src = parser.add_mutually_exclusive_group(required=False)
    src.add_argument("--course", type=Path, nargs="+", help="一个或多个白板课程 JSON 文件路径")
    src.add_argument("--script", type=Path, help="纯文本讲稿文件路径（每行一句）")
    src.add_argument("--text", type=str, help="直接合成单句文本")
    src.add_argument("--build-cache", action="store_true", help="预生成 FP16 快速加载权重与默认男声参考音特征缓存")

    parser.add_argument("--interactive", action="store_true", help="常驻模式：合成完一课不卸载模型，可连续拖入下一课（0秒预热）")
    parser.add_argument("--name", type=str, help="自定义输出任务名")
    parser.add_argument("--voice", type=Path, default=DEFAULT_VOICE, help="音色参考音频")
    parser.add_argument("--style", type=Path, default=DEFAULT_STYLE, help="语气参考音频，传 none 关闭")
    parser.add_argument("--emo-alpha", type=float, default=0.65, help="语气迁移强度 0~1，默认 0.65")
    parser.add_argument("--device", choices=("cuda:0", "cpu"), default="cuda:0")
    parser.add_argument("--no-accel", action="store_true", help="关闭 PyTorch CUDA Graph 推理加速（排障回退用）")
    parser.add_argument("--no-low-vram", action="store_true", help="关闭语义模型的 CPU 加载和用后释放")
    parser.add_argument("--by-cue", action="store_true", help="兼容旧课，按句合成。默认每帧一份 WAV")
    parser.add_argument("--pause-cue", type=float, default=0.55, help="仅逐句模式或文本试音使用的句间停顿（秒）")
    parser.add_argument("--pause-frame", type=float, default=1.10, help="换帧/翻步停顿（秒）")
    parser.add_argument("--out-dir", type=Path, help="指定输出目录（默认整帧课程输出到同级 audio_hide/<课名>_整帧/）")
    parser.add_argument("--no-bind", action="store_true", help="不自动把 audio 相对路径写回课程 JSON")
    parser.add_argument("--no-sync-time", action="store_true", help="不自动根据实测音频时长延长/对齐课程 JSON 的 cues 与 ms")
    parser.add_argument("--force", action="store_true", help="忽略已有分段，全部重新合成")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--hold-seconds", type=int, default=-1, help="完成后等待秒数；<0 表示等待按回车，0 表示立即退出")
    args = parser.parse_args()
    if args.out_dir:
        args.out_dir = args.out_dir.resolve()

    voice_path = args.voice.resolve()
    if not voice_path.is_file():
        print(f"[错误] 音色参考音频不存在：{voice_path}")
        return 1

    use_style = str(args.style).lower() != "none"
    style_path = args.style.resolve() if use_style else None
    if style_path and not style_path.is_file():
        print(f"[错误] 语气参考音频不存在：{style_path}")
        return 1

    if args.build_cache:
        return build_fast_caches(voice_path, style_path, args.device)

    jobs = []
    if args.course:
        multi = len(args.course) > 1
        for cp in args.course:
            course_path = cp.resolve()
            if not course_path.is_file():
                print(f"[错误] 课程文件不存在：{course_path}")
                return 1
            _, items = load_items_from_course(course_path, args.by_cue)
            if not items:
                print(f"[错误] 课程未提取到任何讲稿：{course_path}")
                return 1
            jobs.append({
                "course_path": course_path,
                "items": items,
                "task_name": (args.name if (args.name and not multi) else course_path.stem),
                "source_desc": str(course_path),
                "multi": multi,
            })
    elif args.script:
        script_path = args.script.resolve()
        if not script_path.is_file():
            print(f"[错误] 讲稿文件不存在：{script_path}")
            return 1
        default_title, items = load_items_from_script(script_path)
        jobs.append({
            "course_path": None,
            "items": items,
            "task_name": args.name or default_title,
            "source_desc": str(script_path),
            "multi": False,
        })
    elif args.text:
        jobs.append({
            "course_path": None,
            "items": [{"id": "s001", "frame": 1, "cue": 1, "goal": "单句试音", "text": clean_spoken_text(args.text)}],
            "task_name": args.name or "单句试音",
            "source_desc": "inline",
            "multi": False,
        })
    elif not args.interactive:
        parser.error("请提供 --course / --script / --text / --interactive 或 --build-cache")

    setup_offline_env()

    started_at = time.time()
    first_title = jobs[0]["task_name"] if jobs else "常驻待命"
    use_accel = args.device == "cuda:0" and not args.no_accel
    backend = "PyTorch CUDA Graph" if use_accel else f"常规推理（{args.device}）"
    first_total = len(jobs[0]["items"]) if jobs else 0
    first_out = DEFAULT_OUT_ROOT
    if jobs and jobs[0]["course_path"]:
        suffix = "" if args.by_cue else "_整帧"
        first_out = jobs[0]["course_path"].parent / "audio_hide" / (jobs[0]["task_name"] + suffix)
    if args.out_dir and len(jobs) == 1:
        first_out = args.out_dir

    set_console_title(f"IndexTTS2 讲课语音工作台 - {first_title} [快速预热模型]")
    print_dashboard(
        first_title, f"正在加载离线模型，{backend}...", 0, first_total,
        started_at, None, [], "初始化中...", voice_path.name, (style_path.name if style_path else "关闭"), first_out
    )

    import numpy as np
    import soundfile as sf
    import torch
    from indextts.infer_v2 import IndexTTS2

    local_checkpoints = CHECKPOINTS.relative_to(INDEXTTS_ROOT)
    model = IndexTTS2(
        cfg_path=str(local_checkpoints / "config.yaml"),
        model_dir=str(local_checkpoints),
        device=args.device,
        use_fp16=(args.device == "cuda:0"),
        use_cuda_kernel=False,
        use_accel=use_accel,
        use_qwen_emo=False,
        low_vram=(args.device == "cuda:0" and not args.no_low_vram),
    )
    warmup_sec = time.time() - started_at
    preload_log = f"模型快速预热完成，耗时 {warmup_sec:.1f} 秒"

    for job in jobs:
        run_single_job(job, model, args, voice_path, style_path, preload_log, np, sf, torch)
        preload_log = "已复用常驻模型（0.0 秒预热）"

    while args.interactive:
        try:
            raw = input("\n[常驻模式 · 0秒预热] 请拖入下一份课程 JSON 路径（直接按回车退出）：").strip().strip('"').strip("'")
        except EOFError:
            break
        if not raw:
            break
        next_cp = Path(raw).resolve()
        if not next_cp.is_file():
            print(f"[提示] 文件不存在：{next_cp}")
            continue
        try:
            _, items = load_items_from_course(next_cp, args.by_cue)
            if not items:
                print(f"[提示] 未提取到讲稿：{next_cp}")
                continue
            run_single_job(
                {"course_path": next_cp, "items": items, "task_name": next_cp.stem, "source_desc": str(next_cp), "multi": True},
                model, args, voice_path, style_path, "已复用常驻模型（0.0 秒预热）", np, sf, torch,
            )
        except Exception as exc:
            print(f"[错误] 合成失败：{exc}")

    if not args.interactive:
        if args.hold_seconds < 0:
            try:
                input("\n按回车键关闭工作台窗口...")
            except EOFError:
                pass
        elif args.hold_seconds > 0:
            print(f"\n窗口将在 {args.hold_seconds} 秒后自动关闭...")
            time.sleep(args.hold_seconds)
    return 0


if __name__ == "__main__":
    with guard_console_output():
        raise SystemExit(main())
