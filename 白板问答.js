(() => {
  const board = document.querySelector('main')
  const tool = el('tutorTool')
  const marker = el('tutorMarker')
  const panel = el('tutorPanel')
  const settings = el('tutorSettings')
  const form = el('tutorForm')
  const question = el('tutorQuestion')
  const send = el('tutorSend')
  const status = el('tutorStatus')
  const answer = el('tutorAnswer')
  const proceed = el('tutorContinue')
  const laser = document.createElement('canvas')
  laser.id = 'tutorLaser'
  laser.hidden = true
  laser.setAttribute('aria-hidden', 'true')
  board.append(laser)

  const modelSelect = el('tutorModel')
  const effortSelect = el('tutorEffort')
  const fetchModelsBtn = el('tutorFetchModels')
  const modelStatus = el('tutorModelStatus')
  const STORAGE_KEY = 'voteaching.tutor.config.v1'
  const DEFAULT_EFFORTS = ['none', 'low', 'high', 'max']
  const EFFORT_LABELS = {
    none: '关闭 (none)',
    low: '低 (low)',
    high: '高 (high)',
    max: '最高 (max)'
  }

  function loadSavedPreferences() {
    const defaults = {key: '', model: 'deepseek-flash', effort: 'high', instructions: ''}
    try {
      const raw = localStorage.getItem(STORAGE_KEY)
      if (!raw) return defaults
      const parsed = JSON.parse(raw)
      return {
        key: typeof parsed?.key === 'string' ? parsed.key : '',
        model: typeof parsed?.model === 'string' && parsed.model ? parsed.model : defaults.model,
        effort: typeof parsed?.effort === 'string' && parsed.effort ? parsed.effort : defaults.effort,
        instructions: typeof parsed?.instructions === 'string' ? parsed.instructions : ''
      }
    } catch {
      return defaults
    }
  }

  function savePreferences(prefs) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs))
    } catch {}
  }

  let preferences = loadSavedPreferences()
  let availableModels = [
    {id: 'deepseek-flash', efforts: DEFAULT_EFFORTS},
    {id: 'deepseek-v4-pro', efforts: DEFAULT_EFFORTS}
  ]
  if (preferences.model && !availableModels.some(m => m.id === preferences.model)) {
    availableModels.unshift({id: preferences.model, efforts: DEFAULT_EFFORTS})
  }
  let gesture
  let target
  let activeRequest
  let laserFrame
  let keptStrokes = []
  let resumeMode
  let answerPosition
  let answerGesture

  const viewportMargin = 12
  function clamp(value, min, max) {
    return Math.min(Math.max(value, min), Math.max(min, max))
  }

  function answerBounds() {
    const rect = answer.getBoundingClientRect()
    return {left: rect.left, top: rect.top, width: rect.width, height: rect.height}
  }

  function placeAdjustedAnswer() {
    const bounds = answerPosition
    const availableWidth = Math.max(1, innerWidth - 2 * viewportMargin)
    const availableHeight = Math.max(1, innerHeight - 2 * viewportMargin)
    const width = Math.min(bounds.width, availableWidth)
    const height = Math.min(bounds.height, availableHeight)
    panel.style.left = clamp(bounds.left, viewportMargin, innerWidth - viewportMargin - width) + 'px'
    panel.style.top = clamp(bounds.top, viewportMargin, innerHeight - viewportMargin - height) + 'px'
    panel.style.width = width + 'px'
    answer.style.height = height + 'px'
    answer.dataset.resized = ''
  }

  function adjustAnswer(start, mode, dx, dy) {
    const next = {...start}
    if (mode === 'move') {
      next.left += dx
      next.top += dy
    } else {
      if (mode !== 'height') next.width = clamp(start.width + dx, 220, innerWidth - viewportMargin - start.left)
      if (mode !== 'width') next.height = clamp(start.height + dy, 150, innerHeight - viewportMargin - start.top)
    }
    answerPosition = next
    placeAdjustedAnswer()
  }

  for (const [id, mode] of [
    ['tutorMove', 'move'], ['tutorResizeRight', 'width'],
    ['tutorResizeBottom', 'height'], ['tutorResizeCorner', 'both']
  ]) {
    const handle = el(id)
    handle.addEventListener('pointerdown', event => {
      if (!event.isPrimary || event.button !== 0 || answerGesture) return
      answerGesture = {handle, id: event.pointerId, start: answerBounds(), x: event.clientX, y: event.clientY}
      handle.setPointerCapture(event.pointerId)
    })
    handle.addEventListener('pointermove', event => {
      const drag = answerGesture
      if (drag?.handle !== handle || drag.id !== event.pointerId) return
      adjustAnswer(drag.start, mode, event.clientX - drag.x, event.clientY - drag.y)
    })
    handle.addEventListener('lostpointercapture', event => {
      if (answerGesture?.handle === handle && answerGesture.id === event.pointerId) answerGesture = undefined
    })
    handle.addEventListener('keydown', event => {
      const direction = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[event.key]
      if (!direction) return
      event.preventDefault()
      adjustAnswer(answerBounds(), mode, direction[0] * 12, direction[1] * 12)
    })
  }

  function setModelStatus(message, isError = false) {
    modelStatus.textContent = message
    modelStatus.dataset.error = String(isError)
    modelStatus.hidden = !message
  }

  function syncEffortOptions(selectedEffort) {
    const info = availableModels.find(m => m.id === modelSelect.value)
    const levels = info?.efforts?.length ? info.efforts : DEFAULT_EFFORTS
    const current = selectedEffort ?? effortSelect.value ?? preferences.effort
    effortSelect.replaceChildren()
    for (const level of levels) {
      const opt = document.createElement('option')
      opt.value = level
      opt.textContent = EFFORT_LABELS[level] ?? level
      effortSelect.append(opt)
    }
    effortSelect.value = levels.includes(current) ? current : (levels.includes('high') ? 'high' : levels[0])
  }

  function syncModelOptions(selectedModel) {
    const current = selectedModel ?? modelSelect.value ?? preferences.model
    modelSelect.replaceChildren()
    for (const item of availableModels) {
      const opt = document.createElement('option')
      opt.value = item.id
      opt.textContent = item.id
      modelSelect.append(opt)
    }
    modelSelect.value = availableModels.some(m => m.id === current) ? current : availableModels[0].id
    syncEffortOptions()
  }

  modelSelect.addEventListener('change', () => syncEffortOptions())

  fetchModelsBtn.onclick = async () => {
    const key = el('tutorKey').value.trim()
    if (!key) {
      setModelStatus('请先输入 API Key。', true)
      el('tutorKey').focus()
      return
    }
    fetchModelsBtn.disabled = true
    setModelStatus('正在获取可用模型列表…')
    try {
      const response = await fetch('https://api.deepseek.com/models', {
        headers: {Authorization: 'Bearer ' + key}
      })
      if (!response.ok) {
        if (response.status === 401) throw new Error('API Key 无效，无法获取模型列表。')
        throw new Error(`获取失败（HTTP ${response.status}）。`)
      }
      const payload = await response.json()
      const list = Array.isArray(payload?.data) ? payload.data : []
      const parsed = list
        .filter(item => typeof item?.id === 'string' && item.id.trim())
        .map(item => ({
          id: item.id.trim(),
          efforts: Array.isArray(item.effort?.supported_levels) && item.effort.supported_levels.length
            ? item.effort.supported_levels
            : DEFAULT_EFFORTS
        }))
      if (!parsed.length) throw new Error('未返回可用模型，请稍后重试。')
      availableModels = parsed
      syncModelOptions(modelSelect.value)
      setModelStatus(`已获取 ${parsed.length} 个可用模型。`)
    } catch (error) {
      const msg = error instanceof TypeError ? '无法连接到 DeepSeek，请检查网络。' : error.message
      setModelStatus(msg, true)
    } finally {
      fetchModelsBtn.disabled = false
    }
  }

  function openSettings() {
    el('tutorKey').value = preferences.key
    el('tutorInstructions').value = preferences.instructions
    syncModelOptions(preferences.model)
    syncEffortOptions(preferences.effort)
    setModelStatus('')
    if (!settings.open) settings.showModal()
  }

  el('openTutorSettings').onclick = openSettings
  el('closeTutorSettings').onclick = () => settings.close()
  el('tutorSettingsForm').onsubmit = event => {
    event.preventDefault()
    const key = el('tutorKey').value.trim()
    if (!key) return
    preferences = {
      key,
      model: modelSelect.value || 'deepseek-flash',
      effort: effortSelect.value || 'high',
      instructions: el('tutorInstructions').value.trim()
    }
    savePreferences(preferences)
    settings.close()
  }

  function boardPoint(x, y) {
    const rect = board.getBoundingClientRect()
    if (x < rect.left || x > rect.right || y < rect.top || y > rect.bottom) return null
    return [(x - rect.left) / rect.width, (y - rect.top) / rect.height]
  }

  function positionMarker(x, y) {
    marker.style.left = x + 'px'
    marker.style.top = y + 'px'
    marker.hidden = false
  }

  function placePanel() {
    if (!target || panel.hidden) return
    if (!answer.hidden && answerPosition) {
      placeAdjustedAnswer()
      return
    }
    const rect = board.getBoundingClientRect()
    const mx = rect.left + target[0] * rect.width
    const my = rect.top + target[1] * rect.height
    const margin = 12
    const gap = 16
    const pw = panel.offsetWidth
    const ph = panel.offsetHeight
    const navRect = document.querySelector('nav')?.getBoundingClientRect()
    const maxBottom = Math.min(window.innerHeight - margin, navRect ? navRect.top - margin : window.innerHeight - margin)
    let left = mx + gap
    let top = my + gap
    if (left + pw > window.innerWidth - margin) {
      left = Math.max(margin, window.innerWidth - margin - pw)
    }
    if (top + ph > maxBottom) {
      const above = my - gap - ph
      top = above >= margin ? above : Math.max(margin, maxBottom - ph)
    }
    panel.style.left = Math.round(left) + 'px'
    panel.style.top = Math.round(top) + 'px'
  }

  function placeMarker() {
    if (!target) return
    const rect = board.getBoundingClientRect()
    positionMarker(rect.left + target[0] * rect.width, rect.top + target[1] * rect.height)
    placePanel()
  }

  function setStatus(message) {
    status.textContent = message
    status.hidden = !message
    placePanel()
  }

  function setTarget(x, y) {
    const point = boardPoint(x, y)
    const element = document.elementFromPoint(x, y)
    if (!point || !element || !board.contains(element) || element.closest('nav, header')) return false
    if (panel.hidden) resumeMode = animation != null ? 'playing' : (waitingForNext ? 'waiting' : null)
    if (activeRequest) return false
    target = point
    pause()
    panel.hidden = false
    form.hidden = false
    answer.hidden = true
    tool.setAttribute('aria-pressed', 'false')
    placeMarker()
    setStatus('')
    return true
  }

  tool.addEventListener('pointerdown', event => {
    if (!event.isPrimary || event.button !== 0 || activeRequest || !panel.hidden) return
    gesture = {id: event.pointerId, x: event.clientX, y: event.clientY, moved: false}
    tool.setPointerCapture(event.pointerId)
  })
  tool.addEventListener('pointermove', event => {
    if (gesture?.id !== event.pointerId) return
    if (Math.hypot(event.clientX - gesture.x, event.clientY - gesture.y) > 8) gesture.moved = true
    if (gesture.moved) positionMarker(event.clientX, event.clientY)
  })
  tool.addEventListener('pointerup', event => {
    if (gesture?.id !== event.pointerId) return
    const {moved} = gesture
    gesture = undefined
    if (moved && !setTarget(event.clientX, event.clientY)) marker.hidden = true
    if (!moved) armSelection()
  })
  tool.addEventListener('lostpointercapture', () => {
    if (!gesture) return
    gesture = undefined
    if (!target) marker.hidden = true
  })

  function armSelection() {
    if (panel.hidden) {
      const on = tool.getAttribute('aria-pressed') !== 'true'
      tool.setAttribute('aria-pressed', String(on))
      tool.title = on ? '轻点白板选择提问位置' : '拖到白板上提问'
    }
  }

  tool.addEventListener('click', event => {
    if (event.detail === 0) {
      const rect = board.getBoundingClientRect()
      if (setTarget(rect.left + rect.width / 2, rect.top + rect.height / 2)) question.focus()
    }
  })
  board.addEventListener('click', event => {
    if (tool.getAttribute('aria-pressed') === 'true' && setTarget(event.clientX, event.clientY)) question.focus()
  })
  window.addEventListener('resize', () => {
    placeMarker()
    if (keptStrokes.length && !laser.hidden) drawKeptStrokes()
  })
  question.addEventListener('input', () => {
    send.style.width = Math.min(72, 44 + Array.from(question.value.trim()).length) + 'px'
  })

  function clearLaser() {
    cancelAnimationFrame(laserFrame)
    laserFrame = undefined
    keptStrokes = []
    const paint = laser.getContext('2d')
    paint.clearRect(0, 0, laser.width, laser.height)
    laser.hidden = true
  }

  function finish(resume) {
    activeRequest?.abort()
    activeRequest = undefined
    clearLaser()
    gesture = target = undefined
    marker.hidden = panel.hidden = answer.hidden = true
    answerPosition = answerGesture = undefined
    panel.style.width = ''
    answer.style.height = ''
    delete answer.dataset.resized
    form.hidden = send.disabled = false
    proceed.disabled = true
    question.value = ''
    send.style.width = ''
    tool.setAttribute('aria-pressed', 'false')
    tool.title = '拖到白板上提问'
    const mode = resumeMode
    resumeMode = null
    if (resume && mode === 'playing') play()
    if (resume && mode === 'waiting') {
      pause({frameEnded: true})
      beginCountdown()
    }
  }

  document.addEventListener('whiteboardpagechange', () => finish(false))
  el('tutorCancel').onclick = () => finish(true)
  proceed.onclick = () => {
    if (!resumeMode && elapsed < frameDuration) resumeMode = 'playing'
    finish(true)
  }

  async function snapshot(point) {
    const image = await html2canvas(board, {
      scale: Math.min(1.4, 1440 / board.clientWidth),
      backgroundColor: '#fafbf8',
      logging: false,
      ignoreElements: node => node === laser || node.tagName === 'NAV'
    })
    const paint = image.getContext('2d')
    const x = point[0] * image.width
    const y = point[1] * image.height
    paint.beginPath()
    paint.arc(x, y, 14, 0, Math.PI * 2)
    paint.strokeStyle = '#08745d'
    paint.lineWidth = 3
    paint.stroke()
    return image.toDataURL('image/jpeg', .88)
  }

  function renderLatexText(container, text) {
    container.replaceChildren()
    const pattern = /(?<!\\)\$\$([\s\S]+?)(?<!\\)\$\$|\\\[([\s\S]+?)\\\]|(?<!\\)\$([^$\n]+?)(?<!\\)\$|\\\((.+?)\\\)/g
    let last = 0
    let match
    while ((match = pattern.exec(text)) !== null) {
      if (match.index > last) {
        container.append(document.createTextNode(text.slice(last, match.index).replace(/\\\$/g, '$')))
      }
      const displayTex = match[1] ?? match[2]
      const inlineTex = match[3] ?? match[4]
      const tex = (displayTex ?? inlineTex ?? '').trim()
      const holder = document.createElement(displayTex != null ? 'div' : 'span')
      if (window.katex && tex) {
        katex.render(tex, holder, {
          displayMode: displayTex != null,
          throwOnError: false,
          trust: false,
          maxSize: 10
        })
      } else {
        holder.textContent = match[0]
      }
      container.append(holder)
      last = pattern.lastIndex
    }
    if (last < text.length) {
      container.append(document.createTextNode(text.slice(last).replace(/\\\$/g, '$')))
    }
  }

  // Keep live ranges locally. Only send IDs, visible symbols and their centers.
  function collectTargets() {
    const targets = new Map(), catalog = []
    const boardRect = board.getBoundingClientRect()
    for (const term of board.querySelectorAll('#math .term')) {
      const math = term.querySelector('.katex-html')
      if (!math || !Number(getComputedStyle(term).opacity)) continue
      const id = 'F' + (catalog.length + 1)
      const parts = [], symbols = []
      let complete = true
      function add(part, label) {
        const r = part.getBoundingClientRect()
        if (!r.width || !r.height) return
        const key = id + '.' + (parts.length + 1)
        parts.push(part)
        targets.set(key, [part])
        symbols.push([key, label,
          Math.round((r.left + r.width/2 - boardRect.left)*1000/boardRect.width),
          Math.round((r.top + r.height/2 - boardRect.top)*1000/boardRect.height)])
      }
      function visit(node) {
        const css = getComputedStyle(node)
        if (!Number(css.opacity) || css.visibility === 'hidden' || css.display === 'none' || node.style.clipPath) {
          complete = false
          return
        }
        if (node.matches('.frac-line, .overline-line, .underline-line, .rule, svg')) {
          add(node, node.matches('svg') ? '图形' : '横线')
          return
        }
        for (const child of node.childNodes) {
          if (child.nodeType === Node.ELEMENT_NODE) visit(child)
          if (child.nodeType !== Node.TEXT_NODE) continue
          for (const match of child.data.matchAll(/[^\s\u200b-\u200d\u2060]/gu)) {
            const range = document.createRange()
            range.setStart(child, match.index)
            range.setEnd(child, match.index + match[0].length)
            add(range, match[0])
          }
        }
      }
      visit(math)
      if (!parts.length) continue
      targets.set(id, parts)
      catalog.push({id, tex: complete ? term.querySelector('annotation')?.textContent : undefined, symbols})
    }
    return {targets, catalog}
  }

  function strokePoints(stroke) {
    if (!stroke.parts) return stroke.points
    const boardRect = board.getBoundingClientRect()
    const rects = stroke.parts.map(part => part.getBoundingClientRect())
    const left = Math.min(...rects.map(r => r.left)) - boardRect.left
    const right = Math.max(...rects.map(r => r.right)) - boardRect.left
    const top = Math.min(...rects.map(r => r.top)) - boardRect.top
    const bottom = Math.max(...rects.map(r => r.bottom)) - boardRect.top
    const point = (x,y) => [1000*x/boardRect.width, 1000*y/boardRect.height]
    if (stroke.shape === 'underline') {
      return [point(left-2,bottom+3), point(right+2,bottom+3)]
    }
    const cx = (left+right)/2, cy = (top+bottom)/2
    const rx = (right-left)/2+5, ry = (bottom-top)/2+4
    // Rounded corners keep long formulas inside the loop.
    return Array.from({length: 81}, (_, i) => {
      const angle = i*Math.PI/40
      const round = n => Math.sign(n)*Math.sqrt(Math.abs(n))
      return point(cx+rx*round(Math.cos(angle)), cy+ry*round(Math.sin(angle)))
    })
  }

  function validateReply(text, targets) {
    const result = JSON.parse(text)
    if (typeof result?.addtext !== 'string' || !result.addtext.trim()) {
      throw new Error('模型没有返回可显示的讲解，请重试。')
    }
    const validPoints = raw => {
      if (!Array.isArray(raw)) return null
      const points = raw.slice(0, 120)
      return points.length >= 2 && points.every(point =>
        Array.isArray(point) && point.length === 2 &&
        point.every(n => Number.isFinite(n) && n >= 0 && n <= 1000)
      ) ? points : null
    }
    const paths = Array.isArray(result.laser) ? result.laser.slice(0, 24).flatMap(item => {
      if (Array.isArray(item)) {
        const points = validPoints(item)
        return points ? [{mode: 'insist', points}] : []
      }
      if (item && typeof item === 'object') {
        const points = validPoints(item.points)
        const mode = item.mode === 'instant' ? 'instant' : 'insist'
        if (item.target != null || item.shape === 'circle' || item.shape === 'underline') {
          if (!['circle', 'underline'].includes(item.shape)) return []
          const ids = Array.isArray(item.target) ? item.target : [item.target]
          if (!ids.length || ids.length > 60 || !ids.every(id => targets.has(id))) return []
          return [{mode, shape: item.shape, parts: ids.flatMap(id => targets.get(id))}]
        }
        return points ? [{mode, points}] : []
      }
      return []
    }) : []
    return {text: result.addtext.trim().slice(0, 5000), paths}
  }

  function resizeLaser() {
    const width = Math.round(board.clientWidth * devicePixelRatio)
    const height = Math.round(board.clientHeight * devicePixelRatio)
    if (laser.width !== width) laser.width = width
    if (laser.height !== height) laser.height = height
    return {width, height}
  }

  function strokePointAt(points, i) {
    const a = points[Math.floor(i)], b = points[Math.ceil(i)], f = i % 1
    return [(a[0] + (b[0] - a[0]) * f) * laser.width / 1000,
            (a[1] + (b[1] - a[1]) * f) * laser.height / 1000]
  }

  function drawSolidStroke(paint, points, progress = points.length - 1) {
    if (points.length < 2 || progress <= 0) return
    paint.beginPath()
    paint.moveTo(...strokePointAt(points, 0))
    const whole = Math.floor(progress)
    for (let i = 1; i <= whole; i++) {
      paint.lineTo(...strokePointAt(points, i))
    }
    if (progress > whole) paint.lineTo(...strokePointAt(points, progress))
    paint.lineCap = 'round'
    paint.lineJoin = 'round'
    paint.strokeStyle = 'rgba(236,55,54,0.88)'
    paint.lineWidth = 4 * devicePixelRatio
    paint.stroke()
  }

  function drawKeptStrokes() {
    const {width, height} = resizeLaser()
    const paint = laser.getContext('2d')
    paint.clearRect(0, 0, width, height)
    for (const stroke of keptStrokes) drawSolidStroke(paint, strokePoints(stroke))
  }

  function animateLaser(strokes, done) {
    clearLaser()
    if (!strokes.length) {
      done()
      return
    }
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
      keptStrokes = strokes.filter(s => s.mode !== 'instant')
      if (keptStrokes.length) {
        laser.hidden = false
        drawKeptStrokes()
      }
      done()
      return
    }
    laser.hidden = false
    let started
    const paint = laser.getContext('2d')
    const slotMs = Math.max(360, Math.min(900, Math.round(4200 / strokes.length)))
    const drawMs = Math.round(slotMs * 0.78)
    function draw(now) {
      started ??= now
      const elapsed = now - started
      const strokeIndex = Math.floor(elapsed / slotMs)
      const {width, height} = resizeLaser()
      paint.clearRect(0, 0, width, height)
      const completedInsist = strokes
        .slice(0, Math.min(strokeIndex, strokes.length))
        .filter(s => s.mode !== 'instant')
        
      for (const stroke of completedInsist) drawSolidStroke(paint, strokePoints(stroke))

      if (strokeIndex >= strokes.length) {
        keptStrokes = completedInsist
        if (!keptStrokes.length) clearLaser()
        done()
        return
      }

      const current = strokes[strokeIndex]
      const localMs = elapsed % slotMs
      const points = strokePoints(current)
      const progress = Math.min(1, localMs / drawMs) * (points.length - 1)

      if (current.mode === 'instant') {
        const fade = localMs <= drawMs ? 1 : Math.max(0, 1 - (localMs - drawMs) / (slotMs - drawMs))
        for (let i = Math.floor(progress); i >= 0; i--) {
          paint.beginPath()
          paint.moveTo(...strokePointAt(points, i))
          paint.lineTo(...strokePointAt(points, Math.min(i + 1, progress)))
          paint.lineCap = 'round'
          paint.strokeStyle = `rgba(236,55,54,${0.8 * fade * Math.exp((i - progress) / Math.max(3, points.length / 3))})`
          paint.lineWidth = 4 * devicePixelRatio
          paint.stroke()
        }
        if (fade > 0) {
          paint.beginPath()
          paint.arc(...strokePointAt(points, progress), 4 * devicePixelRatio, 0, Math.PI * 2)
          paint.fillStyle = `rgba(236,55,54,${fade})`
          paint.fill()
        }
      } else {
        drawSolidStroke(paint, points, progress)
        paint.beginPath()
        paint.arc(...strokePointAt(points, progress), 4.5 * devicePixelRatio, 0, Math.PI * 2)
        paint.fillStyle = '#ec3736'
        paint.fill()
      }
      laserFrame = requestAnimationFrame(draw)
    }
    laserFrame = requestAnimationFrame(draw)
  }

  form.onsubmit = async event => {
    event.preventDefault()
    if (!target || activeRequest) return
    if (!preferences.key) {
      openSettings()
      return
    }
    const request = new AbortController()
    activeRequest = request
    send.disabled = true
    setStatus('正在读取白板并生成讲解…')
    const timeout = setTimeout(() => request.abort('timeout'), 45000)
    try {
      const point = target.map(n => Math.round(n * 1000))
      const current = lesson.frames[index]
      const cue = current.cues?.findLast(item => item[0] <= elapsed)?.[1] ?? current.say
      const {targets, catalog} = collectTargets()
      const image = await snapshot(target)
      const effort = preferences.effort || 'high'
      const body = {
        model: preferences.model || 'deepseek-flash',
        reasoning_effort: effort,
        thinking: {type: effort === 'none' ? 'disabled' : 'enabled'},
        response_format: {type: 'json_object'},
        max_tokens: 4096,
        messages: [
          {
            role: 'system',
            content: [
              '你是随堂数学白板助教，负责解答学生在听课过程中针对白板某一处提出的疑问。',
              '【讲解要求】',
              '1. 结合白板截图（图中绿色圆圈标出了学生指向的位置）、当前课程目标、讲稿与学生问题，直接切入困惑点，循序渐进、简明清晰地讲清推导依据与关键步骤，不写空话套话。',
              '2. 所有数学公式、符号与表达式必须使用标准 LaTeX 格式书写：行内公式用 $...$，独立公式用 $$...$$（在 JSON 字符串中反斜杠需双写，如 \\frac{du}{dx}、\\int、\\cos）。',
              '3. 标注已有公式或符号时必须从可见清单中选择 target 编号，用 shape 指定 circle 圈选或 underline 下划线，禁止估算坐标。整式用 F1 等编号，单个符号用 F1.2 等编号，局部表达式用同一公式内多个符号编号组成的数组。重复符号按中心位置区分。仅自由画图、箭头或辅助线使用 points。',
              '4. 每一笔通过 mode 控制留痕方式：默认使用 "insist"（实色绘制、不褪色，保持留在白板上直到学生点击「好」才消失，专门用于自由作画与持久标记）；仅在短暂指向引导视线时使用 "instant"（拖尾并在短时间后自行消失）。',
              '【输出格式】',
              '严格输出单个 JSON 对象，不要包含额外说明或 Markdown 代码块：',
              '{"addtext":"中文讲解","laser":[{"shape":"circle","target":"F1"},{"shape":"underline","target":["F2.1","F2.2"]},{"mode":"instant","points":[[100,200],[300,400]]}]}',
              'addtext 必填，laser 可选，最多 24 笔，示例编号仅示意。自由绘图 points 为 2–120 个坐标点，相对白板截图左上角归一化到 0–1000，优先利用空白区域。'
            ].join('\n')
          },
          {
            role: 'user',
            content: [
              {
                type: 'text',
                text: [
                  `课程目标：${current.goal}`,
                  `当前讲稿：${cue}`,
                  `可见公式清单（symbols 每项为编号、符号、中心 x、中心 y，坐标 0–1000）：${JSON.stringify(catalog)}`,
                  `学生指向坐标（0–1000）：(${point.join(', ')})`,
                  preferences.instructions ? `补充讲解要求：${preferences.instructions}` : '',
                  `学生问题：${question.value.trim() || question.placeholder}`
                ].filter(Boolean).join('\n')
              },
              {type: 'image_url', image_url: {url: image}}
            ]
          }
        ]
      }
      const reply = await fetch('https://api.deepseek.com/chat/completions', {
        method: 'POST',
        signal: request.signal,
        headers: {'Content-Type': 'application/json', Authorization: 'Bearer ' + preferences.key},
        body: JSON.stringify(body)
      })
      if (!reply.ok) {
        if (reply.status === 401) throw new Error('DeepSeek 未接受 API Key，请检查设置。')
        if (reply.status === 429) throw new Error('DeepSeek 请求达到限制，请稍后重试。')
        throw new Error(`DeepSeek 暂时无法响应（HTTP ${reply.status}）。`)
      }
      const data = await reply.json()
      const message = data.choices?.[0]?.message?.content
      if (!message) throw new Error('DeepSeek 返回空讲解，请重试。')
      const result = validateReply(message, targets)
      if (activeRequest !== request) return
      form.hidden = true
      answer.hidden = false
      marker.hidden = true
      renderLatexText(el('tutorText'), result.text)
      setStatus('')
      placePanel()
      animateLaser(result.paths, () => {
        proceed.disabled = false
        proceed.focus()
      })
    } catch (error) {
      if (activeRequest !== request) return
      const message = request.signal.aborted ? '这次讲解超时，请重试。' :
        error instanceof SyntaxError ? '模型返回的讲解格式有误，请重试。' :
        error instanceof TypeError ? '无法连接到 DeepSeek，请检查网络。' : error.message
      setStatus(message)
    } finally {
      clearTimeout(timeout)
      if (activeRequest === request) {
        activeRequest = undefined
        send.disabled = false
      }
    }
  }
})()
