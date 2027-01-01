// Большой файл грузится с телефона прямо в Google; сервер только выдаёт ссылку и проверяет результат.
// Большой файл — прямо в Google, частями (HEAD 24.11: «видео не загружаются»). Раньше файл шёл одним куском: на телефоне
// любой обрыв связи на видео в сотни мегабайт рвал загрузку целиком. Теперь части по 8 МБ: обрыв — ждём, спрашиваем у Google,
// сколько уже принято, и продолжаем с этого места (до 8 попыток подряд). Экран на время загрузки не гаснет, где это возможно.
const CHUNK = 8 * 1024 * 1024   // кратно 256 КБ — требование Google
const wait = ms => new Promise(r => setTimeout(r, ms))
const put = (url, body, headers = {}, onLoaded = null) => new Promise((ok, fail) => {
  const x = new XMLHttpRequest()
  x.open('PUT', url)
  for (const [k, v] of Object.entries(headers)) x.setRequestHeader(k, v)
  if (onLoaded) x.upload.onprogress = e => onLoaded(e.loaded)
  x.onload = () => ok(x)
  x.onerror = x.onabort = x.ontimeout = () => fail(new Error('нет сети'))
  x.send(body)
})
const accepted = (x, fallback) => { let r = null; try { r = x.getResponseHeader('Range') } catch { /* заголовок не отдан */ } const m = /-(\d+)$/.exec(r || ''); return m ? +m[1] + 1 : fallback }
// chunk — размер части (кратно 256 КБ); resume — сначала спросить у Google, сколько уже принято (повтор из очереди телефона)
export async function sendToGoogle(url, file, onProgress = () => {}, { chunk = CHUNK, resume = false } = {}) {
  let off = 0, tries = 0
  if (resume) {
    const q = await put(url, null, { 'Content-Range': `bytes */${file.size}` })   // нет сети — ошибка наверх, очередь повторит
    if (q.status < 300) return JSON.parse(q.responseText)
    if (q.status === 308) off = accepted(q, 0)
    else if ([400, 401, 403, 404, 410].includes(q.status)) throw Object.assign(new Error('загрузка устарела'), { stale: true })
  }
  if (!resume && file.size <= chunk) {   // маленький файл — одним запросом, как раньше
    for (let t = 0; ; t++) {
      try {
        const x = await put(url, file, {}, n => onProgress(n / file.size))
        if (x.status < 300) return JSON.parse(x.responseText)
        if (x.status < 500 && x.status !== 429) throw Object.assign(new Error('Google ' + x.status), { fatal: true })
      } catch (e) { if (e.fatal || t >= 4) throw e }
      await wait(1500 * (t + 1))
    }
  }
  for (;;) {
    const end = Math.min(file.size, off + chunk)
    let x = null
    try { x = await put(url, file.slice(off, end), { 'Content-Range': `bytes ${off}-${end - 1}/${file.size}` }, n => onProgress(Math.min(1, (off + n) / file.size))) } catch { /* обрыв — ниже */ }
    if (x && x.status < 300) return JSON.parse(x.responseText)
    if (x && x.status === 308) { off = accepted(x, end); tries = 0; continue }
    if (x && [400, 401, 403, 404, 410].includes(x.status)) throw Object.assign(new Error(x.status === 404 || x.status === 410 ? 'загрузка устарела — выбери файл ещё раз' : 'Google ' + x.status), { stale: true })
    if (++tries > 8) throw new Error('нет сети')
    await wait(Math.min(30000, 1000 * 2 ** tries))
    try {   // сколько Google уже принял
      const q = await put(url, null, { 'Content-Range': `bytes */${file.size}` })
      if (q.status < 300) return JSON.parse(q.responseText)
      if (q.status === 308) off = accepted(q, 0)
    } catch { /* сети всё ещё нет — следующая попытка */ }
  }
}
