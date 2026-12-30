"""Build a release from the checked-out commit and the verified public demo."""
import argparse
import hashlib
import re
import subprocess
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist"
VERSION = re.compile(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
REPO = "https://github.com/arisubluearchive0630-source/VoTeaching"
DEMO = REPO + "/releases/download/v1.0.0/VoTeaching-Calculus-1225-v1.0.0.zip"
DEMO_SHA256 = "e2ffbc3a21e62e53ef7d19e79ea57a236dd9d711a190f590a06b3e8258d53bea"
PLAYER = (
    "白板.html", "环境音.js", "教师动作.js", "公式书写.js", "动态推导.js",
    "version.txt", "版本更新.js",
    "白板问答.js", "vendor/html2canvas/html2canvas.min.js", "vendor/html2canvas/LICENSE",
    "LICENSE", "NOTICE.md", "katex/LICENSE", "katex/katex.min.css",
    "katex/katex.min.js", "katex/白板字形.js", "IndexTTS2/LICENSE", "IndexTTS2/LICENSE_ZH.txt",
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8")


def commit_list(ref):
    lines = []
    for sha, subject in (line.split("\t", 1) for line in git("log", "--format=%H%x09%s", ref).splitlines()):
        subject = re.sub(r"([\\`*_[\]<>|])", r"\\\1", subject)
        lines.append(f"- [`{sha[:8]}`]({REPO}/commit/{sha}) {subject}")
    return "\n".join(lines) or "此范围没有新提交。"


def validate_version(version):
    if not VERSION.fullmatch(version):
        raise ValueError("版本号必须为 v主版本.次版本.修订号，例如 v1.1.0")
    if version in git("tag", "--list", version).splitlines():
        raise ValueError(f"{version} 标签已存在，请指定新版本号")


def write_version(version):
    validate_version(version)
    player = ROOT / "白板.html"
    html = player.read_bytes()
    updated, count = re.subn(rb'(<meta name="voteaching-version" content=")[^"]+(">)',
                             lambda m: m[1] + version.encode("ascii") + m[2], html)
    if count != 1:
        raise ValueError("白板必须包含唯一的版本标记")
    player.write_bytes(updated)
    (ROOT / "version.txt").write_bytes(version.encode("ascii") + b"\n")


def build(version, local_demo):
    validate_version(version)
    if git("show", "HEAD:version.txt").strip() != version:
        raise ValueError("请先用 --write-version 更新版本并提交")
    ancestors = git("tag", "--merged", "HEAD", "--sort=-version:refname").splitlines()
    previous = next((tag for tag in ancestors if VERSION.fullmatch(tag)), None)
    head = git("rev-parse", "HEAD").strip()
    all_commits = commit_list(head)
    new_commits = commit_list(f"{previous}..{head}") if previous else all_commits

    OUT.mkdir(exist_ok=True)
    baseline = OUT / "public-demo.zip"
    if local_demo:
        baseline.write_bytes(local_demo.read_bytes())
    else:
        with urlopen(DEMO, timeout=60) as response:
            baseline.write_bytes(response.read())
    if hashlib.sha256(baseline.read_bytes()).hexdigest() != DEMO_SHA256:
        raise ValueError("公开示范课附件的 SHA-256 校验失败")
    fonts = git("ls-tree", "-r", "--name-only", "HEAD", "katex/fonts").splitlines()
    player = (*PLAYER, *(name for name in fonts if re.fullmatch(r"katex/fonts/KaTeX_[\w-]+\.woff2", name)))
    asset = f"VoTeaching-Calculus-1225-{version}.zip"
    with ZipFile(baseline) as original, ZipFile(OUT / asset, "w", ZIP_DEFLATED) as release:
        for name in original.namelist():
            if name not in player:
                release.writestr(name, original.read(name))
        for name in player:
            contents = subprocess.check_output(["git", "show", f"{head}:{name}"], cwd=ROOT)
            release.writestr(name, contents)

    checksum = hashlib.sha256((OUT / asset).read_bytes()).hexdigest()
    (OUT / "SHA256SUMS.txt").write_text(f"{checksum}  {asset}\n", encoding="utf-8")
    (OUT / "COMMITS.md").write_text(f"# {version} 完整提交历史\n\n{all_commits}\n", encoding="utf-8")
    change_heading = f"自 {previous} 以来的提交" if previous else "首次发布的提交"
    notes = f"""## 12 月 25 日高数示范课

下载 `{asset}` 并完整解压。使用 Chrome 或 Edge 打开 `白板.html`，点击「打开课程目录」并选择解压后的 `课程` 文件夹。

附件采用当前版本的白板和已公开的示范课程录音。试听时无需安装模型。完整提交历史见附件 `COMMITS.md`。

SHA-256 `{checksum}`
"""
    if previous:
        notes += f"\n[比较 {previous} 与 {version}]({REPO}/compare/{previous}...{version})\n"
    for heading, commits in ((change_heading, new_commits), ("完整提交历史", all_commits)):
        if heading == "完整提交历史" and not previous:
            continue
        section = f"\n## {heading}\n\n{commits}\n"
        if len((notes + section).encode("utf-8")) < 120_000:
            notes += section
    (OUT / "RELEASE.md").write_text(notes, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("--demo", type=Path, help="使用已下载的公开示范课 ZIP 进行离线验证")
    parser.add_argument("--write-version", action="store_true", help="只更新白板和版本文件")
    args = parser.parse_args()
    if args.write_version:
        write_version(args.version)
    else:
        build(args.version, args.demo)
