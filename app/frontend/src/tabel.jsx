import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { Sheet } from './ui.jsx'
import { Plan } from './plan.jsx'
import './tabel.css'

// Табель месяца (HEAD 01.12: «как табель: кто где и как был, какая выработка… база лидерборда»). Всё — из смен, руками не ведётся.
// Строки — люди, столбцы — дни; клетка — часы (или м² / КПД / звёзды), цвет — КПД к норме, полоска — ночь, пунктир — на проверке,
// серая — выходной (отмечен заранее), красная — не вышел и выходной не отметил. Нажал клетку — что было в этот день.

const ym = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
const shiftM = (m, k) => { const [y, mm] = m.split('-').map(Number); return ym(new Date(y, mm - 1 + k, 1)) }
const MONTH = m => new Date(m + '-01T12:00').toLocaleDateString('ru-RU', { month: 'long', year: 'numeric' })
const num = x => x == null ? '—' : String(Math.round(x * 10) / 10).replace('.', ',')
const pct = k => k == null ? '—' : Math.round(k * 100) + '%'
const MODES = [['h', 'Часы'], ['m2', 'м²'], ['kpd', 'КПД'], ['stars', '★']]
const ZONES = [['', 'Все'], ['mural', 'Роспись'], ['print', 'Печать'], ['shop', 'Мастерская'], ['design', 'Дизайн']]
const kcls = k => k == null ? 'nk' : k >= 1.05 ? 'hi' : k >= 0.85 ? 'mid' : 'lo'
const ST = { submitted: 'на проверке', approved: 'утверждено' }

function MonthBar({ m, setM }) {
  return <div className="tzmonth"><button className="ghost mini" onClick={() => setM(shiftM(m, -1))}>‹</button>
    <b>{MONTH(m)}</b><button className="ghost mini" onClick={() => setM(shiftM(m, 1))} disabled={m >= ym()}>›</button></div>
}

function cellText(c, mode) {
  if (c.st === 'off') return 'В'
  if (c.st === 'absent') return '✕'
  if (c.st !== 'work' && c.st !== 'pend') return ''
  return mode === 'm2' ? (c.m2 ? num(c.m2) : '·') : mode === 'kpd' ? (c.kpd != null ? Math.round(c.kpd * 100) : '·') : mode === 'stars' ? (c.stars ? num(c.stars) : '·') : num(c.h)
}

function cellTitle(c, day, objt) {
  if (c.st === 'off') return `${day}: выходной${c.late ? ' (отмечен поздно)' : ''}`
  if (c.st === 'absent') return `${day}: не вышел, выходной не отмечен`
  if (c.st !== 'work' && c.st !== 'pend') return ''
  return `${day}: ${num(c.h)} ч${c.night ? `, ночь ${num(c.night)} ч` : ''}${c.m2 ? `, ${num(c.m2)} м²` : ''}${c.kpd != null ? `, КПД ${pct(c.kpd)}` : ''}`
    + `${c.stars ? `, ★${num(c.stars)}` : ''}${c.objs?.length ? ' · ' + c.objs.map(o => objt?.[o] ? `№${o} ${objt[o]}` : `№${o}`).join(', ') : ''}${c.st === 'pend' ? ' · на проверке' : ''}`
}

function Cell({ c, mode, onOpen, title }) {
  const cls = c.st === 'work' || c.st === 'pend' ? 'tc ' + kcls(c.kpd) + (c.st === 'pend' ? ' pend' : '') + (c.night > 0 ? ' night' : '') + (c.road ? ' road' : '')
    : c.st === 'off' ? 'tc off' + (c.late ? ' late' : '') : c.st === 'absent' ? 'tc abs' : c.st === 'future' ? 'tc fut' : 'tc none'
  const click = c.st === 'work' || c.st === 'pend' || c.st === 'off'
  return <td className={cls} title={title} onClick={click ? onOpen : undefined}>{cellText(c, mode)}</td>
}

