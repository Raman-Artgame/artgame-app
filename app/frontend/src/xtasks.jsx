import React, { useEffect, useRef, useState } from 'react'
import { api, uuid } from './api.js'
import { FbFiles, toAtt } from './feedback.jsx'

// «Доп. задания от HEAD» (HEAD 05.12, пока только Глебу): сам описал → HEAD поставил сумму → «Готово» с фото →
// HEAD «Принять» → сумма в зарплату месяца принятия. Койны игры — позже.
const MAX = 5
let NAME = 'Задачи от HEAD'   // имя приходит с сервера (xtasks.py NAME → /me xt_name); здесь — запасное
export const setXtName = n => { if (n) NAME = n }
export const xtName = () => NAME
const money = x => Math.round(+x).toLocaleString('ru-RU') + ' ₸'
const dm = s => s ? new Date(s.length === 10 ? s + 'T12:00' : s).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }) : ''
const TONE = { proposed: 'st-submitted', work: '', done: 'st-submitted', accepted: 'st-approved', rejected: 'st-rejected' }

export function Files({ att, setAtt, label }) {
  const inp = useRef(null)
  const [err, setErr] = useState('')
  const pick = async list => {
    setErr(''); const add = []
    for (const f of [...list].slice(0, MAX - att.length)) { try { add.push(await toAtt(f)) } catch (e) { setErr(e.message) } }
    setAtt(a => [...a, ...add].slice(0, MAX))
  }
  return <div>
    {att.length > 0 && <div className="fbfiles">{att.map((a, i) => <span key={i} className="fbatt">
      {a.img ? <img src={a.data} alt={a.name} /> : <span className="dmfic">{a.name}</span>}
      <button className="ghost mini" aria-label="Убрать" onClick={() => setAtt(att.filter((_, j) => j !== i))}>✕</button></span>)}</div>}
    <input ref={inp} type="file" accept="image/*,application/pdf" multiple hidden onChange={e => { pick(e.target.files); e.target.value = '' }} />
    {att.length < MAX && <button className="ghost dmclip" onClick={() => inp.current?.click()}>📎 {label}</button>}
    {err && <p className="small why">{err}</p>}
  </div>
}

function Item({ x, children }) {
  return <div className="xtask">
    <div className="row"><b>{x.title}</b><span className={'tag ' + (TONE[x.status] || '')}>{x.status_title}</span></div>
    <div className="small muted">{[x.full_name, x.due && `срок ${dm(x.due)}`, x.amount != null && money(x.amount), x.pay_ym && `в зарплату за ${new Date(x.pay_ym + '-15').toLocaleDateString('ru-RU', { month: 'long', year: 'numeric' }).replace(' г.', '')}`].filter(Boolean).join(' · ')}</div>
    {x.descr && <p className="small">{x.descr}</p>}
    <FbFiles files={x.files} />
    {x.done_note && <p className="small"><b>Сделано:</b> {x.done_note}</p>}
    <FbFiles files={x.done_files} />
    {x.head_note && <p className="small paynote">HEAD: {x.head_note}</p>}
    {children}
  </div>
}

// Сотрудник: свой раздел в меню (HEAD 22.12: «не в кабинете, а отдельным блоком — такая история возможно будет ещё и у других»)
export function MyXTasks() {
  const [d, setD] = useState(null)
  const [open, setOpen] = useState(false)
  const [v, set] = useState({ title: '', descr: '', due: '' })
  const [att, setAtt] = useState([])
  const [uid, setUid] = useState(uuid)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [doneId, setDoneId] = useState(null)
  const [note, setNote] = useState('')
  const [datt, setDatt] = useState([])
  const load = () => api('/xtasks/my').then(setD, () => setD({ on: false, items: [] }))
  useEffect(() => { load() }, [])
  if (!d) return <div className="card muted">Загрузка…</div>
  const files = a => a.map(x => ({ name: x.name, data: x.data }))
  const send = () => { setBusy(true); setMsg('')
    api('/xtasks', { method: 'POST', body: { title: v.title.trim(), descr: v.descr.trim() || null, due: v.due || null, client_uid: uid, files: files(att) } })
      .then(() => { set({ title: '', descr: '', due: '' }); setAtt([]); setUid(uuid()); setOpen(false); setMsg('Отправлено HEAD. Он поставит сумму — придёт в бот.'); load() }, e => setMsg(e.message))
      .finally(() => setBusy(false)) }
  const done = id => { setBusy(true); setMsg('')
    api(`/xtasks/${id}/done`, { method: 'POST', body: { note: note.trim(), files: files(datt) } })
      .then(() => { setDoneId(null); setNote(''); setDatt([]); setMsg('Отправлено HEAD на приёмку.'); load() }, e => setMsg(e.message))
      .finally(() => setBusy(false)) }
  return <div className="card xtasks">
    <div className="head"><div><h3>{NAME}</h3><p className="small muted">HEAD попросил что-то сверх основной работы — опиши задачу и отправь. HEAD утвердит и поставит сумму. Сделаешь — нажми «Готово»; когда HEAD примет, сумма добавится в зарплату этого месяца.</p></div>
      {d.on && !open && <button className="mini" onClick={() => setOpen(true)}>+ Новая задача</button>}</div>
    {open && <div className="xform">
      <input value={v.title} onChange={e => set({ ...v, title: e.target.value })} placeholder="Что сделать (коротко)" maxLength={200} />
      <textarea rows="3" value={v.descr} onChange={e => set({ ...v, descr: e.target.value })} placeholder="Описание: как объяснил HEAD, что получится в итоге" />
      <label className="small muted">Срок <input type="date" value={v.due} onChange={e => set({ ...v, due: e.target.value })} /></label>
      <Files att={att} setAtt={setAtt} label="Фото или файл" />
      <div className="pair"><button disabled={busy || v.title.trim().length < 3} onClick={send}>{busy ? 'Отправляю…' : 'Отправить HEAD'}</button>
        <button className="ghost" onClick={() => setOpen(false)}>Отмена</button></div></div>}
    {msg && <p className="small">{msg}</p>}
    {!d.items.length && !open && <p className="small muted">Задач пока нет.</p>}
    {d.items.map(x => <Item key={x.id} x={x}>
      {x.status === 'proposed' && <a className="small" onClick={() => api(`/xtasks/${x.id}/cancel`, { method: 'POST' }).then(load, e => setMsg(e.message))}>отменить</a>}
      {x.status === 'work' && (doneId === x.id ? <div className="xform">
        <textarea rows="2" value={note} onChange={e => setNote(e.target.value)} placeholder="Что сделано" />
        <Files att={datt} setAtt={setDatt} label="Фото результата" />
        <div className="pair"><button disabled={busy || note.trim().length < 3} onClick={() => done(x.id)}>Отправить на приёмку</button>
          <button className="ghost" onClick={() => setDoneId(null)}>Отмена</button></div></div>
        : <button className="mini" onClick={() => { setDoneId(x.id); setNote(''); setDatt([]) }}>Готово</button>)}
    </Item>)}
  </div>
}

