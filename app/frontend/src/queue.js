// Офлайн-очередь: запись сохраняется на телефоне и уходит, когда появится сеть.
// client_uid не даёт серверу создать дубль при повторной отправке.
import { api, readOnlyHit, testAs, uuid, viewAs } from './api.js'
import { sendToGoogle } from './gup.js'
const KEY = 'artgame.queue.v1'
// HEAD 16.11 (проверка под нагрузку): очередь жила только в localStorage — это ~5 МБ, то есть 5–8 фото. На объекте без сети
// следующее фото не помещалось, сохранение молча падало, и запись пропадала даже из отправки. Теперь очередь — в памяти
// приложения (отправляется в любом случае) + в IndexedDB телефона (сотни МБ, переживает закрытие); localStorage — запасной.
let mem = (() => { try { return JSON.parse(localStorage.getItem(KEY) || '[]') } catch { return [] } })()
let full = false   // телефон не смог сохранить очередь: не закрывать приложение, пока не уйдёт
const idb = () => new Promise((ok, no) => {
  try { const r = indexedDB.open('artgame', 1); r.onupgradeneeded = () => r.result.createObjectStore('kv'); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error) } catch (e) { no(e) }
})
const idbDo = (mode, fn) => idb().then(d => new Promise((ok, no) => {
  const t = d.transaction('kv', mode); const r = fn(t.objectStore('kv')); t.oncomplete = () => ok(r && r.result); t.onerror = () => no(t.error)
  // HEAD 27.12 (Елизавета: 7 смен без видео и без причины): память телефона кончилась — браузер отменяет запись (abort), а не error.
  // Раньше ответа не было вовсе: видео не вставало в очередь, «Закончить» висело, смена уже ушла. Теперь — запасной путь (в памяти приложения).
  t.onabort = () => no(t.error || new Error('abort'))
}))
const load = () => mem

// Черновик формы смены (Маликов 05.12: «загружал пока работал, оно обнулилось, когда свернул приложение»): Telegram на телефоне
// при сворачивании может перезапустить мини-приложение, и снятые фото и видео стен пропадали до «Закончить». Теперь черновик
// формы лежит в IndexedDB телефона по смене и возвращается сам.
export const draftGet = key => idbDo('readonly', s => s.get('draft:' + key)).catch(() => null)
export const draftPut = (key, val) => idbDo('readwrite', s => s.put(val, 'draft:' + key)).catch(() => {})
export const draftDel = key => idbDo('readwrite', s => s.delete('draft:' + key)).catch(() => {})
function save(q) {
  mem = q
  let ls = false
  try { localStorage.setItem(KEY, JSON.stringify(q)); ls = true } catch { /* не поместилось — держит IndexedDB */ }
  if (ls) { full = false; idbDo('readwrite', s => s.delete(KEY)).catch(() => {}); return Promise.resolve() }
  try { localStorage.removeItem(KEY) } catch {}
  return idbDo('readwrite', s => s.put(q, KEY)).then(() => { full = false }, () => { full = true })
}
// при запуске — то, что лежит в IndexedDB (большая очередь с прошлого раза)
const ready = idbDo('readonly', s => s.get(KEY)).then(q => {
  if (Array.isArray(q) && q.length) {
    const seen = new Set(mem.map(x => x.path + x.body.client_uid))
    mem = [...mem, ...q.filter(x => !seen.has(x.path + x.body.client_uid))]
    window.dispatchEvent(new Event('artgame:queue'))
  }
}, () => {})

export const pending = () => load().length
export const queued = (path, uid) => load().some(x => x.path === path && x.body.client_uid === uid)   // уже ждёт отправки
export const unsaved = () => full || blobs.size > 0   // «Не закрывай приложение: телефон не сохранил очередь»
const FKEY = 'artgame.queue.failed'
export const failed = () => { try { return JSON.parse(localStorage.getItem(FKEY) || '[]') } catch { return [] } }
export const clearFailed = () => { try { localStorage.removeItem(FKEY) } catch {} }

