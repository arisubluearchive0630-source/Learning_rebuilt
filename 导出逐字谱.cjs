const fs=require('fs')
const lesson=require('./教师动作.js')(JSON.parse(fs.readFileSync(process.argv[2],'utf8')))
const rows=['帧\t句\t字序\t读音文本\t句内起点ms\t句内终点ms\t动作\t公式行\t按笔顺写入']
let count=0, cues=0
for(const [i,f] of lesson.frames.entries()){
 for(const [k,r] of f.alignment.entries()){
  cues++
  const base=f.cues[k][0]
  r.times.forEach(([s,e],j)=>{
   const a=f.timeline.find(t=>t.cue===k&&t.at<base+e&&t.until>base+s)
   const g=a?.letters?.filter(l=>l.char===j)||[]
   count+=g.length
   const act=g.length?'写':({circle:'圈',point:'指',underline:'划线',arrow:'箭头',brace:'括注'})[a?.type]||'停笔'
   rows.push([i+1,k+1,j+1,r.chars[j],s,e,act,act==='停笔'?'':a.target+1,g.map(l=>l.symbol).join('')].join('\t'))
  })
 }
}
fs.writeFileSync(process.argv[3],'\ufeff'+rows.join('\r\n')+'\r\n')
console.log({cues,chars:rows.length-1,glyphs:count})