function Legend() {
  return <div className="tzlegend small muted">
    <span><i className="tc hi" />выше нормы</span><span><i className="tc mid" />в норме</span><span><i className="tc lo" />ниже нормы</span>
    <span><i className="tc nk" />без нормы (м² не внесены)</span><span><i className="tc night" />ночь 22–06</span><span><i className="tc pend" />на проверке</span>
    <span><i className="tc off">В</i>выходной</span><span><i className="tc abs">✕</i>не вышел, выходной не отмечен</span>
  </div>
}

// Что было в этот день: объект, время, этап, м² против нормы, звёзды, кто проверил, фото
function Day({ pid, d, onClose }) {
  const [x, setX] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => { api(`/tabel/day?person_id=${pid}&day=${d}`).then(setX, e => setErr(e.message)) }, [pid, d])
  const t = s => new Date(s).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })
  const title = new Date(d + 'T12:00').toLocaleDateString('ru-RU', { day: 'numeric', month: 'long', weekday: 'short' })
  return <Sheet title={x ? `${x.person} · ${title}` : title} onClose={onClose}>
    {err && <p className="small muted">{err}</p>}
    {!x && !err && <p className="small muted">Загрузка…</p>}
    {x?.off && <p className="small"><span className="tag">Выходной</span>{x.off.late ? ' отмечен после срока' : ' отмечен заранее'}</p>}
    {x && !x.shifts.length && !x.off && <p className="small muted">Смен нет.</p>}
    {x?.shifts.map(s => <div key={s.id} className="tzday">
      <div className="tzkv"><span>Объект</span><b>{s.object_id ? `№ ${s.object_id} ${s.obj || ''}` : 'Без объекта'}</b></div>
      <div className="tzkv"><span>Время</span><b>{t(s.started_at)}–{s.ended_at ? t(s.ended_at) : '…'} · {num(s.hours)} ч{s.night ? ` · ночь ${num(s.night)} ч` : ''}{s.kind === 'road' ? ' · дорога' : ''}</b></div>
      {(s.stage_title || s.complexity) && <div className="tzkv"><span>Этап / сложность</span><b>{[s.stage_title, s.complexity, s.at_height && 'высота', s.outdoor && 'улица'].filter(Boolean).join(' · ')}</b></div>}
      {(s.m2 != null || s.plan != null) && <div className="tzkv"><span>Сделано / норма</span><b>{num(s.m2)} м² / {num(s.plan)} м²{s.kpd != null ? ` · КПД ${pct(s.kpd)}` : ''}</b></div>}
      {s.work_done && <div className="tzkv"><span>Что сделал</span><b>{s.work_done}</b></div>}
      {progressText(s) && <><ShiftChart x={s} />{s.progress_by && <p className="small muted">Этапы поправил {s.progress_by}</p>}</>}
      <div className="tzkv"><span>Оценка</span><b>{s.cur_stars ? '★'.repeat(s.cur_stars) + '☆'.repeat(5 - s.cur_stars) : '—'}{s.cur_by ? ` · ${s.cur_by}` : ''}{s.cur_note ? ` «${s.cur_note}»` : ''}</b></div>
      <div className="tzkv"><span>Статус</span><b>{ST[s.status] || s.status}{s.checked_by ? ` · ${s.checked_by}` : ''}</b></div>
      {(s.photo_before_url || s.photo_after_url) && <div className="tzph">
        {s.photo_before_url && <a href={s.photo_before_full} target="_blank" rel="noreferrer"><img src={s.photo_before_url} alt="до" /><span className="small muted">до</span></a>}
        {s.photo_after_url && <a href={s.photo_after_full} target="_blank" rel="noreferrer"><img src={s.photo_after_url} alt="после" /><span className="small muted">после</span></a>}</div>}
    </div>)}
  </Sheet>
}

