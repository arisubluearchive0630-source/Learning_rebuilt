"""按整帧录音估计字级时间，兼容旧版分句 WAV。"""
import hashlib, json, re, sys
from pathlib import Path
from time import monotonic
ROOT = Path(__file__).resolve().parent / '.alignment'
sys.path.insert(0, str(ROOT/'lib'))
import torch, yaml, soundfile as sf
from scipy.signal import resample_poly
from funasr.frontends.wav_frontend import WavFrontend
from funasr.models.monotonic_aligner.model import MonotonicAligner
from funasr.utils.timestamp_tools import ts_prediction_lfr6_standard

@torch.inference_mode()
def align(course, output):
    torch.set_num_threads(4)
    folder = ROOT/'model'
    cfg = yaml.safe_load((folder/'config.yaml').read_text('utf8'))
    front = WavFrontend(cmvn_file=str(folder/'am.mvn'), **cfg['frontend_conf'])
    model = MonotonicAligner(input_size=560, **cfg, **cfg['model_conf'])
    model.load_state_dict(torch.load(folder/'model.pt',map_location='cpu',weights_only=True))
    model.eval()
    data = json.loads(course.read_text('utf-8-sig'))
    rows = {}
    start=monotonic()
    for i,f in enumerate(data['frames'],1):
        clips = [(f'f{i:02}', ''.join(c[1].strip() for c in f['cues']))] if data.get('audioMode') == 'frame' else [
            (f'f{i:02}_c{j:02}', c[1]) for j,c in enumerate(f['cues'],1)]
        for key,text in clips:
            wav=course.parent/data['audio']/(key+'.wav')
            x,sr=sf.read(wav,dtype='float32')
            ms=round(len(x)*1000/sr)
            if x.ndim!=1: raise ValueError(key+' requires mono')
            audio=torch.from_numpy(resample_poly(x,16000,sr)).unsqueeze(0)
            features,lens=front(audio,torch.tensor([audio.shape[1]]))
            enc,lens=model.encode(features,lens)
            # One timing unit per Han character or spoken letter, including ln and dx.
            chars=re.findall(r'[一-鿿a-zA-Z0-9]',text)
            if not chars: raise ValueError(key+' 缺少可对齐的文字')
            _,_,alphas,peaks=model.calc_predictor_timestamp(enc,lens,torch.tensor([len(chars)+1]))
            _,times=ts_prediction_lfr6_standard(alphas[0],peaks[0],chars)
            if len(chars)!=len(times): raise ValueError(key+' token count')
            stamps=[[max(0,int(a)),min(ms,int(b))] for a,b in times]
            if any(b<=a or (k and a<stamps[k-1][1]) for k,(a,b) in enumerate(stamps)):
                raise ValueError((key,stamps))
            rows[key]=dict(text=text,ms=ms,chars=''.join(chars),times=stamps,sha256=hashlib.sha256(wav.read_bytes()).hexdigest())
            print(key,len(chars),ms,round(monotonic()-start,2),flush=True)
    output.write_text(json.dumps(rows,ensure_ascii=False),encoding='utf8')

if __name__=='__main__':
    align(Path(sys.argv[1]),Path(sys.argv[2]))
