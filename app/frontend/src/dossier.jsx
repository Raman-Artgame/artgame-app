import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { Sheet } from './ui.jsx'
import './dossier.css'

// Одно досье на человека (HEAD 28.11 «обязательно»): База + анкета + приложение одной карточкой.
// Открывается из «Базы», карточки кандидата и «Команды». Только чтение — править там же, где правил.
const d2 = iso => iso ? new Date(iso).toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit', year: '2-digit' }) : ''
const fmt = ph => ph && ph.length === 11 ? `+7 ${ph.slice(1, 4)} ${ph.slice(4, 7)} ${ph.slice(7, 9)} ${ph.slice(9)}` : ph
const p7 = ph => ph && ph.length === 11 ? '7' + ph.slice(1) : ''
const IC = { form: '✎', meet: '☏', trial: '◐', guest: '◑', hired: '✓', app: '⌂', shift: '▣', rate: '★', offer: '↗', offerno: '↘', no: '✕', reserve: '…', head: '!' }
const st = n => n ? <span className="dsstars">{[1, 2, 3, 4, 5].map(i => <i key={i} className={n >= i - 0.25 ? 'on' : ''}>★</i>)}<b>{n}</b></span> : <em className="muted small">нет оценок</em>

// Карта человека — колесо баланса (HEAD 01.12): 12 осей по 1–5, тёмная тема, подписи вокруг
export function Radar({ axes, size = 300, max = 10 }) {
  const n = axes.length, c = size / 2, R = size / 2 - 58
  const pt = (i, v) => { const a = -Math.PI / 2 + (2 * Math.PI * i) / n, r = R * (v / max); return [c + r * Math.cos(a), c + r * Math.sin(a)] }
  const poly = axes.map(([, v], i) => pt(i, v || 0).join(',')).join(' ')
  return <svg className="radar" viewBox={`-46 -6 ${size + 92} ${size + 12}`} role="img" aria-label="Колесо баланса">
    {[.2, .4, .6, .8, 1].map(l => <polygon key={l} points={axes.map((_, i) => pt(i, l * max).join(',')).join(' ')} className={'rg' + (l === 1 ? ' out' : '')} />)}
    {axes.map((_, i) => { const [x, y] = pt(i, max); return <line key={i} x1={c} y1={c} x2={x} y2={y} className="ra" /> })}
    <polygon points={poly} className="rv" />
    {axes.map(([t, v], i) => { const [x, y] = pt(i, v || 0); return v ? <circle key={i} cx={x} cy={y} r="3.2" className={'rd' + (v <= max * .5 ? ' lo' : v >= max * .9 ? ' hi' : '')} /> : null })}
    {axes.map(([t, v], i) => { const a = -Math.PI / 2 + (2 * Math.PI * i) / n, x = c + (R + 12) * Math.cos(a), y = c + (R + 12) * Math.sin(a)
      const anchor = Math.abs(Math.cos(a)) < .2 ? 'middle' : Math.cos(a) > 0 ? 'start' : 'end'
      return <text key={'t' + i} x={x} y={y + (Math.sin(a) > .5 ? 10 : Math.sin(a) < -.5 ? -4 : 4)} textAnchor={anchor} className="rt">
        <tspan>{t}</tspan><tspan className={'rn' + (v && v <= max * .5 ? ' lo' : '')} dx="4">{v ?? '—'}</tspan></text> })}
  </svg>
}

export function DossierBtn({ q, label = 'Досье' }) {
  const [on, setOn] = useState(false)
  return <>
    <button className="ghost mini dsbtn" onClick={e => { e.stopPropagation(); setOn(true) }}>{label}</button>
    {on && <Dossier q={q} close={() => setOn(false)} />}
  </>
}

export function Dossier({ q, close }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => { api('/hr/dossier?' + new URLSearchParams(q)).then(setD, e => setErr(e.message)) }, [JSON.stringify(q)])
  return <Sheet title="Досье" onClose={close} wide>
    {!d ? <p className="muted">{err || 'Собираю всё о человеке…'}</p> : <Body d={d} />}
  </Sheet>
}

// Надёжность по фактам (HEAD 28.11 «5. Обязательно»): минусы и плюсы — что было на деле, не только слова в базе
function Rely({ r }) {
  if (!r) return null
  const lbl = r.value === 'risk' ? 'Ненадёжный' : r.value === 'ok' ? 'Надёжный' : r.facts.length ? 'Решай сам: есть и плюсы, и минусы' : 'Фактов пока нет'
  return <section className={'dsrely v-' + (r.value || 'mix')}><h4>Надёжность</h4>
    <p className="dsrelyh"><b>{lbl}</b>{r.by_head && <em> · решение HEAD{r.facts_value && r.facts_value !== r.value ? `, по фактам — ${r.facts_value === 'risk' ? 'ненадёжный' : 'надёжный'}` : ''}</em>}</p>
    {r.facts.length > 0 && <ul className="dsfacts">{r.facts.map((f, i) => <li key={i} className={f.sign < 0 ? 'neg' + (f.strong ? ' strong' : '') : 'pos'}>
      <i>{f.sign < 0 ? '−' : '+'}</i>{f.text}</li>)}</ul>}
  </section>
}

