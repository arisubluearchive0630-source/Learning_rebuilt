// Native Web Audio. Keep the WAV files and the alignment clock untouched.
function classroomSound(select) {
  let ctx, master, pen, filter, active=false, contact=false, last=null, timer
  try { select.value=localStorage.getItem('vo.classroom') || '1' } catch {}
  function build(){
    ctx=new AudioContext()
    master=ctx.createGain()
    master.gain.value=0
    master.connect(ctx.destination)
    function noise(seconds,frequency,q,volume,type){
      const buffer=ctx.createBuffer(1,Math.round(ctx.sampleRate*seconds),ctx.sampleRate)
      const samples=buffer.getChannelData(0)
      for(let i=0;i<samples.length;i++) samples[i]=2*Math.random()-1
      const source=ctx.createBufferSource()
      source.buffer=buffer
      source.loop=true
      const band=ctx.createBiquadFilter(), gain=ctx.createGain()
      band.type=type
      band.frequency.value=frequency
      band.Q.value=q
      gain.gain.value=volume
      source.connect(band).connect(gain).connect(master)
      source.start()
      return [gain,band]
    }
    // Quiet air circulation and diffuse indoor room tone.
    noise(5.3,270,.35,.052,'lowpass')
    noise(7.1,610,.8,.013,'bandpass')
    ;[pen,filter]=noise(3.7,2350,1.2,0,'bandpass')
  }
  function update(){
    const level=active ? [0,.6,1,1.65][Number(select.value)] : 0
    if(!level&&!ctx) return
    try {
      if(!ctx) build()
      clearTimeout(timer)
      if(level && ctx.state!=='running') ctx.resume().catch(()=>{})
      master.gain.setTargetAtTime(level,ctx.currentTime,level ? .09 : .018)
      if(!level){
        touch(null)
        timer=setTimeout(()=>ctx.suspend().catch(()=>{}),180)
      }
    } catch {
      select.value='0'
      select.disabled=true
      select.title='浏览器无法启用 Web Audio'
    }
  }
  function touch(pos){
    if(!pen) return
    if(!pos){
      if(contact) pen.gain.setTargetAtTime(0,ctx.currentTime,.012)
      contact=false
      last=null
      return
    }
    if(!active||select.value==='0') return
    const now=ctx.currentTime
    const v=last ? Math.min(1,Math.hypot(pos[0]-last.x,pos[1]-last.y)/Math.max(1,(now-last.t)*820)) : .25
    if(!contact || now-last.t>.03){
      filter.frequency.setTargetAtTime(1400+1500*v+Math.random()*220,now,.02)
      pen.gain.setTargetAtTime(.012+.035*v,now,.009)
      last={x:pos[0],y:pos[1],t:now}
    }
    contact=true
  }
  select.onchange=()=>{
    try { localStorage.setItem('vo.classroom',select.value) } catch {}
    update()
  }
  function unlock(){if(active && ctx?.state==='suspended') update()}
  window.addEventListener('pointerdown',unlock)
  window.addEventListener('keydown',unlock)
  return {set(on){active=on;update()},touch}
}
