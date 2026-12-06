// Офлайн-очередь: запись сохраняется на телефоне и уходит, когда появится сеть.
// client_uid не даёт серверу создать дубль при повторной отправке.
import { api, readOnlyHit, testAs, uuid, viewAs } from './api.js'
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
export const unsaved = () => full   // «Не закрывай приложение: телефон не сохранил очередь»
const FKEY = 'artgame.queue.failed'
export const failed = () => { try { return JSON.parse(localStorage.getItem(FKEY) || '[]') } catch { return [] } }
export const clearFailed = () => { try { localStorage.removeItem(FKEY) } catch {} }

// Что ждёт отправки, по видам (HEAD 05.12: «чтобы видно было — ждёт загрузки / догружено»)
const kindOf = x => x.body?.video ? 'video' : (x.body?.photo || x.body?.data || x.body?.photo_after || x.body?.photo_before) ? 'photo' : 'other'
export function queueInfo() {
  const n = { video: 0, photo: 0, other: 0, total: 0, busy: !!running }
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

let running = null
export function flush() {  // одна отправка за раз
  if (!running) running = doFlush().finally(() => { running = null; window.dispatchEvent(new Event('artgame:queue')) })
  return running
}

async function doFlush() {
  if (viewAs() && !testAs()) return load().length   // своё неотправленное HEAD отправит, когда вернётся к себе
  await ready
  let q = load()
  while (q.length) {
    // слабая сеть: запрос может висеть бесконечно — обрываем и повторяем позже (время — по размеру: видео 3 МБ ≈ 3 мин)
    const size = q[0].body.video?.length || q[0].body.photo?.length || q[0].body.photo_after?.length || 0
    try { await api(q[0].path, { method: 'POST', body: q[0].body, timeout: 45000 + size / 20 }) }
    catch (e) {
      if (!e.status || e.status >= 500) break   // сеть/сервер — ждём
      // 4xx — сервер не принял: раньше пропадало молча (HEAD 08.11 «расход никуда не подгрузился») — теперь видно, почему
      const f = failed(); f.unshift({ path: q[0].path, amount: q[0].body.amount ?? null, note: q[0].body.note || '', error: e.message, at: Date.now() })
      try { localStorage.setItem(FKEY, JSON.stringify(f.slice(0, 20))) } catch {}
      window.dispatchEvent(new CustomEvent('artgame:dropped', { detail: e.message }))
    }
    const sent = q[0]
    q = load().filter(x => x !== sent); await save(q)   // пока отправляли, могли добавить новое — не затираем
  }
  return q.length
}

window.addEventListener('online', flush)
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && load().length) flush() })   // вернулся в приложение — догружаем
setInterval(() => { if (load().length) flush() }, 15000)  // повтор, если сеть «есть», но запрос не прошёл
