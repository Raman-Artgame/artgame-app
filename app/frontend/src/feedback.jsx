import React, { useEffect, useRef, useState } from 'react'
import { api, uuid } from './api.js'
import { shrink } from './work.jsx'

// «Написать обращение» (HEAD 08.11): у всех в «Кабинете» — ошибка, доработка, вопрос. HEAD видит в «Пульте», ответ приходит сюда и в бот.
const KIND = [['bug', '🐞 Ошибка'], ['idea', '💡 Доработка'], ['question', '❓ Вопрос'], ['other', '✉️ Другое']]
const KT = Object.fromEntries(KIND)
const ST = { new: 'отправлено', work: 'в работе', done: 'готово' }
const dm = s => new Date(s).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })

// Скриншоты и фото (Ануар, «да» HEAD 03.12): до 5 штук; фото сжимаются на телефоне, PDF и прочее — до 20 МБ.
const MAX_FILES = 5
const MAX_SIZE = 20 * 1024 * 1024
const readUrl = f => new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => bad(new Error('Файл не прочитался, выбери его ещё раз')); r.readAsDataURL(f) })
const ext = n => { const m = /\.([A-Za-zА-Яа-я0-9]{1,5})$/.exec(n || ''); return m ? m[1].toUpperCase() : 'ФАЙЛ' }
export async function toAtt(f) {
  if (/^image\/(jpeg|png|webp|heic|heif)$/.test(f.type)) {
    const data = await shrink(f).catch(() => null)
    if (data) return { name: f.name.replace(/\.[^.]+$/, '') + '.jpg', data, img: true }
  }
  if (f.size > MAX_SIZE) throw new Error(`«${f.name}» больше 20 МБ`)
  return { name: f.name, data: await readUrl(f), img: /^image\//.test(f.type) }
}

// Вложения обращения: миниатюры открываются целиком, файл — значком с названием.
export function FbFiles({ files }) {
  if (!files?.length) return null
  return <div className="fbfiles">{files.map((f, i) => <a key={i} href={f.url} target="_blank" rel="noreferrer" title={f.name}>
    {f.thumb ? <img loading="lazy" src={f.thumb} alt={f.name} /> : <span className="dmfic">{ext(f.name)}</span>}</a>)}</div>
}

export function Feedback() {
  const [open, setOpen] = useState(false)
  const [v, set] = useState({ kind: 'bug', text: '', place: '' })
  const [items, setItems] = useState([])
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [att, setAtt] = useState([])
  const [uid, setUid] = useState(uuid)
  const inp = useRef(null)
  const pick = async list => {
    setMsg('')
    const room = MAX_FILES - att.length
    const take = [...list].slice(0, room)
    if (list.length > room) setMsg(`Можно до ${MAX_FILES} файлов — лишние не добавлены.`)
    const add = []
    for (const f of take) { try { add.push(await toAtt(f)) } catch (e) { setMsg(e.message) } }
    setAtt(a => [...a, ...add].slice(0, MAX_FILES))
  }
  const load = () => api('/feedback/my').then(r => setItems(r.items), () => setItems([]))
  useEffect(() => { load() }, [])
  const send = () => {
    setBusy(true); setMsg('')
    api('/feedback', { method: 'POST', body: { ...v, text: v.text.trim(), client_uid: uid, files: att.map(a => ({ name: a.name, data: a.data })) } })
      .then(() => { set({ kind: 'bug', text: '', place: '' }); setAtt([]); setUid(uuid()); setOpen(false); setMsg('Отправлено HEAD. Ответ придёт сюда и в бот.'); load() }, e => setMsg(e.message))
      .finally(() => setBusy(false))
  }
  return <div className="card fb">
    <div className="head"><div><h3>Написать обращение</h3><p className="small muted">Нашёл ошибку, есть идея, как сделать удобнее, или вопрос — напиши HEAD.</p></div>
      {!open && <button className="mini" onClick={() => setOpen(true)}>Написать</button>}</div>
    {open && <div className="fbform">
      <div className="chips">{KIND.map(([k, t]) => <button key={k} className={v.kind === k ? 'on' : ''} onClick={() => set({ ...v, kind: k })}>{t}</button>)}</div>
      <input placeholder="Где: вкладка или экран (например, «Смена»)" value={v.place} onChange={e => set({ ...v, place: e.target.value })} />
      <textarea rows={4} placeholder={v.kind === 'bug' ? 'Что сделал и что пошло не так' : 'Опиши коротко'} value={v.text} onChange={e => set({ ...v, text: e.target.value })} />
      {att.length > 0 && <div className="fbfiles">{att.map((a, i) => <span key={i} className="fbatt">
        {a.img ? <img src={a.data} alt={a.name} /> : <span className="dmfic">{ext(a.name)}</span>}
        <button className="ghost mini" aria-label="Убрать" onClick={() => setAtt(att.filter((_, j) => j !== i))}>✕</button></span>)}</div>}
      <input ref={inp} type="file" accept="image/*,application/pdf,video/*" multiple hidden onChange={e => { pick(e.target.files); e.target.value = '' }} />
      {att.length < MAX_FILES && <button className="ghost dmclip" disabled={busy} onClick={() => inp.current?.click()}>📎 Скриншот или фото{att.length ? ` · ещё ${MAX_FILES - att.length}` : ''}</button>}
      <div className="seg"><button className="ghost" onClick={() => setOpen(false)}>Отмена</button>
        <button disabled={busy || v.text.trim().length < 3} onClick={send}>{busy ? 'Отправляю…' : 'Отправить'}</button></div>
    </div>}
    {msg && <p className="small ok">{msg}</p>}
    {items.length > 0 && <div className="fblist">{items.map(f => <div key={f.id} className="fbrow">
      <div className="small muted">{KT[f.kind]} · {dm(f.created_at)}{f.place ? ' · ' + f.place : ''}</div>
      <div>{f.text}</div>
      <FbFiles files={f.files} />
      {f.answer && <div className="fbans"><b>HEAD:</b> {f.answer}</div>}
      <span className={'tag' + (f.status === 'done' ? ' st-approved' : '')}>{ST[f.status]}</span>
    </div>)}</div>}
  </div>
}

// В «Пульте» HEAD: новые и в работе — ответить, взять в работу, закрыть.
export function FeedbackInbox({ items, reload, bare }) {   // bare — внутри строки «Обращения» на Пульте (HEAD 08.12), без своей карточки
  const [ans, setAns] = useState({})
  if (!items?.length) return null
  const act = (id, body) => api(`/feedback/${id}`, { method: 'POST', body }).then(reload, e => alert(e.message))
  return <div className={bare ? 'fb fbbare' : 'card fb'}>{!bare && <h3>Обращения · {items.length}</h3>}
    {items.map(f => <div key={f.id} className="fbrow">
      <div className="small muted">{KT[f.kind]} · {f.full_name}{f.role_title ? ' · ' + f.role_title : ''} · {dm(f.created_at)}{f.place ? ' · ' + f.place : ''}</div>
      <div>{f.text}</div>
      <FbFiles files={f.files} />
      <textarea rows={2} placeholder="Ответ (придёт человеку в бот)" value={ans[f.id] || ''} onChange={e => setAns({ ...ans, [f.id]: e.target.value })} />
      <div className="qbtns">
        {f.status === 'new' && <button className="ghost mini" onClick={() => act(f.id, { status: 'work', answer: ans[f.id] || null })}>В работу</button>}
        <button className="mini" onClick={() => act(f.id, { status: 'done', answer: ans[f.id] || null })}>Готово</button>
        {f.status === 'work' && <span className="tag">в работе</span>}
      </div>
    </div>)}
  </div>
}
