import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { Invite } from './hr.jsx'
import './staffing.css'

// «Нужны люди» (HEAD 28.11): куратор ГИП / HEAD пишет, сколько и кого нужно и на какие дни, — бот сам спрашивает свободных своих
// «Да / Нет», первые «Да» встают в команду объекта. HEAD ещё видит людей из «Базы» с контактами и зовёт их через «Пригласить сразу».
const p7 = ph => (ph || '').replace(/\D/g, '').replace(/^8(?=\d{10}$)/, '7')
const dm = s => s ? s.split('-').reverse().slice(0, 2).join('.') : ''
const iso = d => d.toISOString().slice(0, 10)
const ST = { sent: ['ждём ответ', ''], yes: ['✓ идёт', 'ok'], no: ['отказался', 'muted'], late: ['уже набрали', 'muted'], nobot: ['нет бота — позвони', 'warn'], base: ['из базы', ''] }

export function NeedPeople({ id, reload }) {
  const [d, setD] = useState(null)
  const [form, setForm] = useState(null)
  const [err, setErr] = useState('')
  const load = () => api(`/staff/objects/${id}`).then(setD, () => setD({ can_edit: false, items: [] }))
  useEffect(() => { load() }, [id])
  if (!d || !d.can_edit) return null
  const done = r => { setD({ ...d, items: [r, ...d.items.filter(x => x.id !== r.id)] }); reload?.() }
  const open = d.items.filter(x => x.status === 'open')
  return <div className="stf">
    <div className="stfhead"><b>Нужны люди</b>
      {!form && <button className="mini" onClick={() => { const t = new Date(Date.now() + 864e5); setErr('')
        setForm({ need: 2, roles: ['support'], date_from: iso(t), date_to: iso(t), city: '', note: '' }) }}>+ Позвать людей</button>}</div>
    {!form && !d.items.length && <p className="small muted">Напиши, сколько людей и на какие дни, — бот сам спросит свободных, кто ответит «Да», встанет в команду.</p>}
    {form && <Form f={form} set={setForm} roles={d.roles} err={err} cancel={() => setForm(null)}
      go={() => { setErr(''); api(`/staff/objects/${id}`, { method: 'POST', body: { ...form, need: +form.need } })
        .then(r => { setForm(null); done(r) }, e => setErr(e.message)) }} />}
    {[...open, ...d.items.filter(x => x.status !== 'open')].map(r => <Req key={r.id} r={r} roles={d.roles} done={done} />)}
  </div>
}

function Form({ f, set, roles, err, go, cancel }) {
  const tog = k => set({ ...f, roles: f.roles.includes(k) ? f.roles.filter(x => x !== k) : [...f.roles, k] })
  return <div className="stfform">
    <label>Сколько человек</label>
    <div className="stfnum"><button className="ghost" onClick={() => set({ ...f, need: Math.max(1, f.need - 1) })}>−</button><b>{f.need}</b>
      <button className="ghost" onClick={() => set({ ...f, need: Math.min(30, f.need + 1) })}>+</button></div>
    <label>Кто нужен</label>
    <div className="tbchips stfroles">{(roles || []).map(([k, t]) => <button key={k} className={f.roles.includes(k) ? 'on' : ''} onClick={() => tog(k)}>{t}</button>)}</div>
    <div className="stfdates"><div><label>С</label><input type="date" value={f.date_from} onChange={e => set({ ...f, date_from: e.target.value, date_to: e.target.value > f.date_to ? e.target.value : f.date_to })} /></div>
      <div><label>По</label><input type="date" value={f.date_to} min={f.date_from} onChange={e => set({ ...f, date_to: e.target.value })} /></div></div>
    <label>Город <i className="small muted">— пусто: город объекта</i></label>
    <input value={f.city} maxLength={60} onChange={e => set({ ...f, city: e.target.value })} />
    <label>Что делать <i className="small muted">— увидят в сообщении бота</i></label>
    <input value={f.note} maxLength={300} placeholder="Грунт и выкрас фона, с 10:00" onChange={e => set({ ...f, note: e.target.value })} />
    {err && <p className="hrerr">{err}</p>}
    <div className="seg"><button disabled={!f.roles.length} onClick={go}>Позвать через бот</button><button className="ghost" onClick={cancel}>Отмена</button></div>
  </div>
}

