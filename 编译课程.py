"""Build a V2 lesson next to its V1 source, keeping the same audio paths."""
import hashlib,json,re,sys
from pathlib import Path

def read(file):
    return json.loads(Path(file).read_text('utf-8-sig'))

def split_frame(frame, row, phrases, key, wav):
    """只切分字幕和动作的时间轴。所有分句共享同一份 WAV。"""
    original = ''.join(c[1].strip() for c in frame['cues'])
    if row['text'] != original or row['sha256'] != hashlib.sha256(wav.read_bytes()).hexdigest():
        raise ValueError(key + ' 录音或讲稿已更改，请核对配音并重新对齐')
    if not isinstance(phrases, list) or not phrases or not all(isinstance(t, str) for t in phrases):
        raise ValueError(key + ' 语义分句应为非空字符串数组')
    if ''.join(phrases) != original:
        raise ValueError(key + ' 语义分句拼接后必须与整帧讲稿完全一致')
    words = [re.sub(r'[^一-鿿a-zA-Z0-9]', '', t) for t in phrases]
    times = row['times']
    if not all(words) or ''.join(words) != row['chars'] or len(times) != len(row['chars']):
        raise ValueError(key + ' 语义分句中缺少有效字词或对齐记录不完整')
    frame['ms'] = row['ms']
    frame['cues'] = []
    offset = 0
    for phrase, chars in zip(phrases, words):
        stop = offset + len(chars)
        # Keep leading silence in cue 0, and any inter-phrase pause in the previous cue.
        start = times[offset][0] if offset else 0
        end = times[stop][0] if stop < len(times) else row['ms']
        local = [[a-start, b-start] for a,b in times[offset:stop]]
        if end <= start or any(not 0 <= a < b <= end-start for a,b in local):
            raise ValueError(key + ' 语义分句时间越界，请重新对齐')
        frame['cues'].append([start, phrase, end-start])
        frame['alignment'].append(dict(ms=end-start, chars=chars, times=local, sha256=row['sha256']))
        offset = stop

def build(source,stamps,script):
    course=read(source)
    if course['version']!=1: raise ValueError('请选择原版课程')
    rows=read(stamps)
    plan=read(script)
    per_frame = course.get('audioMode') == 'frame'
    if 'segments' in plan and (not per_frame or not isinstance(plan['segments'], list)
                               or len(plan['segments']) != len(plan['frames'])):
        raise ValueError('segments 仅用于整帧配音，必须与动作帧数一致')
    course['version']=2
    course['title']+=' · V2 '+plan['name']
    course['frames']=course['frames'][:len(plan['frames'])]
    if len(course['frames'])!=len(plan['frames']): raise ValueError('帧数不匹配')
    for i,(frame,actions) in enumerate(zip(course['frames'],plan['frames']),1):
        frame.pop('beats',None)
        frame.pop('entrances',None)
        for action in actions:
            if action['type']=='write' and 'latex' in action:
                frame['formulas'][action['target']][2]=action['latex']
        frame['effects']=plan.get('effects',{}).get(str(i),[])
        frame.update(actions=actions,alignment=[],laser=[],strokes=[])
        if per_frame:
            key = f'f{i:02}'
            if key not in rows:
                raise ValueError(key + ' 缺少整帧对齐记录，请运行语音对齐.py')
            phrases = plan['segments'][i-1] if 'segments' in plan else [c[1].strip() for c in frame['cues']]
            split_frame(frame, rows[key], phrases, key, source.parent/course['audio']/(key+'.wav'))
            continue
        for j,c in enumerate(frame['cues'],1):
            key=f'f{i:02}_c{j:02}'
            row=rows[key]
            wav=source.parent/course['audio']/(key+'.wav')
            if row['text']!=c[1] or row['sha256']!=hashlib.sha256(wav.read_bytes()).hexdigest():
                raise ValueError(key+' 录音或文字已更改，请重新对齐')
            c[2:]=[row['ms']]
            frame['alignment'].append({k:row[k] for k in ('ms','chars','times','sha256')})
    out=source.with_name(source.stem+'_V2_'+plan['name']+'.json')
    out.write_text(json.dumps(course,ensure_ascii=False,indent=2),encoding='utf8')
    print(out)

if __name__=='__main__': build(*map(Path,sys.argv[1:]))
