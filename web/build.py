"""Render the current player with the public demo. Never read local courses or models."""
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'public'
URL = 'https://github.com/arisubluearchive0630-source/VoTeaching/releases/download/v1.0.0/VoTeaching-Calculus-1225-v1.0.0.zip'
DIGEST = 'e2ffbc3a21e62e53ef7d19e79ea57a236dd9d711a190f590a06b3e8258d53bea'


def output(name, data):
    path = OUT / name
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(data)


def build(archive):
    if hashlib.sha256(archive).hexdigest() != DIGEST:
        raise ValueError("Unexpected release checksum")
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        demo = json.loads(z.read(next(f for f in z.namelist() if f.endswith('.json'))))
        for i, frame in enumerate(demo['frames'], 1):
            for j, stamp in enumerate(frame['alignment'], 1):
                name = f'f{i:02}.wav' if demo.get('audioMode') == 'frame' else f'f{i:02}_c{j:02}.wav'
                if j > 1 and demo.get('audioMode') == 'frame':
                    if stamp['sha256'] != frame['alignment'][0]['sha256']:
                        raise ValueError(name)
                    continue
                wav = z.read('课程/' + demo['audio'] + '/' + name)
                if hashlib.sha256(wav).hexdigest() != stamp['sha256']:
                    raise ValueError(name)
                output('audio/' + name, wav)
        for name in z.namelist():
            if name.startswith('IndexTTS2/') and 'LICENSE' in name:
                output(name, z.read(name))
    demo['audio'] = 'audio'
    output('course.json', json.dumps(demo, ensure_ascii=False, separators=(',', ':')).encode())
    for name in ['LICENSE', 'NOTICE.md', 'katex/LICENSE', 'katex/katex.min.css',
                 'katex/katex.min.js', 'katex/白板字形.js', '公式书写.js',
                 '教师动作.js', '环境音.js', '动态推导.js', 'version.txt', '版本更新.js',
                 '白板问答.js', 'vendor/html2canvas/html2canvas.min.js', 'vendor/html2canvas/LICENSE']:
        output(name, (ROOT/name).read_bytes())
    for font in (ROOT/'katex/fonts').glob('KaTeX_*.woff2'):
        output('katex/fonts/' + font.name, font.read_bytes())

    html = (ROOT/'白板.html').read_text('utf8')
    def splice(start, stop, content):
        nonlocal html
        a = html.index(start)
        b = html.index(stop, a)
        html = html[:a] + content + html[b:]

    splice('<select id="courseSelect"', '<button id="openTutorSettings"',
           '<button id="chapters">课程目录</button>')
    splice('<script id="sample"', '<script>\n',
           (ROOT/'web/classroom.html').read_text('utf8'))
    splice("el('file').onchange", '</script>', (ROOT/'web/classroom.js').read_text('utf8'))
    splice('function syncAudio(t)', "el('mute').onclick", '')
    splice('    const nowT = Math.min(duration,', '    if (elapsed >= duration)',
           '''    const next = Math.min(duration,(performance.now()-start)*speed)
    const actual = syncAudio(next)
    start += (next-actual)/speed
    render(actual)
''')
    html = html.replace('if (el(\'help\').hidden) play()', "if (!el('cover').open && el('help').hidden) play()")
    html = html.replace('    frameDuration = Math.max(f.ms', "    el('startLesson').disabled=false\n    frameDuration = Math.max(f.ms")
    html = html.replace('<title>白板实验室</title>', '''<title>分部积分与有理函数积分 · VoTeaching</title>
<meta name="description" content="高等数学有声示范课。跟着逐字板书，看清换元、约分与分部积分的每一步。">''')
    output('index.html', html.encode())
    print('Ready:', len(demo['frames']), 'steps,', len(list((OUT/'audio').glob('*.wav'))), 'recordings')


if __name__ == '__main__':
    if len(sys.argv) == 2:
        build(Path(sys.argv[1]).read_bytes())
    else:
        with urlopen(URL, timeout=90) as response:
            build(response.read())
