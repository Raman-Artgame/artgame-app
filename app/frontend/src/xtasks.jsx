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
const today = () => { const t = new Date(); return new Date(t - t.getTimezoneOffset() * 6e4).toISOString().slice(0, 10) }
const dm = s => s ? new Date(s.length === 10 ? s + 'T12:00' : s).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }) : ''
const at = s => new Date(s).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Almaty' })
const TONE = { proposed: 'st-submitted', work: '', done: 'st-submitted', accepted: 'st-approved', rejected: 'st-rejected' }
const PATH = [['proposed', 'Ждёт HEAD'], ['work', 'В работе'], ['done', 'На проверке'], ['accepted', 'Принято']]
const files = a => a.map(x => ({ name: x.name, data: x.data }))
let wanted = null   // задача, которую открыла кнопка бота (?go=xt:12)
export const openXTask = id => { wanted = +id || null; window.dispatchEvent(new Event('artgame:xt')) }
const useOpen = () => {
  const [open, setOpen] = useState(wanted)
  useEffect(() => { wanted = null; const on = () => { if (wanted) setOpen(wanted); wanted = null }; window.addEventListener('artgame:xt', on); return () => window.removeEventListener('artgame:xt', on) }, [])
  return [open, id => setOpen(o => o === id ? null : id)]
}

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

// Короткие шаги при создании: по строке на шаг
const Lines = ({ v, set }) => <textarea rows="3" value={v} onChange={e => set(e.target.value)} placeholder={'Шаги, если задача большая — каждый с новой строки:\nЭскиз\nМакет в печать'} />
const lines = t => t.split('\n').map(x => x.trim()).filter(Boolean).slice(0, 20)

function Steps({ x, head, act }) {
  const [t, setT] = useState('')
  const [busy, setBusy] = useState(null)
  const inp = useRef(null)
  const [sid, setSid] = useState(null)
  const doing = x.status === 'work' && !head, edit = ['proposed', 'work'].includes(x.status)
  const add = () => act(`/xtasks/${x.id}/steps`, { title: t.trim() }).then(ok => ok && setT(''))
  const photo = async list => { setBusy(sid)
    try { const a = []; for (const f of [...list].slice(0, MAX)) a.push(await toAtt(f)); await act(`/xtasks/${x.id}/steps/${sid}`, { files: files(a) }) } catch (e) { alert(e.message) } finally { setBusy(null) } }
  if (!x.steps.length && !edit) return null
  return <div className="xsec"><h4>Шаги{x.steps.length > 0 && <span className="muted"> · {x.steps.filter(s => s.done_at).length} из {x.steps.length}</span>}</h4>
    <input ref={inp} type="file" accept="image/*,application/pdf" multiple hidden onChange={e => { photo(e.target.files); e.target.value = '' }} />
    {x.steps.map(s => <div key={s.id} className={'xstep' + (s.done_at ? ' ok' : '')}>
      <button className="xcheck" aria-label={(s.done_at ? 'Снять отметку: ' : 'Сделано: ') + s.title} disabled={!doing} onClick={() => act(`/xtasks/${x.id}/steps/${s.id}`, { done: !s.done_at })}>{s.done_at ? '✓' : ''}</button>
      <div className="xstepm"><span>{s.title}</span>{s.done_at && <span className="small muted"> · {dm(s.done_at)}</span>}<FbFiles files={s.files} /></div>
      {doing && s.files.length < MAX && <button className="ghost mini" aria-label={'Фото к шагу: ' + s.title} disabled={busy === s.id} onClick={() => { setSid(s.id); inp.current?.click() }}>{busy === s.id ? '…' : '📷'}</button>}
      {edit && !s.done_at && <button className="ghost mini" aria-label={'Убрать шаг: ' + s.title} onClick={() => confirm(`Убрать шаг «${s.title}»?`) && act(`/xtasks/${x.id}/steps/${s.id}`, { remove: true })}>✕</button>}
    </div>)}
    {edit && <div className="xadd"><input value={t} onChange={e => setT(e.target.value)} placeholder="Добавить шаг" maxLength={200} onKeyDown={e => e.key === 'Enter' && t.trim().length > 1 && add()} />
      <button className="mini ghost" disabled={t.trim().length < 2} onClick={add}>Добавить</button></div>}
  </div>
}

