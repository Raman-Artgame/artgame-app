import React, { useEffect, useState } from 'react'
import { api } from './api.js'

// «Из разговоров» («да» HEAD 03.12): Claude сам заполняет пустые поля лида/сделки по звонкам и переписке.
// Здесь МОП видит, что записано само, и решает расхождения: в карточке уже одно, клиент сказал другое → «Заменить» / «Оставить».
const LABEL = { budget: 'Бюджет', wish_date: 'Срок', wishes: 'Хочет', object: 'Объект', city: 'Город', service: 'Услуга', address: 'Адрес',
  area: 'Площадь', category: 'Категория', subcategory: 'Подкатегория', name: 'Имя', company: 'Компания' }
const SHOW = ['budget', 'wish_date', 'wishes']   // этого нет в шапке карточки — показываем всегда

export function FromTalks({ entity, id, onChange }) {
  const [a, setA] = useState(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const load = () => api(`/autofill/${entity}/${id}`).then(setA, () => setA(null))
  useEffect(() => { load() }, [entity, id])
  if (!a || (!Object.keys(a.found || {}).length && !a.conflicts.length)) return null
  const decide = async (key, take) => {
    setBusy(key); setErr('')
    try { await api(`/autofill/${entity}/${id}/apply`, { method: 'POST', body: { key, take } }); await load(); if (take && onChange) onChange() }
    catch (e) { setErr('Не записалось: ' + e.message) } finally { setBusy('') }
  }
  const auto = Object.keys(a.written || {}).filter(k => !SHOW.includes(k))
  return <div className="card fromtalks">
    <h3>Из разговоров с клиентом</h3>
    {SHOW.filter(k => a.found[k] && k !== 'wishes').map(k => <div key={k} className="row"><span className="muted small">{LABEL[k]}</span><b>{a.found[k]}</b></div>)}
    {a.found.wishes && <p className="wish"><span className="muted small">Что хочет клиент</span><br />{a.found.wishes}</p>}
    {auto.length > 0 && <p className="small muted">Claude заполнил сам: {auto.map(k => `${(LABEL[k] || k).toLowerCase()} — ${a.written[k]}`).join(', ')}.</p>}
    {a.conflicts.map(c => <div key={c.key} className="hint">
      <div><b>{LABEL[c.key] || c.label}:</b> в карточке «{c.now}», клиент сказал «{c.new}»</div>
      <div className="dealbtns"><button className="mini" disabled={!!busy} onClick={() => decide(c.key, true)}>Заменить</button>
        <button className="ghost mini" disabled={!!busy} onClick={() => decide(c.key, false)}>Оставить</button></div>
    </div>)}
    {err && <p className="small why">{err}</p>}
    <p className="small muted">{a.sources.join(', ')}{a.at ? ' · ' + new Date(a.at).toLocaleString('ru-RU', { timeZone: 'Asia/Almaty', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : ''}</p>
  </div>
}
