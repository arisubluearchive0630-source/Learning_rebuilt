const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const katex = require('./katex/katex.min.js')

function check(file) {
  const player = path.resolve(__dirname, '白板.html')
  const html = fs.readFileSync(player, 'utf8')
  const start = html.indexOf('function validPath(')
  const end = html.indexOf('function trace(', start)
  if (start < 0 || end < 0) throw Error('请核对播放器校验函数的位置')
  const validate = vm.runInNewContext(html.slice(start, end) + '\nvalidate', {}, {timeout:1000})
  const lesson = require('./教师动作.js')(JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '')))
  validate(lesson)
  let duration = 0
  lesson.frames.forEach((frame, i) => {
    duration += frame.ms
    for (const [j, term] of (frame.formulas ?? []).entries()) {
      try {
        katex.renderToString(term[2], {trust:false, maxSize:10, throwOnError:true})
      } catch (error) {
        throw Error('第 ' + (i+1) + ' 帧 formulas[' + j + '] ' + error.message)
      }
    }
  })
  console.log(file, '校验通过', lesson.frames.length, '帧，原速', duration/1000, '秒')
}

const files = process.argv.slice(2)
if (!files.length) {
  console.error('用法 node 检查课程.cjs 课程.json')
  process.exitCode = 1
}
for (const file of files) {
  try { check(file) }
  catch (error) {
    console.error(file, error.message)
    process.exitCode = 1
  }
}
