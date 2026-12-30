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
    document.getElementById('releaseDetails').hidden = typeof body !== 'string' || !body.trim()
    if (typeof body === 'string') document.getElementById('releaseNotes').textContent = body
    const notice = document.getElementById('releaseUpdate')
    notice.hidden = false
    const cover = document.getElementById('cover')
    if (cover) {
      const home = notice.nextElementSibling
      const placeNotice = () => {
        if (cover.open) cover.querySelector('#lessonIntro').append(notice)
        else home.before(notice)
      }
      new MutationObserver(placeNotice).observe(cover, {attributes: true, attributeFilter: ['open']})
      placeNotice()
    }
  } catch {
    // A failed update check must not interrupt offline playback.
  }
}

checkReleaseUpdate()
