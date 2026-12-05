import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { FbFiles } from './feedback.jsx'
import { Files } from './xtasks.jsx'

// КПД дизайна (HEAD 05.12): отчёт в конце рабочего дня и сводка HEAD за месяц. Флаги 🟢/🟡/🔴 — только для анализа.
const KIND = { deal: 'Сделка', xtask: 'Доп. задание', head: 'Задача HEAD', other: 'Прочее' }
const hm = s => new Date(s).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Almaty' })
const h1 = x => (Math.round(x * 10) / 10).toLocaleString('ru-RU')
const FLAG = { green: '🟢', yellow: '🟡', red: '🔴' }

// «Закончить рабочий день»: строки отчёта (подсказка из «Ленты дня») + скрины. value = { rows, shots }
export function DesignReport({ total, value, onChange }) {
  const [f, setF] = useState(null)
  const { rows, shots } = value
  const set = (i, x) => onChange({ ...value, rows: rows.map((r, j) => j === i ? { ...r, ...x } : r) })
  useEffect(() => {
    api('/designday/feed').then(x => {
      setF(x)
      if (!rows.length) onChange({ ...value, rows: x.blocks.filter(b => b.kind !== 'other').map(b => ({ kind: b.kind, ref: b.ref, title: b.title, hours: b.guess_h, note: '', hint: b.what })) })
    }, () => setF({ blocks: [], gaps: [], tasks: [], xtasks: [] }))
  }, [])
  const got = rows.reduce((s, r) => s + (+r.hours || 0), 0)
  const left = Math.round((total - got) * 10) / 10
  const refs = k => k === 'deal' ? [...(f?.blocks || []).filter(b => b.kind === 'deal'), ...(f?.tasks || [])].filter((x, i, a) => a.findIndex(y => y.ref === x.ref) === i)
    : k === 'xtask' ? f?.xtasks || [] : []
  return <div className="dzrep">
    <h3>Отчёт за день</h3>
    <p className="small muted">Распиши все часы: по каким сделкам, доп. заданиям, задачам HEAD и что прочее. Подсказка — из того, что ты делал в приложении сегодня. Photoshop, звонки и встречи впиши сам.</p>
    {f?.gaps?.length > 0 && <div className="warnbox small">В приложении пусто: {f.gaps.map(g => `${hm(g.from)}–${hm(g.to)}`).join(', ')}. Напиши, что делал в это время.</div>}
    {rows.map((r, i) => <div key={i} className="dzrow">
      <div className="dzrowtop">
        <select value={r.kind} onChange={e => set(i, { kind: e.target.value, ref: null, title: null })}>{Object.entries(KIND).map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
        {refs(r.kind).length > 0 && <select value={r.manual ? 'manual' : r.ref || ''} onChange={e => { const x = refs(r.kind).find(y => String(y.ref) === e.target.value); set(i, { ref: x ? x.ref : null, title: x?.title || null, manual: e.target.value === 'manual' }) }}>
          <option value="">— выбрать —</option>{refs(r.kind).map(x => <option key={x.ref} value={x.ref}>{x.title}</option>)}{r.kind === 'deal' && <option value="manual">Другая сделка…</option>}</select>}
        {r.kind === 'deal' && (!refs('deal').length || r.manual) && <input className="dzref" inputMode="numeric" placeholder="№" value={r.ref || ''} onChange={e => set(i, { ref: +e.target.value.replace(/\D/g, '') || null })} />}
        <input className="dzh" inputMode="decimal" value={r.hours} onChange={e => set(i, { hours: e.target.value.replace(',', '.') })} aria-label="часы" /><span className="small muted">ч</span>
        <button className="ghost mini" aria-label="Убрать строку" onClick={() => onChange({ ...value, rows: rows.filter((_, j) => j !== i) })}>✕</button>
      </div>
      {r.hint && <div className="small muted">В приложении: {r.hint}</div>}
      <input value={r.note} onChange={e => set(i, { note: e.target.value })} placeholder={r.kind === 'head' ? 'Какая задача HEAD и что сделал' : r.kind === 'other' ? 'Что именно: обед, разбор почты, уборка…' : 'Что сделал и как: эскиз, правки, файлы в печать'} />
    </div>)}
    <button className="ghost mini" onClick={() => onChange({ ...value, rows: [...rows, { kind: 'deal', ref: null, hours: left > 0 ? left : 1, note: '' }] })}>+ Строка</button>
    <p className={'small ' + (Math.abs(left) <= 0.5 ? 'ok' : 'why')}>Расписано {h1(got)} из {h1(total)} ч{Math.abs(left) > 0.5 ? (left > 0 ? ` — осталось ${h1(left)} ч` : ` — лишние ${h1(-left)} ч`) : ''}</p>
    <Files att={shots} setAtt={x => onChange({ ...value, shots: typeof x === 'function' ? x(shots) : x })} label="Скрин работы (хотя бы один)" />
  </div>
}

export const reportOk = (v, total) => v.rows.length > 0 && v.shots.length > 0 && Math.abs(v.rows.reduce((s, r) => s + (+r.hours || 0), 0) - total) <= 0.5
  && v.rows.every(r => +r.hours > 0 && (r.note || '').trim().length >= 3 && (!['deal', 'xtask'].includes(r.kind) || r.ref))
export const reportBody = v => ({ report: v.rows.map(({ kind, ref, title, hours, note }) => ({ kind, ref: ref || null, title: title || null, hours: +hours, note: note.trim() })),
  report_files: v.shots.map(a => ({ name: a.name, data: a.data })) })

function Day({ d }) {
  const [open, setOpen] = useState(false)
  return <div className="dzday">
    <div className="dzdayrow" onClick={() => setOpen(!open)}>
      <span>{new Date(d.day + 'T12:00').toLocaleDateString('ru-RU', { day: 'numeric', month: 'short', weekday: 'short' })}</span>
      <span className="muted">{hm(d.start)}–{hm(d.end)}</span>
      <b>{h1(d.hours)} ч</b>
      <span>{d.over ? `+${h1(d.over)} ${FLAG[d.flag] || ''}` : ''}</span>
    </div>
    {d.issues.length > 0 && d.over > 0 && <div className="small muted">{d.issues.join(' · ')}</div>}
    {open && <div className="dzdayrep">{d.report.length ? d.report.map((r, i) => <div key={i} className="small"><b>{h1(r.hours)} ч</b> · {KIND[r.kind]}{r.title ? ` · ${r.title}` : r.ref ? ` №${r.ref}` : ''} — {r.note}</div>)
      : <div className="small why">Отчёта нет (день до 05.12 или внесён задним числом)</div>}</div>}
  </div>
}

function Person({ x, team }) {
  const k = x.by_kind, all = x.reported || 1
  return <div className="card dzkpd">
    <div className="row"><h3>{x.name}</h3><span className="small muted">{x.role === 'lead_designer' ? 'Главный дизайнер' : 'Дизайнер'}</span></div>
    {!x.days ? <p className="small muted">Рабочих дней в этом месяце не отмечено.</p> : <>
      <div className="dzstats">
        <div><b>{x.days}</b><span>дней</span></div>
        <div><b>{h1(x.hours)}</b><span>часов, ~{h1(x.avg_day)} в день</span></div>
        {x.overtime_on && <div><b>{h1(x.over_h)}</b><span>сверхурочных, {x.over_days} дн. {FLAG.green}{x.flags.green} {FLAG.yellow}{x.flags.yellow} {FLAG.red}{x.flags.red}</span></div>}
        <div><b>{x.sent}/{x.done}</b><span>эскизов отправлено / утверждено</span></div>
        <div><b>{x.per_task != null ? h1(x.per_task) : '—'}</b><span>ч на задачу{team && x.per_task ? `, среднее ${h1(team)}` : ''}</span></div>
        <div><b>{x.on_time != null ? x.on_time + '%' : '—'}</b><span>в срок{x.rounds != null ? `, правок ${h1(x.rounds)}` : ''}</span></div>
      </div>
      <div className="dzbar">{Object.keys(KIND).map(c => k[c] > 0 && <i key={c} className={'k-' + c} style={{ width: (100 * k[c] / all) + '%' }} title={KIND[c]} />)}</div>
      <div className="small dzlegend">{Object.entries(KIND).map(([c, t]) => <span key={c}><i className={'k-' + c} />{t} {h1(k[c])} ч</span>)}{x.no_report ? <span className="why">без отчёта {x.no_report} дн.</span> : null}</div>
      {x.deals.length > 0 && <details><summary className="small">Часы по сделкам</summary>{x.deals.map(d => <div key={d.ref} className="small dzdeal"><span>{d.title}</span><b>{h1(d.hours)} ч</b></div>)}</details>}
      <details><summary className="small">По дням</summary>{x.day_list.map(d => <Day key={d.id} d={d} />)}</details>
    </>}
  </div>
}

// HEAD: «Команда» → «КПД»: вся команда (табель, смены, сделки МОП) и дизайн подробно (отчёт дня)
const pct = x => x == null ? '—' : Math.round(x * 100) + '%'
const money = x => Math.round(+x).toLocaleString('ru-RU') + ' ₸'

function Team({ t }) {
  const by = {}
  for (const r of t.rows) (by[r.group] = by[r.group] || []).push(r)
  return <>
    {Object.entries(by).map(([g, rs]) => <div key={g} className="card tkpd">
      <h3>{t.groups[g] || g}</h3>
      {rs.filter(r => r.days || r.absent).sort((a, b) => b.hours - a.hours).map(r => <div key={r.id} className="tkrow">
        <div className="row"><b>{r.name}</b><span className="small muted">{r.role_title}</span></div>
        <div className="tkstats small">
          <span><b>{r.days}</b> из {r.avail} дн.</span><span>загрузка <b>{pct(r.load)}</b></span><span><b>{h1(r.shifts)}</b> смен</span>
          {r.m2 > 0 && <span><b>{h1(r.m2)}</b> м²</span>}{r.kpd != null && <span>КПД <b>{pct(r.kpd)}</b></span>}
          {r.stars != null && <span>★ <b>{h1(r.stars)}</b></span>}{r.over > 0 && <span>сверх {t.shift_hours} ч: <b>{h1(r.over)}</b> ч</span>}
          {r.off > 0 && <span className="muted">выходных {r.off}</span>}
        </div>
        {r.notes.length > 0 && <div className="small why">⚠ {r.notes.join(' · ')}</div>}
      </div>)}
      {rs.some(r => !r.days && !r.absent) && <p className="small muted">Не выходили: {rs.filter(r => !r.days && !r.absent).map(r => r.name).join(', ')}</p>}
    </div>)}
    {t.mop.length > 0 && <div className="card tkpd"><h3>Продажи</h3>
      {t.mop.map(x => <div key={x.id} className="tkrow"><div className="row"><b>{x.name}</b>
        <span className="small">{x.deals == null ? 'нет данных Битрикса' : x.linked === false ? 'не связан с Битриксом' : <>сдано <b>{x.deals}</b> · {money(x.net)} без НДС</>}</span></div></div>)}
      {t.warn && <p className="small why">{t.warn}</p>}</div>}
  </>
}

export function DesignKpd() {
  const [ym, setYm] = useState(() => new Date().toISOString().slice(0, 7))
  const [v, setV] = useState(() => { try { return sessionStorage.getItem('artgame.kpd.v') || 'team' } catch { return 'team' } })
  const [m, setM] = useState(null)
  const pick = x => { setV(x); try { sessionStorage.setItem('artgame.kpd.v', x) } catch { /* */ } }
  useEffect(() => { setM(null); api((v === 'team' ? '/teamkpd?ym=' : '/designday/kpd?ym=') + ym).then(setM, e => setM({ err: e.message })) }, [ym, v])
  const shift = n => { const [y, mo] = ym.split('-').map(Number); const d = new Date(y, mo - 1 + n, 15); setYm(d.toISOString().slice(0, 7)) }
  return <>
    <div className="card">
      <div className="row"><h2>КПД и загрузка</h2>
        <div className="segf"><button onClick={() => shift(-1)}>‹</button><button className="on">{new Date(ym + '-15').toLocaleDateString('ru-RU', { month: 'long', year: 'numeric' }).replace(' г.', '')}</button><button onClick={() => shift(1)}>›</button></div></div>
      <div className="segf">{[['team', 'Вся команда'], ['design', 'Дизайн']].map(([k, t]) => <button key={k} className={v === k ? 'on' : ''} onClick={() => pick(k)}>{t}</button>)}</div>
      <p className="small muted">{v === 'team' ? 'Из табеля, смен и сделок — людям ничего нового. Загрузка — вышел из доступных дней (без отмеченных выходных). ⚠ — на что посмотреть, на деньги не влияет.'
        : <>Из рабочих дней и отчётов в конце дня: куда ушли часы, сколько часов на задачу, в срок ли. {m?.note || ''}</>} Сводка приходит в бот 1-го числа.</p>
    </div>
    {!m ? <div className="card muted">Загрузка…</div> : m.err ? <div className="card why">{m.err}</div>
      : v === 'team' ? (m.rows ? <Team t={m} /> : null) : (m.people || []).map(x => <Person key={x.person_id} x={x} team={m.team_per_task} />)}
  </>
}