function Due({ x, head, act }) {
  const [v, setV] = useState(null)
  const can = head ? x.status === 'work' : ['proposed', 'work'].includes(x.status), ask = !head && x.status === 'work'
  const send = () => act(`/xtasks/${x.id}/due`, { due: v.due, note: v.note.trim() || null }).then(ok => ok && setV(null))
  return <>
    {x.due_asked && <div className="paynote small">{head ? <><b>Просит перенести срок на {dm(x.due_asked)}</b><br />Причина: {x.due_why}
      <div className="pair"><button className="mini" onClick={() => act(`/xtasks/${x.id}/due/decide`, { ok: true, due: x.due_asked })}>Перенести</button>
        <button className="mini ghost" onClick={() => act(`/xtasks/${x.id}/due/decide`, { ok: false, due: x.due_asked })}>Оставить прежний</button></div></>
      : <>Перенос на {dm(x.due_asked)} ждёт решения HEAD</>}</div>}
    {can && !v && !x.due_asked && <a className="small" role="button" onClick={() => setV({ due: x.due || '', note: '' })}>{ask ? 'Попросить перенести срок' : 'Поменять срок'}</a>}
    {v && <div className="xform"><label className="small muted">Новый срок<input type="date" min={today()} value={v.due} onChange={e => setV({ ...v, due: e.target.value })} /></label>
      {ask && <input value={v.note} onChange={e => setV({ ...v, note: e.target.value })} placeholder="Почему нужен другой срок" />}
      <div className="pair"><button disabled={!v.due || v.due === x.due || (ask && v.note.trim().length < 3)} onClick={send}>{ask ? 'Отправить HEAD' : 'Сохранить'}</button><button className="ghost" onClick={() => setV(null)}>Отмена</button></div></div>}
  </>
}

function Feed({ x, act }) {
  const [t, setT] = useState('')
  const [att, setAtt] = useState([])
  const [uid, setUid] = useState(uuid)
  const [busy, setBusy] = useState(false)
  const send = () => { setBusy(true); act(`/xtasks/${x.id}/comment`, { text: t.trim(), files: files(att), client_uid: uid }).then(ok => { if (ok) { setT(''); setAtt([]); setUid(uuid()) } }).finally(() => setBusy(false)) }
  return <div className="xsec"><h4>Ход работы и комментарии</h4>
    <div className="xfeed">{x.feed.map(f => <div key={f.id} className={f.kind === 'comment' ? 'xmsg' + (f.head ? ' hd' : '') : 'xev small muted'}>
      <div className="small muted">{f.kind === 'comment' && <b>{f.head ? 'HEAD' : f.who}</b>} {at(f.created_at)}{f.kind === 'event' && <> · {f.head ? 'HEAD' : f.who}</>}</div>
      {f.text && <div>{f.text}</div>}<FbFiles files={f.files} /></div>)}</div>
    <textarea rows="2" value={t} onChange={e => setT(e.target.value)} placeholder="Комментарий" maxLength={2000} />
    <div className="xadd"><Files att={att} setAtt={setAtt} label="Фото" /><button className="mini" disabled={busy || (!t.trim() && !att.length)} onClick={send}>{busy ? 'Отправляю…' : 'Написать'}</button></div>
  </div>
}

function DoneForm({ x, act }) {
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState('')
  const [att, setAtt] = useState([])
  const [busy, setBusy] = useState(false)
  const left = x.steps.filter(s => !s.done_at).length
  if (!open) return <button className="xmain" onClick={() => setOpen(true)}>Готово</button>
  const send = () => { setBusy(true); act(`/xtasks/${x.id}/done`, { note: note.trim(), files: files(att) }).finally(() => setBusy(false)) }
  return <div className="xform">
    {left > 0 && <p className="small why">Не отмечено шагов: {left}. HEAD это увидит.</p>}
    <textarea rows="2" value={note} onChange={e => setNote(e.target.value)} placeholder="Что сделано" />
    <Files att={att} setAtt={setAtt} label="Фото или файл результата" />
    {!att.length && <p className="small muted">Без фото или файла результата сдать нельзя.</p>}
    <div className="pair"><button disabled={busy || note.trim().length < 3 || !att.length} onClick={send}>{busy ? 'Отправляю…' : 'Сдать на проверку'}</button><button className="ghost" onClick={() => setOpen(false)}>Отмена</button></div></div>
}

