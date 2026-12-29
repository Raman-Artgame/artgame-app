// «Сводка недели» HEAD (HEAD 29.12): то, что раньше висело на Пульте и сыпалось в бот по одному. Сверху — отдел продаж:
// каждый менеджер, как справляется и что поменять; ниже — объекты (решения по ним — те же кнопки, что были на Пульте).
import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { money } from './crm.jsx'
import { Pulse } from './head.jsx'

const mins = m => m == null ? '—' : m < 90 ? `${Math.round(m)} мин` : m < 2880 ? `${Math.round(m / 60)} ч` : `${Math.round(m / 1440)} дн.`
const num = v => v == null ? '—' : v
// Цифра недели и рядом прошлая: вниз или вверх лучше — зависит от строки
function Row({ t, w, p, fmt = num, up }) {
  const d = w != null && p != null && w !== p ? (up ? w > p : w < p) : null
  return <div className="dgrow"><span className="muted">{t}</span><b className={up == null || d == null ? '' : d ? 'okc' : 'why'}>{fmt(w)}</b><span className="small muted">{fmt(p)}</span></div>
}

function Items({ list, more, go }) {
  return <div className="dgitems">{list.map((x, i) => <button key={x.entity + x.id + i} className="dgitem" onClick={() => go(x.entity + ':' + x.id)}>
    <span><b>{x.entity === 'lead' ? 'Лид ' : '№ '}{x.id}{x.title ? ' · ' + x.title : ''}</b><span className="small muted">{[x.text, x.amount ? money(x.amount) : ''].filter(Boolean).join(' · ')}</span></span><span className="muted">›</span></button>)}
    {more > 0 && <span className="small muted">и ещё {more} — Пульт → «Отдел продаж»</span>}</div>
}

function Mop({ m, go, replyMin }) {
  const [all, setAll] = useState(false), [adv, setAdv] = useState(null)
  const w = m.week, p = m.prev
  return <div className="card dgmop">
    <div className="head"><h3>{m.name}</h3><span className={'sdpill ' + ({ bad: 'red', warn: 'ylw' }[m.level] || '')}>{m.verdict}</span></div>
    {m.advice.length > 0 ? <><p className="small muted">Что сделать</p>
      {m.advice.map((a, i) => <div key={i} className={'dgadv ' + a.level}>
        <div role={a.items.length ? 'button' : undefined} onClick={() => a.items.length && setAdv(adv === i ? null : i)}>
          <b>{a.do}</b><div className="small muted">{a.why}{a.items.length ? (adv === i ? ' ▴' : ' · показать ▾') : ''}</div></div>
        {adv === i && <Items list={a.items} more={a.more} go={go} />}
      </div>)}</> : <p className="small okc">Менять ничего не нужно.</p>}
    {m.good.length > 0 && <p className="small"><b className="okc">Получилось:</b> {m.good.join(' · ')}</p>}
    <button className="ghost mini" onClick={() => setAll(!all)}>{all ? 'Скрыть цифры' : 'Цифры недели'}</button>
    {all && <div className="dgnums">
      <div className="dgrow h"><span /><span>неделя</span><span>до неё</span></div>
      <Row t="Новые лиды" w={w.leads} p={p.leads} />
      <Row t="Новые сделки" w={w.deals} p={p.deals} up />
      <Row t="Согласовано КП" w={w.kp} p={p.kp} up />
      <Row t="Закрыто сделок" w={w.won} p={p.won} up />
      <Row t="на сумму" w={w.won_sum} p={p.won_sum} fmt={v => v == null ? '—' : money(v)} up />
      <Row t="Потеряно сделок" w={w.lost} p={p.lost} up={false} />
      <Row t="на сумму" w={w.lost_sum} p={p.lost_sum} fmt={v => v == null ? '—' : money(v)} up={false} />
      <Row t="Исходящие звонки" w={w.calls} p={p.calls} />
      <Row t="Пропущенные звонки" w={w.missed} p={p.missed} up={false} />
      <Row t="Обычно отвечает за" w={w.reply_med} p={p.reply_med} fmt={mins} up={false} />
      <Row t={`Ждали дольше ${replyMin} мин`} w={w.slow} p={p.slow} up={false} />
      <p className="small muted">Сейчас: провалов {m.now.fail.length}, ждут ответа {m.now.wait.length}, неполных карточек {m.now.empty.length}.
        {m.month && ` За месяц закрыто ${m.month.count} на ${money(m.month.net)} без НДС${m.month.next ? `, до следующей ступени ${money(m.month.next.left)}` : ''}.`}</p>
    </div>}
  </div>
}

