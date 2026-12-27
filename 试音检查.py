"""检查试音分段。可在命令行指定一个或多个任务目录。"""
import sys
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf


def inspect_audio(path):
    x, sr = sf.read(path)
    if x.ndim != 1 or not x.size or not np.isfinite(x).all():
        raise ValueError(f"需要有效的单声道音频 {path}")
    hz, voiced, _ = librosa.pyin(
        x, sr=sr, fmin=65, fmax=360, frame_length=2048, hop_length=256
    )
    f0 = np.round(np.percentile(hz[voiced], [10, 50, 90]), 1) if voiced.any() else "无浊音"
    clips = np.count_nonzero((x >= 32767 / 32768) | (x <= -1))
    with np.errstate(divide="ignore"):
        rms = 10 * np.log10(np.mean(x * x))
        peak = 20 * np.log10(np.max(np.abs(x)))
    print(f"{path.parent.name}/{path.name} {len(x)/sr:.3f}s RMS {rms:.2f} dBFS "
          f"峰值 {peak:.2f} dBFS 满幅样本 {clips} F0(P10/P50/P90) {f0} Hz")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent / "配音输出"
    folders = list(map(Path, sys.argv[1:])) or sorted(root.glob("*试音"))
    files = [p for folder in folders for p in sorted(folder.glob("s[0-9]*.wav"))]
    if not files:
        sys.exit("未找到试音分段")
    for wav in files:
        inspect_audio(wav)