function csv(t) {
  const head = ['Сотрудник', 'Роль', ...t.days.map(d => d.d), 'Дней', 'Часы', 'Смен', 'Ночь ч', 'м²', 'КПД %', 'Звёзды', 'Объектов', 'Выходных', 'Не вышел']
  const rows = t.rows.map(r => [r.name, r.role_title || '', ...r.cells.map(c => c.st === 'off' ? 'В' : c.st === 'absent' ? 'Н' : c.h != null ? String(c.h).replace('.', ',') : ''),
    r.tot.days, num(r.tot.hours), num(r.tot.shifts), num(r.tot.night), num(r.tot.m2), r.tot.kpd != null ? Math.round(r.tot.kpd * 100) : '', num(r.tot.stars),
    r.tot.objects, r.tot.off, r.tot.absent])
  const text = '﻿' + [head, ...rows].map(x => x.map(v => `"${String(v ?? '').replace(/"/g, '""')}"`).join(';')).join('\n')
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }))
  a.download = `tabel-${t.ym}.csv`
  a.click()
}

// «Факт» — что было (из смен), «План» — кто где вперёд (HEAD 22.12). Что открыто — помнит вкладка браузера
export function Tabel({ start = 'fact' }) {   // МОП (HEAD 28.12) — сразу «План»: кто где и кто свободен
  const [v, setV] = useState(() => sessionStorage.getItem('artgame.tabel') || start)
  const pick = k => { setV(k); sessionStorage.setItem('artgame.tabel', k) }
  const sw = <div className="chips plsw">{[['fact', 'Факт'], ['plan', 'План']].map(([k, n]) => <button key={k} className={v === k ? 'on' : ''} onClick={() => pick(k)}>{n}</button>)}</div>
  return v === 'plan' ? <Plan title="Табель" sw={sw} /> : <Fact sw={sw} />
}

function Fact({ sw }) {
  const [m, setM] = useState(ym())
  const [zone, setZone] = useState('')
  const [obj, setObj] = useState('')
  const [mode, setMode] = useState('h')
  const [t, setT] = useState(null)
  const [err, setErr] = useState('')
  const [open, setOpen] = useState(null)
  useEffect(() => { setT(null); setErr('')
    api(`/tabel?ym=${m}${zone ? '&zone=' + zone : ''}${obj !== '' ? '&object_id=' + obj : ''}`).then(setT, e => setErr(e.message)) }, [m, zone, obj])
  const groups = t ? [...new Set(t.rows.map(r => r.group))] : []
  const dayIso = d => `${m}-${String(d).padStart(2, '0')}`
  return <>
    <div className="card tzcard"><div className="tztop"><div className="plhd"><h2>Табель</h2>{sw}</div><MonthBar m={m} setM={setM} /></div>
      <p className="small muted">Собирается сам из смен. Нажми клетку — объект, время, этап, м², звёзды и фото за день.</p>
      <div className="tzbar">
        <div className="chips">{ZONES.map(([k, n]) => <button key={k} className={zone === k ? 'on' : ''} onClick={() => setZone(k)}>{n}</button>)}</div>
        <select value={obj} onChange={e => setObj(e.target.value)}><option value="">Все объекты</option>
          {(t?.objects || []).map(o => <option key={o.id} value={o.id}>№ {o.id} {o.title}</option>)}</select>
        <div className="chips">{MODES.map(([k, n]) => <button key={k} className={mode === k ? 'on' : ''} onClick={() => setMode(k)}>{n}</button>)}</div>
        {t && <button className="ghost mini tzcsv" onClick={() => csv(t)}>⬇ Скачать для таблицы</button>}
      </div>
      {err && <p className="small muted">{err}</p>}
      {!t && !err && <p className="small muted">Загрузка…</p>}
      {t && <div className="tzscroll"><table className="tzgrid">
        <thead><tr><th className="nm" />{t.days.map(d => <th key={d.d} className={d.we ? 'we' : ''}>{d.d}<i>{d.wd}</i></th>)}
          <th className="sep" />{['Дней', 'Часы', 'Смен', 'Ночь', 'м²', 'КПД', '★', 'Объ.', 'Вых.', 'Не вышел'].map(x => <th key={x} className="tt">{x}</th>)}</tr></thead>
        <tbody>{groups.map(g => <React.Fragment key={g}>
          <tr className="grp"><td className="nm">{t.groups[g]}</td><td colSpan={t.days.length + 11} /></tr>
          {t.rows.filter(r => r.group === g).map(r => <tr key={r.id}>
            <td className="nm"><b>{r.name}</b><span className="small muted">{r.role_title}</span></td>
            {r.cells.map(c => <Cell key={c.d} c={c} mode={mode} title={cellTitle(c, c.d + '.' + m.slice(5), t.objtitles)} onOpen={() => setOpen({ pid: r.id, d: dayIso(c.d) })} />)}
            <td className="sep" />
            <td className="tt">{r.tot.days}</td><td className="tt">{num(r.tot.hours)}</td><td className="tt b">{num(r.tot.shifts)}</td>
            <td className="tt">{r.tot.night ? num(r.tot.night) : '—'}</td><td className="tt">{r.tot.m2 ? num(r.tot.m2) : '—'}</td>
            <td className={'tt b k' + kcls(r.tot.kpd)}>{pct(r.tot.kpd)}</td><td className="tt">{num(r.tot.stars)}</td><td className="tt">{r.tot.objects || '—'}</td>
            <td className="tt">{r.tot.off || '—'}</td><td className={'tt' + (r.tot.absent ? ' kabs' : '')}>{r.tot.absent || '—'}</td>
          </tr>)}</React.Fragment>)}</tbody></table></div>}
      {t && !t.rows.length && <p className="small muted">За этот месяц смен нет.</p>}
      {t && <Legend />}
      {t && <p className="small muted">Смен = часы ÷ {num(t.shift_hours)}. «Не вышел» считаем с {new Date(t.off_from + 'T12:00').toLocaleDateString('ru-RU')} — с запуска выходных; по фильтру объекта не считаем.</p>}
    </div>
    {t?.leaders && <Leaders lb={t.leaders} />}
    {open && <Day pid={open.pid} d={open.d} onClose={() => setOpen(null)} />}
  </>
}

