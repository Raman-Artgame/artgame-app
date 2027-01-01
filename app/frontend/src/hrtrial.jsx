// Пробный день кандидата (HEAD 28.11): куратор ГИП (или кого назначил HEAD) руководит кандидатом на объекте и после смены
// оценивает: звёзды, 7 обязательных пунктов, итог «брать / под вопросом / не брать» и подробный комментарий.
// Карточка — вверху приложения у оценщика, пока не оценено; решение принимает HEAD в «Кандидатах».
import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import './hrtrial.css'
import { WheelSliders } from './team.jsx'

// HEAD 09.12 (Анна: «мне не видно её портфолио»): куратор видит анкету кандидата целиком — фото работ, портфолио, резюме, ответы
export function CandPeek({ id, open: start = false }) {
  const [open, setOpen] = useState(start), [c, setC] = useState(null), [err, setErr] = useState(''), [big, setBig] = useState(null)
  useEffect(() => { if (open && !c) api(`/hr/trials/${id}/cand`).then(setC, e => setErr(e.message)) }, [open])
  return <div className="card trpeek">
    <button className="ghost trpeekbtn" onClick={() => setOpen(!open)}>{open ? '▴ Скрыть анкету' : '▾ Анкета и работы кандидата'}</button>
    {open && (!c ? <p className="small muted">{err || 'Загружаю…'}</p> : <>
      {c.photos.length > 0 ? <div className="trpics all">{c.photos.map(u => <img key={u} src={u} alt="" loading="lazy" onClick={() => setBig(u)} />)}</div>
        : <p className="small muted">Фото работ не прикрепил{c.portfolio ? ' — смотри портфолио по ссылке' : ''}.</p>}
      {c.portfolio && <a className="btn ghost mini" href={c.portfolio} target="_blank" rel="noreferrer">Портфолио: {c.portfolio.replace(/^https?:\/\/(www\.)?/, '').slice(0, 40)}</a>}
      {c.resume_text && <div className="trqa"><h4>Резюме</h4><p className="small">{c.resume_text}</p></div>}
      {c.resume_files.length > 0 && <p className="small muted">Резюме файлом: {c.resume_files.join(', ')} — у HEAD в карточке.</p>}
      {c.qa.map(([t, rows]) => <div key={t} className="trqa"><h4>{t}</h4>{rows.map(([q, a]) => <div key={q} className="trqarow"><span>{q}</span><b>{a}</b></div>)}</div>)}
    </>)}
    {big && <div className="trbig" onClick={() => setBig(null)}><img src={big} alt="" /></div>}
  </div>
}

const dd = d => d ? `${d.slice(8, 10)}.${d.slice(5, 7)}` : ''