function Body({ d }) {
  const w = d.work
  return <div className="ds">
    <div className="dshead">
      <span className="dsava">{d.photos[0] ? <img src={d.photos[0]} alt="" /> : (d.name || '?').trim()[0]?.toUpperCase()}</span>
      <div><h3>{d.name}</h3>
        <p className="small muted">{[d.city, d.app?.nick && '@' + d.app.nick, d.app && `в приложении с ${d2(d.app.since)}`].filter(Boolean).join(' · ')}</p>
        <i className={'dsnow t-' + d.now.tone}>{d.now.label}{d.now.note ? ` · ${d.now.note}` : ''}</i></div>
    </div>
    {d.phone && <div className="dscontact"><b>{fmt(d.phone)}</b>
      <a className="btn ghost mini" href={`tel:+${p7(d.phone)}`}>Позвонить</a>
      <a className="btn ghost mini" href={`https://wa.me/${p7(d.phone)}`} target="_blank" rel="noreferrer">WhatsApp</a>
      <a className="btn ghost mini" href={`https://t.me/+${p7(d.phone)}`} target="_blank" rel="noreferrer">Telegram</a></div>}
    {d.phones.length > 1 && <p className="small muted">Ещё номера: {d.phones.slice(1).map(fmt).join(', ')}</p>}

    <div className="dstiles">
      <div><span>Смен</span><b>{w.shifts}</b><em>{w.hours ? `${w.hours} ч` : '—'}</em></div>
      <div><span>Проектов</span><b>{d.projects.length}</b><em>{w.last ? `последняя ${d2(w.last)}` : 'не выходил'}</em></div>
      <div><span>Оценка</span><b>{d.stars ?? '—'}</b><em>{d.stars_n ? `оценок: ${d.stars_n}` : 'нет'}</em></div>
      <div><span>«Нужны люди»</span><b>{d.offers.yes}</b><em>{d.offers.yes + d.offers.no + d.offers.silent ? `да ${d.offers.yes} · нет ${d.offers.no} · молчал ${d.offers.silent}` : 'не звали'}</em></div>
    </div>
    {(w.rejected > 0 || w.wait > 0) && <p className="small muted">{w.rejected ? `Отклонённых смен: ${w.rejected}. ` : ''}{w.wait ? `На проверке: ${w.wait}.` : ''}</p>}

    {d.photos.length > 1 && <div className="dsphotos">{d.photos.map(u => <img key={u} src={u} alt="" loading="lazy" />)}</div>}

    <Rely r={d.reliable} />

    {d.wheel && <section className="dswheel"><h4>Карта человека · оценок: {d.wheel.n}</h4>
      <Radar axes={d.wheel.axes} />
      <p className="small">{d.wheel.best.length > 0 && <>Сильное: <b className="ok">{d.wheel.best.join(', ')}</b>. </>}
        {d.wheel.weak.length > 0 && <>Подтянуть: <b className="why">{d.wheel.weak.join(', ')}</b>.</>}{d.wheel.avg ? ` Среднее ${d.wheel.avg}.` : ''}</p></section>}

    {d.base.length > 0 && <section><h4>В базе</h4>
      {d.base.map(b => <div key={b.id} className="dsbase">
        <p><b>{b.dir}</b> · {b.status || '—'}{b.sheet_status && b.sheet_status !== b.status ? ` (в таблице «${b.sheet_status}»)` : ''}
          {b.reliable === 'risk' && <i className="dsrisk">ненадёжный</i>}{b.reliable === 'ok' && <i className="dsok">надёжный</i>}</p>
        {b.why && <p className="dswhy"><b>Почему:</b> {b.why}</p>}
        {b.comment ? <p className="dscomment">{b.comment}</p> : <p className="muted small">Комментария нет.</p>}
        <p className="small muted">{[b.age && `возраст ${b.age}`, b.last_contact && b.last_contact !== '—' && `контакт: ${b.last_contact}`].filter(Boolean).join(' · ')}
          {b.portfolio && /^https?:/.test(b.portfolio) && <> · <a href={b.portfolio} target="_blank" rel="noreferrer">портфолио ↗</a></>}</p>
      </div>)}</section>}

    {d.cands.length > 0 && <section><h4>Анкеты</h4>
      {d.cands.map(c => <p key={c.id} className="dsrow"><span>{d2(c.at)}</span><b>{c.dir}</b><i>{c.stage}</i>
        {c.trial_verdict && <em>пробная: {'★'.repeat(c.trial_stars || 0)} {c.trial_verdict}</em>}{c.note && <em>«{c.note}»</em>}</p>)}</section>}

    {d.projects.length > 0 && <section><h4>Проекты</h4>
      {d.projects.map(p => <p key={p.id} className="dsrow"><span>{d2(p.last)}</span><b>{p.title}</b><i>{p.shifts} см.</i>{p.stars && <em>★ {p.stars}</em>}</p>)}</section>}

    {d.reviews.length > 0 && <section><h4>Что говорят кураторы</h4>
      {d.reviews.map((r, i) => <div key={i} className="dsrev"><p>{st(r.stars)}<span className="small muted">{[r.by, r.title, r.src, d2(r.at)].filter(Boolean).join(' · ')}</span></p>
        {r.note && <p className="dscomment">{r.note}</p>}</div>)}</section>}

    {d.events.length > 0 && <section><h4>История</h4>
      <ol className="dstime">{d.events.map((e, i) => <li key={i} className={'k-' + e.kind}><i>{IC[e.kind] || '·'}</i><span>{d2(e.at)}</span>
        <div><b>{e.text}</b>{e.by && <em> · {e.by}</em>}{e.note && <p>{e.note}</p>}</div></li>)}</ol></section>}
    {d.accounts > 1 && <p className="small hrhot">В приложении {d.accounts} аккаунта с этим номером — проверь, не дубль ли.</p>}
  </div>
}
