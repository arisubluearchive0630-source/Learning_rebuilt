from pathlib import Path
import sys
h=Path('白板.html').read_text('utf8')
Path('.qa').mkdir(exist_ok=True)
h=h.replace('<meta charset="utf-8">','<meta charset="utf-8"><base href="../">')
h=h[:h.index('const urlCourse =')]+'const testLesson='+Path(sys.argv[1]).read_text('utf8')+'''
;(async()=>{
 const report=[]
 try{
 muted=true
 console.warn=(...args)=>report.push(args.join(' '))
 load(testLesson)
 for(let i=0;i<lesson.frames.length;i++){
    show(i)
    await document.fonts.ready
    await new Promise(resolve=>setTimeout(resolve,30))
    pause()
    const f=lesson.frames[i]
    const nodes=[...document.querySelectorAll('#math .term')]
    const spans=[]
    const arcs=[]
    const orig=ctx.arc
    ctx.arc=function(...a){arcs.push(a[2]);return orig.apply(this,a)}
    drawPen([10,10],"#111")
    ctx.arc=orig
    if(arcs.length!==1||Math.abs(arcs[0]*boardScale-1)>.001)throw Error('diameter')
    for(let t=0;t+4999<f.ms;t+=5000){
      if(captionAnchor(f,t+600)!==captionAnchor(f,t+4999))throw Error('caption movement '+i)
    }
    if(!writingPlan.glyphs.length || frameDuration!==f.ms) throw Error("plan "+i)
    for (let j=0;j<nodes.length;j++){
      const node=nodes[j]
      const [x,y]=f.formulas[j]
      const b=beatWindow(f,f.beats[j])
      const ink=writingPlan.glyphs.filter(g=>node.contains(g.ink))
      const letters=f.timeline.find(a=>a.type==='write'&&a.target===j).letters
      if(letters){
        if(letters.length!==ink.length)throw Error("count "+[i,j])
        for(const [k,g] of ink.entries()){
          const l=letters[k]
          if(l.at!==g.at || l.end!==g.end || l.symbol!==(g.ink.textContent||'▔'))throw Error("mismatch "+[i,j,k])
          if(!formulaWriting.penAt(writingPlan,(g.at+g.end)/2))throw Error('missing pen')
        }
      }else if(!ink.length || Math.abs(ink[0].at-b.at)>1 || Math.abs(ink.at(-1).end-b.until)>1) throw Error('timing '+[i,j])
      render(b.until+1)
      if(ink.some(g=>g.ink.style.opacity!=='1')) throw Error('end '+[i,j])
      render(b.at-1)
      if(ink.some(g=>g.ink.style.opacity!=='0')) throw Error('seek '+[i,j])
      spans.push([x-node.offsetWidth/2,y-node.offsetHeight/2,node.offsetWidth,node.offsetHeight])
    }
    for(const [j,r] of spans.entries()){
      if(r[0]<0 || r[0]+r[2]>1200 || r[1]<78 || r[1]+r[3]>540)report.push(['bounds',i,j,r])
      for(const s of spans.slice(j+1)) if(overlapArea(r,s)>0)report.push(['overlap',i,j,r,s])
    }
    for(const c of f.cues){render(c[0]+200);if(activeCaption.lines.length>2)report.push(['caption',i])}
    for(const line of annotations){
      render(line[0][0]+1)
      if(!pointerAt(f,elapsed).pos || line[0][2]>540) throw Error('stroke '+i)
    }
    for(const a of f.timeline.filter(a=>a.marks?.length)){
       const ink=writingPlan.glyphs.filter(g=>nodes[a.target].contains(g.ink))
       const text=ink.map(g=>g.ink.textContent).join('')
       const bounds=[a.at,...a.marks.map(m=>m.time),a.until]
       for(let k=1;k<bounds.length;k++){
         const count=ink.filter(g=>g.at>=bounds[k-1]-.01&&g.at<bounds[k]-.01).length
         if((bounds[k]-bounds[k-1])/count<105)report.push(['fast',i+1,a.target,k,Math.round((bounds[k]-bounds[k-1])/count),text])
       }
       for(const m of a.marks){
         const g=ink.find(g=>Math.abs(g.at-m.time)<1)
         if(!g || g.ink.textContent!==m.symbol) report.push(['mark',i,a.target,m,text])
         else {render(m.time-1); if(g.ink.style.opacity!=='0')throw Error('early')}
       }
    }
    for(const e of writingPlan.effects??[]){
      for(const b of [...e.boxes,e.to].filter(Boolean)) {
        if(!(b.w>0 && b.h>0 && b.x>=0 && b.x+b.w<=1200 && b.y>=0 && b.y+b.h<=540)) throw Error('effect bounds '+i)
      }
      const time=(e.at+e.until)/2
      render(time)
      const sample=ctx.canvas.toDataURL()
      render(e.at-1)
      if(ctx.canvas.toDataURL()===sample)throw Error('blank effect '+i)
      render(time)
      if(ctx.canvas.toDataURL()!==sample)throw Error('seek effect '+i)
    }
    report.push([i+1,nodes.length,annotations.length,writingPlan.effects?.length??0])
 }
 const Original=window.AudioContext
 const offline=new OfflineAudioContext(1,48000,48000)
 offline.resume=()=>Promise.resolve()
 window.AudioContext=function(){return offline}
 const select=document.createElement('select')
 select.innerHTML='<option value="1">Low</option>'
 const testRoom=classroomSound(select)
 select.value='1'
 testRoom.set(true)
 testRoom.touch([1,2])
 window.AudioContext=Original
 const out=await offline.startRendering()
 const rms=Math.sqrt(out.getChannelData(0).reduce((s,x)=>s+x*x,0)/48000)
 if(!(rms>.0001&&rms<.03))throw Error('audio '+rms)
 report.push(['rms',rms])
 const id=Number(location.hash.slice(1)||4)-1
 show(id)
 await document.fonts.ready
 await new Promise(resolve=>setTimeout(resolve,50))
 pause()
 const eff=writingPlan.effects?.[0]
 render(eff ? eff.at+(eff.until-eff.at)*(eff.to?.55:1) : lesson.frames[id].ms-200)
 }catch(e){report.push(String(e),e.stack)}
 const result=document.createElement('pre')
 result.id='result'
 result.hidden=true
 result.textContent=JSON.stringify(report)
 document.body.append(result)
})()
</script></html>'''
Path('.qa/board.html').write_text(h,encoding='utf8')

