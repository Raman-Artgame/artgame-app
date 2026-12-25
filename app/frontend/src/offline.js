// Работа без сети (HEAD 04.12 «планшет отдела продаж: КП и всё нужное — офлайн»).
// sw.js держит копию приложения и последних ответов сервера. Здесь — регистрация и «Скачать для работы без сети»:
// заранее кладём на планшет место МОП целиком (Расчёт, КП, Документы, Скрипты, «Клиентам»), цены из «Значений»,
// каталоги PDF. Когда сеть вернулась — набор обновляется сам (не чаще раза в час).
import { useEffect, useState } from 'react'
import { api, webToken, inTelegram } from './api.js'

const KEY = 'artgame.offline.v1'
export const packInfo = () => { try { return JSON.parse(localStorage.getItem(KEY) || 'null') } catch { return null } }
const savePack = x => { try { localStorage.setItem(KEY, JSON.stringify(x)); window.dispatchEvent(new Event('artgame:pack')) } catch { /* без памяти */ } }

export function registerSW() {
  if (!('serviceWorker' in navigator) || !import.meta.env.PROD) return
  addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(() => {}))
  // выход из приложения — копию данных с планшета убираем
  addEventListener('artgame:logout', () => {
    navigator.serviceWorker.controller?.postMessage({ type: 'artgame:clear' })
    try { localStorage.removeItem(KEY) } catch { /* */ }
  })
  // сеть вернулась — набор обновляется сам (цены, файлы, каталоги), если ему больше часа
  addEventListener('online', () => {
    const p = packInfo()
    if (p && Date.now() - p.at > 3600e3) setTimeout(() => api('/places').then(l => downloadPack(l)).catch(() => {}), 3000)
  })
}

export function useOnline() {
  const [on, setOn] = useState(navigator.onLine !== false)
  useEffect(() => {
    const a = () => setOn(true), b = () => setOn(false)
    addEventListener('online', a); addEventListener('offline', b)
    return () => { removeEventListener('online', a); removeEventListener('offline', b) }
  }, [])
  return on
}

export function usePack() {
  const [p, setP] = useState(packInfo)
  useEffect(() => { const on = () => setP(packInfo()); addEventListener('artgame:pack', on); return () => removeEventListener('artgame:pack', on) }, [])
  return p
}

const auth = () => {
  const d = window.Telegram?.WebApp?.initData
  return d ? { 'X-Telegram-Init-Data': d } : webToken() ? { Authorization: `Bearer ${webToken()}` } : {}
}
const get = (u, extra = {}) => fetch(u, { headers: { ...auth(), 'X-AG-Refresh': '1', ...extra } }).then(r => { if (!r.ok) throw new Error(r.status); return r })

// Открыть место в невидимом окне: страница сама подтянет свои библиотеки PDF, шрифты и картинки — sw.js их запомнит.
function warmFrame(url) {
  return new Promise(ok => {
    const f = document.createElement('iframe')
    f.style.cssText = 'position:fixed;left:-9999px;top:0;width:1024px;height:800px;opacity:0;pointer-events:none'
    f.setAttribute('aria-hidden', 'true'); f.tabIndex = -1
    const done = () => { setTimeout(() => { f.remove(); ok() }, 4000) }
    f.onload = done; setTimeout(done, 20000)
    f.src = url; document.body.appendChild(f)
  })
}

// places — из /places (url вида /api/p/mop/<ссылка>/index.html); onStep(сделано, всего, что)
export async function downloadPack(places, onStep = () => {}) {
  if (!navigator.serviceWorker?.controller) {
    if ('serviceWorker' in navigator && import.meta.env.PROD) await navigator.serviceWorker.ready
    if (!navigator.serviceWorker?.controller) throw new Error(inTelegram()
      ? 'В Telegram без сети приложение не откроется. На планшете откройте ARTGAME в браузере и добавьте на экран «Домой».'
      : 'Обновите страницу один раз и нажмите снова.')
  }
  try { await navigator.storage?.persist?.() } catch { /* не дали — копия всё равно есть */ }
  const jobs = [], fail = []
  const job = (what, f, opt) => jobs.push([what, f, opt])   // opt — не страшно, если не скачалось (у роли нет такого раздела)
  for (const u of ['/api/me', '/api/places', '/api/catalogs']) job('данные', () => get(u))
  for (const u of ['/api/work/dict', '/api/bx/scripts', '/api/bx/deals']) job('данные', () => get(u), true)
  const mop = places.find(p => p.code === 'mop')
  let prices = null
  if (mop) {
    const base = mop.url.replace(/\/index\.html$/, '')
    job('цены из «Значений»', async () => { const r = await (await get(base + '/_db/config/values')).json(); prices = r?.data?._updated || null })
    for (const s of ['/api/p/_shim.js', '/api/p/_bx.js', '/api/p/_kp.js']) job('страница КП', () => get(s))
    job('Расчёт и КП', () => warmFrame(mop.url + '?mode=tools&dark=1#kp'))
    const list = await (await get(base + '/_list')).json().catch(() => ({ files: [] }))
    for (const f of list.files || []) job('файлы «Клиентам»', () => get(`${base}/${f.split('/').map(encodeURIComponent).join('/')}`))
  }
  const cats = await (await get('/api/catalogs')).json().catch(() => ({ rows: [] }))
  for (const c of (cats.rows || []).filter(r => r.status !== 'rework' && !r.hidden)) job('каталоги', () => get(`/api/catalogs/${c.id}/pdf`))
  job('просмотр PDF', () => import('./pdfview.jsx').then(m => fetch(m.WORKER)))
  let n = 0
  const run = async () => {
    while (jobs.length) {
      const [what, f, opt] = jobs.shift()
      try { await f() } catch (e) { if (!opt) fail.push(what) }
      onStep(++n, n + jobs.length, what)
    }
  }
  const total = jobs.length
  onStep(0, total, '')
  await Promise.all([run(), run(), run()])
  const info = { at: Date.now(), files: total - fail.length, failed: [...new Set(fail)], prices: prices || packInfo()?.prices || null }
  savePack(info)
  return info
}

export const fmtWhen = t => {
  if (!t) return ''
  const d = new Date(t)
  return `${String(d.getDate()).padStart(2, '0')}.${String(d.getMonth() + 1).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}
