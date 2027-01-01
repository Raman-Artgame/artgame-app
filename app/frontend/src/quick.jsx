import React, { useEffect, useRef, useState } from 'react'
import { api } from './api.js'

// Быстрая проверка HEAD (27.12): сначала пачка без вопросов — одна оценка и одна кнопка, потом остальное по одному на экран:
// нажал звезду — утверждено, сразу следующая. Решение уходит на сервер через UNDO_MS — за это время его можно вернуть;
// закрыл экран или свернул приложение — уходит сразу.
const UNDO_MS = 5000
const money = n => Number(n).toLocaleString('ru-RU') + ' ₸'
const LOW = ['Мало сделано за день', 'Качество слабое', 'Отчёт неполный']
const WHY = {
  shifts: ['Время не то', 'Площадь не сходится', 'Фото не от этой смены', 'Нет отчёта о работе'],
  expenses: ['Сумма не сходится с чеком', 'Чек не читается', 'Повтор', 'Не рабочий расход'],
  appeals: ['Не подтверждается', 'Уже внесено', 'Мало данных'],
}
export const QT = { shifts: 'Смены', appeals: 'Правки', pays: 'Оплаты клиентов', expenses: 'Расходы' }
const byOne = { shifts: 'по одной', appeals: 'по одной', pays: 'сверить', expenses: 'по одному' }

// Строки разделов: сколько уйдёт пачкой, сколько смотреть
export function QuickHome({ q, start, prod, onProd }) {
  const list = Object.keys(QT).filter(k => q[k] && q[k].pack.length + q[k].look.length)
  if (!list.length && !prod) return null
  return <div className="card qhome"><h2>Быстрая проверка</h2>
    {list.map(k => <button key={k} className="qrow" onClick={() => start(k)}><b>{QT[k]}</b>
      <span>{q[k].pack.length > 0 && <i className="ok">{q[k].pack.length} пачкой</i>}{q[k].look.length > 0 && <i className="why">{q[k].look.length} {byOne[k]}</i>}</span><em aria-hidden="true">›</em></button>)}
    {prod > 0 && <button className="qrow" onClick={onProd}><b>В Продакшн</b><span><i className="ok">лучшее отмечено</i><i className="why">ждут: {prod}</i></span><em aria-hidden="true">›</em></button>}
  </div>
}

function Stars({ from = 1, cur, pick }) {
  return <div className="qstars" role="group" aria-label="Оценка">{[1, 2, 3, 4, 5].filter(n => n >= from).map(n =>
    <button key={n} className={n <= cur ? 'on' : ''} aria-label={`${n} из 5`} onClick={() => pick(n)}>★<small>{n}</small></button>)}</div>
}

function Reasons({ title, list, ok, back }) {
  const [t, setT] = useState('')
  return <><b>{title}</b>
    <div className="qwhys">{list.map(x => <button key={x} className="ghost" onClick={() => ok(x)}>{x}</button>)}</div>
    <div className="qown"><input value={t} onChange={e => setT(e.target.value)} placeholder="Своими словами" aria-label="Своя причина" /><button className="mini" disabled={!t.trim()} onClick={() => ok(t.trim())}>Готово</button></div>
    <button className="ghost" onClick={back}>Назад</button></>
}

