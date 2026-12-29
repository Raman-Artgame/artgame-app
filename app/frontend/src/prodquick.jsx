import React, { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Viewer } from './objects.jsx'

// Разбор «В Продакшн» (HEAD 29.12: «утверждение продакшн опять не удобно»): проект на экран, лучшее и выбор куратора уже отмечены.
// Касание снимает или ставит галочку, лупа открывает крупно. Одна кнопка: отмеченное — в «Продакшн», остальное — в отчёты, сразу следующий.
// Решение уходит через UNDO_MS — за это время его можно вернуть; закрыл экран или свернул приложение — уходит сразу.
const UNDO_MS = 5000
const files = n => `${n} ${n % 10 === 1 && n % 100 !== 11 ? 'файл' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'файла' : 'файлов'}`

function Tile({ x, on, toggle, zoom }) {
  const [bad, setBad] = useState(false)
  const src = x.thumb || x.poster, video = x.media_type !== 'photo'
  const cur = (x.review_note || '').startsWith('Выбрал(а) куратор ')
  return <div className="pqtile"><button className="qtile" aria-pressed={on} onClick={toggle} aria-label={(on ? 'Отмечено: ' : 'Не отмечено: ') + x.name}>
    {src && !bad ? <img src={src} alt="" onError={() => setBad(true)} /> : <div className="nopic">{video ? '▶ Видео' : 'Нет превью'}</div>}
    <span className="qtick" aria-hidden="true">✓</span>
    {(x.doubt || cur || video) && <div>{video && <span>Видео</span>}{cur && <span className="muted">выбрал куратор</span>}{x.doubt && <span className="why">{x.doubt}</span>}</div>}</button>
    <button className="pqzoom" onClick={zoom} aria-label={(video ? 'Смотреть ' : 'Крупно ') + x.name}>{video ? '▶' : '⤢'}</button></div>
}

export function ProdQuick({ plan, onClose }) {
  const [at, setAt] = useState(0)
  const [on, setOn] = useState(() => new Set(plan.flatMap(o => o.items.filter(x => x.pick).map(x => x.id))))
  const [sum, setSum] = useState({ ok: 0, keep: 0, later: 0 })
  const [open, setOpen] = useState(null)
  const [toast, setToast] = useState(null)   // { t, undo } | { t, err }
  const wait = useRef(null), alive = useRef(true), main = useRef(null)
  const flush = (keepalive = false) => {
    const w = wait.current
    if (!w) return Promise.resolve()
    wait.current = null
    clearTimeout(w.tm)
    if (alive.current) setToast(t => t?.id === w.id ? null : t)   // уже ушло — вернуть можно на экране «В Продакшн»
    return api('/media/best/take', { method: 'POST', body: w.body, keepalive }).catch(e => {
      const t = `Не сохранилось: №${w.o.id} ${w.o.title}. ${e.message}. Проект остался в списке.`
      if (alive.current) setToast({ t, err: true }); else alert(t)
    })
  }
  useEffect(() => {
    alive.current = true
    const hide = () => document.visibilityState === 'hidden' && flush(true), bye = () => flush(true)
    document.addEventListener('visibilitychange', hide)
    window.addEventListener('pagehide', bye)
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { alive.current = false; document.removeEventListener('visibilitychange', hide); window.removeEventListener('pagehide', bye); document.body.style.overflow = prev; flush(true) }
  }, [])
  useEffect(() => {
    if (main.current) main.current.scrollTop = 0
    for (const x of plan[at + 1]?.items || []) if (x.thumb || x.poster) new Image().src = x.thumb || x.poster   // следующий проект — сразу с картинками
  }, [at])
  const o = plan[at]
  const ok = o ? o.items.filter(x => on.has(x.id)) : []
  const flip = id => setOn(s => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n })
  const all = v => setOn(s => { const n = new Set(s); o.items.forEach(x => v ? n.add(x.id) : n.delete(x.id)); return n })
  const send = () => {
    flush()
    const id = Math.random(), was = sum, keep = o.items.filter(x => !on.has(x.id))
    wait.current = { id, o, body: { ok: ok.map(x => x.id), keep: keep.map(x => x.id) }, tm: setTimeout(() => flush(), UNDO_MS) }
    setToast({ id, t: `№${o.id}: ${ok.length ? `в «Продакшн» ${files(ok.length)}` : 'всё в отчётах'}`, undo: () => { clearTimeout(wait.current?.tm); wait.current = null; setToast(null); setSum(was); setAt(at) } })
    setSum({ ...sum, ok: sum.ok + ok.length, keep: sum.keep + keep.length })
    setAt(at + 1)
  }
  const later = () => { flush(); setSum({ ...sum, later: sum.later + 1 }); setAt(at + 1) }
  const close = async () => { await flush(); onClose() }
  return <div className="quick" role="dialog" aria-modal="true" aria-label="Разбор «В Продакшн»">
    {toast && <div className={'qtoast' + (toast.err ? ' err' : '')} role="status"><span>{toast.t}</span>
      <button onClick={toast.undo || (() => setToast(null))}>{toast.undo ? 'Вернуть' : 'Понятно'}</button></div>}
    <header><button className="ghost" aria-label="Закрыть" onClick={close}>✕</button><b>{o ? `№${o.id} ${o.title}` : 'Готово'}</b>
      <span className="muted">{o ? `${at + 1} из ${plan.length}` : ''}</span></header>
    <div className="qbar"><i style={{ width: `${at / plan.length * 100}%` }} /></div>
    {o ? <><main ref={main} key={o.id}>
      <div className="pqhint"><p className="small muted">С галочкой уйдёт в «Продакшн», остальное останется в отчётах.</p>
        {o.items.length > 2 && <button className="ghost mini" onClick={() => all(ok.length < o.items.length)}>{ok.length < o.items.length ? 'Отметить все' : 'Снять все'}</button>}</div>
      <div className="qgrid">{o.items.map(x => <Tile key={x.id} x={x} on={on.has(x.id)} toggle={() => flip(x.id)} zoom={() => setOpen(x)} />)}</div>
    </main><footer>
      <button onClick={send}>{ok.length ? `В «Продакшн» · ${ok.length} из ${o.items.length}` : 'Оставить всё в отчётах'}</button>
      <button className="ghost" onClick={later}>Потом</button></footer>
      <Viewer f={open} onClose={() => setOpen(null)} list={o.items.length > 1 ? o.items : null} onNav={setOpen}
        extra={open && <button className={on.has(open.id) ? 'ghost' : ''} onClick={() => flip(open.id)}>{on.has(open.id) ? '✓ Отмечено, снять' : 'Отметить в «Продакшн»'}</button>} /></>
      : <><main><div className="qsum"><div><b className="ok">{sum.ok}</b>в «Продакшн»</div><div><b>{sum.keep}</b>в отчётах</div></div>
        {sum.later > 0 && <p>Отложено проектов: {sum.later}. Останутся в списке.</p>}
        {sum.ok > 0 && <p className="small muted">Копии на Диск делает сервер, экран можно закрыть. Передумал: «Что ушло за неделю» → «Вернуть».</p>}</main>
        <footer><button onClick={close}>Закрыть</button></footer></>}
  </div>
}