// Лидерборд месяца (база игры, HEAD 01.12): только утверждённые смены. Игра откроется команде 15.12 — пока видит только HEAD.
function Leaders({ lb }) {
  const B = [['m2', 'Выработка, м²', v => num(v)], ['kpd', 'КПД к норме', v => pct(v)], ['stars', 'Звёзды', v => '★' + num(v)], ['shifts', 'Надёжность, смен', v => num(v)]]
  return <div className="card"><h3>В лидерборд игры</h3>
    <p className="small muted">Только смены, которые ты утвердил. КПД и звёзды — от {lb.min_shifts} смен. Команде откроется вместе с игрой 15.12.</p>
    <div className="tzlb">{B.map(([k, title, f]) => <div key={k} className="tzlbc"><b>{title}</b>
      {lb[k].length ? lb[k].slice(0, 5).map((x, i) => <div key={x.id} className="row small"><span>{i + 1}. {x.name}</span>
        <span>{f(x.value)}{k === 'shifts' && x.absent ? <i className="muted"> · не вышел {x.absent}</i> : null}</span></div>)
        : <p className="small muted">Пока пусто.</p>}</div>)}</div></div>
}

// «Мой месяц» в «Кабинете»: свой табель календарём (на телефоне), итоги месяца
export function MyMonth() {
  const [m, setM] = useState(ym())
  const [t, setT] = useState(null)
  const [open, setOpen] = useState(null)
  useEffect(() => { setT(null); api('/tabel/my?ym=' + m).then(setT, () => setT(false)) }, [m])
  const r = t?.rows?.[0]
  const first = t ? (new Date(m + '-01T12:00').getDay() + 6) % 7 : 0
  return <div className="card"><div className="tztop"><h3>Мой месяц</h3><MonthBar m={m} setM={setM} /></div>
    {t === false && <p className="small muted">Не загрузилось.</p>}
    {r && <><div className="tzcal">{['пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс'].map(w => <span key={w} className="small muted">{w}</span>)}
      {Array.from({ length: first }, (_, i) => <span key={'e' + i} />)}
      {r.cells.map(c => { const work = c.st === 'work' || c.st === 'pend'
        return <button key={c.d} className={'tcal ' + (work ? 'tc ' + kcls(c.kpd) + (c.st === 'pend' ? ' pend' : '') + (c.night > 0 ? ' night' : '')
          : c.st === 'off' ? 'tc off' : c.st === 'absent' ? 'tc abs' : 'tc none')} disabled={!work && c.st !== 'off'}
          onClick={() => setOpen(`${m}-${String(c.d).padStart(2, '0')}`)}><em>{c.d}</em><b>{work ? num(c.h) : c.st === 'off' ? 'В' : c.st === 'absent' ? '✕' : ''}</b></button> })}</div>
      <div className="kv tzkvs">
        <div><span className="muted small">Смен</span><b>{num(r.tot.shifts)}</b></div><div><span className="muted small">Часы</span><b>{num(r.tot.hours)}</b></div>
        <div><span className="muted small">Дней</span><b>{r.tot.days}</b></div><div><span className="muted small">м²</span><b>{r.tot.m2 ? num(r.tot.m2) : '—'}</b></div>
        <div><span className="muted small">КПД</span><b className={'k' + kcls(r.tot.kpd)}>{pct(r.tot.kpd)}</b></div><div><span className="muted small">Звёзды</span><b>{num(r.tot.stars)}</b></div>
        {r.tot.night > 0 && <div><span className="muted small">Ночь, ч</span><b>{num(r.tot.night)}</b></div>}
        {r.tot.absent > 0 && <div><span className="muted small">Не вышел</span><b className="kabs">{r.tot.absent}</b></div>}</div>
      <p className="small muted">Цифра — часы за день. Зелёный — выше нормы, синий — в норме, оранжевый — ниже. «В» — выходной, «✕» — не вышел и не отметил выходной.</p></>}
    {open && r && <Day pid={r.id} d={open} onClose={() => setOpen(null)} />}
  </div>
}