// kind — раздел; q — {pack, look} из живого списка; name(x) — подпись; body(x) — содержимое экрана; next — {k, n} следующий раздел
export function Quick({ kind, q, all, name, body, role, reload, onClose, next, start }) {
  const [s, set] = useState(() => ({ pack: q.pack.map(x => x.id), look: q.look.map(x => x.id), off: [], stars: 0, at: 0, ok: 0, no: 0, later: 0 }))
  const [mode, setMode] = useState('')     // 'low' — почему 1–2★, 'no' — почему отказ
  const [low, setLow] = useState(0)
  const [toast, setToast] = useState(null) // { t, undo } | { t, err }
  const wait = useRef(null)                // решение, которое ещё можно вернуть
  const alive = useRef(true)
  const first = useRef(new Map([...q.pack, ...q.look].map(x => [x.id, x])))   // запись, как была при открытии
  const get = id => all.find(x => x.id === id) || first.current.get(id)

  const flush = (keepalive = false) => {
    const w = wait.current
    if (!w) return Promise.resolve()
    wait.current = null
    clearTimeout(w.tm)
    if (alive.current) setToast(t => t?.id === w.id ? { ...t, undo: null } : t)   // уже ушло — вернуть нельзя
    return api(w.path, { method: 'POST', body: w.body, keepalive }).then(r => {
      if (alive.current && w.after) w.after(r)
      else if (alive.current) setToast(t => t?.id === w.id ? null : t)
    }, e => { if (alive.current) setToast({ t: `Не сохранилось: ${w.name}. ${e.message}`, err: true }); else alert(`Не сохранилось: ${w.name}. ${e.message}`) })
  }
  useEffect(() => {
    alive.current = true
    const hide = () => document.visibilityState === 'hidden' && flush(true)
    const bye = () => flush(true)
    document.addEventListener('visibilitychange', hide)
    window.addEventListener('pagehide', bye)
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { alive.current = false; document.removeEventListener('visibilitychange', hide); window.removeEventListener('pagehide', bye); document.body.style.overflow = prev; flush(true) }
  }, [])
  const act = (nm, text, path, reqBody, to, after) => {
    flush()
    const id = Math.random(), prev = s
    wait.current = { id, path, body: reqBody, name: nm, after, tm: setTimeout(() => flush(), UNDO_MS) }
    setToast({ id, t: text, undo: () => { clearTimeout(wait.current?.tm); wait.current = null; setToast(null); setMode(''); set(prev) } })
    setMode(''); setLow(0)
    set({ ...s, ...to })
  }
  const close = async (then) => { await flush(); await reload(); then ? then() : onClose() }

  const n = x => name(x)
  const inPack = s.pack.filter(id => !s.off.includes(id))
  const phase = s.pack.length ? 'pack' : s.at < s.look.length ? 'look' : 'end'
  const x = phase === 'look' ? get(s.look[s.at]) : null
  useEffect(() => {   // следующая смена открывается сразу: её фото уже скачаны
    const y = phase !== 'end' && get(s.look[phase === 'pack' ? 0 : s.at + 1])
    if (y) for (const u of [y.photo_before_full, y.photo_after_full]) if (u) new Image().src = u
  }, [s.at, phase])

  // ---------- пачка ----------
  const needStars = kind === 'shifts' && inPack.some(id => get(id).need_stars)
  const noStars = kind === 'shifts' && inPack.some(id => !get(id).cur_at)
  const sum = kind === 'expenses' ? s.pack.reduce((a, id) => a + +get(id).amount, 0) : 0
  const sendPack = () => kind === 'shifts'
    ? act('пачка смен', `Утверждено: ${inPack.length}`, '/review/shifts/pack', { ids: inPack, ...(s.stars ? { stars: s.stars } : {}) },
      { pack: [], off: [], look: [...s.off, ...s.look], ok: s.ok + inPack.length },
      r => r.left > 0 ? setToast({ t: `${r.left} из пачки изменились, пока ты смотрел, и остались на проверке`, err: true }) : setToast(t => t?.undo ? null : t))
    : act('пачка расходов', `Утверждено: ${s.pack.length}`, '/review/expenses/bulk', undefined, { pack: [], ok: s.ok + s.pack.length })
  const skipPack = () => { flush(); setToast(null); set({ ...s, pack: [], off: [], look: [...s.pack, ...s.look] }) }

  // ---------- по одной ----------
  const canStar = x && !x.cur_at && (kind === 'shifts' || (kind === 'appeals' && x.kind === 'shift_late'))
  const decide = (approve, d = {}) => {
    const path = kind === 'shifts' ? `/shift/${x.id}/review` : kind === 'expenses' ? `/expense/${x.id}/review` : kind === 'appeals' ? `/appeals/${x.id}/decide` : `/fin/ledger/${x.id}/${approve ? 'check' : 'cancel'}`
    const b = kind === 'pays' ? undefined : { approve, ...d, ...(approve && role?.(x) ? { role: role(x) } : {}) }
    act(n(x), `${n(x)}: ${approve ? (d.stars ? `${d.stars}★, ` : '') + (kind === 'pays' ? 'сверено' : 'утверждено') : kind === 'pays' ? 'отменено' : 'отклонено'}`, path, b,
      { at: s.at + 1, ok: s.ok + (approve ? 1 : 0), no: s.no + (approve ? 0 : 1) })
  }
  const star = k => { if (k <= 2) { setLow(k); setMode('low') } else decide(true, { stars: k }) }
  const later = () => { flush(); setToast(null); setMode(''); set({ ...s, at: s.at + 1, later: s.later + 1 }) }

  return <div className="quick" role="dialog" aria-modal="true" aria-label="Быстрая проверка">
    {toast && <div className={'qtoast' + (toast.err ? ' err' : '')} role="status"><span>{toast.t}</span>
      <button onClick={toast.undo || (() => setToast(null))}>{toast.undo ? 'Вернуть' : 'Понятно'}</button></div>}
    <header><button className="ghost" aria-label="Закрыть" onClick={() => close()}>✕</button>
      <b>{phase === 'pack' ? `${QT[kind]} без вопросов` : phase === 'look' ? n(x) : 'Готово'}</b>
      <span className="muted">{phase === 'pack' ? (kind === 'shifts' ? `${inPack.length} из ${s.pack.length}` : s.pack.length) : phase === 'look' ? `${s.at + 1} из ${s.look.length}` : ''}</span></header>
    {phase === 'look' && <div className="qbar"><i style={{ width: `${s.at / s.look.length * 100}%` }} /></div>}

    {phase === 'pack' && <><main>
      <p className="small muted">{kind === 'shifts' ? 'К фото вопросов нет. Мелкие пометки — жёлтым. Нажми на смену, чтобы убрать её из пачки и посмотреть отдельно.' : 'Бот проверил чек: сумма и дата сошлись.'}</p>
      {kind === 'shifts' ? <div className="qgrid">{s.pack.map(id => {
        const y = get(id), on = !s.off.includes(id), pic = y.photo_after_url || y.photo_before_url || y.photos?.[0]?.url
        return <button key={id} className="qtile" aria-pressed={on} onClick={() => set({ ...s, off: on ? [...s.off, id] : s.off.filter(v => v !== id) })}>
          {pic ? <img src={pic} alt="" /> : <div className="nopic">{y.kind === 'road' ? 'Дорога' : 'Без фото'}</div>}<span className="qtick" aria-hidden="true">✓</span>
          <div><b>{y.person_name}</b><span>{y.object_title}</span><span className="muted">{facts(y)}</span>
            {y.cur_stars ? <span className="stars">{'★'.repeat(y.cur_stars)} куратор</span> : null}
            {y.quick?.notes?.length > 0 && <span className="why">{y.quick.notes.join(' · ')}</span>}</div></button>
      })}</div> : <div className="qlist">{s.pack.map(id => { const y = get(id); return <div key={id}><div><b>{y.person_name}</b><span className="muted small">{[y.object_title, y.note].filter(Boolean).join(' · ')}</span></div><b>{money(y.amount)}</b></div> })}</div>}
    </main><footer>
      {noStars && <><div className="small muted">Оценка всем в пачке{inPack.some(id => get(id).cur_at) ? ', кроме оценённых куратором' : ''}{needStars ? '' : ' — по желанию'}</div>
        <Stars from={3} cur={s.stars} pick={k => set({ ...s, stars: k === s.stars ? 0 : k })} /></>}
      {kind === 'shifts' && !inPack.length ? <button onClick={skipPack}>Смотреть все по одной</button>
        : <button disabled={needStars && !s.stars} onClick={sendPack}>{needStars && !s.stars ? 'Поставь оценку' : kind === 'shifts' ? `Утвердить ${inPack.length}${noStars && s.stars ? ` · ${s.stars}★` : ''}` : `Утвердить ${s.pack.length} на ${money(sum)}`}</button>}
    </footer></>}

    {phase === 'look' && <><main key={x.id}>{body(x)}</main><footer>
      {mode === 'no' ? (kind === 'pays' ? <><b>Отменить оплату?</b><p className="small muted">Она останется в журнале зачёркнутой, «Поступило» в сделке уменьшится.</p>
        <div className="qtwo"><button onClick={() => decide(false)}>Да, отменить</button><button className="ghost" onClick={() => setMode('')}>Назад</button></div></>
        : <Reasons title="Почему отклоняем?" list={WHY[kind]} ok={reason => decide(false, { reason })} back={() => setMode('')} />)
        : mode === 'low' ? <Reasons title={`${low}★ — что не так?`} list={LOW} ok={note => decide(true, { stars: low, note })} back={() => { setMode(''); setLow(0) }} />
          : <>{canStar && <><div className="small muted">Нажал звезду — утвердил, сразу следующая</div><Stars cur={0} pick={star} /></>}
            {!(canStar && x.need_stars) && <button className={canStar ? 'ghost' : ''} onClick={() => decide(true)}>{canStar ? 'Утвердить без оценки' : kind === 'pays' ? '✓ Деньги пришли' : '✓ Утвердить'}</button>}
            <div className="qtwo"><button className="ghost" onClick={() => setMode('no')}>{kind === 'pays' ? 'Ошибка' : 'Отклонить'}</button><button className="ghost" onClick={later}>Потом</button></div></>}
    </footer></>}

    {phase === 'end' && <><main><div className="qsum"><div><b className="ok">{s.ok}</b>{kind === 'pays' ? 'сверено' : 'утверждено'}</div><div><b>{s.no}</b>{kind === 'pays' ? 'отменено' : 'отклонено'}</div></div>
      {s.later > 0 && <p>Отложено: {s.later}. Останется в списке.</p>}</main>
      <footer>{next && <button onClick={() => close(() => start(next.k))}>Дальше: {QT[next.k]} · {next.n}</button>}
        <button className={next ? 'ghost' : ''} onClick={() => close()}>Закрыть</button></footer></>}
  </div>
}

const num = v => String(+(+v).toFixed(1)).replace('.', ',')
const facts = y => [new Date(y.started_at).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }),
  y.ended_at && `${num((new Date(y.ended_at) - new Date(y.started_at)) / 36e5)} ч`, y.area_m2 && `${num(y.area_m2)} м²`, y.kpd != null && `КПД ${Math.round(y.kpd > 3 ? y.kpd : y.kpd * 100)}%`].filter(Boolean).join(' · ')