function Decide({ x, act }) {
  const [amt, setAmt] = useState('')
  const [due, setDue] = useState(x.due || '')
  const [note, setNote] = useState('')
  const go = action => act(`/xtasks/${x.id}/decide`, { action, amount: action === 'take' ? +amt : null, due: action === 'take' ? due : null, note: note.trim() || null })
  const memo = <input placeholder="Комментарий" value={note} onChange={e => setNote(e.target.value)} />
  if (x.status === 'proposed') return <div className="xform">
    <div className="pair"><label className="small muted">Сумма, ₸<input type="number" inputMode="numeric" value={amt} onChange={e => setAmt(e.target.value)} /></label>
      <label className="small muted">Срок<input type="date" min={today()} value={due} onChange={e => setDue(e.target.value)} /></label></div>{memo}
    <div className="pair"><button disabled={!(+amt > 0) || !due} onClick={() => go('take')}>Беру в работу</button><button className="ghost" disabled={!note.trim()} onClick={() => go('reject')}>Не берём</button></div></div>
  return <div className="xform">{memo}
    <div className="pair"><button onClick={() => go('accept')}>Принять · {money(x.amount)}</button><button className="ghost" disabled={!note.trim()} onClick={() => go('return')}>Вернуть с правкой</button></div>
    {!note.trim() && <p className="small muted">Чтобы вернуть, напишите в комментарии, что поправить.</p>}</div>
}

// Одна задача: строка в списке, по нажатию — вся карточка. head — глазами HEAD (решения), иначе — исполнителя.
function Task({ x, head, open, toggle, put, setMsg }) {
  const act = (path, body) => { setMsg('')
    return api(path, { method: 'POST', body }).then(r => { put(r); window.dispatchEvent(new Event('artgame:pulse')); return true }, e => { setMsg(e.message); return false }) }
  const ref = useRef(null)
  const [first] = useState(open)
  useEffect(() => { if (first) ref.current?.scrollIntoView({ block: 'start' }) }, [])
  const n = x.steps.length, d = x.steps.filter(s => s.done_at).length, step = PATH.findIndex(p => p[0] === x.status)
  return <div ref={ref} className={'xtask' + (open ? ' on' : '') + (x.late ? ' late' : '')}>
    <button className="xhead" aria-expanded={open} onClick={toggle}>
      <span className="row"><b>{x.title}</b><span className={'tag ' + (x.returned ? 'st-rejected' : TONE[x.status] || '')}>{x.status_title}</span></span>
      <span className="small muted xmeta">{head && <span>{x.full_name}</span>}{x.due && <span className={x.late ? 'why' : ''}>{x.late ? 'просрочено, срок был ' : 'срок '}{dm(x.due)}</span>}
        {x.amount != null && <span>{money(x.amount)}</span>}{n > 0 && <span>шаги {d} из {n}</span>}{x.due_asked && <span className="why">просит перенести срок</span>}
        {x.pay_ym && <span>в зарплату за {new Date(x.pay_ym + '-15').toLocaleDateString('ru-RU', { month: 'long' })}</span>}</span>
      {n > 0 && <span className="xbar" aria-hidden="true"><i style={{ width: 100 * d / n + '%' }} /></span>}
    </button>
    {open && <div className="xbody">
      {step >= 0 && <div className="xpath">{PATH.map(([k, t], i) => <span key={k} className={i < step ? 'ok' : i === step ? 'on' : ''}>{t}</span>)}</div>}
      {x.returned && x.head_note && <p className="small paynote"><b>Что поправить:</b> {x.head_note}</p>}
      {x.descr && <p className="xdescr">{x.descr}</p>}
      <FbFiles files={x.files} />
      <Due x={x} head={head} act={act} />
      <Steps x={x} head={head} act={act} />
      {x.done_note && x.status !== 'work' && <div className="xsec"><h4>Результат</h4><p>{x.done_note}</p><FbFiles files={x.done_files} /></div>}
      {head && ['proposed', 'done'].includes(x.status) && <Decide key={x.status} x={x} act={act} />}
      {!head && x.status === 'work' && <DoneForm x={x} act={act} />}
      <Feed x={x} act={act} />
      {!head && x.status === 'proposed' && <a className="small" role="button" onClick={() => confirm('Отменить задачу?') && api(`/xtasks/${x.id}/cancel`, { method: 'POST' }).then(() => put(null, x.id), e => setMsg(e.message))}>Отменить задачу</a>}
    </div>}
  </div>
}