// Куратор ГИП подтверждает день, который выбрал кандидат (HEAD 28.11): время, место, что взять — бот сразу пишет кандидату.
function TrialConfirm({ x, close }) {
  const [v, setV] = useState({ day: x.trial_on || '', time: x.time || '09:00', place: x.place || '', bring: x.bring || '' })
  const [err, setErr] = useState(''), [busy, setBusy] = useState(false)
  const [w, setW] = useState(null)
  useEffect(() => { window.scrollTo?.(0, 0) }, [])
  const send = async () => {
    setBusy(true); setErr('')
    try { await api(`/hr/trials/${x.id}/confirm`, { method: 'POST', body: v }); close() } catch (e) { setErr(e.message) }
    setBusy(false)
  }
  return <div className="wrap trform">
    <button className="ghost mini" onClick={close}>← Назад</button>
    <div className="card"><span className="tag">Пробный день · подтверждение</span><h2>{x.full_name}</h2>
      <p className="small muted">{x.dir_title}{x.object ? ` · объект «${x.object}»` : ''}</p>
      <p className="small">Кандидат выбрал <b>{dd(x.trial_on)}</b>. Подтверди или поставь другой день — бот сразу пришлёт ему время, адрес и твой телефон.</p>
      <Contact phone={x.phone} /></div>
    <CandPeek id={x.id} />
    <div className="card trconf">
      <label>День</label><input type="date" value={v.day} onChange={e => setV({ ...v, day: e.target.value })} />
      <label>Во сколько прийти</label><input type="time" value={v.time} onChange={e => setV({ ...v, time: e.target.value })} />
      <label>Адрес / куда подойти</label><input value={v.place} maxLength={200} placeholder="Например: ТРЦ Mega, вход 3, у охраны" onChange={e => setV({ ...v, place: e.target.value })} />
      <label>Что взять с собой</label><input value={v.bring} maxLength={300} placeholder="Рабочая одежда, удостоверение…" onChange={e => setV({ ...v, bring: e.target.value })} /></div>
    {/* HEAD 28.11: куратору этот день не подходит — дать кандидату другое окно, он выберет день сам */}
    <div className="card trconf">{w === null ? <button className="ghost mini" onClick={() => setW({ date_from: '', date_to: '' })}>Предложить кандидату другие дни</button> : <>
      <label>Новое окно дат — кандидат выберет день кнопкой в боте</label>
      <div className="hrwin"><span>с</span><input type="date" value={w.date_from} onChange={e => setW({ ...w, date_from: e.target.value, date_to: w.date_to >= e.target.value ? w.date_to : e.target.value })} />
        <span>по</span><input type="date" min={w.date_from} value={w.date_to} onChange={e => setW({ ...w, date_to: e.target.value })} /></div>
      <button className="ghost" disabled={busy || !w.date_from || !w.date_to} onClick={async () => { setBusy(true); setErr('')
        try { await api(`/hr/trials/${x.id}/move`, { method: 'POST', body: w }); close() } catch (e) { setErr(e.message) } setBusy(false) }}>Отправить кандидату новые дни</button></>}</div>
    <div className="trfoot"><div className="wrap">
      {err && <p className="hrerr">{err}</p>}
      <button disabled={!v.day || !v.time || !v.place.trim() || busy} onClick={send}>{busy ? 'Отправляю…' : 'Подтвердить и отправить кандидату'}</button></div></div>
  </div>
}

// Связь с кандидатом (HEAD 28.11 «для куратора ГИП нужны контакты»): номер крупно, сразу под именем — звонок, WhatsApp, Telegram.
const p7 = ph => (ph || '').replace(/\D/g, '').replace(/^8(?=\d{10}$)/, '7')
const fmtPh = ph => { const d = p7(ph); return d.length === 11 ? `+7 ${d.slice(1, 4)} ${d.slice(4, 7)} ${d.slice(7, 9)} ${d.slice(9)}` : ph }
export function Contact({ phone }) {
  if (!phone) return <p className="small hrerr">Телефона кандидата нет — спроси у HEAD.</p>
  const d = p7(phone)
  return <div className="trcontact"><span className="small muted">Телефон кандидата</span><a className="trphone" href={`tel:+${d}`}>{fmtPh(phone)}</a>
    <div className="trcbtns"><a className="btn mini" href={`tel:+${d}`}>Позвонить</a>
      <a className="btn ghost mini" href={`https://wa.me/${d}`} target="_blank" rel="noreferrer">WhatsApp</a>
      <a className="btn ghost mini" href={`https://t.me/+${d}`} target="_blank" rel="noreferrer">Telegram</a></div></div>
}

// Рекомендация куратора после гостевой недели (HEAD 28.11): звёзды, итог, комментарий — решает HEAD.
const VERD = [['take', 'Брать'], ['maybe', 'Под вопросом'], ['no', 'Не брать']]
function GuestForm({ x, close }) {
  const [v, setV] = useState({ stars: 0, verdict: '', comment: '' })
  const [err, setErr] = useState(''), [busy, setBusy] = useState(false)
  useEffect(() => { window.scrollTo?.(0, 0) }, [])
  const need = Math.max(0, 60 - v.comment.trim().replace(/\s+/g, ' ').length)
  const send = async () => {
    setBusy(true); setErr('')
    try { await api(`/hr/trials/${x.id}/guest`, { method: 'POST', body: v }); close() } catch (e) { setErr(e.message) }
    setBusy(false)
  }
  return <div className="wrap trform">
    <button className="ghost mini" onClick={close}>← Назад</button>
    <div className="card"><span className="tag">Гостевая неделя · смен: {x.shifts}</span><h2>{x.full_name}</h2>
      <p className="small muted">{x.dir_title}. Твоя рекомендация уходит HEAD — он решает: принять, продлить или отказ. Человек её не видит.</p></div>
    <CandPeek id={x.id} />
    <div className="card"><h3>Как отработал неделю</h3>
      <div className="trstars">{[1, 2, 3, 4, 5].map(n => <button key={n} type="button" className={n <= v.stars ? 'on' : ''} aria-label={`${n} из 5`} onClick={() => setV({ ...v, stars: n })}>★</button>)}</div></div>
    <div className="card"><h3>Брать в команду?</h3>
      <div className="trseg big">{VERD.map(([m, t]) => <button key={m} type="button" className={(v.verdict === m ? 'on ' : '') + m} onClick={() => setV({ ...v, verdict: m })}>{t}</button>)}</div>
      <textarea rows={5} value={v.comment} onChange={e => setV({ ...v, comment: e.target.value })} placeholder="Выходил вовремя, проклейку освоил, по фону ещё медленно. Брать саппортом…" />
      <p className={'small ' + (need ? 'muted' : 'trok')}>{need ? `Ещё ${need} знаков` : '✓ Достаточно подробно'}</p></div>
    <div className="trfoot"><div className="wrap">{err && <p className="hrerr">{err}</p>}
      <button disabled={!v.stars || !v.verdict || need > 0 || busy} onClick={send}>{busy ? 'Отправляю…' : 'Отправить рекомендацию HEAD'}</button></div></div>
  </div>
}