// HEAD: на Пульте — что ждёт суммы и приёмки; «+ Дать задание» — тем, у кого включено в «Команде»
export function HeadXTasks() {
  const [d, setD] = useState(null)
  const [people, setPeople] = useState([])
  const [amt, setAmt] = useState({})
  const [note, setNote] = useState({})
  const [msg, setMsg] = useState('')
  const [give, setGive] = useState(null)
  const load = () => api('/xtasks').then(setD, () => setD({ items: [] }))
  useEffect(() => { load(); api('/people').then(l => setPeople(l.filter(p => p.extra_tasks && p.status === 'active')), () => {}) }, [])
  if (!d || (!d.items.length && !people.length)) return null
  const act = (id, action) => { setMsg('')
    api(`/xtasks/${id}/decide`, { method: 'POST', body: { action, amount: +amt[id] || null, note: (note[id] || '').trim() || null } }).then(() => { load(); window.dispatchEvent(new Event('artgame:pulse')) }, e => setMsg(e.message)) }
  const giveSend = () => api('/xtasks', { method: 'POST', body: { client_uid: uuid(), person_id: +give.person_id, title: give.title.trim(), descr: give.descr.trim() || null,
    due: give.due || null, amount: +give.amount } }).then(() => { setGive(null); load() }, e => setMsg(e.message))
  return <div className="card xtasks">
    <div className="head"><div><h3>{NAME} {d.items.length > 0 && <span className="tag st-rejected">{d.items.filter(x => x.status !== 'work').length}</span>}</h3>
      <p className="small muted">Поставь сумму — человек делает — прими. Сумма идёт в зарплату месяца, когда принял.</p></div>
      {people.length > 0 && !give && <button className="mini ghost" onClick={() => setGive({ person_id: people[0].id, title: '', descr: '', due: '', amount: '' })}>+ Дать задание</button>}</div>
    {give && <div className="xform">
      <select value={give.person_id} onChange={e => setGive({ ...give, person_id: e.target.value })}>{people.map(p => <option key={p.id} value={p.id}>{p.full_name}</option>)}</select>
      <input value={give.title} onChange={e => setGive({ ...give, title: e.target.value })} placeholder="Что сделать" />
      <textarea rows="2" value={give.descr} onChange={e => setGive({ ...give, descr: e.target.value })} placeholder="Описание" />
      <div className="pair"><input type="date" value={give.due} onChange={e => setGive({ ...give, due: e.target.value })} />
        <input type="number" inputMode="numeric" value={give.amount} onChange={e => setGive({ ...give, amount: e.target.value })} placeholder="Сумма, ₸" /></div>
      <div className="pair"><button disabled={give.title.trim().length < 3 || !(+give.amount > 0)} onClick={giveSend}>Дать задание</button>
        <button className="ghost" onClick={() => setGive(null)}>Отмена</button></div></div>}
    {msg && <p className="small why">{msg}</p>}
    {d.items.map(x => <Item key={x.id} x={x}>
      {(x.status === 'proposed' || x.status === 'done') && <div className="xform">
        {x.status === 'proposed' && <input type="number" inputMode="numeric" placeholder="Сумма, ₸" value={amt[x.id] || ''} onChange={e => setAmt({ ...amt, [x.id]: e.target.value })} />}
        <input placeholder="Комментарий" value={note[x.id] || ''}
          onChange={e => setNote({ ...note, [x.id]: e.target.value })} />
        {x.status === 'proposed' ? <div className="pair"><button disabled={!(+amt[x.id] > 0)} onClick={() => act(x.id, 'take')}>Беру в работу</button>
          <button className="ghost" disabled={!(note[x.id] || '').trim()} onClick={() => act(x.id, 'reject')}>Не берём</button></div>
          : <div className="pair"><button onClick={() => act(x.id, 'accept')}>Принять · {money(x.amount)}</button>
            <button className="ghost" disabled={!(note[x.id] || '').trim()} onClick={() => act(x.id, 'return')}>Вернуть на доработку</button></div>}
      </div>}
    </Item>)}
  </div>
}
