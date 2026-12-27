// Measure once after the KaTeX fonts settle. Every paint depends only on lesson time.
function prepareDerivations(frame,terms,plan,math){
  if(!frame.timeline || !frame.effects?.length) return []
  const board=math.getBoundingClientRect(), scale=board.width/1200
  const byLine=terms.map(({node,letters})=>{
    const row=[]
    plan.glyphs.filter(g=>node.contains(g.ink)).forEach((g,k)=>{
      if(letters?.[k]) row[letters[k].index]=g.ink
    })
    return row
  })
  if(frame.effects.some(e=>[...e.src,...(e.dest??[])].some(g=>!byLine[g.target]?.[g.index]))){
    console.warn('推导字形定位失败，保留基础板书')
    return []
  }
  function bounds(refs){
    const boxes=refs.map(g=>byLine[g.target][g.index].getBoundingClientRect())
    const min=key=>Math.min(...boxes.map(b=>b[key]))
    const max=key=>Math.max(...boxes.map(b=>b[key]))
    const x=(min('left')-board.left)/scale,y=(min('top')-board.top)/scale
    const w=(max('right')-min('left'))/scale,h=(max('bottom')-min('top'))/scale
    return {x,y,w,h,cx:x+w/2,cy:y+h/2}
  }
  return frame.effects.map(e=>{
    const {src,dest,type}=e
    const bar=Array.from(e.source[1]).indexOf('▔')
    const groups=type==='reduce'?[src.slice(0,bar),src.slice(bar+1)]:[src]
    const to=dest && bounds(type==='substitute'?dest.slice(0,1):dest)
    return {...e,boxes:groups.map(bounds),to}
  })
}

function drawDerivations(ctx,effects,t){
  for(const e of effects??[]){
    if(t<e.at || (e.to&&t>=e.until)) continue
    ctx.save()
    const progress=Math.min(1,(t-e.at)/(e.until-e.at))
    const ease=p=>p*p*(3-2*p)
    const p=ease(progress)
    const color=e.type==='transpose'?'#ae4423':'#007260'
    for(const [i,b] of e.boxes.entries()){
      ctx.fillStyle=color
      ctx.globalAlpha=.15*Math.min(1,p*7,(1-p)*6)
      ctx.beginPath()
      ctx.roundRect(b.x-3,b.y+1,b.w+6,b.h-2,5)
      ctx.fill()
      if(!e.to){
        const q=ease(Math.max(0,Math.min(1,progress*e.boxes.length-i)))
        ctx.globalAlpha=.87
        ctx.lineCap='round'
        ctx.lineWidth=2.5
        ctx.strokeStyle='#bd4830'
        ctx.beginPath()
        ctx.moveTo(b.x-2,b.cy+b.h*.33)
        ctx.lineTo(b.x-2+(b.w+4)*q,b.cy+b.h*(.33-.66*q))
        ctx.stroke()
        continue
      }
      const x=b.cx+(e.to.cx-b.cx)*p
      const y=b.cy+(e.to.cy-b.cy)*p-24*Math.sin(Math.PI*p)
      ctx.globalAlpha=Math.min(1,progress*6,(1-progress)*6)
      ctx.font='italic '+Math.max(20,Math.min(31,b.h*.77))+'px KaTeX_Main,serif'
      ctx.textBaseline='middle'
      ctx.textAlign='center'
      const text=e.type==='transpose'&&p<.45 ? e.source[1] : e.label
      const width=ctx.measureText(text).width+18
      ctx.fillStyle='#fffef8'
      ctx.strokeStyle=color
      ctx.lineWidth=1.5
      ctx.beginPath()
      ctx.roundRect(x-width/2,y-19,width,38,10)
      ctx.fill()
      ctx.stroke()
      ctx.fillStyle=color
      ctx.fillText(text,x,y+1)
    }
    ctx.restore()
  }
}