// Выходные на неделю (HEAD 01.12): отметь дни, когда не выйдешь, до понедельника; нет выходных — просто «Сохранить»
export function DaysOff({ personId, title = 'Выходные' }) {
  const [d, setD] = useState(null)
  const [pick, setPick] = useState({})
  const [msg, setMsg] = useState('')
  const load = () => api('/daysoff' + (personId ? '?person_id=' + personId : '')).then(x => { setD(x)
    setPick(Object.fromEntries(x.weeks.map(w => [w.week, w.days.filter(y => y.off).map(y => y.day)]))) }, () => setD(false))
  useEffect(() => { load() }, [personId])
  if (!d) return null
  const flip = (w, day) => setPick({ ...pick, [w]: pick[w].includes(day) ? pick[w].filter(x => x !== day) : [...pick[w], day] })
  const save = w => api('/daysoff', { method: 'POST', body: { week: w, days: pick[w], ...(personId ? { person_id: personId } : {}) } })
    .then(() => { setMsg('Сохранено. Куратор ГИП видит, когда тебя можно ставить.'); load() }, e => setMsg(e.message))
  const dm = s => new Date(s + 'T12:00').toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })
  return <div className="card" id="daysoff"><h3>{title}</h3>
    <p className="small muted">Нажми дни, когда не выйдешь. Отметить неделю — до понедельника {d.deadline_time}. Позже — только с сегодняшнего дня, с пометкой «поздно».
      Нет выходных — просто «Сохранить».</p>
    {d.weeks.map((w, i) => { const changed = JSON.stringify([...pick[w.week]].sort()) !== JSON.stringify(w.days.filter(y => y.off).map(y => y.day).sort())
      return <div key={w.week} className="tzoffw">
        <div className="row small"><b>{i ? 'Следующая неделя' : 'Эта неделя'} · {dm(w.days[0].day)}–{dm(w.days[6].day)}</b>
          <span className={w.saved ? 'muted' : 'why'}>{w.saved ? '✓ отмечено' : w.open ? `до ${dm(w.week)} ${d.deadline_time}` : 'срок прошёл'}</span></div>
        <div className="tzoffd">{w.days.map(y => { const on = pick[w.week].includes(y.day)
          return <button key={y.day} className={(on ? 'on' : '') + (y.worked ? ' wk' : '')} disabled={!y.can} onClick={() => flip(w.week, y.day)}>
            <em>{y.wd}</em><b>{y.n}</b><i>{on ? (y.late ? 'поздно' : 'выходной') : y.worked ? 'смена' : ''}</i></button> })}</div>
        {(changed || !w.saved) && <button className="mini" onClick={() => save(w.week)}>Сохранить{pick[w.week].length ? ` · выходных ${pick[w.week].length}` : ' · работаю всю неделю'}</button>}
      </div> })}
    {msg && <p className="small muted">{msg}</p>}
  </div>
}

