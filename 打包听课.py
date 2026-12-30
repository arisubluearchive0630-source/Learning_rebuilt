"""Bundle one compiled V2 course with local browser assets and verified WAVs."""
import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def package(source):
    course = json.loads(source.read_text('utf-8-sig'))
    if course.get('version') != 2 or not course.get('audio'):
        raise ValueError('请传入带音频的 V2 课程')
    audio = Path(course['audio'])
    if audio.anchor or '..' in audio.parts:
        raise ValueError('打包要求使用课程目录内的相对音频路径')
    folder = (source.parent / audio).resolve()
    folder.relative_to(source.parent.resolve())
    files = {}
    for filename in ('白板.html', '环境音.js', '教师动作.js', '公式书写.js', '动态推导.js', 'version.txt',
                     '版本更新.js', '白板问答.js', 'vendor/html2canvas/html2canvas.min.js', 'vendor/html2canvas/LICENSE'):
        files[filename] = ROOT / filename
    for name in ('LICENSE', 'NOTICE.md', 'katex/LICENSE', 'katex/katex.min.css',
                 'katex/katex.min.js', 'katex/白板字形.js', 'IndexTTS2/LICENSE',
                 'IndexTTS2/LICENSE_ZH.txt'):
        files[name] = ROOT / name
    for font in sorted((ROOT / 'katex/fonts').glob('KaTeX_*.woff2')):
        files[font.relative_to(ROOT).as_posix()] = font
    for name in ('LICENSE.txt', 'LICENSE_ZH.txt'):
        license_path = ROOT / 'IndexTTS2/checkpoints_2' / name
        if license_path.is_file():
            files['IndexTTS2/weights/' + name] = license_path
    files['课程/' + source.name] = source
    for i, frame in enumerate(course['frames'], 1):
        if not frame['cues'] or len(frame['alignment']) != len(frame['cues']):
            raise ValueError(f'第 {i} 帧语句与对齐记录不匹配')
        for j, row in enumerate(frame['alignment'], 1):
            wav = folder / (f'f{i:02}.wav' if course.get('audioMode') == 'frame' else f'f{i:02}_c{j:02}.wav')
            if j > 1 and course.get('audioMode') == 'frame':
                if row['sha256'] != frame['alignment'][0]['sha256']:
                    raise ValueError(f'第 {i} 帧引用了不同的整帧录音')
                continue
            wav.resolve().relative_to(folder)
            if hashlib.sha256(wav.read_bytes()).hexdigest() != row['sha256']:
                raise ValueError(f'音频已变化，请重新对齐 {wav.name}')
            files['课程/' + wav.relative_to(source.parent.resolve()).as_posix()] = wav
    out = ROOT / '听课包' / (source.stem + '.zip')
    out.parent.mkdir(exist_ok=True)
    temp = out.with_suffix('.zip.tmp')
    with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, file in files.items():
            archive.write(file, name)
        archive.writestr('先读我.txt', '请完整解压，使用 Chrome 或 Edge 打开白板.html。点右上角「打开课程目录」，选择解压后的「课程」文件夹。如未自动开始，点击播放。无需联网或安装模型。请阅读随附的 NOTICE.md 和许可条款。'.encode('utf-8-sig'))
    with zipfile.ZipFile(temp) as archive:
        if archive.testzip() is not None:
            raise IOError('压缩包校验失败')
    temp.replace(out)
    print(out, sum(name.endswith('.wav') for name in files), 'WAV')


if __name__ == '__main__':
    package(Path(sys.argv[1]).resolve())
