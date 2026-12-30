const cover=el('cover'), chapter=el('chapter')
cover.showModal()
cover.oncancel=e=>e.preventDefault()
katex.render('\\displaystyle\\int u\\,dv=uv-\\int v\\,du',el('theorem'))
const failure=el('soundError')
let speechGeneration=0
const preload=new Audio()
preload.preload='auto'
function prime(frame,which){
  if(!lesson.frames[frame]?.cues[which]) return
  const url=getCueAudioUrl(frame,which).url
  if(preload.src!==url) preload.src=url
}
function syncAudio(t){
  if(muted || !lesson) return t
  const cues=lesson.frames[index].cues
  const i=cues.findLastIndex(c=>c[0]<=t)
  if(i<0) return t
  const info=getCueAudioUrl(index,i)
  const whole=lesson.audioMode==='frame'
  const [base,,ms]=whole ? [0,null,lesson.frames[index].ms] : cues[i]
  if(info.key!==activeAudioKey) {
    const seq=++speechGeneration
    activeAudioKey=info.key
    failure.hidden=true
    voiceAudio.pause()
    if(voiceAudio.src!==info.url || voiceAudio.error) voiceAudio.src=info.url
    voiceAudio.playbackRate=speed
    if(t-base>=ms) return t
    voiceAudio.currentTime=(t-base)/1000
    voiceAudio.play().then(()=>{
      if(!whole && i+1<cues.length) prime(index,i+1)
      else prime(index+1,0)
    }).catch(()=>{
      if(seq!==speechGeneration || activeAudioKey!==info.key || muted) return
      pause()
      failure.textContent='语音未能播放，请点播放重试，或静音继续看板书。'
      failure.hidden=false
    })
  }
  if(!voiceAudio.ended && t-base<ms && !voiceAudio.error){
    return Math.min(base+ms,base+voiceAudio.currentTime*1000)
  }
  return t
}
el('chapters').onclick=()=>{
  pause()
  failure.hidden=true
  chapter.value=String(index)
  el('startText').textContent=elapsed>0 && elapsed<frameDuration ? '继续听课' : '开始试听'
  cover.showModal()
}
chapter.onchange=()=>{
  el('startLesson').disabled=true
  show(Number(chapter.value))
  el('startText').textContent='从这里开始'
  prime(index,0)
}
el('startLesson').onclick=()=>{
  cover.close()
  play()
}
el('mute').addEventListener('click',()=>{failure.hidden=true})
document.addEventListener('visibilitychange',()=>{ if(document.hidden && animation!=null) pause() })
fetch('./course.json').then(r=>{
  if(!r.ok) throw Error('无法读取课程')
  return r.json()
}).then(data=>{
  for(const [i,f] of data.frames.entries()){
    chapter.add(new Option(String(i+1).padStart(2,'0')+'　'+f.goal.split('·')[0].trim(),String(i)))
  }
  load(data,{audioBaseUrl:new URL('./audio/',location.href).href})
  prime(0,0)
}).catch(()=>{
  el('startText').textContent='加载失败，请刷新重试'
  el('startLesson').disabled=false
  el('startLesson').onclick=()=>location.reload()
})
