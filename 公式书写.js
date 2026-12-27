globalThis.formulaWriting = (() => {
  const maxPenTravel = 200
  const outlines = new WeakMap()
  const visibleText = /[^\s\u200b\u200c\u200d\u2060]/
  const ruleSelector = '.frac-line,.overline-line,.underline-line,.rule,.hline,.hdashline,.vertical-separator'

  function distance([ax,ay],[bx,by]) {
    return Math.hypot(bx-ax,by-ay)
  }

  function interpolate(a,b,phase) {
    return a+(b-a)*phase
  }

  function makeRoute(points,width) {
    const lengths = [0]
    for (let i=1;i<points.length;i++) lengths.push(lengths[i-1]+distance(points[i-1],points[i]))
    return {points,lengths,length:lengths.at(-1),width}
  }

  function pointOnRoute(route,phase) {
    const target = route.length*phase
    const end = route.lengths.findIndex(length => length>target)
    if (end<1) return route.points.at(-1)
    const fraction = (target-route.lengths[end-1])/(route.lengths[end]-route.lengths[end-1])
    return route.points[end-1].map((coordinate,i) => interpolate(coordinate,route.points[end][i],fraction))
  }

  function glyphFor(style,char) {
    const fonts = globalThis.boardGlyphs
    const family = style.fontFamily.match(/KaTeX_[\w]+/)?.[0]
    if (!fonts || !family) return
    const italic = style.fontStyle==='italic' || style.fontStyle==='oblique'
    const bold = Number(style.fontWeight)>=600
    const variant = bold && italic ? 'BoldItalic' : bold ? 'Bold' : italic ? 'Italic' : 'Regular'
    const code = char.codePointAt(0)
    return (fonts[family+'-'+variant] ?? fonts[family+(italic ? '-Italic' : '-Regular')])?.[code]
  }

  function hasInk(element) {
    const {visibility,color} = getComputedStyle(element)
    return visibility!=='hidden' && color!=='transparent' && !/^rgba\([^)]*,\s*0\)$/.test(color)
  }

  function collectNodes(element,marks) {
    // Take a snapshot before inserting character spans so the walk visits each node once.
    const children = Array.from(element.childNodes)
    if (element.matches('.vlist') && children.some(child => child.firstElementChild?.nextElementSibling?.matches('.frac-line'))) {
      children.reverse()
    }
    for (const child of children) {
      if (child.nodeType===3 && visibleText.test(child.data) && hasInk(element)) {
        const fragment = document.createDocumentFragment()
        const baseline = document.createElement('span')
        baseline.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline'
        for (const char of child.data) {
          if (!visibleText.test(char)) {
            fragment.append(char)
            continue
          }
          const ink = document.createElement('span')
          ink.textContent = char
          fragment.append(ink)
          marks.push({ink,char,baseline})
        }
        fragment.append(baseline)
        child.replaceWith(fragment)
      } else if (child.nodeType===1 && hasInk(child)) {
        if (child.matches('svg,.hide-tail,'+ruleSelector)) {
          marks.push({ink:child})
        } else {
          collectNodes(child,marks)
        }
      }
    }
  }

  function measureMarks(term,board) {
    const math = term.querySelector('.katex-html')
    if (!math) return []
    const marks = []
    collectNodes(math,marks)
    const scale = board.width/1200
    if (!(scale>0)) return []
    const glyphs = []
    for (const {ink,char,baseline} of marks) {
      const rect = ink.getBoundingClientRect()
      const left = (rect.left-board.left)/scale
      const top = (rect.top-board.top)/scale
      const width = rect.width/scale
      const height = rect.height/scale
      if (!(width>0 && height>0)) continue
      const style = getComputedStyle(ink)
      const glyph = char && glyphFor(style,char)
      let origin, em, outline, routes
      if (glyph && typeof Path2D==='function') {
        em = parseFloat(style.fontSize)/100
        origin = [left,(baseline.getBoundingClientRect().bottom-board.top)/scale]
        if (!outlines.has(glyph)) outlines.set(glyph,new Path2D(glyph[0]))
        outline = outlines.get(glyph)
        routes = glyph[1].map(([brush,coords]) => {
          const points = []
          for (let i=0;i<coords.length;i+=2) {
            points.push([origin[0]+coords[i]*em,origin[1]+coords[i+1]*em])
          }
          return makeRoute(points,brush*em)
        })
      } else {
        // KaTeX builds fraction bars and stretchy operators as rules or SVG.
        // Reveal that native vector from the pen tip, preserving the original shape.
        const tall = height>width*1.5
        routes = [makeRoute(tall ?
          [[left+width/2,top],[left+width/2,top+height]] :
          [[left,top+height/2],[left+width,top+height/2]],0)]
      }
      glyphs.push({ink,outline,origin,em,routes,vertical:!outline && height>width*1.5})
    }
    return glyphs
  }

  function flight(from,to,at) {
    const travel = distance(from,to)
    const end = at+Math.min(maxPenTravel,Math.round(travel*2.1))
    return {from,to,at,end}
  }

  function schedule(glyph,at,previousTip) {
    let time = at
    const events = []
    const start = glyph.routes[0].points[0]
    if (previousTip) {
      const move = flight(previousTip,start,time)
      if (move.end>time) events.push(move)
      time = move.end
    }
    for (const [i,route] of glyph.routes.entries()) {
      if (i) {
        const move = flight(glyph.routes[i-1].points.at(-1),route.points[0],time)
        if (move.end>time) events.push(move)
        time = move.end
      }
      const duration = Math.round(Math.max(65,Math.min(340,route.length*3.5)))
      events.push({route,at:time,end:time+duration})
      time += duration
    }
    return {...glyph,at,end:time,events,tip:glyph.routes.at(-1).points.at(-1)}
  }

  function prepare(terms,root,strokes) {
    const board = root.getBoundingClientRect()
    const busy = strokes.map(stroke => ({down:stroke[0][0],up:stroke.at(-1)[0],tip:stroke.at(-1).slice(1)}))
      .sort((a,b)=>a.down-b.down)
    const queue = [...terms].sort((a,b) => a.at-b.at)
    const glyphs = []
    let end = 0
    let previous
    for (const term of queue) {
      const first = glyphs.length
      const measured=measureMarks(term.node,board)
      const letters=term.letters
      if (letters && letters.length===measured.length &&
          letters.every(g=>(measured[g.index].ink.textContent||'▔')===g.symbol)) {
        for (const {index,at,end:until} of letters) {
          const glyph=measured[index]
          const timed=schedule(glyph,at,at-end>120 ? null : previous)
          const scale=(until-at)/(timed.end-at)
          for(const step of timed.events){
            step.at=at+(step.at-at)*scale
            step.end=at+(step.end-at)*scale
          }
          timed.events.at(-1).end=timed.end=end=until
          previous=timed.tip
          glyph.ink.style.opacity='0'
          glyphs.push(timed)
        }
        term.node.style.opacity='1'
        continue
      }
      if(letters) console.warn('逐字笔顺与字形不一致，回退到整式书写',term.node.textContent)
      for (const glyph of measured) {
        let start = Math.max(end,term.at)
        const recentStroke = busy.findLast(stroke => stroke.up<=start && stroke.up>end)
        let timed = schedule(glyph,start,recentStroke?.tip ?? previous)
        // Give a scripted pen stroke its original time on the shared pen.
        for (const {down,up,tip} of busy) {
          if (start<up && timed.end>down) {
            start = up
            timed = schedule(glyph,start,tip)
          }
        }
        end = timed.end
        previous = timed.tip
        glyphs.push(timed)
        glyph.ink.style.opacity = '0'
      }
      // Fit the original pen motions, including pen lifts, into a narration window.
      if (term.until != null && end > term.at) {
        // Keep each operator hidden until its spoken anchor, even within one equation.
        const knots=[[term.at,term.at]]
        let cursor=first+1
        for (const {symbol,time,nth=1} of term.marks??[]) {
          let remaining=nth
          while (cursor<glyphs.length) {
            if (glyphs[cursor].ink.textContent===symbol && --remaining===0) break
            cursor++
          }
          if (cursor===glyphs.length) {
            console.warn('未匹配板书符号',symbol)
            break
          }
          knots.push([glyphs[cursor++].at,time])
        }
        knots.push([end,term.until])
        const fit = t => {
          const j=knots.findIndex(([old],k)=>k>0&&old>=t)
          const [x,y]=knots[j-1], [u,v]=knots[j]
          return y+(t-x)/(u-x)*(v-y)
        }
        for (let i=first;i<glyphs.length;i++) {
          const glyph = glyphs[i]
          for (const step of [glyph,...glyph.events]) {
            step.at = fit(step.at)
            step.end = fit(step.end)
          }
        }
        end = term.until
      }
      term.node.style.opacity = '1'
    }
    return {glyphs,end}
  }

  function current(plan,t) {
    let low = 0
    let high = plan.glyphs.length
    while (low<high) {
      const mid = (low+high)>>>1
      if (plan.glyphs[mid].end<=t) low = mid+1
      else high = mid
    }
    const glyph = plan.glyphs[low]
    if (!glyph || t<glyph.at) return
    const event = glyph.events.find(step => t<step.end)
    return {glyph,event,phase:(t-event.at)/(event.end-event.at)}
  }

  function penAt(plan,t) {
    const active = current(plan,t)
    if (!active) return
    const {event,phase} = active
    if (event.route) return pointOnRoute(event.route,phase)
    const eased = phase*phase*(3-2*phase)
    const lift = Math.min(18,distance(event.from,event.to)*0.13)
    return [interpolate(event.from[0],event.to[0],eased),
      interpolate(event.from[1],event.to[1],eased)-4*lift*eased*(1-eased)]
  }

  function drawInk(ctx,glyph,t) {
    const [x,y] = glyph.origin
    ctx.save()
    ctx.translate(x,y)
    ctx.scale(glyph.em,glyph.em)
    ctx.clip(glyph.outline,'evenodd')
    ctx.scale(1/glyph.em,1/glyph.em)
    ctx.translate(-x,-y)
    ctx.strokeStyle = ctx.fillStyle = '#111'
    ctx.lineJoin = ctx.lineCap = 'round'
    for (const {route,at,end} of glyph.events) {
      if (!route || t<at) continue
      const phase = Math.min(1,(t-at)/(end-at))
      const start = route.points[0]
      ctx.lineWidth = route.width
      ctx.beginPath()
      if (route.points.length===1) {
        ctx.arc(...start,route.width*phase/2,0,2*Math.PI)
        ctx.fill()
        continue
      }
      ctx.moveTo(...start)
      for (let i=1;i<route.points.length && route.lengths[i]<route.length*phase;i++) {
        ctx.lineTo(...route.points[i])
      }
      ctx.lineTo(...pointOnRoute(route,phase))
      ctx.stroke()
    }
    ctx.restore()
  }

  function paint(plan,t,ctx) {
    const active = current(plan,t)
    for (const glyph of plan.glyphs) {
      const {ink,end,outline,vertical} = glyph
      const full = t>=end
      const reveal = !outline && active?.glyph===glyph && Boolean(active.event.route)
      const opacity = full || reveal ? '1' : '0'
      if (ink.style.opacity!==opacity) ink.style.opacity = opacity
      const hidden = reveal ? 100*(1-active.phase) : 0
      const clip = reveal ? (vertical ? 'inset(0 0 '+hidden+'% 0)' : 'inset(0 '+hidden+'% 0 0)') : ''
      if (ink.style.clipPath!==clip) ink.style.clipPath = clip
    }
    if (active?.glyph.outline) drawInk(ctx,active.glyph,t)
  }

  return {prepare,paint,penAt,onPaper:(plan,t)=>Boolean(current(plan,t)?.event.route)}
})()