// Первый выход гостя (HEAD 01.12 «мне нужны итоговые решения»): куратор сам договаривается с человеком и вписывает день и место —
// бот сразу шлёт ему указания с условиями, человек попадает в команду объекта.
function GuestDay({ x, close }) {
  const [v, setV] = useState({ day: '', note: x.first_note || '' })
  const [err, setErr] = useState(''), [busy, setBusy] = useState(false)
  useEffect(() => { window.scrollTo?.(0, 0) }, [])
  const send = async () => {
    setBusy(true); setErr('')
    try { await api(`/hr/trials/${x.id}/guest-day`, { method: 'POST', body: v }); close() } catch (e) { setErr(e.message) }
    setBusy(false)
  }
  return <div className="wrap trform">
    <button className="ghost mini" onClick={close}>← Назад</button>
    <div className="card"><span className="tag">Гостевая неделя · первый выход</span><h2>{x.full_name}</h2>
      <p className="small muted">{x.dir_title}{x.object ? ` · объект «${x.object}»` : ''}</p>
      <p className="small">HEAD позвал его на гостевую неделю. Созвонись, договорись о первом выходе и впиши день и место — бот сразу пришлёт ему указания, условия и твой телефон, а на объекте он появится у тебя в команде.</p>
      <Contact phone={x.phone} /></div>
    <CandPeek id={x.id} />
    <div className="card trconf">
      <label>День первого выхода</label><input type="date" value={v.day} onChange={e => setV({ ...v, day: e.target.value })} />
      <label>Куда и во сколько</label><input value={v.note} maxLength={200} placeholder="Например: ТРЦ Mega, вход 3, в 9:00" onChange={e => setV({ ...v, note: e.target.value })} /></div>
    <div className="trfoot"><div className="wrap">{err && <p className="hrerr">{err}</p>}
      <button disabled={!v.day || v.note.trim().length < 3 || busy} onClick={send}>{busy ? 'Отправляю…' : 'Отправить ему указания'}</button></div></div>
  </div>
}

// Кабинет гостя (HEAD 01.12 «пусть там так же будут условия: оплата и так далее»): первый выход, куратор, что взять, условия
export function GuestTerms() {
  const [d, setD] = useState(null)
  useEffect(() => { api('/hr/guest/me').then(setD, () => {}) }, [])
  if (!d?.guest) return <p className="small muted">Гостевая неделя: отмечай смены — они оплачиваются по понедельникам. Герой, ранги и учёба откроются, когда тебя примут в команду.</p>
  const p = p7(d.curator_phone)
  return <div className="trguest">
    <p className="small"><span className="muted">Первый выход: </span>{d.first_on ? <b>{dd(d.first_on)}{d.note ? `, ${d.note}` : ''}</b>
      : <>куратор {d.curator || ''} свяжется и договорится о дне и месте</>}</p>
    {d.curator && <p className="small"><span className="muted">Куратор: </span>{d.curator}{p && <> · <a href={`tel:+${p}`}>{fmtPh(d.curator_phone)}</a></>}</p>}
    <p className="small"><span className="muted">С собой: </span>{d.bring}</p>
    <ul className="trterms">{d.terms.map(t => <li key={t}>{t}</li>)}</ul></div>
}