// ---------- Этапы смены ползунками (HEAD 01.12): доля смены + ≈ м², готовность рисунка, доп. работы ----------
// Временная версия до КПД по видам работ (2027). Роспись и печать — свои этапы (= tabel.STAGES). Куратор ГИП правит при оценке.
// [ключ, название, есть ли ≈ м²]; у «Печати» м² — из поля «Напечатано, м²».
export const STAGES = {
  mural: [['transfer', 'Перенос эскиза', true], ['fill', 'Заливка', true], ['outline', 'Контур и обводка', true], ['detail', 'Детализация', true]],
  print: [['print', 'Печать', false], ['prep', 'Подготовка стены', true], ['move', 'Перестановка принтера', false], ['setup', 'Настройка и калибровка', false]],
}
export const WORKS_BY = {
  mural: { prep: 'Грунт', tape: 'Проклейка', fix: 'Исправление', lacquer: 'Лак', clean: 'Подготовка и уборка' },
  print: { fix: 'Перепечатка, исправление', lacquer: 'Лак, ламинация', heads: 'Чистка головок', clean: 'Уборка' },
}
const WORKS = { ...WORKS_BY.print, ...WORKS_BY.mural, transfer: 'Перенос эскиза' }
const n1 = x => String(+(+x).toFixed(1)).replace('.', ',')

function Range({ label, value, set, max = 100, note, children }) {
  return <div className="tzrange"><div className="row small"><span>{label}</span><b>{value ?? 0}%</b></div>
    <input type="range" min="0" max="100" step="5" value={value ?? 0} onChange={e => set(Math.min(+e.target.value, max))} />
    {children}
    {note && <p className="small muted">{note}</p>}</div>
}

// v.parts = { fill: { pct: 60, m2: '12' } } — пока вводят, м² строкой; на сервер уходит числом (partsBody)
export const partsBody = parts => Object.fromEntries(Object.entries(parts || {}).map(([k, x]) => [k, { pct: x.pct || 0, m2: x.m2 === '' || x.m2 == null ? null : +String(x.m2).replace(',', '.') }])
  .filter(([, x]) => x.pct || x.m2))
export const partsM2 = parts => { const m = Object.values(partsBody(parts)).map(x => x.m2).filter(x => x > 0); return m.length ? +m.reduce((a, b) => a + b, 0).toFixed(1) : null }

