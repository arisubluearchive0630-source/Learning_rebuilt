// Compile source phrases into deterministic intervals. All offsets are cue-local ms.
function timeLetters(parts,row,first,last,base,fail) {
  const letters=[]
  let pos=first
  // Distribute only inside the matched spoken units. Unmatched speech and silence stay idle.
  function add(word,ink,offset,idx) {
    const chars=Array.from(ink)
    const weights=Array.from(word,(_,i)=>[])
    chars.forEach((symbol,j)=>{
      const k=Math.floor(j*word.length/chars.length)
      weights[k].push({symbol,index:idx+j})
    })
    weights.forEach((group,k)=>{
      const [start,end]=row.times[offset+k]
      group.forEach((g,j)=>letters.push({...g,char:offset+k,
        at:base+start+(end-start)*j/group.length,
        end:base+start+(end-start)*(j+1)/group.length}))
    })
  }
  for (const [word,ink,mode] of parts) {
    const k=row.chars.indexOf(word,pos)
    if(!word || k<0 || k+word.length>last+1) fail('逐字短语未匹配：'+word)
    const idx=letters.length, bar=ink.indexOf('▔'), div=word.indexOf('分之')
    if(mode==='fraction'){
      if(bar<=0||bar>=ink.length-1||div<=0||div+2>=word.length) fail('分式映射错误：'+word)
      add(word.slice(0,div),ink.slice(bar+1),k,idx+bar+1)
      add('分之','▔',k+div,idx+bar)
      add(word.slice(div+2),ink.slice(0,bar),k+div+2,idx)
    } else add(word,ink,k,idx)
    pos=k+word.length
  }
  if(!letters.length)fail('没有可写字形')
  return letters
}

function compileLesson(data) {
  if (data.version!==2) return data
  const clean = s=>s.replace(/[^一-鿿a-zA-Z0-9]/g,'')
  const frames=data.frames.map((f,i)=>{
    function fail(reason){throw Error('第 '+(i+1)+' 帧：'+reason)}
    if (!f.clear || !Array.isArray(f.actions) || f.beats || f.laser?.length) fail('V2 需要独立页面和 actions')
    f.cues.forEach(([at,text,ms],k)=>{
      const row=f.alignment?.[k]
      if (row?.chars!==clean(text) || row.ms!==ms || row.times?.length!==row.chars.length ||
          !row.times.every(([a,b],j)=>Number.isInteger(a)&&Number.isInteger(b)&&a>=0&&b>a&&b<=ms&&(!j||a>=row.times[j-1][1])))
        fail('第 '+(k+1)+' 句需要重新对齐')
    })
    const beats=[], timeline=[]
    let free=0
    for (const a of f.actions) {
      const row=f.alignment[a.cue]
      if (!Number.isInteger(a.cue)||!row) fail('无效的语句编号')
      const base=f.cues[a.cue][0]
      const find=(phrase,from=0,n=1)=>{
        const word=clean(phrase)
        if (!word || !Number.isInteger(n) || n<1) fail('无效的锚点')
        let idx=from
        for(let j=0;j<n;j++){
          idx=row.chars.indexOf(word,idx)
          if(idx<0) fail('未找到 '+phrase)
          if(j<n-1) idx+=word.length
        }
        return idx
      }
      const first=find(a.anchor,0,a.occurrence??1)
      const last=a.through ? find(a.through,first)+clean(a.through).length-1 : first+clean(a.anchor).length-1
      const at=base+row.times[first][0], until=base+row.times[last][1]
      if(at<free) fail('笔动作重叠：'+a.anchor)
      free=until
      if(!Number.isInteger(a.target)||a.target<0) fail('目标必须为公式下标')
      if(a.type==='write'){
        if(a.target!==beats.length) fail('按书写顺序列出公式')
        beats.push([a.cue,100*(at-base)/row.ms,100*(until-base)/row.ms])
        let prev=at
        const marks=(a.marks??[]).map(([symbol,phrase,nth=1])=>{
          if (!Number.isSafeInteger(nth)||nth<1) fail('符号序号应从 1 开始')
          const time=base+row.times[find(phrase,first)][0]
          if(time<=prev||time>=until||typeof symbol!=='string'||!symbol)fail('书写分段错误：'+phrase)
          prev=time
          return {symbol,time,nth}
        })
        const letters=a.parts ? timeLetters(a.parts,row,first,last,base,fail) : null
        if(a.order && letters){
          if(a.order.length!==letters.length || new Set(a.order).size!==letters.length ||
             a.order.some(x=>!Number.isInteger(x)||x<0||x>=letters.length))fail('笔顺索引错误')
          for(const g of letters)g.index=a.order[g.index]
        }
        timeline.push({type:a.type,target:a.target,at,until,marks,letters,cue:a.cue})
      }else{
        if(a.target>=beats.length || !['point','circle','underline','cancel','arrow','brace'].includes(a.type) ||
           !Array.isArray(a.range)||a.range.length!==2||!a.range.every(Number.isFinite)||
           !(0<=a.range[0]&&a.range[0]<a.range[1]&&a.range[1]<=100)) fail('无效批注：'+a.anchor)
        timeline.push({type:a.type,target:a.target,at,until,range:a.range,symbol:a.symbol,symbolIndex:a.symbolIndex??0,left:a.left===true,cue:a.cue})
      }
    }
    // Effects share the speech clock but do not consume the writing pen.
    function locate(ref){
      if(!Array.isArray(ref)) fail('缺少推导对象')
      const [target,word,nth=1]=ref
      const a=timeline.find(t=>t.type==='write'&&t.target===target)
      if(!a?.letters || typeof word!=='string' || !word || !Number.isInteger(nth)||nth<1)fail('推导对象无效')
      const glyphs=[...a.letters].sort((x,y)=>x.index-y.index)
      const text=glyphs.map(g=>g.symbol).join('')
      let start=-1
      for(let n=0;n<nth;n++){
        start=text.indexOf(word,start+1)
        if(start<0)fail('未找到字形 '+word)
      }
      const offset=Array.from(text.slice(0,start)).length
      return glyphs.slice(offset,offset+Array.from(word).length).map(g=>({target,index:g.index,end:g.end}))
    }
    const effects=(f.effects??[]).map(e=>{
      const row=f.alignment[e.cue]
      if(!row||!['reduce','cancel','transpose','substitute'].includes(e.type)) fail('无效推导动作')
      const first=row.chars.indexOf(clean(e.anchor))
      const last=row.chars.indexOf(clean(e.through),first)
      if(first<0||last<0||!clean(e.through)||!clean(e.anchor))fail('未找到推导时间 '+e.anchor)
      const base=f.cues[e.cue][0]
      const at=base+row.times[first][0], until=base+row.times[last+clean(e.through).length-1][1]
      const src=locate(e.source)
      if(src.some(g=>g.end>at+.01))fail('推导早于落笔 '+e.anchor)
      if(e.type==='reduce'&&!/^.+▔.+$/.test(e.source[1]))fail('缺少约分分式')
      const move=e.type==='transpose'||e.type==='substitute'
      if(move&&(!e.label||typeof e.label!=='string'))fail('缺少移动项')
      return {...e,at,until,src,dest:move?locate(e.target):null}
    })
    return {...f,beats,timeline,effects,laser:[],strokes:[]}
  })
  return {...data,version:1,frames}
}