// Список: ответ сервера на любое действие — свежая задача, подменяем её на месте
const usePut = setD => (r, gone) => setD(d => ({ ...d, items: gone ? d.items.filter(x => x.id !== gone) : d.items.map(x => x.id === r.id ? { full_name: x.full_name, ...r } : x) }))
const LIVE = ['proposed', 'work', 'done']

// Сотрудник: свой раздел в меню (HEAD 22.12: «не в кабинете, а отдельным блоком — такая история возможно будет ещё и у других»)
export function MyXTasks() {
  const [d, setD] = useState(null)
  const [add, setAdd] = useState(false)
  const [v, set] = useState({ title: '', descr: '', due: '', steps: '' })
  const [att, setAtt] = useState([])
  const [uid, setUid] = useState(uuid)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [open, toggle] = useOpen()
  const [old, setOld] = useState(false)
  const load = () => api('/xtasks/my').then(setD, e => { setMsg(e.message); setD({ on: false, items: [] }) })
  useEffect(() => { load() }, [])
  const put = usePut(setD)
  if (!d) return <div className="card muted">Загрузка…</div>
  const send = () => { setBusy(true); setMsg('')
    api('/xtasks', { method: 'POST', body: { title: v.title.trim(), descr: v.descr.trim() || null, due: v.due || null, steps: lines(v.steps), client_uid: uid, files: files(att) } })
      .then(() => { set({ title: '', descr: '', due: '', steps: '' }); setAtt([]); setUid(uuid()); setAdd(false); setMsg('Отправлено HEAD. Утвердит — придёт в бот.'); load() }, e => setMsg(e.message))
      .finally(() => setBusy(false)) }
  const live = d.items.filter(x => LIVE.includes(x.status)), past = d.items.filter(x => !LIVE.includes(x.status))
  const row = x => <Task key={x.id} x={x} open={open === x.id} toggle={() => toggle(x.id)} put={put} setMsg={setMsg} />
  return <div className="card xtasks">
    <div className="head"><div><h3>{NAME}</h3><p className="small muted">HEAD попросил что-то сверх основной работы — опиши задачу и отправь. HEAD утвердит сумму и срок. Когда примет результат, сумма добавится в зарплату этого месяца.</p></div>
      {d.on && !add && <button className="mini" onClick={() => setAdd(true)}>+ Новая задача</button>}</div>
    {add && <div className="xform">
      <input value={v.title} onChange={e => set({ ...v, title: e.target.value })} placeholder="Что сделать (коротко)" maxLength={200} />
      <textarea rows="3" value={v.descr} onChange={e => set({ ...v, descr: e.target.value })} placeholder="Описание: как объяснил HEAD, что получится в итоге" />
      <label className="small muted">Срок <input type="date" min={today()} value={v.due} onChange={e => set({ ...v, due: e.target.value })} /></label>
      <Lines v={v.steps} set={t => set({ ...v, steps: t })} />
      <Files att={att} setAtt={setAtt} label="Фото или файл к заданию" />
      <div className="pair"><button disabled={busy || v.title.trim().length < 3} onClick={send}>{busy ? 'Отправляю…' : 'Отправить HEAD'}</button>
        <button className="ghost" onClick={() => setAdd(false)}>Отмена</button></div></div>}
    {msg && <p className="small" role="status">{msg}</p>}
    {!live.length && !add && <p className="small muted">Задач в работе нет.</p>}
    {live.map(row)}
    {past.length > 0 && <a className="small xold" role="button" onClick={() => setOld(!old)}>{old ? 'Скрыть завершённые' : `Завершённые: ${past.length}`}</a>}
    {(old ? past : past.filter(x => x.id === open)).map(row)}
  </div>
}

