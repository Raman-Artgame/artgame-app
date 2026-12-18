// «Клиент ждёт» (HEAD 03.12 «горящие вещи, где реально ждут люди, — прям интерактивные, и чтобы не пропадали»).
// Красная полоса вверху «Сегодня» и Пульта: кто ждёт и сколько, кнопки «Беру», «Открыть диалог», «Через 15 мин».
// Пока человек не ответил клиенту в Битриксе, полоса не сворачивается. Данные — /api/hot (backend hot.py), раз в минуту.
import React, { useEffect, useState } from 'react'
import { api } from './api.js'

const CH = { whatsapp: 'WhatsApp', instagram: 'Instagram' }
const ago = m => m < 60 ? `${m} мин` : m < 1440 ? `${Math.floor(m / 60)} ч ${String(m % 60).padStart(2, '0')} мин` : `${Math.floor(m / 1440)} дн.`

export function HotStrip({ canTake = true, onOpen, fold = false }) {
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(!fold)   // HEAD 08.12: у HEAD — одна строка внизу Пульта, раскрывается нажатием (это работа МОП)
  const [note, setNote] = useState('')
  const load = () => api('/hot').then(r => setItems(r.items || []), () => {})
  useEffect(() => { load(); const t = setInterval(load, 60000); return () => clearInterval(t) }, [])
  if (!items.length) return null
  const act = (x, what) => api(`/hot/${x.sid}/${what}`, { method: 'POST' })
    .then(r => { setNote(r.msg || ''); setTimeout(() => setNote(''), 5000); load() }, e => setNote(e.message))
  const longest = Math.max(...items.map(x => x.mins || 0))
  if (!open) return <div className="card qrow hotfold" role="button" onClick={() => setOpen(true)}>
    <div className="qmain"><b>🔥 Клиент ждёт: {items.length}</b><div className="small muted">дольше всех — {ago(longest)} · отвечают МОП · нажмите — список</div></div>
    <span className="muted">▾</span></div>
  return <div className="card hotstrip">
    <h3 role={fold ? 'button' : undefined} onClick={fold ? () => setOpen(false) : undefined}>🔥 Клиент ждёт <span className="small">{items.length}</span>{fold && <span className="muted small"> ▴</span>}</h3>
    {note && <p className="small ok">{note}</p>}
    {items.map(x => <div key={x.sid} className="hotrow">
      <div className="hotmain" onClick={() => onOpen && onOpen(x)}>
        <div><b>{x.name || 'Клиент'}</b> <span className="hotmins">ждёт {ago(x.mins)}</span></div>
        <div className="small muted">{[CH[x.channel] || x.channel, x.entity === 'lead' ? `лид № ${x.id}` : `сделка № ${x.id}`].filter(Boolean).join(' · ')}</div>
        {x.text && <div className="small">«{x.text.slice(0, 160)}»</div>}
        {x.reason === 'bot' && <div className="small muted">Последним писал бот, человек в диалог не заходил.</div>}
        {x.taker && <div className="small">✋ {x.mine ? 'Вы взяли — ответьте клиенту' : `Взял(а) ${x.taker}`}</div>}
        {x.snooze && <div className="small muted">⏰ Напомню позже</div>}
      </div>
      <div className="qbtns">
        {canTake && !x.taker && <button className="mini hotbtn" onClick={() => act(x, 'take')}>✋ Беру</button>}
        {x.url && <a className="ghost mini btnlink" href={x.url} target="_blank" rel="noreferrer">💬 Открыть диалог</a>}
        {!x.snooze && <button className="ghost mini" onClick={() => act(x, 'snooze')}>⏰ 15 мин</button>}
      </div>
    </div>)}
  </div>
}