function teacherPaths(frame,terms,plan) {
  const paths=[]
  for(const a of frame.timeline??[]){
    if(a.type==='write') continue
    const {node,x,y}=terms[a.target]
    let [l,r]=a.range.map(p=>x+node.offsetWidth*(p/100-.5))
    if(a.symbol){
      const mark=plan.glyphs.filter(g=>node.contains(g.ink)&&g.ink.textContent===a.symbol)[a.symbolIndex]
      if(mark){
        const rect=mark.ink.getBoundingClientRect(), box=node.getBoundingClientRect()
        const scale=node.offsetWidth/box.width
        l=x-node.offsetWidth/2+(rect.left-box.left)*scale
        r=l+rect.width*scale
      }
    }
    const mid=(l+r)/2, h=node.offsetHeight/2, bottom=y+h+5
    let points
    switch(a.type){
      case 'point': points=[[l,bottom],[r,bottom]];break
      case 'underline':points=[[l,bottom],[r,bottom]];break
      case 'cancel':points=[[l,y+h*.78],[r,y-h*.78]];break
      case 'circle':points=Array.from({length:49},(_,i)=>{
        const angle=i*Math.PI/24
        return [mid+((r-l)/2+4)*Math.cos(angle),y+(h+2)*Math.sin(angle)]
      });break
      case 'arrow':{
        const [start,end,d]=a.left?[r,l,9]:[l,r,-9]
        points=[[start,bottom],[end,bottom],[end+d,bottom-6],[end,bottom],[end+d,bottom+6]]
        break
      }
      case 'brace':points=[[l,bottom-4],[l+5,bottom],[mid-6,bottom],[mid,bottom+6],[mid+6,bottom],[r-5,bottom],[r,bottom-4]];break
    }
    const path=points.map(([px,py],k)=>[a.at+(a.until-a.at)*k/(points.length-1),px,py])
    path.point=a.type==='point'
    path.color=['circle','cancel'].includes(a.type)?'#d34032':'#207ab8'
    paths.push(path)
  }
  return paths
}
if(typeof module!=='undefined')module.exports=compileLesson

