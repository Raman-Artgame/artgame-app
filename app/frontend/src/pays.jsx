import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { cleanTitle, money } from './crm.jsx'
import { PaySheet, Payments } from './dealcard.jsx'
import { useWide } from './ui.jsx'

// «Оплаты» (HEAD 10.11): у кого в «Команде» стоит «Вносит оплаты клиентов» (Анна) — оплата клиента по любой сделке.
// Сделка по номеру или части названия → «Поступило» и «Долг» по журналу → «Внести оплату» с фото чека; HEAD сверяет в «Проверке».
// Оплата из поля сделки без даты (вносили в Битрикс до 10.11) — «Дата и чек»: заменяет поле, двойного счёта нет.
// HEAD 28.11 «почему тут нет выкатывающего списка проектов, на которых мы работаем?»: сверху «Ждём оплату» — проекты со счётом
// и дальше, где есть долг (у МОП — свои), у каждого «Внести»; поиск по номеру — для любой другой сделки; внизу — мои оплаты.
const ST = { ok: ['принято HEAD', 'ok'], check: ['на сверке', 'wait'], off: ['отменено', 'off'] }
const ddmm = s => s ? s.slice(8, 10) + '.' + s.slice(5, 7) : ''
export function PayDesk() {
  const [q, setQ] = useState('')
  const [list, setList] = useState(null)
  const [d, setD] = useState(null)
  const [sheet, setSheet] = useState(null)   // {} — новая оплата, {slot} — «Дата и чек» к оплате из поля сделки без даты
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [wait, setWait] = useState(null)
  const [mine, setMine] = useState(null)
  const [more, setMore] = useState(false)
  const wide = useWide()   // компьютер: слева «Ждём оплату» и мои оплаты, справа сделка и поиск
  const loadSide = () => { api('/pay/waiting').then(setWait, e => setWait({ err: e.message })); api('/pay/mine').then(setMine, () => setMine([])) }
  useEffect(loadSide, [])
  const open = id => { setErr(''); return api(`/pay/deals/${id}`).then(x => { setD(x); return x }, e => { setErr(e.message); throw e }) }
  const pay = id => open(id).then(() => setSheet({}), () => {})
  const find = () => {
    const s = q.trim()
    if (!s) return
    setErr(''); setD(null); setList(null)
    api('/pay/deals?q=' + encodeURIComponent(s)).then(r => { setList(r); if (r.length === 1) open(r[0].id).catch(() => {}) }, e => setErr(e.message))
  }
  const done = t => { setSheet(null); setMsg(t); open(d.id).catch(() => {}); loadSide(); setTimeout(() => setMsg(''), 5000) }
  const ws = wait?.items || []
  const shown = more ? ws : ws.slice(0, 8)
  const mineCard = mine?.length > 0 && <div className="card paymine"><h3>Мои оплаты</h3>
      {mine.map(x => { const [t, c] = ST[x.state] || ST.check
        return <div key={x.id} className="row" onClick={() => open(x.deal_id).catch(() => {})}>
          <span>{ddmm(x.op_date)} · № {x.deal_id}{x.title ? ' · ' + cleanTitle(x.title, x.deal_id) : ''}</span>
          <span><b>{money(x.amount)}</b> <span className={'paystate ' + c}>{t}</span></span></div> })}
    </div>
  const waitCard = <div className="card paywait"><div className="head"><h2>Ждём оплату</h2>{wait?.items && <span className="muted small">{ws.length} · долг {money(wait.debt)}</span>}</div>
      {!wait ? <p className="small muted">Смотрю проекты…</p> : wait.err ? <p className="small muted">{wait.err}</p> : <>
        <p className="small muted">{wait.all ? 'Проекты со счётом и дальше, где есть долг.' : 'Ваши проекты со счётом и дальше, где есть долг.'} Оплату вносите с фото чека или выписки — HEAD сверит.</p>
        {!ws.length && <p className="small ok">Долгов нет — все проекты оплачены по графику.</p>}
        {shown.map(x => <div key={x.id} className={'qrow payrow' + (d?.id === x.id ? ' on' : '')} onClick={() => open(x.id).catch(() => {})}>
          <div className="qmain"><b>№ {x.id} · {cleanTitle(x.title, x.id)}</b>
            <div className="small muted">{[x.stage_name, wait.all ? x.manager : '', 'поступило ' + money(x.received)].filter(Boolean).join(' · ')}</div></div>
          <div className="paydebt"><span className="small muted">долг</span><b>{money(x.debt)}</b></div>
          <button className="mini" onClick={e => { e.stopPropagation(); pay(x.id) }}>Внести</button>
        </div>)}
        {ws.length > 8 && <button className="ghost mini" onClick={() => setMore(!more)}>{more ? 'Свернуть' : `Показать все (${ws.length})`}</button>}
      </>}
    </div>
  const side = <>
    {msg && <div className="toast">{msg}</div>}
    {d && <div className="card"><h3>№ {d.id} · {cleanTitle(d.title, d.id)}</h3>
      <span className="tag">{d.stage_name}</span>{d.manager && <span className="tag">{d.manager}</span>}
      <div className="kv">
        <div><span className="muted small">Сумма</span><b>{money(d.sum)}</b></div>
        <div><span className="muted small">Поступило</span><b>{money(d.pay.received)}</b></div>
        <div><span className="muted small">{d.pay.lost ? 'Упущено' : 'Долг'}</span><b>{money(d.pay.lost || d.pay.debt)}</b></div>
        {d.pay.overpaid > 0 && <div><span className="muted small">Переплата</span><b>{money(d.pay.overpaid)}</b></div>}
      </div>
      {d.pay.on_check > 0 && <p className="small why">На сверке у HEAD: {money(d.pay.on_check)}.</p>}
      <Payments pay={d.pay} onDate={x => setSheet({ slot: x })} />
      <div className="dealbtns"><button className="mini" onClick={() => setSheet({})}>+ Внести оплату</button></div>
    </div>}
    <div className="card"><h3>Другая сделка</h3>
      <p className="small muted">Нет в списке — найдите по номеру или части названия.</p>
      <div className="dealbar"><input value={q} onChange={e => setQ(e.target.value)} onKeyDown={e => e.key === 'Enter' && find()}
        placeholder="№ сделки или название" enterKeyHint="search" /><button className="mini" disabled={!q.trim()} onClick={find}>Найти</button></div>
      {err && <p className="small why">{err}</p>}
      {list && !list.length && <p className="small muted">Не нашёл. Проверьте номер или напишите часть названия.</p>}
      {list?.length > 1 && list.map(x => <div key={x.id} className={'qrow' + (d?.id === x.id ? ' on' : '')} onClick={() => open(x.id).catch(() => {})}>
        <div className="qmain"><b>№ {x.id} · {cleanTitle(x.title, x.id)}</b><div className="small muted">{[x.stage_name, x.manager, money(x.sum)].filter(Boolean).join(' · ')}</div></div>
        <span className="muted">›</span></div>)}
    </div>
  </>
  const sheetEl = sheet && d && <PaySheet d={d} slot={sheet.slot} onClose={() => setSheet(null)} onDone={done} />
  if (wide) return <div className="paycols"><div>{waitCard}{mineCard}</div><div>{side}</div>{sheetEl}</div>
  return <>{waitCard}{side}{mineCard}{sheetEl}</>
}
