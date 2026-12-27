"""Fetch only the files used by VoTeaching. --check works offline."""
import argparse
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent
TTS = ROOT / "IndexTTS2" / "checkpoints_2"
AUX = TTS / "hf_cache"
ALIGN = ROOT / ".alignment" / "model"
TIMESTAMP = "iic/speech_timestamp_prediction-v1-16k-offline"
# The byte counts identify the tested binary releases and catch truncated files.
GROUPS = [
    ("IndexTeam/IndexTTS-2", TTS, {
        "config.yaml": None, "bpe.model": 475997, "gpt.pth": 3484663079,
        "s2mel.pth": 1202198223, "feat1.pt": 57170, "feat2.pt": 374866,
        "wav2vec2bert_stats.pt": 9343, "LICENSE.txt": None, "LICENSE_ZH.txt": None,
    }),
    ("facebook/w2v-bert-2.0", AUX / "w2v-bert-2.0", {
        "config.json": None, "preprocessor_config.json": None, "model.safetensors": 2322063736,
    }),
    ("amphion/MaskGCT", AUX, {"semantic_codec/model.safetensors": 177183712}),
    ("funasr/campplus", AUX, {"campplus_cn_common.bin": 28036335}),
    ("nvidia/bigvgan_v2_22khz_80band_256x", AUX / "bigvgan", {
        "config.json": None, "bigvgan_generator.pt": 449228171,
    }),
    (TIMESTAMP, ALIGN, {
        "config.yaml": None, "configuration.json": None, "am.mvn": None,
        "model.pt": 158469618, "tokens.json": None, "seg_dict": None,
    }),
]


def fetch(repo, name, directory, output):
    directory.mkdir(parents=True, exist_ok=True)
    if repo == TIMESTAMP:
        from modelscope.hub.file_download import model_file_download
        source = model_file_download(model_id=repo, file_path=name, local_dir=str(directory))
    else:
        from huggingface_hub import hf_hub_download
        source = hf_hub_download(repo_id=repo, filename=name, local_dir=str(directory))
    # IndexTTS2 expects MaskGCT under a flat, renamed path.
    if source and Path(source).resolve() != output.resolve():
        shutil.copyfile(source, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="仅检查本地文件，不联网")
    args = parser.parse_args()
    errors = []
    total = 0
    for repo, directory, files in GROUPS:
        for name, expected in files.items():
            total += 1
            dest = directory / ("semantic_codec_model.safetensors" if name == "semantic_codec/model.safetensors" else name)
            if not dest.exists() and not args.check:
                print("下载", repo, name, flush=True)
                fetch(repo, name, directory, dest)
            if not dest.is_file() or dest.stat().st_size < 64:
                errors.append(f"缺失或为空 {dest.relative_to(ROOT)}")
            elif expected and dest.stat().st_size != expected:
                errors.append(f"大小与测试版本不同 {dest.relative_to(ROOT)}，预期 {expected} 字节")
            elif dest.suffix in (".yaml", ".json", ".txt"):
                with dest.open("rb") as stream:
                    if stream.read(256).lstrip().lower().startswith((b"<html", b"<!doctype", b"version https://git-lfs")):
                        errors.append(f"网页或指针文件 {dest.relative_to(ROOT)}")
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"已检查 {total} 个模型相关文件。请另行提供已授权的参考音。")


if __name__ == "__main__":
    main()