// Что ждёт отправки, по видам (HEAD 05.12: «чтобы видно было — ждёт загрузки / догружено»)
const kindOf = x => x.body?.video || x.body?.big ? 'video' : (x.body?.photo || x.body?.data || x.body?.photo_after || x.body?.photo_before) ? 'photo' : 'other'
export function queueInfo() {
  const n = { video: 0, photo: 0, other: 0, total: 0, busy: !!running, pct: bigPct }
  for (const x of load()) { n[kindOf(x)] += 1; n.total += 1 }
  return n
}

// wait: false — положить и не ждать отправки (HEAD 05.12: на объекте слабая сеть, видео уходит минутами — «Закончить» не держим)
export function enqueue(path, body, { wait = true } = {}) {
  // HEAD смотрит как сотрудник: в очередь не кладём, иначе после выхода запись ушла бы от имени HEAD
  if (viewAs() && !testAs()) { readOnlyHit(); return Promise.reject(Object.assign(new Error('read only'), { status: 403 })) }
  const q = load(); const item = { path, body: { client_uid: uuid(), ...body } }
  // та же запись уже ждёт в очереди (повторное нажатие) — второй раз не кладём
  const saved = q.some(x => x.path === path && x.body.client_uid === item.body.client_uid) ? Promise.resolve() : save([...q, item])
  if (!wait) return saved.then(() => { flush(); return load().length })
  return saved.then(flush)
}

// ---------- Большое видео без сжатия (HEAD 10.12: «Видео большое (21 МБ), а этот телефон не смог его сжать» — видео стены 2
// не ушло совсем). Оригинал не кладём в общую очередь (она целиком пишется в память телефона при каждой отправке): файл лежит
// в IndexedDB отдельно, в очереди — только его описание. Отправка — прямо в Google частями по 2 МБ: оборвалась сеть —
// продолжаем с того места, что Google уже принял (ссылка загрузки хранится в очереди и живёт неделю).
const BIG_CHUNK = 2 * 1024 * 1024   // кратно 256 КБ; меньше части — меньше пересылать заново на слабой сети
const blobs = new Map()             // IndexedDB не сохранил файл — держим в памяти, пока приложение открыто
let bigPct = null                   // сколько процентов большого видео ушло (для статуса)
const blobGet = uid => blobs.has(uid) ? Promise.resolve(blobs.get(uid)) : idbDo('readonly', s => s.get('blob:' + uid)).catch(() => null)
const blobDel = uid => { blobs.delete(uid); return idbDo('readwrite', s => s.delete('blob:' + uid)).catch(() => {}) }

// body: { tag, wall, close_kept, … } — как у обычного видео, без самого видео; path — …/video-big
export function enqueueBig(path, body, file) {
  if (viewAs() && !testAs()) { readOnlyHit(); return Promise.reject(Object.assign(new Error('read only'), { status: 403 })) }
  const uid = body.client_uid || uuid()
  const item = { path, body: { ...body, client_uid: uid, big: { size: file.size, mime: file.type || 'video/mp4', name: file.name || 'video.mp4' } } }
  return idbDo('readwrite', s => s.put(file, 'blob:' + uid)).catch(() => { blobs.set(uid, file); full = true })
    .then(() => save([...load(), item])).then(() => { flush(); return load().length })
}

// 'ok' — дошло; 'wait' — нет сети, повторим; Error — сервер не принял (в «не ушло» с причиной)
async function sendBig(item) {
  const b = item.body, uid = b.client_uid
  const file = await blobGet(uid)
  if (!file) return new Error('видео не сохранилось на телефоне — дошли его кнопкой «Дослать видео»')
  const net = e => (!e.status || e.status >= 500) ? 'wait' : e
  let fresh = false
  if (!item.up) {
    let r
    try { r = await api(item.path, { method: 'POST', body: { client_uid: uid, tag: b.tag, wall: b.wall, close_kept: !!b.close_kept, wide: !!b.wide, ...b.big }, timeout: 45000 }) }
    catch (e) { return net(e) }
    if (r.done) return 'ok'
    item.up = { file_id: r.file_id, url: r.upload_url }; fresh = true
    await save(load())   // ссылку загрузки — в память телефона: закрыл приложение — продолжим с того же места
  }
  let g
  try {
    bigPct = 0; window.dispatchEvent(new Event('artgame:queue'))
    g = await sendToGoogle(item.up.url, file, p => { const n = Math.round(p * 100); if (n !== bigPct) { bigPct = n; window.dispatchEvent(new Event('artgame:queue')) } },
      { chunk: BIG_CHUNK, resume: !fresh })
  } catch (e) {
    if (e.stale) { item.up = null; await save(load()) }   // ссылка устарела — завтра начнём заново
    return 'wait'
  } finally { bigPct = null }
  try { await api(`${item.path}/${item.up.file_id}/done`, { method: 'POST', body: { drive_id: g.id, tag: b.tag, wall: b.wall, close_kept: !!b.close_kept, wide: !!b.wide }, timeout: 45000 }) }
  catch (e) { return net(e) }
  return 'ok'
}

