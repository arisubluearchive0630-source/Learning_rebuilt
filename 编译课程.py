"""Build a V2 lesson next to its V1 source, keeping the same audio paths."""
import hashlib,json,sys
from pathlib import Path

def read(file):
    return json.loads(Path(file).read_text('utf-8-sig'))

def build(source,stamps,script):
    course=read(source)
    if course['version']!=1: raise ValueError('请选择原版课程')
    rows=read(stamps)
    plan=read(script)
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