export function ShiftSliders({ zone = 'mural', v, set, last }) {
  const st = STAGES[zone] || [], parts = v.parts || {}
  const sum = st.reduce((a, [k]) => a + (parts[k]?.pct || 0), 0)
  const put = (k, x) => set({ ...v, parts: { ...parts, [k]: { ...parts[k], ...x } } })
  const flip = k => set({ ...v, works: (v.works || []).includes(k) ? v.works.filter(x => x !== k) : [...(v.works || []), k] })
  const m2 = zone === 'mural' ? partsM2(parts) : null
  return <div className="tzsliders">
    <label className="muted">На что ушла смена</label>
    {st.map(([k, t, hasM2], i) => <Range key={k} label={t} value={parts[k]?.pct || 0} max={100 - sum + (parts[k]?.pct || 0)} set={x => put(k, { pct: x })}
      note={i === st.length - 1 && sum < 100 ? `Остальное (${100 - sum}%) — отметь ниже, что ещё делал.` : k === 'print' && parts[k]?.pct > 0 ? 'Сколько м² напечатал — в поле «Напечатано, м²» выше.' : null}>
      {hasM2 && (parts[k]?.pct > 0 || parts[k]?.m2) ? <div className="tzm2"><span className="small muted">примерно</span>
        <input inputMode="decimal" value={parts[k]?.m2 ?? ''} placeholder="0" onChange={e => put(k, { m2: e.target.value.replace(/[^\d.,]/g, '') })} /><span className="small muted">м²</span></div> : null}
    </Range>)}
    {zone === 'mural' && <p className="small">Сделано за смену ≈ <b>{m2 != null ? n1(m2) : '—'} м²</b> <span className="muted">— сумма по этапам</span></p>}
    <label className="muted">Ещё делал (можно несколько)</label>
    <div className="chips">{Object.entries(WORKS_BY[zone] || {}).map(([k, t]) => <button key={k} className={(v.works || []).includes(k) ? 'on' : 'ghost'} onClick={() => flip(k)}>{t}</button>)}</div>
    <Range label={zone === 'print' ? 'Готовность печати' : 'Готовность рисунка'} value={v.ready_pct ?? last ?? 0} set={x => set({ ...v, ready_pct: x })}
      note={last != null ? `После прошлой смены на объекте было ${last}%.` : 'Насколько всё на объекте готово после этой смены.'} />
  </div>
}

const partText = x => `${x.title.toLowerCase()} ${x.pct}%${x.m2 ? ` ≈ ${n1(x.m2)} м²` : ''}`
const partsList = x => x.parts?.length ? x.parts
  : Object.entries(x.parts && !Array.isArray(x.parts) ? x.parts : { ...(x.fill_pct ? { fill: { pct: x.fill_pct } } : {}), ...(x.detail_pct ? { detail: { pct: x.detail_pct } } : {}) })
    .map(([k, p]) => ({ key: k, title: (STAGES[x.zone_code] || []).find(s => s[0] === k)?.[1] || k, ...p }))
export const progressText = x => {
  const parts = [...partsList(x).map(partText), ...(x.works || []).map(w => (WORKS_BY[x.zone_code] || {})[w] || WORKS[w] || w),
    x.ready_pct != null && `готовность ${x.ready_pct}%`].filter(Boolean)
  return parts.length ? parts.join(' · ') : ''
}

// HEAD 03.12: «чтобы красиво отображалось в виде диаграммы, чтобы понятно было» → «сделай как-то покрасивее».
// Кольцо (выбор HEAD 03.12 из двух вариантов): мягкая палитра (не спорит с красными кнопками), итог м² крупно, у каждого этапа — доля и ≈ м²; доп. работы — строкой, не кнопками.
const STAGE_COLOR = { transfer: '#7C9CFF', fill: '#FF7A9A', outline: '#B694FF', detail: '#FFC870',
  print: '#FF7A9A', prep: '#7C9CFF', move: '#6FD6E0', setup: '#B694FF' }
const REST_COLOR = '#3A3640'
function shiftData(x) {
  const order = (STAGES[x.zone_code] || []).map(s => s[0])   // по ходу работ: перенос → заливка → контур → детализация
  const parts = partsList(x).filter(p => p.pct > 0 || p.m2 > 0).sort((a, b) => order.indexOf(a.key) - order.indexOf(b.key))
  const works = (x.works || []).map(w => (WORKS_BY[x.zone_code] || {})[w] || WORKS[w] || w)
  const sum = Math.min(100, parts.reduce((a, p) => a + (p.pct || 0), 0))
  return { parts, works, rest: 100 - sum, m2: parts.reduce((a, p) => a + (+p.m2 || 0), 0) }
}

