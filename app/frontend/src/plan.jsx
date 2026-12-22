import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { Sheet } from './ui.jsx'
import './plan.css'

// «План» (HEAD 22.12: «видеть всех и кто где задействован, прогнозировать перегрузку»; «удобно ли по 3 переключателям?» → две кнопки).
// «Люди»: строки — люди; «Проекты»: строки — объекты. По датам — нажать день в шапке: весь день целиком, ещё раз — обратно к неделе.
// Прошлое — из смен, выходные отмечают сами люди, вперёд ставит куратор ГИП или HEAD. Проблемы считает сервер (plan.build).

const D = 864e5
const at = s => new Date(s + 'T12:00')
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const plus = (s, n) => iso(new Date(at(s).getTime() + n * D))
const monday = s => plus(s, -((at(s).getDay() + 6) % 7))
const dm = s => `${s.slice(8, 10)}.${s.slice(5, 7)}`
const span = (a, b) => `${at(a).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })} – ${at(b).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })}`.replace(/\./g, '')
const COL = ['#6B4FA0', '#2C5F8A', '#1F6E5B', '#8A5A1C', '#7A3F63', '#4F6B24', '#8C3B2E', '#3E5AA8', '#6A5B2A', '#2B6C78']
const COMMON = /^(№|тоо|ип|тц|трц|жк|школа|детский|сад|колледж|ресторан|кафе|кофейня|завод|магазин|картина|картины|офис|отель|клиника)$/i
const words = t => (t || '').replace(/[«»"()]/g, ' ').split(/[\s,–—-]+/).filter(Boolean)
const short = t => { const w = words(t), x = w.find(x => !COMMON.test(x) && x.length > 1) || w[0] || ''; return x.length > 3 && x === x.toUpperCase() ? x[0] + x.slice(1).toLowerCase() : x }
const isPhone = () => window.innerWidth < 760
const recall = (k, d) => localStorage.getItem('artgame.plan.' + k) || d

export function Plan({ title, sw, curator = false }) {
  const [phone, setPhone] = useState(isPhone)
  const [view, setView] = useState(() => curator ? 'obj' : recall('view', 'ppl'))
  const [month, setMonth] = useState(false)
  const [start, setStart] = useState(() => monday(iso(new Date())))
  const [day, setDay] = useState(() => curator && isPhone() ? iso(new Date()) : null)
  const [t, setT] = useState(null)
  const [err, setErr] = useState('')
  const [f, setF] = useState({ obj: '', gip: '', city: '', grp: '' })
  const [showF, setShowF] = useState(false)
  const [bad, setBad] = useState(false)
  const [all, setAll] = useState(false)
  const [sheet, setSheet] = useState(null)
  const n = month ? 35 : phone ? 7 : 14
  const load = () => api(`/plan?start=${start}&days=${n}`).then(x => { setT(x); setErr('') }, e => setErr(e.message))
  useEffect(() => { load() }, [start, n])
  useEffect(() => { const r = () => setPhone(isPhone()); window.addEventListener('resize', r); return () => window.removeEventListener('resize', r) }, [])
  const pickView = k => { setView(k); if (!curator) localStorage.setItem('artgame.plan.view', k) }
  const move = k => { const s = plus(start, 7 * k); setStart(s); if (day) setDay(plus(day, 7 * k)) }
  const byId = Object.fromEntries((t?.objects || []).map(o => [o.id, o]))
  const col = id => COL[(t?.objects || []).findIndex(o => o.id === id) % COL.length] || '#3A3542'
  const name = id => id ? short(byId[id]?.title) || '№' + id : 'Офис'
  const pp = new Set((t?.problems || []).map(x => x.person_id)), po = new Set((t?.problems || []).flatMap(x => x.objs))
  const okObj = o => (!f.obj || o.id === +f.obj) && (!f.gip || o.gips.includes(f.gip)) && (!f.city || o.city === f.city)
  const objFilter = f.obj || f.gip || f.city
  const objs = (t?.objects || []).filter(o => o.mine && okObj(o) && (!bad || po.has(o.id)) && (!curator || o.on))
  const okIds = new Set((t?.objects || []).filter(okObj).map(o => o.id))
  const ppl = (t?.people || []).filter(p => (!f.grp || p.group === f.grp) && (!bad || pp.has(p.id)) && (!objFilter || p.cells.some(c => c.objs.some(o => okIds.has(o)))))
  const uniq = k => [...new Set((t?.objects || []).flatMap(k).filter(Boolean))].sort()
  const nf = Object.values(f).filter(Boolean).length
  const probs = t?.problems || []
  const openProb = x => x.person_id ? setSheet({ p: x.person_id, d: x.day }) : setSheet({ o: x.object_id, d: x.day })
  const ctx = { t, byId, col, name, setSheet, day, setDay, phone, month }
  return <div className="card tzcard plcard">
    <div className="tztop"><div className="plhd"><h2>{title}</h2>{sw}</div>
      <div className="tzmonth"><button className="ghost mini" aria-label="Раньше" onClick={() => move(-1)}>‹</button><b>{span(start, plus(start, n - 1))}</b>
        <button className="ghost mini" aria-label="Позже" onClick={() => move(1)}>›</button></div></div>
    <div className="tzbar">
      <div className="chips">{[['ppl', 'Люди'], ['obj', 'Проекты']].map(([k, x]) => <button key={k} className={view === k ? 'on' : ''} onClick={() => pickView(k)}>{x}</button>)}</div>
      <div className="chips"><button className={bad ? 'on' : ''} onClick={() => setBad(!bad)}>Только проблемы<span>{probs.length}</span></button>
        <button className={showF || nf ? 'on' : ''} onClick={() => setShowF(!showF)}>Фильтр{nf ? <span>{nf}</span> : null}</button>
        <button className={month ? 'on' : ''} onClick={() => { setMonth(!month); setDay(null) }}>Месяц</button></div>
    </div>
    {showF && <div className="plf">
      <select aria-label="Объект" value={f.obj} onChange={e => setF({ ...f, obj: e.target.value })}><option value="">Все объекты</option>{(t?.objects || []).map(o => <option key={o.id} value={o.id}>№ {o.id} {o.title}</option>)}</select>
      <select aria-label="Куратор" value={f.gip} onChange={e => setF({ ...f, gip: e.target.value })}><option value="">Все кураторы</option>{uniq(o => o.gips).map(x => <option key={x}>{x}</option>)}</select>
      <select aria-label="Город" value={f.city} onChange={e => setF({ ...f, city: e.target.value })}><option value="">Все города</option>{uniq(o => [o.city]).map(x => <option key={x}>{x}</option>)}</select>
      <select aria-label="Направление" value={f.grp} onChange={e => setF({ ...f, grp: e.target.value })}><option value="">Все направления</option>{[...new Set((t?.people || []).map(p => p.group))].map(g => <option key={g} value={g}>{t.groups[g]}</option>)}</select>
      {nf > 0 && <button className="ghost mini" onClick={() => setF({ obj: '', gip: '', city: '', grp: '' })}>Сбросить</button>}
    </div>}
    {err && <p className="small muted">{err}</p>}
    {!t && !err && <p className="small muted">Загрузка…</p>}
    {probs.length > 0 && <div className="plal">{probs.slice(0, all ? 99 : phone ? 2 : 5).map((x, i) => <button key={i} className={x.kind === 'nodate' ? 'w' : ''} onClick={() => openProb(x)}><b>{x.title}</b>{x.text}</button>)}
      {probs.length > (phone ? 2 : 5) && <button className="w more" onClick={() => setAll(!all)}>{all ? 'Свернуть' : `Ещё ${probs.length - (phone ? 2 : 5)}`}</button>}</div>}
    {t && day && <DayStrip t={t} day={day} setDay={setDay} />}
    {t && (day ? <Day {...ctx} objs={objs} ppl={ppl} /> : month && view === 'obj' ? <Gantt {...ctx} objs={objs} />
      : view === 'ppl' ? <People {...ctx} ppl={ppl} /> : <Objects {...ctx} objs={objs} />)}
    {sheet?.p && t && <PersonSheet {...ctx} p={t.people.find(x => x.id === sheet.p)} d={sheet.d} reload={load} onClose={() => setSheet(null)} />}
    {sheet?.o && <ObjSheet id={sheet.o} d={sheet.d} head={t.head} reload={load} onClose={() => setSheet(null)} />}
  </div>
}

function Head({ t, setDay }) {
  return <thead><tr><th className="nm" />{t.days.map((d, i) => <th key={d.d} className={(d.we ? 'we' : '') + (d.d === t.today ? ' now' : '') + (i && i % 7 === 0 ? ' wk' : '')}>
    <button title="Показать весь день" onClick={() => setDay(d.d)}><b>{d.n}</b><i>{d.wd}</i></button></th>)}</tr></thead>
}

function People({ t, ppl, col, name, setSheet, setDay, phone, month }) {
  const small = phone || month
  return <><div className="tzscroll"><table className={'plg' + (small ? ' sm' : '') + (month ? ' mo' : '')}><Head t={t} setDay={setDay} />
    <tbody>{[...new Set(ppl.map(p => p.group))].map(g => <React.Fragment key={g}><tr className="grp"><td colSpan={t.days.length + 1}>{t.groups[g]}</td></tr>
      {ppl.filter(p => p.group === g).map(p => <tr key={p.id}><td className="nm"><b>{p.name}</b><span className="muted">{p.role_title}</span></td>
        {p.cells.map(c => { const two = c.objs.length > 1, past = c.d < t.today, warn = c.flags.some(x => x === 'two' || x === 'off' || x === 'streak')
          const txt = c.objs.length ? c.objs.map(name).map(x => month ? '' : phone ? x.slice(0, 3) : x) : c.off ? 'В' : c.flags.includes('miss') ? '✕' : past ? '' : '+'
          return <td key={c.d} title={`${dm(c.d)}: ${c.objs.length ? c.objs.map(o => o ? `№ ${o} ${name(o)}` : 'офис, мастерская').join(', ') : c.off ? 'выходной' : c.flags.includes('miss') ? 'стоял в плане, смены нет' : past ? 'смены нет' : 'свободен'}`}
            className={'plc' + (c.objs.length ? '' : c.off ? ' off' : c.flags.includes('miss') ? ' miss' : ' free') + (past ? ' past' : '') + (warn ? ' bad' : '') + (two ? ' dbl' : '') + (c.flags.includes('extra') ? ' extra' : '')}
            style={c.objs.length ? { background: two && warn ? '#5b1526' : c.objs[0] ? col(c.objs[0]) : '#3A3542' } : undefined}
            onClick={() => setSheet({ p: p.id, d: c.d })}>{Array.isArray(txt) ? txt.map((x, i) => <span key={i}>{x}</span>) : txt}</td> })}</tr>)}</React.Fragment>)}</tbody></table></div>
    {!ppl.length && <p className="small muted">Никого не нашлось.</p>}
    <div className="tzlegend small muted"><span><i className="plc off">В</i>выходной, отметил сам</span><span><i className="plc free">+</i>свободен</span><span><i className="plc bad" />перегруз</span>
      <span><i className="plc extra" style={{ background: '#3A3542' }} />вышел не по плану</span><span>бледные — уже отработано</span></div></>
}

function Objects({ t, objs, setSheet, setDay, phone }) {
  return <><div className="tzscroll"><table className={'plg' + (phone ? ' sm' : '')}><Head t={t} setDay={setDay} />
    <tbody>{objs.map(o => <tr key={o.id}><td className="nm"><button onClick={() => setSheet({ o: o.id, d: t.start > t.today ? t.start : t.today })}><b>{o.title}</b>
      <span className="muted">{o.due ? `Сдача ${dm(o.due)} · ` : ''}{o.gips.length ? o.gips.join(', ') : 'ГИП не назначен'}</span></button></td>
      {o.cells.map(c => <td key={c.d} className={'plq' + (c.low ? ' low' : c.in && o.need && c.n >= o.need ? ' ok' : c.n ? ' some' : '') + (c.d < t.today ? ' past' : '')}
        onClick={() => setSheet({ o: o.id, d: c.d })}>{o.need && c.in && (o.live || c.n) ? `${c.n}/${o.need}` : c.n || ''}</td>)}</tr>)}</tbody></table></div>
    {!objs.length && <p className="small muted">Объектов не нашлось.</p>}
    <p className="small muted">Поставлено / нужно. Красное: на этой неделе людей меньше, чем нужно; следующая краснеет с пятницы. Нажми на объект, чтобы вписать даты и поставить людей.</p></>
}

function Gantt({ t, objs, col, setSheet, setDay }) {
  const N = t.days.length, ix = s => Math.round((at(s) - at(t.start)) / D)
  const dated = objs.filter(o => o.start || o.due), none = objs.filter(o => !o.start && !o.due && o.live)
  const need = t.days.map((d, i) => objs.reduce((a, o) => a + (o.cells[i].in && o.need && o.live ? o.need : 0), 0))
  const free = t.days.map((d, i) => t.people.filter(p => !p.cells[i].off).length)
  const lab = o => <button className="gn" onClick={() => setSheet({ o: o.id, d: t.today })}><b>{o.title}</b><span className="muted">{o.gips.length ? 'ГИП: ' + o.gips.join(', ') : 'ГИП не назначен'}</span></button>
  return <div className="tzscroll"><div className="plgt" style={{ '--n': N }}>
    <span /><div className="gd">{t.days.map(d => <button key={d.d} className={(d.we ? 'we' : '') + (d.d === t.today ? ' now' : '')} onClick={() => setDay(d.d)}>{d.n}<i>{d.wd}</i></button>)}</div>
    {dated.map(o => { const a = Math.max(0, o.start ? ix(o.start) : 0), b = Math.min(N, (o.due ? ix(o.due) : N - 1) + 1), w = b - a
      const x = `${o.need ? o.need + ' чел.' : 'людей не указано'} · ${o.due ? 'сдача ' + dm(o.due) : 'нет даты сдачи'}`
      return <React.Fragment key={o.id}>{lab(o)}<div className="gt">{w > 0 ? <><div className="gb" style={{ left: a / N * 100 + '%', width: w / N * 100 + '%', background: col(o.id) }}>{w >= 7 ? x : ''}</div>
        {w < 7 && <em style={b > N - 8 ? { right: (N - a) / N * 100 + '%' } : { left: b / N * 100 + '%' }}>{x}</em>}</> : <em style={{ left: 0 }}>{x}</em>}</div></React.Fragment> })}
    {none.map(o => <React.Fragment key={o.id}>{lab(o)}<button className="gno" onClick={() => setSheet({ o: o.id, d: t.today })}>Нет дат старта и сдачи{o.last ? ` · последняя смена ${dm(o.last)}` : ' · смен не было'}</button></React.Fragment>)}
    <span className="gn"><b>Нужно людей</b><span className="muted">по объектам с датами</span></span><div className="gd ld">{need.map((x, i) => <span key={i} className={x > free[i] ? 'b' : x ? 'k' : ''}>{x || ''}</span>)}</div>
    <span className="gn"><b>Есть людей</b><span className="muted">без отмеченных выходных</span></span><div className="gd ld">{free.map((x, i) => <span key={i}>{x}</span>)}</div>
  </div></div>
}

function DayStrip({ t, day, setDay }) {
  const w = t.days.filter(d => monday(d.d) === monday(day))
  return <div className="plds"><div>{w.map(d => <button key={d.d} className={(d.d === day ? 'on' : '') + (d.we ? ' we' : '')} onClick={() => setDay(d.d === day ? null : d.d)}><i>{d.wd}</i>{d.n}
    <u className={t.problems.some(x => x.day === d.d) ? 'b' : ''} /></button>)}</div>
    <button className="ghost mini" onClick={() => setDay(null)}>Вся неделя</button></div>
}

function Day({ t, day, objs, ppl, col, setSheet }) {
  const cell = p => p.cells.find(c => c.d === day)
  if (!t.days.some(d => d.d === day)) return <p className="small muted">Загрузка…</p>
  const past = day < t.today
  const here = o => t.people.filter(p => cell(p).objs.includes(o.id))
  const free = ppl.filter(p => !cell(p).objs.length && !cell(p).off), off = ppl.filter(p => cell(p).off && !cell(p).objs.length), office = ppl.filter(p => cell(p).objs.includes(0))
  const chip = p => <button key={p.id} className={cell(p).flags.some(x => x === 'two' || x === 'off' || x === 'streak') ? 'bad' : ''} onClick={() => setSheet({ p: p.id, d: day })}>{p.name}{cell(p).flags.includes('two') ? ' · два объекта' : cell(p).flags.includes('off') ? ' · выходной' : ''}</button>
  const list = objs.filter(o => here(o).length || (o.live && !past && (o.on || o.cells.find(c => c.d === day).in)))
  return <div className="pld">
    {list.map(o => { const c = o.cells.find(c => c.d === day); return <div key={o.id} className="plo" style={{ borderColor: col(o.id) }}>
      <div className="row"><b>{o.title}</b><b className={c.low ? 'kabs' : o.need && c.in && c.n >= o.need ? 'khi' : ''}>{o.need && c.in ? `${c.n} из ${o.need}` : c.n}</b></div>
      <span className="small muted">{o.gips.length ? 'ГИП: ' + o.gips.join(', ') : 'ГИП не назначен'}</span>
      <div className="chips">{here(o).map(chip)}{!past && o.live && <button className="add" onClick={() => setSheet({ o: o.id, d: day })}>+ поставить</button>}</div></div> })}
    {!list.length && <p className="small muted">На этот день никого не поставили.</p>}
    {office.length > 0 && <div className="plo"><div className="row"><b>Офис, мастерская</b><b>{office.length}</b></div><div className="chips">{office.map(chip)}</div></div>}
    <div className="plo free"><div className="row"><b>{past ? 'Без смены' : 'Свободны'}</b><b>{free.length}</b></div><div className="chips">{free.map(chip)}</div></div>
    <div className="plo"><div className="row"><b>Выходной</b><b>{off.length}</b></div><p className="small muted">{off.map(p => p.name).join(', ')}</p></div>
  </div>
}

// Нажал на человека: где он в этот день, куда можно поставить, и все его дни на экране
function PersonSheet({ t, p, d, byId, name, col, reload, onClose }) {
  const [busy, setBusy] = useState(0)
  const [err, setErr] = useState('')
  const [day, setD] = useState(d)
  const c = p.cells.find(x => x.d === day) || p.cells[0], past = c.d < t.today
  const can = t.objects.filter(o => o.live && o.mine && (t.head || o.on))
  const put = (o, on) => { setBusy(o.id); setErr(''); api('/plan/cell', { method: 'POST', body: { object_id: o.id, person_id: p.id, day: c.d, on } }).then(reload).catch(e => setErr(e.message)).finally(() => setBusy(0)) }
  const why = t.problems.filter(x => x.person_id === p.id)
  return <Sheet title={p.name} onClose={onClose}>
    <p className="small muted">{p.role_title}</p>
    {why.map((x, i) => <p key={i} className="small kabs">{x.kind === 'streak' ? '' : dm(x.day) + ': '}{x.text}</p>)}
    <div className="plmy">{p.cells.map(x => <button key={x.d} className={'mini' + (x.d === c.d ? ' on' : '')} onClick={() => setD(x.d)}><i>{dm(x.d)}</i>
      <b style={x.objs.length ? { background: x.objs[0] ? col(x.objs[0]) : '#3A3542' } : undefined}>{x.objs.length ? x.objs.map(name).join(' + ') : x.off ? 'В' : '·'}</b></button>)}</div>
    <h3>{at(c.d).toLocaleDateString('ru-RU', { weekday: 'long', day: 'numeric', month: 'long' })}</h3>
    {past ? <p className="small muted">{c.objs.length ? 'Был: ' + c.objs.map(o => o ? `№ ${o} ${byId[o]?.title || ''}` : 'офис, мастерская').join(', ') : c.off ? 'Выходной' : 'Смены нет'}. Прошедшие дни берутся из смен.</p>
      : <>{c.off && <p className="small">Отметил выходной. Поставить нельзя.</p>}
        {!can.length && <p className="small muted">Ставить людей можно на свои объекты, где включён план.</p>}
        {can.map(o => { const on = c.plan.includes(o.id); return <label key={o.id} className="check plck"><input type="checkbox" checked={on} disabled={!!busy || (c.off && !on)} onChange={() => put(o, !on)} />
          <i style={{ background: col(o.id) }} /><span>{o.title}{o.city ? <em className="muted"> · {o.city}</em> : null}</span></label> })}
        {c.plan.filter(o => !can.some(x => x.id === o)).map(o => <p key={o} className="small muted">Уже стоит: {byId[o]?.title}</p>)}</>}
    {err && <p className="small kabs">{err}</p>}
  </Sheet>
}

// Объект на неделю — экран куратора: даты, сколько людей, «Как на прошлой неделе», галочки по дням
function ObjSheet({ id, d, head, reload, onClose }) {
  const [week, setWeek] = useState(() => monday(d))
  const [t, setT] = useState(null)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [more, setMore] = useState([])
  const load = () => api(`/plan?start=${week}&days=7`).then(setT, e => setErr(e.message))
  useEffect(() => { setMsg(''); load() }, [week])
  const o = t?.objects.find(x => x.id === id)
  const run = (path, body, ok) => { setBusy(true); setErr(''); setMsg('')
    return api(path, { method: 'POST', body }).then(r => Promise.all([load(), reload()]).then(() => ok && setMsg(ok(r)))).catch(e => setErr(e.message)).finally(() => setBusy(false)) }
  if (!o) return <Sheet title={`№ ${id}`} onClose={onClose}><p className="small muted">{err || (t ? 'Объект уже не в работе.' : 'Загрузка…')}</p></Sheet>
  const can = o.live && o.mine && (head || o.on)
  const rows = t.people.filter(p => o.crew.includes(p.id) || more.includes(p.id) || p.cells.some(c => c.objs.includes(id) || c.plan.includes(id)))
  const rest = t.people.filter(p => !rows.includes(p)), freeN = p => p.cells.filter(c => c.d >= t.today && !c.off && !c.objs.length).length
  const last = t.days[6].d
  return <Sheet title={o.title} onClose={onClose} wide>
    <p className="small muted">№ {o.id}{o.city ? ` · ${o.city}` : ''} · {o.gips.length ? 'ГИП: ' + o.gips.join(', ') : 'ГИП не назначен'}</p>
    {head && o.live && <label className="check"><input type="checkbox" checked={o.on} disabled={busy} onChange={e => run('/plan/object/' + id, { on: e.target.checked })} />
      <span>План включён: виден куратору, бот пишет людям «Завтра ты на…»</span></label>}
    <div className="plset">
      <label>Старт<input type="date" key={'s' + o.start} defaultValue={o.start || ''} disabled={!can || busy} onBlur={e => (e.target.value || null) !== o.start && run('/plan/object/' + id, { start: e.target.value || null })} /></label>
      <label>Сдача<input type="date" key={'d' + o.due} defaultValue={o.due || ''} disabled={!can || busy} onBlur={e => (e.target.value || null) !== o.due && run('/plan/object/' + id, { due: e.target.value || null })} /></label>
      <label>Нужно людей<input inputMode="numeric" key={'n' + o.need} defaultValue={o.need || ''} placeholder="—" disabled={!can || busy}
        onBlur={e => { const v = parseInt(e.target.value) || null; if (v !== o.need) run('/plan/object/' + id, { need: v }) }} /></label></div>
    {o.need_norm && <p className="small muted">Число людей взято из нормы по КП, можно поправить.</p>}
    <div className="tztop plwk"><div className="tzmonth"><button className="ghost mini" onClick={() => setWeek(plus(week, -7))}>‹</button><b>{span(week, last)}</b><button className="ghost mini" onClick={() => setWeek(plus(week, 7))}>›</button></div>
      {can && last >= t.today && <button className="mini" disabled={busy} onClick={() => run('/plan/copy', { object_id: id, week }, r => r.added ? `Поставлено: ${r.added}.${r.off ? ` Пропущено из-за выходных: ${r.off}.` : ''}` : 'Добавить нечего: на прошлой неделе никого не было или все уже стоят.')}>Как на прошлой неделе</button>}</div>
    {msg && <p className="small khi">{msg}</p>}{err && <p className="small kabs">{err}</p>}
    <div className="plm"><span />{t.days.map((x, i) => <span key={x.d} className={'h' + (x.we ? ' we' : '')}>{x.wd}<b>{x.n}</b></span>)}
      {rows.map(p => <React.Fragment key={p.id}><span className="n"><b>{p.name}</b><em className="muted">{p.role_title}</em></span>
        {p.cells.map(c => { const past = c.d < t.today, on = past ? c.objs.includes(id) : c.plan.includes(id), other = c.objs.filter(x => x !== id)
          return <button key={c.d} aria-label={`${p.name}, ${dm(c.d)}`} aria-pressed={on} disabled={past || busy || !can || (c.off && !on)} className={(on ? 'y' : c.off ? 'v' : other.length ? 'x' : '') + (c.flags.some(x => x === 'two' || x === 'off') && on ? ' bad' : '')}
            onClick={() => run('/plan/cell', { object_id: id, person_id: p.id, day: c.d, on: !on })}>{on ? '✓' : c.off ? 'В' : other.length ? (other[0] ? short(t.objects.find(x => x.id === other[0])?.title) : 'Офис').slice(0, 3) : ''}</button> })}</React.Fragment>)}
      <span className="n"><b>Всего</b></span>{o.cells.map(c => <span key={c.d} className={'h ' + (c.low ? 'kabs' : '')}><b>{c.n}{o.need && c.in ? '/' + o.need : ''}</b></span>)}</div>
    {!rows.length && <p className="small muted">В команде пока никого.</p>}
    {can && <select value="" aria-label="Добавить человека" onChange={e => setMore([...more, +e.target.value])}><option value="">+ Добавить человека</option>
      {[...rest].sort((a, b) => freeN(b) - freeN(a)).map(p => <option key={p.id} value={p.id}>{p.name}, {p.role_title} · свободных дней {freeN(p)}</option>)}</select>}
    <p className="small muted">Сохраняется сразу. {o.on ? 'Людям бот напишет накануне вечером.' : 'Пока план не включён, бот людям не пишет.'}</p>
  </Sheet>
}

// «Где я» в «Кабинете»: художнику и саппорту — только его ближайшие дни, без кнопок
export function MyPlan() {
  const [t, setT] = useState(null)
  useEffect(() => { api('/plan/my').then(setT, () => {}) }, [])
  if (!t?.days.length) return null
  const w = d => d === t.today ? 'Сегодня' : d === plus(t.today, 1) ? 'Завтра' : null
  return <div className="card"><h3>Где я на неделе</h3>{t.days.map((x, i) => <div key={i} className="row small"><span>{w(x.day) || `${x.wd} ${dm(x.day)}`}</span>
    <span style={{ textAlign: 'right' }}><b>{x.title}</b><br /><span className="muted">{[x.city, x.address].filter(Boolean).join(', ')}</span></span></div>)}</div>
}