export function TrialInbox({ me, children }) {
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(null)
  const load = () => api('/hr/trials').then(x => setItems(x.items || []), () => setItems([]))
  useEffect(() => { if (!me._view_as) load() }, [])
  // одна и та же структура всегда — приложение под карточкой не пересоздаётся, когда список пришёл
  const cur = items.find(x => x.id === open)
  return <>{!open && items.length > 0 && <div className="wrap trinbox">{items.map(x => <button key={x.id} className={'trcard' + (['wait', 'guestday'].includes(x.state) ? ' wait' : '')} onClick={() => setOpen(x.id)}>
    <span className="tag">{x.state === 'guestday' ? 'Гостевая неделя · договорись о первом выходе' : x.state === 'guest' ? `Гостевая неделя · смен: ${x.shifts}` : <>{x.state === 'wait' ? 'Подтверди пробный день' : 'Пробный день'} · {dd(x.trial_on) || 'дата уточняется'}{x.time ? `, ${x.time}` : ''}</>}</span>
    <b>{x.full_name}</b><em>{x.dir_title}{x.object ? ` · ${x.object}` : ''}</em>
    <span className="trgo">{x.state === 'guestday' ? 'Созвонись, впиши день и место — бот отправит ему указания →' : x.state === 'guest' ? 'Неделя закончилась. Дай рекомендацию HEAD: брать ли в команду →' : x.state === 'wait' ? 'Кандидат выбрал этот день. Подтверди время и место или предложи другой →' : 'Ты руководишь им на объекте. После смены — оценить →'}</span></button>)}</div>}
    {open && (cur?.state === 'guestday' ? <GuestDay x={cur} close={() => { setOpen(null); load() }} /> : cur?.state === 'wait' ? <TrialConfirm x={cur} close={() => { setOpen(null); load() }} /> :
      cur?.state === 'guest' ? <GuestForm x={cur} close={() => { setOpen(null); load() }} /> : <TrialForm id={open} close={() => { setOpen(null); load() }} />)}
    <div className="trapp" hidden={!!open}>{children}</div></>
}

