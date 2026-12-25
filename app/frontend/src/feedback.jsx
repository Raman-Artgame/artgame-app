import React, { useEffect, useRef, useState } from 'react'
import { api, uuid } from './api.js'
import { shrink } from './work.jsx'
import { failed } from './queue.js'

// «Написать обращение» (HEAD 08.11): у всех в «Кабинете» — ошибка, доработка, вопрос. HEAD видит в «Пульте», ответ приходит сюда и в бот.
const KIND = [['bug', '🐞 Ошибка'], ['idea', '💡 Доработка'], ['question', '❓ Вопрос'], ['other', '✉️ Другое']]
const KT = Object.fromEntries(KIND)
const ST = { new: 'отправлено', work: 'в работе', claude: 'чиним', done: 'готово' }
const HST = { new: 'новое', work: 'в работе', claude: 'у Claude', done: 'готово' }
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
    // HEAD 20.12: с обращением — размер экрана и что телефон не смог отправить за сутки (для починки, человек ничего не заполняет)
    const errors = failed().filter(e => Date.now() - (e.at || 0) < 864e5).slice(0, 10).map(e => ({ ...e, at: new Date(e.at).toISOString() }))
    api('/feedback', { method: 'POST', body: { ...v, text: v.text.trim(), client_uid: uid, files: att.map(a => ({ name: a.name, data: a.data })), screen: `${innerWidth}×${innerHeight}`, errors } })
      .then(r => { set({ kind: 'bug', text: '', place: '' }); setAtt([]); setUid(uuid()); setOpen(false); setMsg(`Обращение №${r.id} отправлено HEAD. Ответ придёт сюда и в бот.`); load() }, e => setMsg(e.message))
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
      <div className="small muted">№{f.id} · {KT[f.kind]} · {dm(f.created_at)}{f.place ? ' · ' + f.place : ''}</div>
      <div>{f.text}</div>
      <FbFiles files={f.files} />
      {f.answer && <div className="fbans"><b>HEAD:</b> {f.answer}</div>}
      <span className={'tag' + (f.status === 'done' ? ' st-approved' : '')}>{ST[f.status]}</span>
    </div>)}</div>}
  </div>
}

// Копирование: Clipboard API, а где его нет (WebView Telegram) — через выделенный текст
async function copy(t) {
  try { await navigator.clipboard.writeText(t); return true } catch { /* ниже */ }
  try { const a = document.createElement('textarea'); a.value = t; a.style.position = 'fixed'; a.style.opacity = '0'; document.body.appendChild(a); a.select(); const ok = document.execCommand('copy'); a.remove(); return ok } catch { return false }
}

// «Передать Claude» (HEAD 20.12): пакет для чата проекта — текст со всеми данными + фото.
// Телефон: «Поделиться» → приложение Claude (текст и фото сразу). Компьютер: «Скопировать» + «Скачать файлы».
function ClaudePack({ pk, close }) {
  const [blobs, setBlobs] = useState(null)
  const [msg, setMsg] = useState('')
  const canShare = !!navigator.share
  useEffect(() => {   // файлы заранее: «Поделиться» должен сработать сразу по нажатию (iPhone не ждёт загрузок)
    let live = true
    Promise.all((pk.files || []).map(f => fetch(f.url).then(r => r.blob()).then(b => new File([b], f.name, { type: b.type })).catch(() => null)))
      .then(x => live && setBlobs(x.filter(Boolean)))
    return () => { live = false }
  }, [pk.id])
  const share = async () => {
    const files = blobs && blobs.length && navigator.canShare?.({ files: blobs }) ? blobs : []
    try { await navigator.share(files.length ? { text: pk.text, files } : { text: pk.text }); setMsg('Отправлено. В Claude допиши, если нужно, и жми «Отправить».') }
    catch (e) { if (e?.name !== 'AbortError') { const ok = await copy(pk.text); setMsg(ok ? 'Поделиться не вышло — текст скопирован, вставь в чат проекта.' : 'Не вышло — выдели текст ниже и скопируй.') } }
  }
  const cp = async () => setMsg(await copy(pk.text) ? 'Скопировано. Вставь в чат проекта Claude' + (pk.files?.length ? ' и приложи файлы.' : '.') : 'Не скопировалось — выдели текст ниже и скопируй.')
  return <div className="fbclaude">
    <div className="small muted">Пакет для Claude №{pk.id}{pk.files?.length ? ` · файлов ${pk.files.length}` : ''}</div>
    <div className="qbtns">
      {canShare && <button className="mini" onClick={share}>📤 Отправить в Claude</button>}
      <button className={canShare ? 'ghost mini' : 'mini'} onClick={cp}>📋 Скопировать текст</button>
      {(pk.files || []).map((f, i) => <a key={i} className="btn ghost mini" href={f.url} download={f.name} target="_blank" rel="noreferrer">⬇ {f.name}</a>)}
      <button className="ghost mini" onClick={close}>Свернуть</button>
    </div>
    {msg && <p className="small ok">{msg}</p>}
    <textarea readOnly rows={6} value={pk.text} onFocus={e => e.target.select()} />
  </div>
}

// В «Пульте» HEAD: новые и в работе — ответить, взять в работу, закрыть.
export function FeedbackInbox({ items, reload, bare, focus }) {   // bare — внутри строки «Обращения» на Пульте (HEAD 08.12), без своей карточки
  const [ans, setAns] = useState({})
  const [pk, setPk] = useState(null)       // пакет «Передать Claude» (HEAD 20.12)
  const [busy, setBusy] = useState(null)
  useEffect(() => { if (focus) setTimeout(() => document.getElementById('fb' + focus)?.scrollIntoView({ block: 'center' }), 300) }, [focus])
  if (!items?.length) return null
  const act = (id, body) => api(`/feedback/${id}`, { method: 'POST', body }).then(reload, e => alert(e.message))
  const take = id => api(`/feedback/${id}/take`, { method: 'POST' }).then(reload, e => alert(e.message))
  const toClaude = id => { setBusy(id); api(`/feedback/${id}/claude`, { method: 'POST' }).then(r => { setPk(r); reload() }, e => alert(e.message)).finally(() => setBusy(null)) }
  return <div className={bare ? 'fb fbbare' : 'card fb'}>{!bare && <h3>Обращения · {items.length}</h3>}
    {items.map(f => <div key={f.id} id={'fb' + f.id} className={'fbrow' + (focus === f.id ? ' fbfocus' : '')}>
      <div className="small muted">№{f.id} · {KT[f.kind]} · {f.full_name}{f.role_title ? ' · ' + f.role_title : ''} · {dm(f.created_at)}{f.place ? ' · ' + f.place : ''}</div>
      <div>{f.text}</div>
      <FbFiles files={f.files} />
      {pk?.id === f.id && <ClaudePack pk={pk} close={() => setPk(null)} />}
      <textarea rows={2} placeholder="Ответ (придёт человеку в бот)" value={ans[f.id] || ''} onChange={e => setAns({ ...ans, [f.id]: e.target.value })} />
      <div className="qbtns">
        {f.status === 'new' && <button className="ghost mini" onClick={() => take(f.id)}>✋ Беру</button>}
        {pk?.id !== f.id && <button className="ghost mini" disabled={busy === f.id} onClick={() => toClaude(f.id)}>{busy === f.id ? 'Собираю…' : '🤖 Передать Claude'}</button>}
        <button className="mini" onClick={() => act(f.id, { status: 'done', answer: ans[f.id] || null })}>Готово</button>
        {f.status !== 'new' && <span className="tag">{HST[f.status]}</span>}
      </div>
    </div>)}
  </div>
}