let running = null
export function flush() {  // одна отправка за раз
  if (!running) running = doFlush().finally(() => { running = null; window.dispatchEvent(new Event('artgame:queue')) })
  return running
}

// HEAD 18.12 («загрузка фото очень медленная»): фото шли строго по одному — каждое ждало, пока сервер отдаст его в Google
// (1–3 с), и 10 фото смены ехали полминуты. Теперь фото, которые стоят подряд, уходят по три сразу. «Начать»/«Закончить»,
// расходы и видео — по одному и по порядку, как раньше: фото к смене всегда идут после самой смены.
const PHOTO_PATH = /\/(photos|wall-photo)$/
const PARALLEL = 3
const isPhoto = x => !x.body.big && PHOTO_PATH.test(x.path)
const isMedia = x => isPhoto(x) || /\/video(-big)?$/.test(x.path)

function sendOne(x) {
  // слабая сеть: запрос может висеть бесконечно — обрываем и повторяем позже (время — по размеру: видео 3 МБ ≈ 3 мин)
  const size = x.body.video?.length || x.body.photo?.length || x.body.data?.length || x.body.photo_after?.length || 0
  return x.body.big ? sendBig(x)
    : api(x.path, { method: 'POST', body: x.body, timeout: 45000 + size / 20 }).then(() => 'ok', e => (!e.status || e.status >= 500) ? 'wait' : e)
}

async function doFlush() {
  if (viewAs() && !testAs()) return load().length   // своё неотправленное HEAD отправит, когда вернётся к себе
  await ready
  let q = load(), skips = 0
  const skipped = new Set()
  for (;;) {
    const todo = q.filter(x => !skipped.has(x))
    if (!todo.length) break
    let batch = [todo[0]]
    if (isPhoto(todo[0])) { let i = 1; while (i < todo.length && batch.length < PARALLEL && isPhoto(todo[i])) batch.push(todo[i++]) }
    const res = await Promise.all(batch.map(sendOne))
    const gone = new Set()
    let stop = false
    batch.forEach((x, i) => {
      const r = res[i]
      if (r === 'wait') {   // сеть/сервер — это фото или видео ждёт следующего раза
        // Арслан 17.12 «не загружаются фото и видео за вчера/сегодня»: одно застрявшее видео держало всю очередь — фото за ним
        // не уходили сутками. Теперь застрявшее фото/видео пропускаем один раз и шлём остальное; смену и расходы — строго по порядку.
        if (!isMedia(x) || ++skips > 1) stop = true
        else skipped.add(x)
        return
      }
      if (r !== 'ok') {
        // 4xx — сервер не принял: раньше пропадало молча (HEAD 08.11 «расход никуда не подгрузился») — теперь видно, почему
        const f = failed(); f.unshift({ path: x.path, amount: x.body.amount ?? null, note: x.body.note || '', error: r.message, at: Date.now() })
        try { localStorage.setItem(FKEY, JSON.stringify(f.slice(0, 20))) } catch {}
        window.dispatchEvent(new CustomEvent('artgame:dropped', { detail: r.message }))
      }
      if (x.body.big) blobDel(x.body.client_uid)
      gone.add(x)
    })
    if (gone.size) { q = load().filter(x => !gone.has(x)); await save(q) }   // пока отправляли, могли добавить новое — не затираем
    if (stop) break
  }
  return q.length
}

window.addEventListener('online', flush)
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && load().length) flush() })   // вернулся в приложение — догружаем
setInterval(() => { if (load().length) flush() }, 15000)  // повтор, если сеть «есть», но запрос не прошёл