function TrialForm({ id, close }) {
  const [c, setC] = useState(null)
  const [v, setV] = useState({ stars: 0, wheel: {}, verdict: '', comment: '', next_kind: '', next_day: '', next_note: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [sure, setSure] = useState(false)
  const today = new Date(Date.now() + 5 * 36e5).toISOString().slice(0, 10)   // Алматы
  useEffect(() => { api(`/hr/trials/${id}`).then(setC, e => setErr(e.message)); window.scrollTo?.(0, 0) }, [])
  if (!c) return <div className="wrap"><div className="card muted">{err || 'Загрузка…'}</div></div>
  const left = c.wheel.filter(([k]) => !v.wheel[k]).length
  const need = Math.max(0, c.comment_min - v.comment.trim().replace(/\s+/g, ' ').length)
  const nextOk = v.next_kind && (v.next_kind !== 'date' || v.next_day >= today)
  const ready = v.stars && !left && v.verdict && !need && nextOk
  const send = async () => {
    setBusy(true); setErr('')
    try { await api(`/hr/trials/${id}`, { method: 'POST', body: { ...v, next_day: v.next_kind === 'date' ? v.next_day : null } }); close() } catch (e) { setErr(e.message) }
    setBusy(false)
  }
  const noshow = async () => {
    setBusy(true); setErr('')
    try { await api(`/hr/trials/${id}/noshow`, { method: 'POST' }); close() } catch (e) { setErr(e.message) }
    setBusy(false)
  }
  return <div className="wrap trform">
    <button className="ghost mini" onClick={close}>← Назад</button>
    <div className="card"><span className="tag">Пробный день · {c.trial_on ? `${c.trial_on.slice(8, 10)}.${c.trial_on.slice(5, 7)}` : ''}</span>
      <h2>{c.full_name}</h2><p className="small muted">{c.dir_title}{c.object ? ` · объект «${c.object}»` : ''}{c.time ? ` · в ${c.time}` : ''}</p>
      <Contact phone={c.phone} />
      {c.brief.length > 0 && <div className="trbrief">{c.brief.map(([k, x]) => <div key={k}><span>{k}</span><b>{x}</b></div>)}</div>}
      <CandPeek id={c.id} />
      <p className="small muted">Ты руководишь кандидатом в этот день. Оценка уходит HEAD — он решает, брать ли. Кандидат её не видит.</p>
      <div className="hrrow">
        {sure ? <button className="hot mini" disabled={busy} onClick={noshow}>Да, не пришёл — сообщить HEAD</button> :
          <button className="ghost mini" onClick={() => setSure(true)}>Не пришёл</button>}</div></div>

    <div className="card"><h3>Общая оценка</h3>
      <div className="trstars">{[1, 2, 3, 4, 5].map(n => <button key={n} type="button" className={n <= v.stars ? 'on' : ''} aria-label={`${n} из 5`} onClick={() => setV({ ...v, stars: n })}>★</button>)}</div></div>

    {/* HEAD 01.12 «по колесу баланса… чтобы карта человека рисовалась»: 12 пунктов по 1–5 */}
    <div className="card"><h3>Колесо баланса</h3><p className="small muted">Каждый пункт от 1 до 10: 1–4 — плохо, 5–7 — нормально, 8–10 — отлично. Из них рисуется карта человека.</p>
      {/* HEAD 08.12: ползунки вместо кнопок 1–10 */}
      <WheelSliders items={c.wheel} value={v.wheel} set={w => setV({ ...v, wheel: w })} /></div>

    <div className="card"><h3>Итог: подходит человек?</h3>
      <div className="trseg big">{Object.entries(c.verdicts).map(([m, mt]) => <button key={m} type="button" className={(v.verdict === m ? 'on ' : '') + m}
        onClick={() => setV({ ...v, verdict: m })}>{mt}</button>)}</div>
      <label className="small muted trlbl">Подробный комментарий: что делал, что получилось, что нет, брать ли и почему</label>
      <textarea rows={6} value={v.comment} onChange={e => setV({ ...v, comment: e.target.value })}
        placeholder="Например: пришёл в 9:05, сразу включился в подготовку. Проклейку делал аккуратно, но медленно. Кисть держит уверенно, фон ровный. Указания понимает с первого раза…" />
      <p className={'small ' + (need ? 'muted' : 'trok')}>{need ? `Ещё ${need} знаков` : '✓ Достаточно подробно'}</p></div>

    {/* HEAD 01.12: обязательно — когда следующий выход, если договорились */}
    <div className="card trnext"><h3>Следующий выход</h3>
      <div className="trseg big">{[['date', 'Договорились'], ['wait', 'Пока нет'], ['none', 'Не звать']].map(([m, t]) =>
        <button key={m} type="button" className={(v.next_kind === m ? 'on ' : '') + (m === 'date' ? 'yes' : m === 'none' ? 'no' : 'part')} onClick={() => setV({ ...v, next_kind: m })}>{t}</button>)}</div>
      {v.next_kind === 'date' && <><label className="small muted trlbl">Какого числа выходит</label>
        <input type="date" min={today} value={v.next_day} onChange={e => setV({ ...v, next_day: e.target.value })} /></>}
      {v.next_kind && <input value={v.next_note} maxLength={200} onChange={e => setV({ ...v, next_note: e.target.value })}
        placeholder={v.next_kind === 'date' ? 'Куда и во сколько: «Школа BI, 9:00»' : v.next_kind === 'wait' ? 'Например: свободен с 7 декабря, ждёт звонка' : 'Почему: коротко'} />}
      <p className="small muted">{v.next_kind === 'wait' ? 'HEAD решит и сообщит кандидату.' : v.next_kind === 'date' ? 'HEAD увидит дату на Пульте.' : 'Обязательно: HEAD должен знать, что дальше.'}</p></div>

    <div className="trfoot"><div className="wrap">
      {err && <p className="hrerr">{err}</p>}
      {!ready && <p className="small muted trleft">{[!v.stars && 'звёзды', left && `пункты (${left})`, !v.verdict && 'итог', need && 'комментарий', !nextOk && 'следующий выход'].filter(Boolean).join(' · ')}</p>}
      <button disabled={!ready || busy} onClick={send}>{busy ? 'Отправляю…' : 'Отправить оценку HEAD'}</button></div></div>
  </div>
}