function Req({ r, roles, done }) {
  const [inv, setInv] = useState(0)
  const [err, setErr] = useState('')
  const title = Object.fromEntries(roles || [])
  const own = r.offers.filter(f => !f.base), base = r.offers.filter(f => f.base)
  const act = (url) => { setErr(''); api(url, { method: 'POST' }).then(done, e => setErr(e.message)) }
  const st = r.status === 'filled' ? ['Набрали', 'ok'] : r.status === 'closed' ? ['Закрыта', 'muted'] : [`${r.yes} из ${r.need}`, r.yes ? 'warn' : '']
  return <div className={'stfreq ' + r.status}>
    <div className="stfrow"><div><b>{r.need} чел. · {r.roles.map(k => title[k] || k).join(', ')}</b>
      <div className="small muted">{r.from === r.to ? dm(r.from) : `${dm(r.from)}–${dm(r.to)}`}{r.city ? ' · ' + r.city : ''}{r.note ? ' · ' + r.note : ''}</div></div>
      <span className={'stfst ' + st[1]}>{st[0]}</span></div>
    {r.status === 'open' && <div className="stfbar"><i style={{ width: `${Math.min(100, r.yes / r.need * 100)}%` }} /></div>}
    {own.length ? <div className="stflist">{own.map(f => <div key={f.id} className="stfp">
      <div className="stfwho"><b>{f.name}</b><span className="small muted">{f.reason}</span></div>
      <span className={'stfst ' + ST[f.status][1]}>{ST[f.status][0]}</span>
      {r.status === 'open' && ['sent', 'nobot'].includes(f.status) && <div className="stfbtn">
        {f.status === 'nobot' && f.phone && <a className="btn ghost mini" href={`tel:+${p7(f.phone)}`}>Позвонить</a>}
        <button className="ghost mini" onClick={() => act(`/staff/offers/${f.id}/yes`)}>Согласился</button></div>}
    </div>)}</div> : <p className="small muted">Свободных своих с этой ролью на эти дни нет.</p>}
    {r.status === 'open' && <p className="small muted">Бот спросил {r.asked}. Первые «Да» сразу встают в команду объекта, остальным бот напишет «уже набрали».</p>}
    {base.length > 0 && r.status === 'open' && <div className="stfbase"><div className="small"><b>Из базы</b> <span className="muted">— видишь только ты, зови сам</span></div>
      {base.map(f => <div key={f.id} className="stfp">
        <div className="stfwho"><b>{f.name}{f.rating ? <i className="stfstar"> ★{f.rating}</i> : null}</b><span className="small muted">{f.reason}</span>
          {f.quote && <span className="small muted stfq">«{f.quote}»</span>}</div>
        <div className="stfbtn"><a className="btn ghost mini" href={`https://t.me/+${p7(f.phone)}`} target="_blank" rel="noreferrer">Telegram</a>
          <a className="btn ghost mini" href={`https://wa.me/${p7(f.phone)}`} target="_blank" rel="noreferrer">WhatsApp</a>
          {f.invited ? <span className="tbinv">приглашён</span> : <button className="mini" onClick={() => setInv(inv === f.id ? 0 : f.id)}>Пригласить сразу</button>}</div>
        {inv === f.id && <Invite start={{ name: f.name, phone: f.phone, city: r.city || '', dir: 'art' }} done={() => setInv(0)} />}
      </div>)}</div>}
    {err && <p className="hrerr">{err}</p>}
    {r.status === 'open' && <button className="ghost mini" onClick={() => confirm('Закрыть заявку? Кто ещё не ответил, получит «уже набрали».') && act(`/staff/requests/${r.id}/close`)}>Закрыть заявку</button>}
  </div>
}