// HEAD: на Пульте — все задачи: что ждёт суммы, приёмки, переноса срока; «+ Дать задание» — тем, у кого включено в «Команде»
export function HeadXTasks() {
  const [d, setD] = useState(null)
  const [people, setPeople] = useState([])
  const [msg, setMsg] = useState('')
  const [give, setGive] = useState(null)
  const [att, setAtt] = useState([])
  const [old, setOld] = useState(false)
  const [open, toggle] = useOpen()
  const load = all => api('/xtasks' + (all ? '?open_only=false' : '')).then(setD, () => setD({ items: [] }))
  useEffect(() => { load(); api('/people').then(l => setPeople(l.filter(p => p.extra_tasks && p.status === 'active')), () => {}) }, [])
  const put = usePut(setD)
  if (!d || (!d.items.length && !people.length)) return null
  const send = () => { setMsg(''); api('/xtasks', { method: 'POST', body: { client_uid: give.uid, person_id: +give.person_id, title: give.title.trim(), descr: give.descr.trim() || null,
    due: give.due, amount: +give.amount, steps: lines(give.steps), files: files(att) } }).then(() => { setGive(null); setAtt([]); load(old) }, e => setMsg(e.message)) }
  const live = d.items.filter(x => LIVE.includes(x.status)), past = d.items.filter(x => !LIVE.includes(x.status))
  const wait = live.filter(x => x.status !== 'work' || x.due_asked).length
  const row = x => <Task key={x.id} x={x} head open={open === x.id} toggle={() => toggle(x.id)} put={put} setMsg={setMsg} />
  return <div className="card xtasks">
    <div className="head"><div><h3>{NAME} {wait > 0 && <span className="tag st-rejected">{wait}</span>}</h3>
      <p className="small muted">Поставьте сумму и срок, примите результат — сумма попадёт в зарплату месяца.</p></div>
      {people.length > 0 && !give && <button className="mini ghost" onClick={() => setGive({ uid: uuid(), person_id: people[0].id, title: '', descr: '', due: '', amount: '', steps: '' })}>+ Дать задание</button>}</div>
    {give && <div className="xform">
      <select value={give.person_id} onChange={e => setGive({ ...give, person_id: e.target.value })}>{people.map(p => <option key={p.id} value={p.id}>{p.full_name}</option>)}</select>
      <input value={give.title} onChange={e => setGive({ ...give, title: e.target.value })} placeholder="Что сделать" />
      <textarea rows="2" value={give.descr} onChange={e => setGive({ ...give, descr: e.target.value })} placeholder="Описание" />
      <div className="pair"><label className="small muted">Срок<input type="date" min={today()} value={give.due} onChange={e => setGive({ ...give, due: e.target.value })} /></label>
        <label className="small muted">Сумма, ₸<input type="number" inputMode="numeric" value={give.amount} onChange={e => setGive({ ...give, amount: e.target.value })} /></label></div>
      <Lines v={give.steps} set={t => setGive({ ...give, steps: t })} />
      <Files att={att} setAtt={setAtt} label="Фото или файл к заданию" />
      <div className="pair"><button disabled={give.title.trim().length < 3 || !(+give.amount > 0) || !give.due} onClick={send}>Дать задание</button>
        <button className="ghost" onClick={() => setGive(null)}>Отмена</button></div></div>}
    {msg && <p className="small why" role="status">{msg}</p>}
    {live.map(row)}
    <a className="small xold" role="button" onClick={() => { setOld(!old); load(!old) }}>{old ? 'Скрыть завершённые' : 'Показать завершённые'}</a>
    {(old ? past : past.filter(x => x.id === open)).map(row)}
  </div>
}
