async function checkReleaseUpdate() {
  const repo = 'arisubluearchive0630-source/Learning_rebuilt'
  const versionPattern = /^v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)$/
  const bundledVersion = document.querySelector('meta[name="voteaching-version"]')?.content
  try {
    let localVersion = bundledVersion
    if (location.protocol === 'https:' || location.protocol === 'http:') {
      try {
        const file = await fetch('./version.txt', {cache: 'no-cache', signal: AbortSignal.timeout(5000)})
        if (file.ok) {
          const version = (await file.text()).trim()
          if (versionPattern.test(version)) localVersion = version
        }
      } catch {
        // The embedded version is also available for local file playback.
      }
    }
    if (!versionPattern.test(localVersion)) return
    const response = await fetch(`https://api.github.com/repos/${repo}/releases/latest`, {
      signal: AbortSignal.timeout(5000)
    })
    if (!response.ok) return
    const {tag_name: remoteVersion, body} = await response.json()
    if (typeof remoteVersion !== 'string' || !versionPattern.test(remoteVersion) || localVersion === remoteVersion) return
    document.getElementById('releaseVersion').textContent = `当前版本 ${localVersion}，GitHub 已发布 ${remoteVersion}。`
    document.getElementById('releaseLink').href = `https://github.com/${repo}/releases/tag/${remoteVersion}`
    const notes = document.getElementById('releaseNotes')
    const releaseBody = typeof body === 'string' ? body.trim() : ''
    const changes = releaseBody.split(/^## /m).find(section => /^(自 .* 以来的提交|首次发布的提交)\r?\n/.test(section))
    const commitLines = changes?.split(/\r?\n/).map(line =>
      line.match(/^- \[`([a-f0-9]{8})`\]\(https:\/\/github\.com\/[^/]+\/[^/]+\/commit\/([a-f0-9]{40})\) (.+)$/)
    ).filter(Boolean)
    if (commitLines?.length) {
      const list = document.createElement('ol')
      for (const [, short, hash, subject] of commitLines) {
        const item = document.createElement('li')
        const link = document.createElement('a')
        link.href = `https://github.com/${repo}/commit/${hash}`
        link.target = '_blank'
        link.rel = 'noopener noreferrer'
        link.textContent = short
        item.append(link, ' ' + subject.replace(/\\([\\`*_[\]<>|])/g, '$1'))
        list.append(item)
      }
      notes.replaceChildren(list)
    } else {
      notes.textContent = releaseBody || '发布说明可在 GitHub 查看。'
    }
    if (typeof animation !== 'undefined' && animation != null) pause()
    document.getElementById('releaseUpdate').showModal()
  } catch {
    // A failed update check must not interrupt offline playback.
  }
}

checkReleaseUpdate()
