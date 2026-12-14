import React, { useEffect, useState } from 'react'
import { api } from './api.js'

// Праздник команды (HEAD 04.12: день рождения ARTGAME 15.12; сбор гостей 15:30 — HEAD 14.12, миграция 197) — красный баннер с таймером на самом верху у приглашённых.
// Закрыть нельзя, уходит сам после праздника. Адрес сервер отдаёт только с 12:00 15.12 — баннер сам перезапрашивает его в эту минуту.
// HEAD: «Изменить» — адрес, тексты и кто приглашён.
// HEAD 05.12: только у HEAD — «Свернуть» (тонкая полоса с таймером) и «×» (скрыт до конца сессии); у сотрудников по-прежнему не закрывается.
const VKEY = 'artgame.party.view'
// HEAD 08.12: «Свернуть» помнится и после закрытия приложения (до самого праздника); «×» — по-прежнему до конца сессии.
const getView = () => { try { return sessionStorage.getItem(VKEY) || localStorage.getItem(VKEY) || '' } catch { return '' } }
const TZ = 'Asia/Almaty'
const dayTime = s => new Date(s).toLocaleString('ru-RU', { timeZone: TZ, day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' }).replace(',', ' в')
const two = n => String(n).padStart(2, '0')

export function PartyBanner() {
  const [t, setT] = useState(null)
  const [skew, setSkew] = useState(0)
  const [now, setNow] = useState(Date.now())
  const [edit, setEdit] = useState(false)
  const [view, setView0] = useState(getView)
  const setView = v => { setView0(v); try {
    v ? sessionStorage.setItem(VKEY, v) : sessionStorage.removeItem(VKEY)
    if (v !== 'off') v ? localStorage.setItem(VKEY, v) : localStorage.removeItem(VKEY)
  } catch { /* без памяти */ } }
  const load = () => api('/party').then(x => { setT(x); if (x?.now) setSkew(new Date(x.now) - Date.now()) }, () => {})
  useEffect(() => { load(); const i = setInterval(load, 10 * 60 * 1000); return () => clearInterval(i) }, [])
  useEffect(() => { const i = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(i) }, [])
  const at = now + skew
  const openAt = t && +new Date(t.address_open_at)
  useEffect(() => { if (t && !t.address_open && at >= openAt) load() }, [t && !t.address_open && at >= openAt])   // 12:00 — адрес появится сам
  if (!t || at >= +new Date(t.hide_at)) return null
  const left = Math.max(0, Math.floor((+new Date(t.starts_at) - at) / 1000))
  const d = Math.floor(left / 86400), h = Math.floor(left % 86400 / 3600), m = Math.floor(left % 3600 / 60), s = left % 60
  const addr = t.address_open && t.address
  const head = !!t.can_edit
  if (head && view === 'off') return null
  const clock = left > 0 ? `${d} дн ${two(h)}:${two(m)}:${two(s)}` : 'идёт сейчас'
  if (head && view === 'mini') return <div className="partywrap"><div className="party partymini" role="note" aria-label={t.title}>
    <span><b>{t.title}</b> · {clock}</span>
    <button className="partyctl" onClick={() => setView('')}>Развернуть</button>
    <button className="partyctl partyx" aria-label="Скрыть до конца сессии" onClick={() => setView('off')}>×</button>
  </div></div>
  return <div className="partywrap"><div className="party" role="note" aria-label={t.title}>
    {head && <div className="partyctls"><button className="partyctl" onClick={() => { setEdit(false); setView('mini') }}>Свернуть</button>
      <button className="partyctl partyx" aria-label="Скрыть до конца сессии" onClick={() => setView('off')}>×</button></div>}
    <div className="partyhead"><span className="partykick">Приглашение</span><span className="partywhen">{dayTime(t.starts_at)}</span></div>
    <h2>{t.title}</h2>
    {t.lead && <p className="partylead">{t.lead}</p>}
    {left > 0 ? <div className="partytimer" aria-label="До начала">
      {[[d, 'дн'], [two(h), 'ч'], [two(m), 'мин'], [two(s), 'сек']].map(([v, u]) => <div key={u}><b>{v}</b><span>{u}</span></div>)}
    </div> : <div className="partynow">Праздник уже идёт — ждём тебя!</div>}
    <div className="partyrows">
      <div><span>Где</span>{addr ? <p>{addr}<a className="partymap" href={t.map_url || ('https://2gis.kz/search/' + encodeURIComponent(addr))} target="_blank" rel="noreferrer">Открыть на карте ›</a></p>
        : <p>Пока секрет. Адрес появится здесь сам {dayTime(t.address_open_at)}</p>}</div>
      {t.dress && <div><span>Дресс-код</span><p>{t.dress}</p></div>}
      {t.gift && <div><span>Подарок</span><p>{t.gift}</p></div>}
    </div>
    {t.can_edit && <button className="partyedit" onClick={() => setEdit(!edit)}>{edit ? 'Закрыть правку' : 'Изменить · адрес и кто приглашён'}</button>}
    {edit && <PartyEdit onSaved={load} />}
  </div></div>
}

function PartyEdit({ onSaved }) {
  const [a, setA] = useState(null)
  const [f, setF] = useState({})
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [all, setAll] = useState(false)
  useEffect(() => { api('/party/admin').then(x => { setA(x); setF({ title: x.party.title, address: x.party.address, map_url: x.party.map_url || '', lead: x.party.lead, dress: x.party.dress, gift: x.party.gift }) }, e => setMsg(e.message)) }, [])
  if (!a) return <div className="partybox">{msg || 'Загрузка…'}</div>
  const save = () => { setBusy(true); setMsg('')
    api('/party/' + a.party.id, { method: 'POST', body: f }).then(() => { setMsg('Сохранено'); onSaved() }, e => setMsg(e.message)).finally(() => setBusy(false)) }
  const flip = (x, on) => api(`/party/${a.party.id}/who`, { method: 'POST', body: { person_id: x.id, invited: on } }).then(r => setA({ ...a, ...r }), e => setMsg(e.message))
  const inv = a.people.filter(x => x.invited), out = a.people.filter(x => !x.invited)
  const row = x => <label key={x.id} className="check partyperson"><input type="checkbox" checked={x.invited} onChange={e => flip(x, e.target.checked)} />
    <span>{x.full_name}<em className="small muted"> · {x.role_title || x.role_code}{x.added && x.skipped ? ' · позвали отдельно' : ''}</em></span></label>
  return <div className="partybox">
    <label>Адрес — увидят сами {dayTime(a.party.address_open_at)}</label>
    <textarea rows={2} value={f.address} placeholder="Например: Алматы, пр. Достык 1, ресторан …" onChange={e => setF({ ...f, address: e.target.value })} />
    <label>Ссылка на место — 2ГИС → «Поделиться» → «Копировать ссылку». Пусто — поиск адреса в 2ГИС</label>
    <input value={f.map_url} placeholder="https://2gis.kz/…" onChange={e => setF({ ...f, map_url: e.target.value })} />
    <label>Заголовок</label><input value={f.title} onChange={e => setF({ ...f, title: e.target.value })} />
    <label>Приглашение</label><textarea rows={3} value={f.lead} onChange={e => setF({ ...f, lead: e.target.value })} />
    <label>Дресс-код</label><textarea rows={2} value={f.dress} onChange={e => setF({ ...f, dress: e.target.value })} />
    <label>Подарок</label><textarea rows={2} value={f.gift} onChange={e => setF({ ...f, gift: e.target.value })} />
    <button disabled={busy} onClick={save}>{busy ? 'Сохраняю…' : 'Сохранить'}</button>
    {msg && <p className="small">{msg}</p>}
    <h3>Приглашены · {a.count}</h3>
    <p className="small muted">Все, кроме саппортов. Галочка — позвать или убрать человека.</p>
    {inv.map(row)}
    {out.length > 0 && <button className="ghost mini" onClick={() => setAll(!all)}>{all ? 'Скрыть' : `Не приглашены · ${out.length}`}</button>}
    {all && out.map(row)}
  </div>
}