// Кольцо: доли смены по кругу, в центре ≈ м² за смену
function Ring({ parts, rest, m2 }) {
  const R = 46, C = 2 * Math.PI * R, GAP = parts.length + (rest > 0) > 1 ? 1.2 : 0
  let at = 0
  const seg = (pct, color, key) => {
    const len = Math.max(0, C * pct / 100 - GAP), el = <circle key={key} r={R} cx="60" cy="60" fill="none" stroke={color} strokeWidth="14"
      strokeDasharray={`${len} ${C - len}`} strokeDashoffset={-at} strokeLinecap="butt" />
    at += C * pct / 100
    return el
  }
  return <svg viewBox="0 0 120 120" className="shring" role="img" aria-label={`За смену ≈ ${n1(m2)} м²`}>
    <g transform="rotate(-90 60 60)">{parts.filter(p => p.pct > 0).map(p => seg(p.pct, STAGE_COLOR[p.key] || '#9C97A0', p.key))}
      {rest > 0 && seg(rest, REST_COLOR, 'rest')}</g>
    {m2 > 0 ? <><text x="60" y="58" className="shring-n">{n1(m2)}</text><text x="60" y="76" className="shring-u">м² за смену</text></>
      : <text x="60" y="66" className="shring-u">за смену</text>}
  </svg>
}

export function ShiftChart({ x, children }) {   // HEAD 03.12 выбрал «Кольцо»
  const d = shiftData(x)
  if (!d.parts.length && !d.works.length && x.ready_pct == null) return null
  const ready = x.ready_pct != null && <div className="shready"><span>{x.zone_code === 'print' ? 'Готовность печати' : 'Готовность рисунка'}</span>
    <b>{x.ready_pct}%</b><div><i style={{ width: `${Math.max(0, Math.min(100, x.ready_pct))}%` }} /></div></div>
  const works = d.works.length > 0 && <p className="shworks"><span>Ещё:</span> {d.works.join(', ').toLowerCase()}</p>
  const restRow = d.rest > 0 && { key: 'rest', title: d.works.length ? 'Другое' : 'Не отмечено', pct: d.rest, color: REST_COLOR }
  const rows = [...d.parts.map(p => ({ ...p, color: STAGE_COLOR[p.key] || '#9C97A0' })), ...(restRow ? [restRow] : [])]
  return <div className="shchart" role="group" aria-label="На что ушла смена">
    <div className="shtop">{rows.length > 0 && <Ring parts={d.parts} rest={d.rest} m2={d.m2} />}
      <ul className="shleg">{rows.map(r => <li key={r.key}><i style={{ background: r.color }} />
        <span>{r.title}{r.m2 > 0 && <em>≈ {n1(r.m2)} м²</em>}</span><b>{r.pct}%</b></li>)}</ul></div>
    {works}{ready}{children}
  </div>
}

// Куратор ГИП / HEAD при оценке: «✎ Поправить» — те же ползунки, было → стало пишется в смену
export function ProgressFix({ x, done }) {
  const [v, set] = useState(null)
  const [err, setErr] = useState('')
  if (!STAGES[x.zone_code] || x.kind === 'workshop') return null
  const t = progressText(x)
  const open = () => set({ parts: Object.fromEntries(partsList(x).map(p => [p.key, { pct: p.pct, m2: p.m2 ?? '' }])), ready_pct: x.ready_pct, works: x.works || [] })
  if (!v) return t ? <ShiftChart x={x}><a className="fixlink" onClick={open}>✎ Поправить</a></ShiftChart>
    : <div className="small tzprog"><span className="muted">Ползунки не заполнены.</span> <a className="fixlink" onClick={open}>✎ Поправить</a></div>
  const save = () => api(`/shift-progress/${x.id}`, { method: 'POST', body: { ...v, parts: partsBody(v.parts) } }).then(() => { set(null); done() }, e => setErr(e.message))
  return <div className="fixbox"><ShiftSliders zone={x.zone_code} v={v} set={set} />{err && <p className="small why">{err}</p>}
    <div className="seg"><button className="mini" onClick={save}>Сохранить</button><button className="ghost mini" onClick={() => set(null)}>Отмена</button></div></div>
}