function ObjList({ t, s, list, go }) {
  const [on, setOn] = useState(false)
  if (!list.length) return null
  return <><div className="qrow" onClick={() => setOn(!on)}><div className="qmain"><b>{t}: {list.length}</b><div className="small muted">{s}</div></div><span className="muted">{on ? '▴' : '▾'}</span></div>
    {on && <div className="dgitems">{list.map(o => <button key={o.id} className="dgitem" onClick={() => go('project:' + o.id)}>
      <span><b>№ {o.id} · {(o.title || '').replace(/^\d+\s*·\s*/, '')}</b><span className="small muted">{o.text}</span></span><span className="muted">›</span></button>)}</div>}</>
}

export function Digest({ me, pulse, go }) {
  const [d, setD] = useState(null), [err, setErr] = useState(''), [busy, setBusy] = useState(true)
  const load = q => { setBusy(true); setErr(''); return api('/head/digest' + q).then(setD, e => setErr(e.message)).finally(() => setBusy(false)) }
  useEffect(() => { load('') }, [])
  const o = d?.objects, se = o?.sales_expenses
  const objN = o ? o.over.length + o.handover.length + o.prod.length + o.staff.length : 0
  return <>
    <div className="card dghead"><div className="head"><h1>Сводка недели</h1>
      {d && d.week === d.weeks[0].week && <button className="ghost mini" disabled={busy} onClick={() => load('?fresh=1')}>{busy ? 'Собираю…' : 'Обновить'}</button>}</div>
      {d && d.weeks.length > 1 ? <select value={d.week} disabled={busy} onChange={e => load('?week=' + e.target.value)}>{d.weeks.map(w => <option key={w.week} value={w.week}>{w.span}</option>)}</select>
        : d && <p>{d.span}</p>}
      <p className="small muted">Каждый понедельник в 9:00 приходит в бот. По отдельности об этом бот больше не пишет.</p>
      {busy && !d && <p className="small muted">Собираю цифры из Битрикса, это до минуты…</p>}
      {err && <p className="small why">{err}</p>}
      {d?.warn && <p className="small why">Не всё прочиталось: {d.warn}. Нажмите «Обновить» позже.</p>}</div>
    {d && <h3 className="dgsec">Отдел продаж</h3>}
    {d?.team.length > 0 && <div className="card">{d.team.map((t, i) => <div key={i} className="dgadv bad"><b>{t.do}</b><div className="small muted">{t.why}</div></div>)}</div>}
    {d && !d.mops.length && <div className="card muted">Нет менеджеров, связанных с Битриксом.</div>}
    {d?.mops.map(m => <Mop key={d.week + m.id} m={m} go={go} replyMin={d.reply_min} />)}
    {se?.n > 0 && <div className="card"><div className="qrow" onClick={() => go('review:expenses')}><div className="qmain"><b>Траты отдела продаж: {se.n}</b><div className="small muted">на {money(se.sum)} · ждут одобрения</div></div><span className="muted">›</span></div></div>}
    <h3 className="dgsec">Объекты сейчас</h3>
    <Pulse me={me} pulse={pulse} go={go} week />
    {objN > 0 && <div className="card">
      <ObjList t="Людей больше лимита" s="кто-то вышел на объект сам" list={o.over} go={go} />
      <ObjList t="Не отмечена сдача" s="этап «Сдача» закрыт, «Работы сданы» не нажато · куратору напоминаем" list={o.handover} go={go} />
      <ObjList t="Нет фото и видео после сдачи" s="куратору ГИП бот напоминает сам" list={o.prod} go={go} />
      <ObjList t="Не набрали людей" s="заявке больше суток" list={o.staff} go={go} />
    </div>}
  </>
}
