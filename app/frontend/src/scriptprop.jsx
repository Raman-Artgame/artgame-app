import React, { useEffect, useState } from 'react'
import { api } from './api.js'

// Предложения по скриптам (HEAD 30.11 «Почему так коряво и почему это в пульте?»): доработка скрипта от МОП —
// не простынёй в «Обращениях», а карточкой Было / Стало / Почему. HEAD: «Принять в скрипт» (можно поправить «Стало»)
// или «Отклонить» с ответом автору. На Пульте — только строка-счётчик, сам блок — «Ещё → Скрипты».
const dm = s => new Date(s).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })
const ST = { new: 'ждёт HEAD', accepted: 'принято в скрипт', rejected: 'не принято' }

function Prop({ s, codes, head, reload }) {
  const [now, setNow] = useState(s.proposed)
  const [code, setCode] = useState(s.code || '')
  const [no, setNo] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const title = codes.find(c => c.c === (code || s.code))?.s
  const was = s.was || codes.find(c => c.c === code)?.ru || ''
  const go = body => { setBusy(true); setErr(''); api(`/scripts/proposals/${s.id}`, { method: 'POST', body }).then(reload, e => { setErr(e.message); setBusy(false) }) }
  const open = head && s.status === 'new'
  return <div className="sprop">
    <div className="small muted">{s.full_name} · {dm(s.created_at)}{(s.code || title) ? ` · ${s.code || code} ${title || ''}` : ''}
      {s.status !== 'new' && <span className={'tag' + (s.status === 'accepted' ? ' st-approved' : '')}>{ST[s.status]}</span>}</div>
    {open && !s.code && <select value={code} onChange={e => setCode(e.target.value)}>
      <option value="">Какую реплику заменить?</option>{codes.map(c => <option key={c.c} value={c.c}>{c.c} · {c.s}</option>)}</select>}
    {was && <div className="spblk was"><span className="small muted">Было</span><div>{was}</div></div>}
    <div className="spblk now"><span className="small muted">Стало</span>
      {open ? <textarea rows={6} value={now} onChange={e => setNow(e.target.value)} /> : <div>{s.proposed}</div>}</div>
    {s.why && <div className="spblk spwhy"><span className="small muted">Почему</span><div>{s.why}</div></div>}
    {s.answer && <div className="small"><b>HEAD:</b> {s.answer}</div>}
    {open && (no === null ? <div className="dealbtns wrapbtns">
        <button disabled={busy || (!s.code && !code) || now.trim().length < 5} onClick={() => go({ accept: true, code: code || null, now })}>Принять в скрипт</button>
        <button className="ghost" disabled={busy} onClick={() => setNo('')}>Отклонить</button></div>
      : <><textarea rows={2} value={no} onChange={e => setNo(e.target.value)} placeholder="Почему не принимаем (придёт автору в бот)" />
        <div className="dealbtns wrapbtns"><button disabled={busy || no.trim().length < 3} onClick={() => go({ accept: false, answer: no })}>Отклонить</button>
          <button className="ghost mini" onClick={() => setNo(null)}>Отмена</button></div></>)}
    {open && !s.code && !code && <p className="small muted">Выберите реплику — «Стало» заменит её у всех МОП.</p>}
    {err && <p className="small why">{err}</p>}
  </div>
}

export function ScriptProps({ head, tick = 0, onDone }) {
  const [r, setR] = useState(null)
  const [old, setOld] = useState(false)
  const load = () => api('/scripts/proposals').then(setR, () => setR({ items: [], codes: [] }))
  useEffect(() => { load() }, [tick])
  const reload = () => { load(); onDone?.(); window.dispatchEvent(new Event('artgame:pulse')) }
  if (!r) return null
  const fresh = r.items.filter(s => s.status === 'new'), done = r.items.filter(s => s.status !== 'new')
  if (!head && !r.items.length) return null
  return <div className="card sprops">
    <h3>{head ? 'Предложения по скриптам' : 'Мои правки скриптов'}{fresh.length ? ` · ${fresh.length}` : ''}</h3>
    {head && !fresh.length && <p className="small muted">Новых предложений нет. МОП предлагают правку кнопкой «Предложить правку» у реплики в «Учёбе → Скрипты».</p>}
    {(head ? fresh : r.items).map(s => <Prop key={s.id} s={s} codes={r.codes || []} head={head} reload={reload} />)}
    {head && done.length > 0 && <><button className="ghost mini" onClick={() => setOld(!old)}>Решённые · {done.length} {old ? '▴' : '▾'}</button>
      {old && done.map(s => <Prop key={s.id} s={s} codes={r.codes || []} head={false} reload={reload} />)}</>}
  </div>
}

// «Предложить правку» у реплики (МОП, «Учёба → Скрипты»): «Было» — текущий текст, МОП пишет «Стало» и «Почему».
export function ProposeEdit({ it, onSent }) {
  const [open, setOpen] = useState(false)
  const [now, setNow] = useState(it.ru)
  const [why, setWhy] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  if (!open) return <div className="spedit">{msg && <span className="small ok">{msg}</span>}<button className="ghost mini" onClick={() => { setNow(it.ru); setOpen(true); setMsg('') }}>Предложить правку</button></div>
  const send = () => { setBusy(true); api('/scripts/proposals', { method: 'POST', body: { code: it.c, now, why } })
    .then(() => { setOpen(false); setMsg('Отправлено HEAD — ответ придёт в бот'); onSent?.() }, e => setMsg(e.message)).finally(() => setBusy(false)) }
  return <div className="spform">
    <span className="small muted">Стало</span><textarea rows={6} value={now} onChange={e => setNow(e.target.value)} />
    <input value={why} onChange={e => setWhy(e.target.value)} placeholder="Почему так лучше (коротко)" />
    <div className="dealbtns wrapbtns"><button className="mini" disabled={busy || now.trim() === it.ru.trim() || why.trim().length < 3} onClick={send}>Отправить HEAD</button>
      <button className="ghost mini" onClick={() => setOpen(false)}>Отмена</button></div>
    {msg && <p className="small why">{msg}</p>}
  </div>
}
