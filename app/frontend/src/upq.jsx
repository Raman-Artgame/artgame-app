import React, { useEffect, useRef, useState } from 'react'
import { uploadBig } from './objects.jsx'

// Очередь больших загрузок (HEAD 07.12: «в продакшн загружать сразу много видео»): выбрал пачку — файлы идут по одному,
// у каждого полоска и «Повторить»; обрыв связи не рвёт файл (uploadBig докачивает с того же места), ошибка одного не останавливает остальные.
// Используют «Продакшн → Загрузить», «Продакшн» в карточке проекта и «Видео» в галерее объекта.
export const fsize = b => b >= 1e9 ? (b / 1e9).toFixed(2).replace('.', ',') + ' ГБ' : b >= 1e6 ? (b / 1e6).toFixed(1).replace('.', ',') + ' МБ' : Math.ceil(b / 1e3) + ' КБ'
export const isVid = f => (f.type || '').startsWith('video/') || /\.(mp4|mov|m4v|avi|mkv|webm|3gp|hevc)$/i.test(f.name || '')
export const isImg = f => (f.type || '').startsWith('image/') || /\.(jpe?g|png|heic|heif|webp)$/i.test(f.name || '')
const TNAME = { photo: 'Фото', video: 'Видео', reels: 'Рилс' }

let seq = 0
const UP_PARALLEL = 2
// item: { obj, file, type, extra?, after?, err? } — after(файл) после загрузки; — err сразу: файл не подходит (например, не видео)
export function useUpQueue(onFinish) {
  const [q, setQ] = useState([])
  const qr = useRef([]), running = useRef(0), alive = useRef(true)
  useEffect(() => () => { alive.current = false }, [])
  const upd = (id, patch) => { qr.current = qr.current.map(x => x.id === id ? { ...x, ...patch } : x); alive.current && setQ(qr.current) }
  // HEAD 18.12 («загрузка очень медленная»): два файла сразу, а не строго по одному — пока один ждёт ответа сервера
  // (ссылка загрузки, сверка на Диске), второй уже едет в Google; на хорошей сети пачка уходит заметно быстрее.
  const one = async it => {
    upd(it.id, { st: 'run', pct: 0 })
    let shown = 0
    try {
      const f = await uploadBig(it.obj, 'media', it.file, p => { if (p - shown >= 0.01 || p === 1) { shown = p; upd(it.id, { pct: p }) } }, { media_type: it.type, ...(it.extra || {}) })
      if (it.after && f?.id) await it.after(f)   // HEAD: своё сразу в «Продакшн» (утверждение)
      upd(it.id, { st: 'ok', pct: 1 })
    } catch (e) { upd(it.id, { st: 'err', err: e.message || 'не загрузилось' }) }
  }
  const run = () => {
    for (;;) {
      if (running.current >= UP_PARALLEL) return
      const it = qr.current.find(x => x.st === 'wait')
      if (!it) break
      running.current += 1
      upd(it.id, { st: 'run', pct: 0 })   // сразу «run», чтобы второй поток не взял тот же файл
      one(it).finally(() => {
        running.current -= 1
        if (qr.current.some(x => x.st === 'wait')) return run()
        if (!running.current && alive.current && onFinish) onFinish(qr.current)
      })
    }
  }
  const add = items => {
    qr.current = [...qr.current, ...items.map(x => ({ ...x, id: ++seq, st: x.err ? 'err' : 'wait', pct: 0, err: x.err || '', fatal: !!x.err }))]
    setQ(qr.current); run()
  }
  const retry = id => { upd(id, { st: 'wait', err: '' }); run() }
  const drop = id => { qr.current = qr.current.filter(i => i.id !== id); setQ(qr.current) }
  const clear = () => { qr.current = qr.current.filter(x => x.st === 'run' || x.st === 'wait'); setQ(qr.current) }
  const busy = q.some(x => x.st === 'run' || x.st === 'wait')
  return { q, add, retry, drop, clear, busy }
}

// Отказ от выхода, пока идёт загрузка: в Telegram — подтверждение закрытия, в браузере — beforeunload
export function useKeepOpen(busy) {
  useEffect(() => {
    if (!busy) return
    const tg = window.Telegram?.WebApp
    try { tg?.enableClosingConfirmation?.() } catch { /* старый Telegram */ }
    const stop = e => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', stop)
    return () => { window.removeEventListener('beforeunload', stop); try { tg?.disableClosingConfirmation?.() } catch { /* старый Telegram */ } }
  }, [busy])
}

export function UpList({ uq, done = null }) {
  const { q, busy } = uq
  useKeepOpen(busy)
  if (!q.length) return null
  const ok = q.filter(x => x.st === 'ok').length, bad = q.filter(x => x.st === 'err').length
  return <div className="upq">
    <div className="head"><b>{busy ? `Загружаю: ${ok} из ${q.length}` : bad ? `Загружено ${ok} из ${q.length}` : `✓ Загружено: ${ok}`}</b>
      {!busy && done}</div>
    {busy && <p className="small why">Не закрывай приложение и не блокируй экран, пока идёт загрузка. Пропала связь — продолжится сама с того же места.</p>}
    {q.map(x => <div key={x.id} className={'upi ' + x.st}>
      <div className="upn"><b>{x.file.name}</b><span className="small muted">{x.fatal ? '' : (TNAME[x.type] || '') + ' · '}{fsize(x.file.size)}</span></div>
      <span className="ups">{x.st === 'ok' ? '✓' : x.st === 'run' ? Math.round(x.pct * 100) + '%' : x.st === 'wait' ? 'ждёт' : '✕'}</span>
      {(x.st === 'run' || x.st === 'ok') && <div className="bar"><i style={{ width: Math.round(x.pct * 100) + '%' }} /></div>}
      {x.st === 'err' && <div className="uperr"><span className="small why">Не загрузилось: {x.err}</span>
        {!x.fatal && <button className="mini" onClick={() => uq.retry(x.id)}>Повторить</button>}
        <button className="ghost mini" onClick={() => uq.drop(x.id)}>Убрать</button></div>}
    </div>)}
  </div>
}
