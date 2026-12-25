import { Receipt, Sheet } from './ui.jsx'
import React, { useEffect, useState } from 'react'
import { api, uuid } from './api.js'
import { enqueue, pending } from './queue.js'
import { shrink } from './work.jsx'
import { money } from './crm.jsx'
import { Donut, HBars, MonthBars, mln } from './charts.jsx'

// Финансы (HEAD 06.11.2026): с ноября все деньги ведутся здесь, Google Таблица — витрина.
// Сводка месяца, журнал денег (счета Kaspi / наличные / переводы HEAD), ФОТ всех, кому платим, закупки из бюджета.
const ym = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
const shift = (m, k) => { const [y, mm] = m.split('-').map(Number); return ym(new Date(y, mm - 1 + k, 1)) }
const MONTH = m => new Date(m + '-01').toLocaleDateString('ru-RU', { month: 'long', year: 'numeric' })
const today = () => new Date().toLocaleDateString('sv-SE')
const KIND = { income: 'Приход', opening: 'Остаток на начало', transfer: 'Перевод', fixed: 'Постоянные', variable: 'Переменные', tax: 'Налоги',
  project: 'На объект', stock: 'Склад', canvas: 'Мастерская холстов', sales: 'Отдел продаж' }
const ST = { submitted: 'ждёт HEAD', approved: 'принято', rejected: 'отказ' }
const err = set => e => set(e.message)

function MonthBar({ m, setM }) {
  return <div className="head"><button className="ghost mini" onClick={() => setM(shift(m, -1))}>‹</button>
    <b>{MONTH(m)}</b><button className="ghost mini" onClick={() => setM(shift(m, 1))}>›</button></div>
}

function Summary({ m, d }) {
  const [s, setS] = useState(null)
  const [e, setE] = useState('')
  const [exp, setExp] = useState('')
  const [pay, setPay] = useState(null)
  const [add, setAdd] = useState(false)
  const [bulk, setBulk] = useState(false)
  const load = () => api('/fin/summary?ym=' + m).then(setS, err(setE))
  useEffect(() => { setS(null); load() }, [m])
  if (e) return <p className="small muted">{e}</p>
  if (!s) return <p className="small muted">Загрузка…</p>
  const c = s.costs
  const rows = [['На объекты (чеки)', c.project], ['Склад расходников', c.stock], ['Мастерская холстов', c.canvas], ['Отдел продаж', c.sales],
    ...(c.materials ? [['Материалы и транспорт (оценка старой таблицы)', c.materials]] : []),
    ['ФОТ', c.payroll], ['Постоянные', c.fixed], ['Переменные', c.variable]]
  const sync = () => { setExp('Обновляю…'); api('/fin/export', { method: 'POST' }).then(r => setExp(r.ok ? 'Таблица обновлена.' : r.detail), err(setExp)) }
  return <>
    <div className="card"><h3>Прибыль месяца</h3>
      <div className="kv"><div><span className="muted small">Выручка с НДС</span><b>{money(s.revenue.gross)}</b></div>
        <div><span className="muted small">Без НДС</span><b>{money(s.revenue.net)}</b></div>
        {s.revenue.vat_free > 0 && <div><span className="muted small">Из них без НДС вовсе</span><b>{money(s.revenue.vat_free)}</b></div>}
        {s.revenue.tax > 0 && <div><span className="muted small">Налог ИП Артамонов</span><b>{money(s.revenue.tax)}</b></div>}
        <div><span className="muted small">Расходы</span><b>{money(Object.values(c).reduce((a, x) => a + x, 0))}</b></div>
        <div><span className="muted small">Прибыль до ИПН</span><b>{money(s.profit)}</b></div>
        {s.ipn != null && <div><span className="muted small">ИПН (оценка)</span><b>{money(s.ipn)}</b></div>}</div>
      {rows.map(([t, v]) => <div key={t} className="row"><span>{t}</span><b>{money(v)}</b></div>)}
      <p className="small muted">Выручка — по дате конца работ (лист «Проекты»). ФОТ — начислено за месяц.</p></div>
    <div className="card"><h3>Деньги месяца</h3>
      <div className="kv"><div><span className="muted small">Пришло</span><b>{money(s.cash.in)}</b></div>
        <div><span className="muted small">Ушло</span><b>{money(s.cash.out)}</b></div></div>
      {s.cash.closing.map(b => <div key={b.code} className="row"><span>{b.title}</span>
        <span className="small muted">{money(+s.cash.opening.find(x => x.code === b.code)?.balance)} → <b>{money(+b.balance)}</b></span></div>)}
      {s.cash.company_paid_receipts > 0 && <p className="small muted">Чеки «деньги компании»: {money(s.cash.company_paid_receipts)} — внесите их списание со счёта в «Деньги».</p>}</div>
    {s.budget.length > 0 && <div className="card"><h3>Бюджет: план и факт</h3>
      {/* HEAD 30.11 23:00: «как добавить сюда то» — крупная кнопка сверху и «Отметить оплату» прямо в строке */}
      <button className="bigadd" onClick={() => setAdd(true)}>+ Добавить расход</button>
      {m <= ym() && unpaid(s.budget).length > 1 && <button className="ghost bulkpaid" onClick={() => setBulk(true)}>
        ✓ Уже оплачено — отметить всё ({unpaid(s.budget).length})</button>}
      {s.budget.map(b => { const u = (b.bills || []).find(x => !x.paid), p = (b.bills || []).find(x => x.paid)
        const mark = m <= ym() && isUnpaid(b)
        const wait = u && u.auto && u.status !== 'overdue'   // автосписание ещё впереди — запишется само
        const hot = u && !wait && (m === ym() || u.status === 'overdue')
        return <div key={b.code} className={'row brow' + (hot ? ' unpaid' : '')} role="button" onClick={() => setPay(b)}>
          <span>{b.title}<div className="small muted">{hot ? <span className={['overdue', 'today', 'soon'].includes(u.status) ? 'why' : ''}>не оплачено · {u.status === 'overdue' ? 'срок был ' : 'до '}{dm(u.due)}</span>
            : wait ? <>спишется само {dm(u.due)}</>
            : p && !u ? <span className="ok">{p.auto ? 'списано' : 'оплачено'} {dm(p.paid.date)}</span> : KIND[b.kind]}</div></span>
          <span className="bamt"><span className="small nowrap">{money(b.fact)}{b.estimate ? ' (оценка)' : ''} <span className="muted">/ {b.plan ? money(b.plan) : 'план не задан'}</span> <span className="muted">›</span></span>
            {mark && <button className="mini markpay" onClick={e => { e.stopPropagation(); setPay(b) }}>Отметить оплату</button>}</span></div> })}</div>}
    {pay && <BudgetPay b={pay} m={m} d={d} onClose={() => setPay(null)} onDone={() => { setPay(null); load() }} />}
    {add && <Sheet title="Новый расход" onClose={() => setAdd(false)}><p className="small muted">{MONTH(m)} · чек по желанию</p>
      <LedgerForm d={d} spend period={m} cancel={() => setAdd(false)} done={() => { setAdd(false); load() }} /></Sheet>}
    {bulk && <BulkPaid rows={unpaid(s.budget)} m={m} d={d} onClose={() => setBulk(false)} onDone={() => { setBulk(false); load() }} />}
    {s.warn.map(w => <p key={w} className="small why">{w}</p>)}
    <div className="card"><button className="ghost" onClick={sync}>Обновить Google Таблицу</button>{exp && <p className="small muted">{exp}</p>}</div>
  </>
}

// Строка бюджета без оплаты за месяц: постоянная статья с планом, не раз в год, автосписание не ждём, ничего не внесено.
const isUnpaid = b => b.kind === 'fixed' && b.plan > 0 && !b.yearly && !(b.fact > 0) && !b.estimate && !(b.bills || []).some(x => x.paid || x.auto)
const unpaid = list => list.filter(isUnpaid)
// дата по умолчанию — число оплаты из графика в этом месяце, но не позже сегодня
const dayIn = (m, day) => { const t = today(), x = `${m}-${String(Math.min(day || 1, 28)).padStart(2, '0')}`; return x > t ? (m === ym() ? t : x) : x }

// HEAD 30.11: «по ноябрю это нужно заполнить, так как это всё уже мы оплатили давно» — одним действием, по плану,
// датой оплаты из графика, без чека (в строке журнала пометка «без чека»). Что отмечаем — видно списком до записи.
function BulkPaid({ rows, m, d, onClose, onDone }) {
  const bank = d.accounts.filter(a => a.code !== 'cash')
  const [on, setOn] = useState(rows.map(b => b.code))
  const [acc, setAcc] = useState((bank[0] || d.accounts[0])?.code)
  const [busy, setBusy] = useState(false)
  const [e, setE] = useState('')
  const pick = rows.filter(b => on.includes(b.code))
  const sum = pick.reduce((a, b) => a + b.plan, 0)
  const send = async () => {
    setBusy(true); setE('')
    try {
      for (const b of pick) {
        const bill = (b.bills || []).find(x => !x.paid)
        const base = { client_uid: uuid(), op_date: bill ? (bill.due > today() ? today() : bill.due) : dayIn(m, b.day), account: acc, amount: b.plan, receipt: null }
        await (bill ? api(`/fin/recurring/${bill.id}/pay`, { method: 'POST', body: { ...base, cycle: bill.cycle, no_receipt: true } })
          : api('/fin/ledger', { method: 'POST', body: { ...base, article: b.code, period: m, note: 'без чека' } }))
      }
      onDone()
    } catch (x) { setE(x.message); setBusy(false) }
  }
  return <Sheet title={'Оплачено за ' + MONTH(m)} onClose={onClose}>
    <p className="small muted">Отмечу по плану, датой оплаты, с пометкой «без чека». Чек можно приложить потом в «Деньгах». Лишнее — снимите галочку.</p>
    {rows.map(b => <label key={b.code} className="check bulkrow"><input type="checkbox" checked={on.includes(b.code)}
      onChange={() => setOn(on.includes(b.code) ? on.filter(c => c !== b.code) : [...on, b.code])} />
      <span>{b.title}<span className="small muted"> · {dm((b.bills || []).find(x => !x.paid)?.due || dayIn(m, b.day))}</span></span><b className="nowrap">{money(b.plan)}</b></label>)}
    {bank.length > 1 && <select value={acc} onChange={x => setAcc(x.target.value)}>{bank.map(a => <option key={a.code} value={a.code}>Со счёта: {a.title}</option>)}</select>}
    {e && <p className="small why">{e}</p>}
    <div className="dealbtns"><button disabled={busy || !pick.length} onClick={send}>{busy ? 'Записываю…' : `Оплачено: ${pick.length} на ${money(sum)}`}</button>
      <button className="ghost" onClick={onClose}>Отмена</button></div>
  </Sheet>
}

// HEAD 26.11: «как мне сюда внести или подтвердить, что я уже что-то оплатил?» — нажатие на строку бюджета.
// Статья из графика постоянных оплат закрывает платёж графика (тот же, что «Оплачено» в «Деньгах»), остальные — обычный общий расход.
// Обе дороги пишут одну строку журнала денег; уже оплаченное второй раз не предлагаем.
function BudgetPay({ b, m, d, onClose, onDone }) {
  const bill = (b.bills || []).find(x => !x.paid)
  const was = (b.bills || []).filter(x => x.paid)
  const bank = d.accounts.filter(a => a.code !== 'cash'), hasCash = d.accounts.some(a => a.code === 'cash')
  const [more, setMore] = useState(false)
  const [v, set] = useState({ amount: b.plan && !(bill && b.bills.length > 1) ? String(Math.max(Math.round(b.plan - (bill ? 0 : b.fact)), 0) || '') : '', op_date: bill ? (bill.due > today() ? today() : bill.due) : dayIn(m, b.day), cash: false, account: (bank[0] || d.accounts[0])?.code, receipt: '', noR: false })
  const [busy, setBusy] = useState(false)
  const [e, setE] = useState('')
  const done = !bill && b.fact > 0 && !more   // по статье уже внесено — сначала показать это
  const needR = !v.cash && !(bill && bill.auto) && !v.noR
  const send = () => {
    setBusy(true); setE('')
    const base = { client_uid: uuid(), op_date: v.op_date, account: v.cash ? 'cash' : v.account, amount: +v.amount, receipt: v.receipt || null }
    const noR = v.noR && !v.receipt
    ;(bill ? api(`/fin/recurring/${bill.id}/pay`, { method: 'POST', body: { ...base, cycle: bill.cycle, no_receipt: noR } })
      : api('/fin/ledger', { method: 'POST', body: { ...base, article: b.code, period: m, note: noR ? 'без чека' : null } })).then(onDone, err(setE)).finally(() => setBusy(false))
  }
  return <Sheet title={b.title} onClose={onClose}>
    <p className="small muted">{MONTH(m)} · план {b.plan ? money(b.plan) : 'не задан'} · внесено {money(b.fact)}</p>
    {was.map(x => <p key={x.id} className="small ok">✓ {x.title}: {money(x.paid.amount)}, {dm(x.paid.date)}</p>)}
    {done ? <><p className="small">По этой статье за месяц уже внесено {money(b.fact)}. Второй раз вносить не нужно.</p>
      <div className="dealbtns"><button onClick={onClose}>Понятно</button><button className="ghost" onClick={() => setMore(true)}>Был ещё один платёж</button></div></>
      : <div className="dealedit">
        {bill && <p className="small">{bill.title} · срок {dm(bill.due)}</p>}
        <input inputMode="numeric" value={v.amount} onChange={x => set({ ...v, amount: x.target.value.replace(/\D/g, '') })} placeholder="Сумма, ₸" />
        <input type="date" value={v.op_date} max={today()} onChange={x => set({ ...v, op_date: x.target.value })} />
        <div className="seg"><button className={v.cash ? 'ghost' : ''} onClick={() => set({ ...v, cash: false })}>Переводом</button>
          {hasCash && <button className={v.cash ? '' : 'ghost'} onClick={() => set({ ...v, cash: true })}>Наличными</button>}</div>
        {!v.cash && bank.length > 1 && <select value={v.account} onChange={x => set({ ...v, account: x.target.value })}>{bank.map(a => <option key={a.code} value={a.code}>Со счёта: {a.title}</option>)}</select>}
        <Receipt value={v.receipt} need={needR} pick={async f => set({ ...v, receipt: await shrink(f) })} />
        {!v.cash && !(bill && bill.auto) && !v.receipt && <label className="check"><input type="checkbox" checked={v.noR} onChange={() => set({ ...v, noR: !v.noR })} /> Чека нет — отметить без чека</label>}
        {e && <p className="small why">{e}</p>}
        <div className="dealbtns"><button disabled={busy || !(+v.amount > 0) || !v.op_date || (needR && !v.receipt)} onClick={send}>Оплачено {+v.amount > 0 ? money(+v.amount) : ''}</button>
          <button className="ghost" onClick={onClose}>Отмена</button></div></div>}
  </Sheet>
}

// spend — «+ Расход» с Пульта (HEAD 12.11: «где мне вносить расходы … не особо удобно»): только расходные статьи
export function LedgerForm({ d, done, cancel, spend, period }) {
  const [v, set] = useState({ op_date: period && period < ym() ? dayIn(period, 28) : today(), account: d.accounts[0]?.code, article: spend ? 'other_expense' : 'client_payment', amount: '', to_account: '', deal_id: '', note: '', period: period || '', receipt: '' })
  const [busy, setBusy] = useState(false)
  const [e, setE] = useState('')
  const arts = d.articles.filter(a => a.kind !== 'payroll' && (!spend || (['fixed', 'variable', 'tax'].includes(a.kind) && !a.auto)))
  const kind = arts.find(a => a.code === v.article)?.kind
  const send = () => {
    setBusy(true); setE('')
    api('/fin/ledger', { method: 'POST', body: { client_uid: uuid(), op_date: v.op_date, account: v.account, article: v.article, amount: +v.amount,
      to_account: kind === 'transfer' ? v.to_account : null, deal_id: +v.deal_id || null, note: v.note || null, period: v.period || null, receipt: v.receipt || null } })
      .then(done, err(setE)).finally(() => setBusy(false))
  }
  return <div className="dealedit">
    <select value={v.article} onChange={e => set({ ...v, article: e.target.value })}>
      {Object.entries(KIND).filter(([k]) => arts.some(a => a.kind === k)).map(([k, t]) => <optgroup key={k} label={t}>
        {arts.filter(a => a.kind === k).map(a => <option key={a.code} value={a.code}>{a.title}</option>)}</optgroup>)}</select>
    <input inputMode="numeric" value={v.amount} onChange={e => set({ ...v, amount: e.target.value.replace(/\D/g, '') })} placeholder="Сумма, ₸" />
    {spend || d.accounts.length > 3 ? <select value={v.account} onChange={e => set({ ...v, account: e.target.value })}>
      {d.accounts.map(a => <option key={a.code} value={a.code}>Откуда: {a.title}</option>)}</select>
      : <div className="segf">{d.accounts.map(a => <button key={a.code} className={v.account === a.code ? 'on' : ''} onClick={() => set({ ...v, account: a.code })}>{a.title}</button>)}</div>}
    {kind === 'transfer' && <select value={v.to_account} onChange={e => set({ ...v, to_account: e.target.value })}>
      <option value="">Куда перевести…</option>{d.accounts.filter(a => a.code !== v.account).map(a => <option key={a.code} value={a.code}>{a.title}</option>)}</select>}
    <input type="date" value={v.op_date} onChange={e => set({ ...v, op_date: e.target.value })} />
    {!spend && ['fixed', 'variable', 'tax'].includes(kind) && <input type="month" value={v.period} onChange={e => set({ ...v, period: e.target.value })} title="За какой месяц (если не месяц даты)" />}
    {kind === 'income' && <input inputMode="numeric" value={v.deal_id} onChange={e => set({ ...v, deal_id: e.target.value.replace(/\D/g, '') })} placeholder="№ сделки в Битриксе" />}
    <input value={v.note} onChange={e => set({ ...v, note: e.target.value })} placeholder="Комментарий" />
    <label className="photo">{v.receipt ? <img src={v.receipt} alt="чек" /> : <span>📷 Чек / квитанция (по желанию)</span>}
      <input type="file" accept="image/*" hidden onChange={async e => e.target.files[0] && set({ ...v, receipt: await shrink(e.target.files[0]) })} /></label>
    {e && <p className="small why">{e}</p>}
    <div className="dealbtns"><button disabled={busy || !(+v.amount > 0) || (kind === 'transfer' && !v.to_account)} onClick={send}>Записать</button>
      <button className="ghost" onClick={cancel}>Отмена</button></div>
  </div>
}

// оплата клиента, которую внёс МОП в сделке (HEAD 10.11), и HEAD её ещё не сверил
const unchecked = x => x.source === 'app' && x.status === 'active' && !x.checked_at && ['client_payment', 'design_prepay'].includes(x.article_code)

// График постоянных оплат (HEAD 12.11): в день оплаты — «Оплатить сегодня» здесь, на Пульте и в боте.
// Аренды и счета — переводом с чеком (обязателен) или наличными; подписки — автосписание, пишутся сами.
const RST = { overdue: ['просрочено', 'why'], today: ['сегодня', 'why'], soon: ['скоро', ''], later: ['', ''], paid: ['оплачено', 'ok'], off: ['в архиве', ''] }
const MON = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']
const dm = s => s ? new Date(s + 'T12:00').toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' }) : ''
const when = x => x.every === 'year' ? 'раз в год' : 'каждый месяц'
const ORD = { overdue: 0, today: 1, soon: 2, later: 3, paid: 4, off: 5 }
const bySoon = (a, b) => ORD[a.status] - ORD[b.status] || (a.due || '').localeCompare(b.due || '')
// dueOnly (HEAD 08.12): на Пульте — только «оплатить сейчас», та же кнопка «Оплачено» с чеком, без настройки графика
export function Bills({ d, onPaid, dueOnly }) {
  const [r, setR] = useState(null)
  const [e, setE] = useState('')
  const [pay, setPay] = useState(null)    // {id, amount, cash, receipt}
  const [edit, setEdit] = useState(null)
  const [busy, setBusy] = useState(false)
  const bank = d.accounts.filter(a => a.code !== 'cash')
  const hasCash = d.accounts.some(a => a.code === 'cash')
  const [acc, setAcc] = useState((bank[0] || d.accounts[0])?.code)
  const load = () => api('/fin/recurring').then(setR, err(setE))
  useEffect(() => { load() }, [])
  const send = x => {
    setBusy(true); setE('')
    api(`/fin/recurring/${x.id}/pay`, { method: 'POST', body: { client_uid: uuid(), cycle: x.cycle, account: pay.cash ? 'cash' : acc, op_date: today(),
      amount: +pay.amount, receipt: pay.receipt || null } })
      .then(() => { setPay(null); load(); onPaid && onPaid() }, err(setE)).finally(() => setBusy(false))
  }
  const save = () => api(edit.id ? `/fin/recurring/${edit.id}` : '/fin/recurring', { method: 'POST',
    body: { title: edit.title, article: edit.article, every: edit.every, day: +edit.day, month: edit.every === 'year' ? +edit.month : null,
      auto: edit.auto, account: edit.account || 'kaspi', active: edit.active } }).then(() => { setEdit(null); load() }, err(setE))
  if (!r) return dueOnly ? <p className="small muted">{e || 'Загрузка…'}</p> : <div className="card"><h3>Постоянные оплаты</h3><p className="small muted">{e || 'Загрузка…'}</p></div>
  const open = x => pay?.id === x.id
  const row = x => {
    const [st, cls] = RST[x.status] || ['', '']
    const can = ['overdue', 'today', 'soon'].includes(x.status)
    return <div key={x.id} className="row bill" style={x.active ? null : { opacity: .5 }}>
      <div className="billmain" onClick={dueOnly ? undefined : () => setEdit({ ...x, month: x.month || 1 })} role={dueOnly ? undefined : 'button'}>
        <b>{x.title}</b> · {x.amount ? <span className="nowrap">{money(x.amount)}</span> : <span className="muted">сумма при оплате</span>}
        <div className="small muted">{x.status === 'paid' && x.last_paid ? <><span className="ok">{x.auto ? 'списано' : 'оплачено'} {dm(x.last_paid.date)}</span> · дальше {dm(x.due)}</>
          : <>{dm(x.due)}{st && <> · <span className={cls}>{st}</span></>}</>} · {when(x)}</div></div>
      {can && !open(x) && <button className={'mini' + (['overdue', 'today'].includes(x.status) ? '' : ' ghost')}
        onClick={() => setPay({ id: x.id, amount: x.amount ? String(x.amount) : '', cash: false, receipt: '' })}>Оплачено</button>}
      {open(x) && <div className="dealedit" style={{ flexBasis: '100%' }}>
        <input inputMode="numeric" value={pay.amount} onChange={v => setPay({ ...pay, amount: v.target.value.replace(/\D/g, '') })} placeholder="Сумма, ₸" />
        <div className="seg"><button className={pay.cash ? 'ghost' : ''} onClick={() => setPay({ ...pay, cash: false })}>Переводом</button>
          {hasCash && <button className={pay.cash ? '' : 'ghost'} onClick={() => setPay({ ...pay, cash: true })}>Наличными</button>}</div>
        {!pay.cash && bank.length > 1 && <select value={acc} onChange={v => setAcc(v.target.value)}>{bank.map(a => <option key={a.code} value={a.code}>Со счёта: {a.title}</option>)}</select>}
        <Receipt value={pay.receipt} pick={async f => setPay({ ...pay, receipt: await shrink(f) })} />
        <p className="small muted">{pay.cash ? 'Наличными — чек по желанию.' : x.auto ? 'Автосписание — чек по желанию.' : 'Переводом — приложите чек, без него не сохранится.'}</p>
        <div className="seg"><button disabled={busy || !(+pay.amount > 0) || (!pay.cash && !x.auto && !pay.receipt)} onClick={() => send(x)}>
          Оплачено {+pay.amount > 0 ? money(+pay.amount) : ''}</button><button className="ghost" onClick={() => setPay(null)}>Отмена</button></div></div>}
    </div>
  }
  if (dueOnly) { const now = r.items.filter(x => x.active && ['overdue', 'today'].includes(x.status)).sort(bySoon)
    return <div className="billsdue">{e && <p className="small why">{e}</p>}
      {now.length ? now.map(row) : <p className="small ok">✓ Всё на сегодня оплачено.</p>}</div> }
  const manual = r.items.filter(x => !x.auto && x.active).sort(bySoon), auto = r.items.filter(x => x.auto && x.active).sort(bySoon), off = r.items.filter(x => !x.active)
  return <div className="card">
    <div className="head"><h3>Постоянные оплаты</h3><b className="nowrap">{money(r.month_total)}<span className="small muted"> /мес</span></b></div>
    {r.due.length > 0 ? <p className="small why">Оплатить сейчас: {r.due.length} на {money(r.due_total)}</p>
      : <p className="small muted">Сегодня оплачивать нечего. В день оплаты напомню здесь, на Пульте и в боте.</p>}
    {e && <p className="small why">{e}</p>}
    {edit && <div className="dealedit">
      <input value={edit.title} onChange={v => setEdit({ ...edit, title: v.target.value })} placeholder="Что оплачиваем" />
      <select value={edit.article} onChange={v => setEdit({ ...edit, article: v.target.value })}>
        <option value="">Статья расходов…</option>{r.articles.map(a => <option key={a.code} value={a.code}>{a.title}</option>)}</select>
      <div className="segf"><button className={edit.every === 'month' ? 'on' : ''} onClick={() => setEdit({ ...edit, every: 'month' })}>Каждый месяц</button>
        <button className={edit.every === 'year' ? 'on' : ''} onClick={() => setEdit({ ...edit, every: 'year' })}>Раз в год</button></div>
      <div className="seg"><input inputMode="numeric" value={edit.day} onChange={v => setEdit({ ...edit, day: v.target.value.replace(/\D/g, '').slice(0, 2) })} placeholder="Число" />
        {edit.every === 'year' && <select value={edit.month} onChange={v => setEdit({ ...edit, month: +v.target.value })}>{MON.map((n, i) => <option key={i} value={i + 1}>{n}</option>)}</select>}</div>
      <div className="segf"><button className={edit.auto ? '' : 'on'} onClick={() => setEdit({ ...edit, auto: false })}>Плачу сам</button>
        <button className={edit.auto ? 'on' : ''} onClick={() => setEdit({ ...edit, auto: true })}>Автосписание</button></div>
      <p className="small muted">Сумма — из «Значений» по статье, здесь её не меняем. Нет суммы в «Значениях» — вводите при оплате.</p>
      <div className="dealbtns"><button disabled={edit.title.trim().length < 2 || !edit.article || !(+edit.day >= 1 && +edit.day <= 31)} onClick={save}>Сохранить</button>
        {edit.id && <button className="ghost" onClick={() => setEdit({ ...edit, active: !edit.active })}>{edit.active ? 'В архив' : 'Вернуть'}</button>}
        <button className="ghost" onClick={() => setEdit(null)}>Отмена</button></div></div>}
    {manual.map(row)}
    {auto.length > 0 && <><p className="small muted sub">Автосписание: записывается само в день списания, в бот — «Списано». Не та сумма — отмените строку ниже в «Движении денег», платёж снова появится здесь.</p>{auto.map(row)}</>}
    {!edit && <button className="ghost" onClick={() => setEdit({ title: '', article: '', every: 'month', day: '', month: 1, auto: false, account: 'kaspi', active: true })}>+ Постоянная оплата</button>}
    {off.length > 0 && <details className="paidlog"><summary className="small">В архиве: {off.length}</summary>{off.map(row)}</details>}
    {r.paid.length > 0 && <details className="paidlog"><summary className="small">Оплачено за 60 дней: {r.paid.length}</summary>
      {r.paid.map(x => <div key={x.id} className="row"><div><b>{x.title}</b> · {money(+x.amount)}
        <div className="small muted">{dm(x.op_date)} · {x.account}{x.auto ? ' · автосписание' : x.receipt_url ? <> · <a href={x.receipt_url} target="_blank" rel="noreferrer">чек</a></> : ' · без чека'}</div></div></div>)}</details>}
  </div>
}

function Ledger({ m, d }) {
  const [rows, setRows] = useState(null)
  const [form, setForm] = useState(false)
  const [e, setE] = useState('')
  const load = () => api('/fin/ledger?ym=' + m).then(setRows, err(setE))
  useEffect(() => { setRows(null); load() }, [m])
  const cancel = id => confirm('Отменить операцию? Она останется в журнале зачёркнутой.') && api(`/fin/ledger/${id}/cancel`, { method: 'POST' }).then(() => { load(); setBk(k => k + 1) }, err(setE))
  const [bk, setBk] = useState(0)   // «Постоянные оплаты» — заново после отмены строки
  return <><Bills key={bk} d={d} onPaid={load} /><div className="card">
    <div className="head"><h3>Движение денег</h3>{!form && <button className="mini" onClick={() => setForm(true)}>+ Операция</button>}</div>
    {form && <LedgerForm d={d} cancel={() => setForm(false)} done={() => { setForm(false); load() }} />}
    {e && <p className="small why">{e}</p>}
    {rows?.map(x => <div key={x.id} className="row" style={x.status === 'cancelled' ? { opacity: .45, textDecoration: 'line-through' } : null}>
      <div><b>{x.direction === 'in' ? '+' : '−'}{money(+x.amount)}</b> {x.article_title}
        <div className="small muted">{[new Date(x.op_date).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }), x.account_title, x.payee_name,
          x.deal_id && `сделка № ${x.deal_id}`, x.period !== m && `за ${x.period}`, x.note].filter(Boolean).join(' · ')}
          {x.receipt_url && <> · <a href={x.receipt_url} target="_blank" rel="noreferrer">чек</a></>}</div>
        {x.source === 'bitrix' && x.status === 'active' && <div className="small muted">из Битрикса · счёт:{' '}
          <select className="inline" value={x.account_code} onChange={e => api(`/fin/ledger/${x.id}/account`, { method: 'POST', body: { account: e.target.value } }).then(load, err(setE))}>
            {d.accounts.map(a => <option key={a.code} value={a.code}>{a.title}</option>)}</select></div>}
        {unchecked(x) && <div className="small why">внёс МОП · на сверке: проверьте чек и выписку</div>}</div>
      {unchecked(x) && <button className="mini" onClick={() => api(`/fin/ledger/${x.id}/check`, { method: 'POST' }).then(load, err(setE))}>✓</button>}
      {x.status === 'active' && d.owner && <button className="ghost mini" onClick={() => cancel(x.id)}>✕</button>}
    </div>)}
    {rows && !rows.length && !form && <p className="small muted">Операций за месяц нет. Начните с «Остаток на начало» по каждому счёту.</p>}
  </div></>
}

// HEAD 24.11: «Блок ФОТ коряво, не понятно, что уже выплачивали, что осталось» — у человека сразу видно «осталось N» или
// «✓ выплачено», полоска «выплачено из начисленного»; внутри — за что начислено, каждая выплата с датой и чеком, и «Выплатить».
const dshort = t => new Date(String(t).slice(0, 10) + 'T12:00').toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })
// HEAD 04.12: «развёрнутый список полностью — за что человек получил, на каких проектах работал». Только чтение.
const KINDS = { road: 'дорога', workshop: 'мастерская', night: 'ночь' }
const nSm = n => n + ' ' + (n % 10 === 1 && n % 100 !== 11 ? 'смена' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'смены' : 'смен')
const ymTitle = ym => new Date(ym + '-15').toLocaleDateString('ru-RU', { month: 'short', year: '2-digit' })
function PayeeCard({ id, ym, mark, onClose }) {
  const [m, setM] = useState(ym)
  const [k, setK] = useState(null)
  const [e, setE] = useState('')
  useEffect(() => { setK(null); api(`/fin/payee/${id}/card` + (m ? '?ym=' + m : '')).then(setK, err(setE)) }, [m])
  return <Sheet title={k ? k.payee.name : 'Сводка'} onClose={onClose} wide>
    {e && <p className="small why">{e}</p>}
    {!k ? !e && <p className="small muted">Собираю…</p> : <div className="pslip">
      <p className="small muted">{k.payee.group} · последние месяцы — нажми, чтобы открыть</p>
      <div className="pmonths">{k.months.map(x => <button key={x.ym} className={x.ym === k.month ? 'on' : ''} onClick={() => setM(x.ym)}>
        <span>{ymTitle(x.ym)}</span><b>{money(x.accrued)}</b>{x.hours > 0 && <i>{x.hours} ч</i>}{x.left >= 1 ? <i className="owe">осталось {money(x.left)}</i> : x.accrued ? <i>✓</i> : null}</button>)}</div>
      <div className="fotkv"><span>Начислено <b>{money(k.accrued)}</b></span><span>Выплачено <b>{money(k.paid)}</b></span>
        {k.official > 0 && <span>Официально <b>{money(k.official)}</b></span>}<span>Осталось <b>{money(Math.max(0, k.left))}</b></span>
        {k.hours > 0 && <span>Отработано <b>{k.hours} ч</b></span>}</div>
      {k.projects.length > 0 && <><div className="paysec">По проектам{k.shifts ? ' · ' + nSm(k.shifts) : ''}{k.hours > 0 ? ` · ${k.hours} ч` : ''}</div>
        {k.projects.map(pr => <details key={pr.id || 0} className="pproj"><summary>
          <span><b>{pr.id ? `№ ${pr.id} · ` : ''}{pr.title}</b><span className="small muted">{pr.city}{pr.shifts.length ? ' · ' + nSm(pr.shifts.length) : ''}{pr.hours > 0 ? ` · ${pr.hours} ч` : ''}{pr.checks.length ? ` · чеков ${pr.checks.length}` : ''}</span></span>
          <span className="nowrap">{money(pr.sum)}{pr.held > 0 && <span className="small muted"> + заморожено {money(pr.held)}</span>}</span></summary>
          {pr.shifts.map(x => <div key={x.id} className="small wline"><span>{dshort(x.day)} · {x.role}{x.hours ? ` · ${x.hours} ч` : ''}{KINDS[x.kind] ? ' · ' + KINDS[x.kind] : ''}{x.trip ? ' · командировка' : ''}{x.late ? ' · по обращению' : ''}{x.held ? ' · заморожено до продакшна' : ''}</span>
            <span className="nowrap">{money(x.pay)}{x.bonus ? ` + бонус ${money(x.bonus)}` : ''}</span></div>)}
          {pr.checks.map(x => <div key={'c' + x.id} className="small wline"><span>{dshort(x.day)} · чек: {x.what}</span><span className="nowrap">{money(x.amount)}</span></div>)}
        </details>)}</>}
      {k.deals.length > 0 && <><div className="paysec">Сделки за месяц (для % МОП)<b>{money(k.deals.reduce((s, d) => s + d.net, 0))}</b></div>
        {k.deals.map(d => <div key={d.id} className="small wline"><span>№ {d.id} · {d.title}{d.closed ? ' · ' + dshort(d.closed) : ''}</span>
          <span className="nowrap">{money(d.sum)}{d.net !== d.sum ? <span className="muted"> · без НДС {money(d.net)}</span> : null}</span></div>)}</>}
      {k.warn && <p className="small why">{k.warn}</p>}
      {k.other.length > 0 && <><div className="paysec">Остальное</div>
        {k.other.map((a, i) => <div key={a.id || 'd' + i} className={'small wline' + (a.pending ? ' muted' : '')}><span><b>{a.what}</b>{a.detail ? ' · ' + a.detail : ''}{a.pending ? ' · не в начислено' : ''}</span>
          <span className="nowrap">{money(a.amount)}</span></div>)}</>}
      {k.own_checks?.length > 0 && <><div className="paysec">Чеки «свои деньги» (по понедельникам)<b>{money(k.own_checks.reduce((s, x) => s + x.amount, 0))}</b></div>
        {k.own_checks.map(x => <div key={'o' + x.id} className="small wline"><span>{dshort(x.day)} · {x.what}{x.object ? ' · ' + x.object : ''}{x.note ? ' · ' + x.note : ''}{x.paid ? ' · ✓ выплачен' : ' · к выплате'}</span>
          <span className="nowrap">{money(x.amount)}</span></div>)}</>}
      {!k.projects.length && !k.other.length && !k.own_checks?.length && <p className="small muted">За этот месяц начислений нет.</p>}
      <div className="paysec">Выплаты<b>{money(k.paid)}</b></div>
      {k.payments.map(x => <div key={x.id} className={'small wline' + (x.id === mark ? ' pmark' : '')}><span>{x.id === mark && <b>эта выплата → </b>}{dshort(x.op_date)} · {x.account}{x.advance ? ' · аванс' : ''} · {x.official ? 'официально' : 'неофициально'}
        {x.account_code === 'cash' && (x.ack_at ? ' · получил' : ' · ждёт «Получил»')}{x.receipt_url && <> · <a href={x.receipt_url} target="_blank" rel="noreferrer">чек</a></>}{x.id === mark && x.note && <span className="muted"> · {x.note}</span>}</span>
        <span className="nowrap">{money(+x.amount)}</span></div>)}
      {!k.payments.length && <p className="small muted">Выплат за этот месяц не было.</p>}
      <p className="small muted">Сумма по смене — по ставкам «Значений» на сегодня; итог — как начислено при пересчёте месяца.</p>
    </div>}
  </Sheet>
}

function PayRow({ r, m, d, reload, strict }) {
  const [open, setOpen] = useState(false)
  const left = Math.round(r.left)
  const [v, set] = useState({ amount: '', account: d.accounts[0]?.code, op_date: today(), adj: '', detail: '', receipt: '', official: false })
  const [e, setE] = useState('')
  const [att, setAtt] = useState(null)   // HEAD 29.11: «чтобы чек можно было подкреплять» — id выплаты, к которой крепим чек
  const [busy, setBusy] = useState(false)
  const [card, setCard] = useState(false)
  const [prem, setPrem] = useState(null)   // HEAD 04.12: «премия от HEAD» — сумма и за что
  const attach = (id, file) => { setBusy(true); setE(''); shrink(file).then(receipt => api(`/fin/ledger/${id}/receipt`, { method: 'POST', body: { receipt } }))
    .then(() => { setAtt(null); reload() }, err(setE)).finally(() => setBusy(false)) }
  const flip = () => { if (!open) set({ ...v, amount: left > 0 ? String(left) : '' }); setOpen(!open) }
  // HEAD 04.12: двойное нажатие «Выплачено» записало выплату дважды — один client_uid на форму (сервер не продублирует) + кнопка гаснет
  const [uid, setUid] = useState(uuid)
  const [paying, setPaying] = useState(false)
  const pay = () => !paying && (setPaying(true), api(`/fin/payroll/${m}/pay`, { method: 'POST', dedupe: true, body: { client_uid: uid, payee_id: r.id, amount: +v.amount, account: v.account, op_date: v.op_date, receipt: v.receipt || null, official: v.official } })
    .then(() => { setOpen(false); set({ ...v, receipt: '', official: false }); setUid(uuid()); reload() }, err(setE)).finally(() => setPaying(false)))
  // HEAD 04.12: «Дима неправильно внёс выплату — чтобы можно было заново»: отмена выплаты прямо здесь (строка остаётся зачёркнутой в «Деньгах»)
  const undo = x => confirm(`Отменить выплату ${money(+x.amount)} от ${dshort(x.op_date)}? Она останется в журнале денег зачёркнутой, сумма вернётся в «Осталось».`) &&
    api(`/fin/ledger/${x.id}/cancel`, { method: 'POST' }).then(reload, err(setE))
  const offi = x => api(`/fin/ledger/${x.id}/official`, { method: 'POST', body: { official: !x.official } }).then(reload, err(setE))
  const adj = () => api(`/fin/payroll/${m}/accrual`, { method: 'POST', body: { payee_id: r.id, amount: +v.adj, detail: v.detail } }).then(reload, err(setE))
  const bonus = () => api(`/fin/payroll/${m}/accrual`, { method: 'POST', body: { payee_id: r.id, amount: +prem.amount, detail: prem.detail, bonus: true } })
    .then(() => { setPrem(null); reload() }, err(setE))
  // HEAD 05.12: отметка сотруднику к расчёту месяца — видна ему в «Мои выплаты»
  const [note, setNote] = useState(null)
  const saveNote = () => api(`/fin/payroll/${m}/note`, { method: 'POST', body: { payee_id: r.id, text: note } }).then(() => { setNote(null); reload() }, err(setE))
  const drop = id => api(`/fin/accruals/${id}/cancel`, { method: 'POST' }).then(reload, err(setE))
  const pct = r.accrued > 0 ? Math.max(0, Math.min(100, r.paid / r.accrued * 100)) : 0
  const payForm = <>
    <input inputMode="numeric" value={v.amount} onChange={e => set({ ...v, amount: e.target.value.replace(/\D/g, '') })} placeholder={`Выплата, ₸ (осталось ${Math.max(0, left)})`} />
    <div className="segf accs">{d.accounts.map(a => <button key={a.code} className={v.account === a.code ? 'on' : ''} onClick={() => set({ ...v, account: a.code })}>{a.title}</button>)}</div>
    <div className="segf payoff">{[[false, 'Неофициально'], [true, 'Официально']].map(([k, t]) => <button key={t} className={v.official === k ? 'on' : ''} onClick={() => set({ ...v, official: k })}>{t}</button>)}</div>
    <input type="date" value={v.op_date} onChange={e => set({ ...v, op_date: e.target.value })} />
    <Receipt value={v.receipt} pick={async f => set({ ...v, receipt: await shrink(f) })} />
    {strict && v.account !== 'cash' && !v.receipt && <p className="small muted">Перевод — только с чеком: прикрепи скрин перевода. Наличные — без чека, сотрудник нажмёт «Получил».</p>}
    <button disabled={paying || !(+v.amount > 0) || (strict && v.account !== 'cash' && !v.receipt)} onClick={pay}>{strict ? 'Выплачено' : 'Отметить выплату'}{+v.amount > 0 ? ' ' + money(+v.amount) : ''}</button></>
  return <div className={'row payrow' + (left >= 1 ? ' owe' : '')} style={{ flexDirection: 'column', alignItems: 'stretch' }}>
    <div className="head" onClick={flip} style={{ cursor: 'pointer' }}>
      <span className="payname"><b>{r.name}</b><span className="small muted">{r.group}{r.pay_rule === 'weekly' ? ' · еженедельно' : ''}</span></span>
      {left >= 1 ? <span className="paystate owe"><span className="small">осталось</span><b>{money(left)}</b></span>
        : left <= -1 ? <span className="paystate over"><span className="small">переплата</span><b>{money(-left)}</b></span>
        : r.accrued ? <span className="paystate done">✓ выплачено</span> : <span className="paystate muted">—</span>}
    </div>
    {r.accrued > 0 && <div className="bar paybar" onClick={flip}><i style={{ width: pct + '%' }} /></div>}
    <div className="small muted paysub" onClick={flip}>{r.accrued || r.paid ? <>начислено {r.accrued ? money(r.accrued) : '0 ₸'} · отдали {r.paid ? money(r.paid) : '0 ₸'}{r.last_paid ? ' · ' + dshort(r.last_paid) : ''}</> : 'за месяц начислений нет'} {open ? '▴' : '▾'}</div>
    {card && <PayeeCard id={r.id} ym={m} onClose={() => setCard(false)} />}
    {open && <div className="dealedit">
      <div className="pcardbtns"><button className="ghost mini" onClick={() => setCard(true)}>📋 Подробно: проекты, смены, все месяцы</button>
        <button className="ghost mini" onClick={() => setPrem(prem ? null : { amount: '', detail: '' })}>🎁 Премия от HEAD</button>
        <button className="ghost mini" onClick={() => setNote(note === null ? (r.note || '') : null)}>📝 Отметка сотруднику</button></div>
      {r.note && note === null && <p className="small paynote">📝 {r.note}</p>}
      {note !== null && <div className="premform">
        <textarea rows={3} value={note} onChange={e => setNote(e.target.value)} placeholder="Например: переплата командировочных, осталось отработать…" />
        <button onClick={saveNote}>{note.trim() ? 'Сохранить отметку' : 'Убрать отметку'}</button>
        <p className="small muted">Сотрудник увидит её в «Мои выплаты» за «{ymTitle(m)}». Деньги не меняет.</p></div>}
      {prem && <div className="premform">
        <input inputMode="numeric" value={prem.amount} onChange={e => setPrem({ ...prem, amount: e.target.value.replace(/\D/g, '') })} placeholder="Премия, ₸" />
        <input value={prem.detail} onChange={e => setPrem({ ...prem, detail: e.target.value })} placeholder="За что (увидит сотрудник)" />
        <button disabled={!(+prem.amount > 0) || prem.detail.trim().length < 2} onClick={bonus}>Начислить премию{+prem.amount > 0 ? ' ' + money(+prem.amount) : ''}</button>
        <p className="small muted">Ляжет в начисления месяца «{ymTitle(m)}» и в «Осталось выплатить». Сотруднику придёт сообщение в бот.</p></div>}
      <div className="paysec">За что начислено<b>{money(r.accrued)}</b></div>
      {r.lines.map(a => <div key={a.id} className="small wline"><span>{a.detail || a.kind}</span>
        <span className="nowrap">{money(+a.amount)} {a.kind === 'manual' && <a onClick={() => drop(a.id)}>убрать</a>}</span></div>)}
      {!r.lines.length && <p className="small muted">Начислений за месяц нет.</p>}
      {r.pending?.map(a => <div key={a.id} className="small wline muted"><span>{a.detail} · после конца месяца</span><span className="nowrap">{money(+a.amount)}</span></div>)}
      {r.checks_total > 0 && <p className="small muted">Чеки «свои деньги» {money(r.checks_total)} — не в зарплате, их платят по понедельникам{r.checks_due >= 1 ? ` (ждут ${money(r.checks_due)})` : ' (выплачены)'}.</p>}
      <div className="paysec">Что уже выплачено{r.checks_paid > 0 ? ' (без чеков)' : ''}<b>{money(r.paid)}</b></div>
      {r.paid_official > 0 && <p className="small muted">из них официально {money(r.paid_official)}, неофициально {money(r.paid - r.paid_official)}</p>}
      {(r.payments || []).map(x => <React.Fragment key={x.id}><div className="small wline"><span>{dshort(x.op_date)} · {x.account}{x.advance ? ' · аванс' : ''}{x.checks_pay ? ' · чеки (понедельник, не в зарплате)' : ''}
        {' · '}<a className={'offtag' + (x.official ? ' on' : '')} title="Нажми, чтобы поменять" onClick={() => offi(x)}>{x.official ? 'официально' : 'неофициально'}</a>
        {x.account_code === 'cash' && (x.ack_at ? ' · получил ' + dshort(x.ack_at) : ' · ждёт «Получил»')}
        {x.receipt_url ? <> · <a href={x.receipt_url} target="_blank" rel="noreferrer">чек</a></> : x.account_code !== 'cash' && ' · без чека'}
        {' · '}<a onClick={() => setAtt(att === x.id ? null : x.id)}>{att === x.id ? 'закрыть' : x.receipt_url ? 'заменить чек' : '🧾 прикрепить чек'}</a>
        {d.owner && <>{' · '}<a className="undo" onClick={() => undo(x)}>отменить</a></>}</span>
        <span className="nowrap">{money(+x.amount)}</span></div>
        {att === x.id && <div className="payatt">{busy ? <p className="small muted">Загружаю чек…</p> : <Receipt pick={f => attach(x.id, f)} />}</div>}</React.Fragment>)}
      {!(r.payments || []).length && <p className="small muted">Выплат за этот месяц ещё не было.</p>}
      {left >= 1 ? <><div className="paysec owe">Осталось выплатить<b>{money(left)}</b></div>{payForm}</>
        : <><p className="small ok">{left <= -1 ? `Выплачено больше начисленного на ${money(-left)}.` : r.accrued ? '✓ За этот месяц всё выплачено.' : 'Выплачивать нечего.'}</p>
          <details className="paymore"><summary className="small">Внести ещё одну выплату</summary>{payForm}</details></>}
      <details className="paymore"><summary className="small">Доплата или удержание</summary>
        <input value={v.adj} onChange={e => set({ ...v, adj: e.target.value.replace(/[^\d-]/g, '') })} placeholder="Сумма, ₸ (минус — удержание)" />
        <input value={v.detail} onChange={e => set({ ...v, detail: e.target.value })} placeholder="За что" />
        <button className="ghost" disabled={!+v.adj || v.detail.trim().length < 2} onClick={adj}>Добавить начисление</button></details>
      {e && <p className="small why">{e}</p>}
    </div>}
  </div>
}

function Payroll({ m, d }) {
  const [p, setP] = useState(null)
  const [e, setE] = useState('')
  const [busy, setBusy] = useState(false)
  const [f, setF] = useState(null)   // left | done | all; пока не выбрано — «осталось», если есть кому платить
  const load = () => api('/fin/payroll/' + m).then(setP, err(setE))
  useEffect(() => { setP(null); load() }, [m])
  const [adv, setAdv] = useState(null)   // авансы: запросы сотрудников + «можно» по каждому (HEAD 13.12)
  const loadAdv = () => api('/fin/advances').then(setAdv, () => {})
  useEffect(() => { loadAdv() }, [])
  const compute = () => { setBusy(true); setE(''); api(`/fin/payroll/${m}/compute`, { method: 'POST' }).then(r => { setP(r); setE((r.warn || []).join('; ')) }, err(setE)).finally(() => setBusy(false)) }
  const rows = p?.rows || []
  const owe = rows.filter(r => r.left >= 1).sort((a, b) => b.left - a.left)
  const done = rows.filter(r => r.left < 1 && (r.accrued > 0 || r.paid > 0))
  const over = rows.filter(r => r.left <= -1)
  const oweSum = owe.reduce((s, r) => s + r.left, 0)
  const tab = f || (owe.length ? 'left' : 'all')
  const shown = tab === 'left' ? owe : tab === 'done' ? done : [...owe, ...rows.filter(r => r.left < 1).sort((a, b) => (b.accrued > 0 || b.paid > 0) - (a.accrued > 0 || a.paid > 0))]
  const pct = p?.accrued > 0 ? Math.max(0, Math.min(100, p.paid / p.accrued * 100)) : 0
  return <><AdvanceAsks d={d} a={adv} reload={loadAdv} onPaid={load} /><PayDay d={d} onPaid={load} /><Monday d={d} onPaid={load} /><Advance d={d} a={adv} reload={loadAdv} onPaid={load} /><div className="card fot">
    <div className="head"><h3>ФОТ за месяц</h3><button className="mini" disabled={busy} onClick={compute}>{busy ? 'Считаю…' : 'Пересчитать'}</button></div>
    {p && <><div className="fotsum">
      <div className="fotbig"><span className="small muted">Осталось выплатить</span><b className={oweSum >= 1 ? 'owe' : 'done'}>{oweSum >= 1 ? money(oweSum) : '✓ всё выплачено'}</b>
        {owe.length > 0 && <span className="small muted">{owe.length} чел.</span>}</div>
      <div className="bar"><i style={{ width: pct + '%' }} /></div>
      <div className="fotkv"><span>Начислено <b>{money(p.accrued)}</b></span><span>Выплачено <b>{money(p.paid)}</b></span>
        {p.paid_official > 0 && <span>Официально <b>{money(p.paid_official)}</b></span>}{p.paid_official > 0 && <span>Неофициально <b>{money(p.paid - p.paid_official)}</b></span>}</div>
      {over.length > 0 && <p className="small why">Переплата у {over.length} чел.: {money(-over.reduce((s, r) => s + r.left, 0))} — видно во вкладке «Выплачено».</p>}
    </div>
    <div className="segf fottabs">{[['left', 'Осталось', owe.length], ['done', 'Выплачено', done.length], ['all', 'Все', rows.length]].map(([k, n, c]) =>
      <button key={k} className={tab === k ? 'on' : ''} onClick={() => setF(k)}>{n} · {c}</button>)}</div></>}
    {e && <p className="small why">{e}</p>}
    {shown.map(r => <PayRow key={r.id} r={r} m={m} d={d} reload={load} />)}
    {p && !shown.length && <p className="small muted">{tab === 'left' ? 'Платить некому: за этот месяц всем всё выплачено.' : tab === 'done' ? 'Пока никому не выплачено полностью.' : 'Начислений за месяц нет.'}</p>}
    {p?.pending > 0 && <p className="small muted">Доплаты до минимума по итогам месяца: {money(p.pending)} — не входят в «начислено» и «осталось», пока месяц идёт.
      После конца месяца нажми «Пересчитать» — недостающее до минимума начислится.</p>}
    <p className="small muted">«Пересчитать» берёт смены, бонусы печати, оклады, % МОП и возмещение чеков «свои деньги». Ручные начисления не трогает.</p>
  </div></>
}

// Зарплата за прошлый месяц — с 1-го до срока pay.final_day из «Значений» (HEAD 04.12: «с 1–5 числа должен быть полноценный отдел
// выплаты зарплат за предыдущий месяц»; «месяц считается до 1 числа, до 5-го только выплата»). Месяц пересчитывается сам.
// Наличные — сотрудник жмёт «Получил»; перевод — только с чеком (HEAD 04.12). Сотруднику после «Выплачено» — сообщение в бот.
function PayDay({ d, onPaid }) {
  const [s, setS] = useState(null)
  const [e, setE] = useState('')
  const [f, setF] = useState('left')
  const load = () => api('/fin/payday').then(setS, err(setE))
  useEffect(() => { load() }, [])
  if (e) return <div className="card"><p className="small why">Зарплата за прошлый месяц: {e}</p></div>
  if (!s?.open) return null
  const reload = () => { load(); onPaid && onPaid() }
  const owe = s.rows.filter(r => r.left >= 1).sort((a, b) => b.left - a.left)
  const done = s.rows.filter(r => r.left < 1)
  const cash = s.rows.flatMap(r => (r.payments || []).filter(x => x.account_code === 'cash' && !x.ack_at).map(x => ({ ...x, name: r.name })))
  const pct = s.accrued > 0 ? Math.max(0, Math.min(100, s.paid / s.accrued * 100)) : 0
  const dl = new Date(s.deadline + 'T12:00').toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' })
  return <div className={'card fot payday' + (s.late ? ' late' : '')}>
    <div className="head"><h3>Зарплата за {MONTH(s.month).replace(/ \d+.*$/, '')}</h3>
      <span className={'small nowrap ' + (s.late ? 'why' : 'muted')}>{s.late ? `срок был ${dl}` : s.days_left === 0 ? 'срок сегодня' : `до ${dl}`}</span></div>
    <div className="fotsum">
      <div className="fotbig"><span className="small muted">Осталось выплатить</span><b className={owe.length ? 'owe' : 'done'}>{owe.length ? money(s.left) : '✓ всё выплачено'}</b>
        {owe.length > 0 && <span className="small muted">{owe.length} чел.</span>}</div>
      <div className="bar"><i style={{ width: pct + '%' }} /></div>
      <div className="fotkv"><span>Начислено <b>{money(s.accrued)}</b></span><span>Выплачено <b>{money(s.paid)}</b></span></div>
    </div>
    {s.holds.length > 0 && <div className="dealedit"><div className="paysec">Ещё не в расчёте</div>
      {s.holds.map(h => <div key={h.what} className="small wline"><span>{h.text}{h.who ? ' · ' + h.who : ''}</span>{h.sum ? <span className="nowrap">{money(h.sum)}</span> : null}</div>)}
      <p className="small muted">Примешь или откажешь в «Проверке» — сумма здесь пересчитается сама.</p></div>}
    {(s.warn || []).length > 0 && <p className="small why">{s.warn.join('; ')}</p>}
    {cash.length > 0 && <p className="small muted">Наличные ждут «Получил»: {cash.map(x => `${x.name} ${money(+x.amount)}`).join(', ')}.</p>}
    <div className="segf fottabs">{[['left', 'Осталось', owe.length], ['done', 'Выплачено', done.length]].map(([k, n, c]) =>
      <button key={k} className={f === k ? 'on' : ''} onClick={() => setF(k)}>{n} · {c}</button>)}</div>
    {(f === 'left' ? owe : done).map(r => <PayRow key={r.id} r={r} m={s.month} d={d} reload={reload} strict />)}
    {f === 'left' && !owe.length && <p className="small ok">✓ За {MONTH(s.month).replace(/ \d+.*$/, '')} всем всё выплачено.</p>}
    <p className="small muted">Нажми на человека: за что начислено, что уже получил (аванс, понедельник), сумма к выплате уже вписана. После «Выплачено» сотруднику придёт сообщение в бот.</p>
  </div>
}

// Аванс (HEAD 16.11 «без просьб, сам»; HEAD 13.12 — в любой день): кто сколько заработал за месяц на сегодня — HEAD вписывает сумму и платит
function Advance({ d, a, reload, onPaid }) {
  const [e, setE] = useState('')
  const [who, setWho] = useState('')   // HEAD 16.11: «плашка, чтобы просто выбрать сотрудника, а не весь список смотреть»
  const [v, setV] = useState({ amount: '', cash: false, receipt: '' })
  const [busy, setBusy] = useState(false)
  const [ok, setOk] = useState('')
  const bank = d.accounts.filter(x => x.code !== 'cash')
  const hasCash = d.accounts.some(x => x.code === 'cash')
  const [acc, setAcc] = useState((bank[0] || d.accounts[0])?.code)
  if (!a) return null
  const r = a.rows.find(x => String(x.payee_id) === who)
  const pick = id => { setWho(id); setV({ amount: '', cash: false, receipt: '' }); setE(''); setOk('') }
  const pay = () => {
    setBusy(true); setE('')
    api('/fin/advances/pay', { method: 'POST', dedupe: true, body: { client_uid: uuid(), payee_id: r.payee_id, amount: +v.amount, account: v.cash ? 'cash' : acc, receipt: v.cash ? null : v.receipt || null } })
      .then(() => { setOk(`${r.name}: аванс ${money(+v.amount)} записан`); setWho(''); setV({ amount: '', cash: false, receipt: '' }); reload(); onPaid && onPaid() }, err(setE))
      .finally(() => setBusy(false))
  }
  return <div className="card advance">
    <div className="head"><h3>Аванс</h3><span className="small muted nowrap">в любой день</span></div>
    {!a.rows.length ? <p className="small muted">За месяц пока никому ничего не начислено.</p> :
      <select value={who} onChange={x => pick(x.target.value)}>
        <option value="">Выбери сотрудника</option>
        {a.rows.map(x => <option key={x.payee_id} value={x.payee_id}>{x.name} · можно {money(x.max)}</option>)}</select>}
    {ok && <p className="small">✓ {ok}</p>}
    {e && <p className="small why">{e}</p>}
    {r && <div className="dealedit">
      <div className="kv"><div><span className="muted small">Заработал</span><b>{money(r.earned)}</b></div>
        <div><span className="muted small">Получил</span><b>{money(r.paid)}</b></div><div><span className="muted small">Можно</span><b>{money(r.max)}</b></div></div>
      {r.salary_part > 0 && <p className="small muted">Оклад — за прошедшие дни: {money(r.salary_part)} из {money(r.salary_month)}.</p>}
      {r.asked > 0 && <p className="small muted">Ещё {money(r.asked)} — в его запросе аванса (выше).</p>}
      {r.max > 0 ? <>
        <input inputMode="numeric" value={v.amount} onChange={x => setV({ ...v, amount: x.target.value.replace(/\D/g, '') })} placeholder={`Аванс, ₸ (не больше ${money(r.max)})`} />
        <PayHow v={v} setV={setV} bank={bank} acc={acc} setAcc={setAcc} hasCash={hasCash} />
        <button disabled={busy || !(+v.amount > 0) || +v.amount > r.max} onClick={pay}>Выплачено</button></>
        : <p className="small muted">Всё заработанное уже выплачено.</p>}
      <p className="small muted">Аванс сам вычтется в расчёте 1–5 числа и в понедельник.</p></div>}
  </div>
}

// перевод с чеком или наличные — одинаково для аванса по запросу и без
function PayHow({ v, setV, bank, acc, setAcc, hasCash }) {
  return <><div className="seg"><button className={v.cash ? 'ghost' : ''} onClick={() => setV({ ...v, cash: false })}>Переводом</button>
    {hasCash && <button className={v.cash ? '' : 'ghost'} onClick={() => setV({ ...v, cash: true, receipt: '' })}>Наличными</button>}</div>
    {v.cash ? <p className="small muted">Наличные — без чека. Сотрудник нажмёт «Получил» в «Мои выплаты».</p> : <>
      {bank.length > 1 && <select value={acc} onChange={x => setAcc(x.target.value)}>{bank.map(x => <option key={x.code} value={x.code}>Со счёта: {x.title}</option>)}</select>}
      <Receipt value={v.receipt} pick={async f => setV({ ...v, receipt: await shrink(f) })} /></>}</>
}

const dt = x => new Date(x).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Almaty' })

// Одобренные авансы к оплате — для того, кто платит (HEAD 24.12: Дмитрий Яковлев, галочка «Оплачивает авансы»):
// в «Кабинете», кнопка бота «Отметить оплату» ведёт сюда. Оплатил → сотруднику и HEAD в бот.
export function AdvPay() {
  const [a, setA] = useState(null)
  const [e, setE] = useState('')
  const load = () => api('/advance/to-pay').then(setA, () => setA(false))
  useEffect(() => { load() }, [])
  if (!a) return null
  if (!a.requests.length) return <div className="card advance advasks" id="advpay"><h3>Авансы к оплате</h3><p className="small muted">✓ Всё одобренное оплачено.</p></div>
  return <><AdvanceAsks d={{ accounts: a.accounts }} a={a} reload={load} title="Авансы к оплате" />{e && <p className="small why">{e}</p>}</>
}

// Запросы аванса от сотрудников (HEAD 13.12): одобрить / отказать, одобренное — выплатить. Стоит первым в ФОТ, пока есть запросы.
function AdvanceAsks({ d, a, reload, onPaid, title }) {
  const [e, setE] = useState('')
  const [payNow, setPayNow] = useState(null)   // id запроса, который выплачиваем
  const [v, setV] = useState({ cash: false, receipt: '' })
  const [busy, setBusy] = useState(false)
  const bank = d.accounts.filter(x => x.code !== 'cash')
  const hasCash = d.accounts.some(x => x.code === 'cash')
  const [acc, setAcc] = useState((bank[0] || d.accounts[0])?.code)
  if (!a?.requests?.length) return null
  const decide = (q, approve) => {
    const reason = approve ? null : prompt(`Почему отказ? ${q.name.split(' ')[0]} увидит в боте. Можно пусто.`)
    if (!approve && reason === null) return
    setE(''); api(`/fin/advances/requests/${q.id}/decide`, { method: 'POST', body: { approve, reason } }).then(reload, err(setE))
  }
  const pay = q => {
    setBusy(true); setE('')
    api('/fin/advances/pay', { method: 'POST', dedupe: true, body: { client_uid: uuid(), request_id: q.id, account: v.cash ? 'cash' : acc, receipt: v.cash ? null : v.receipt || null } })
      .then(() => { setPayNow(null); setV({ cash: false, receipt: '' }); reload(); onPaid && onPaid() }, err(setE)).finally(() => setBusy(false))
  }
  return <div className="card advance advasks" id="advpay">
    <div className="head"><h3>{title || 'Просят аванс'}</h3><b className="nowrap">{money(a.requests.reduce((n, q) => n + q.amount, 0))}</b></div>
    {e && <p className="small why">{e}</p>}
    {a.requests.map(q => <div key={q.id} className="crewask">
      <div className="row"><div><b>{q.name}</b> · {money(q.amount)}
        <div className="small muted">{dt(q.created_at)} · можно было {money(q.can_at_ask)}{q.status === 'approved' ? ` · ✓ одобрил ${q.decided_name || 'HEAD'}` + (q.payer_notified_at ? ' · ушло на оплату' : '') : ''}</div></div>
        <span className={'small nowrap ' + (q.status === 'approved' ? 'okc' : 'why')}>{q.status === 'approved' ? 'выплатить' : 'ждёт решения'}</span></div>
      {q.note && <p className="small said">«{q.note}»</p>}
      {q.status === 'asked' && <div className="seg"><button className="mini" onClick={() => decide(q, true)}>Одобрить</button><button className="ghost mini" onClick={() => decide(q, false)}>Отказать</button></div>}
      {q.status === 'approved' && (payNow !== q.id ? <button className="mini" onClick={() => { setPayNow(q.id); setV({ cash: false, receipt: '' }) }}>Выплатить {money(q.amount)}</button>
        : <div className="dealedit"><PayHow v={v} setV={setV} bank={bank} acc={acc} setAcc={setAcc} hasCash={hasCash} />
          <div className="seg"><button disabled={busy} onClick={() => pay(q)}>Выплачено {money(q.amount)}</button><button className="ghost" onClick={() => setPayNow(null)}>Отмена</button></div></div>)}
    </div>)}
    <p className="small muted">Сотрудник просит не больше наработанного за месяц (принятые смены, начисления, оклад за прошедшие дни) минус уже выплаченное. Выплата — строкой ФОТ, вычтется в расчёте 1–5 числа и в понедельник.</p>
  </div>
}

// Выплаты по понедельникам (HEAD 10.11): саппортам — смены, всем — чеки «свои деньги». «Выплачено» пишет строку в журнал денег.
function Monday({ d, onPaid }) {
  const [w, setW] = useState(null)
  const [e, setE] = useState('')
  const bank = d.accounts.filter(a => a.code !== 'cash')
  const hasCash = d.accounts.some(a => a.code === 'cash')
  const [acc, setAcc] = useState((bank[0] || d.accounts[0])?.code)
  const [busy, setBusy] = useState(0)
  const load = () => api('/fin/weekly').then(setW, err(setE))
  useEffect(() => { load() }, [])
  const [open, setOpen] = useState(null)   // HEAD 21.12: «открывать тем, кому выплачено, и смотреть, за что» — сводка человека за месяц выплаты
  const [rc, setRc] = useState(null)   // {payee_id, receipt} — чек перевода перед «Выплачено» (HEAD 10.11)
  const pay = r => {
    setBusy(r.payee_id); setE('')
    api('/fin/weekly/pay', { method: 'POST', dedupe: true, body: { client_uid: uuid(), payee_id: r.payee_id, account: rc?.cash ? 'cash' : acc, op_date: today(), amount: r.total,
      receipt: rc?.payee_id === r.payee_id ? rc.receipt || null : null } })
      .then(() => { setRc(null); load(); onPaid && onPaid() }, err(setE)).finally(() => setBusy(0))
  }
  const day = w && new Date(w.monday + 'T12:00').toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' })
  return <div className="card">
    <div className="head"><h3>К выплате в понедельник</h3>{w && <b className="nowrap">{money(w.total)}</b>}</div>
    <p className="small muted">{day ? `Понедельник, ${day}. ` : ''}Саппортам — принятые смены, всем — одобренные чеки «свои деньги». Нажми «Выплачено», когда перевёл: сотрудник увидит «выплачено».</p>
    {e && <p className="small why">{e}</p>}
    {w && w.rows.length > 0 && bank.length > 1 && <select value={acc} onChange={x => setAcc(x.target.value)}>{bank.map(a => <option key={a.code} value={a.code}>Со счёта: {a.title}</option>)}</select>}
    {!w ? <p className="muted small">Загрузка…</p> : !w.rows.length ? <p className="small muted">Всё выплачено.</p> :
      w.rows.map(r => <div key={r.payee_id} className="row" style={{ flexWrap: "wrap" }}>
        <div><b>{r.name}</b> · {money(r.total)}
          <div className="small muted">{r.lines.map(x => `${x.what} за ${x.ym.slice(5)}.${x.ym.slice(0, 4)}: ${money(x.amount)}`).join(' · ')}{r.checks ? ` · чеков ${r.checks}` : ''}</div>
          <WeeklyDetail id={r.payee_id} /></div>
        {rc?.payee_id === r.payee_id ? null : <button className="mini" onClick={() => setRc({ payee_id: r.payee_id, receipt: '', cash: false })}>Выплачено</button>}
        {rc?.payee_id !== r.payee_id && <div style={{ flexBasis: '100%' }}><Earlier r={r} d={d} done={() => { load(); onPaid && onPaid() }} /></div>}
        {rc?.payee_id === r.payee_id && <div className="dealedit" style={{ flexBasis: '100%' }}>
          <div className="seg"><button className={rc.cash ? 'ghost' : ''} onClick={() => setRc({ ...rc, cash: false })}>Переводом</button>
            {hasCash && <button className={rc.cash ? '' : 'ghost'} onClick={() => setRc({ ...rc, cash: true, receipt: '' })}>Наличными</button>}</div>
          {rc.cash ? <p className="small muted">Наличные — без чека. Сотрудник нажмёт «Получил» в «Мои выплаты», здесь появится дата.</p>
            : <Receipt value={rc.receipt} pick={async f => setRc({ ...rc, receipt: await shrink(f) })} />}
          <div className="seg"><button disabled={busy === r.payee_id} onClick={() => pay(r)}>Выплачено {money(r.total)}</button><button className="ghost" onClick={() => setRc(null)}>Отмена</button></div></div>}
      </div>)}
    {w && w.paid?.length > 0 && <details className="paidlog"><summary className="small">Уже выплачено (45 дней): {w.paid.length}</summary>
      <p className="small muted">Нажми на человека — откроется, за что выплачено: проекты, смены, чеки за этот месяц.</p>
      {w.paid.map(x => <div key={x.id} className="row" style={{ cursor: 'pointer' }} onClick={() => setOpen(x)}><div><b>{x.name}</b> · {money(+x.amount)} <span className="small">›</span>
        <div className="small muted">{new Date(x.op_date + 'T12:00').toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })} · {x.account} · за {x.period}{x.account_code === 'cash' ? (x.ack_at ? ' · получил ' + new Date(x.ack_at).toLocaleDateString('ru-RU') : ' · ждёт «Получил»')
          : x.receipt_url ? <> · <a href={x.receipt_url} onClick={ev => ev.stopPropagation()}>чек</a></> : ' · без чека'}</div></div></div>)}</details>}
    {open && <PayeeCard id={open.payee_id} ym={open.period} mark={open.id} onClose={() => setOpen(null)} />}
  </div>
}

// HEAD 20.11: «оплату произвели ещё в понедельник, но саппортам накинулись деньги за смены» — выплата мимо приложения:
// своя дата и сумма, закрывает самое старое; остаток — на следующий понедельник
const lastMonday = () => { const x = new Date(); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x.toLocaleDateString('sv-SE') }
function Earlier({ r, d, done }) {
  const [v, setV] = useState(null)
  const [e, setE] = useState('')
  const [busy, setBusy] = useState(false)
  const hasCash = d.accounts.some(a => a.code === 'cash')
  const bank = d.accounts.filter(a => a.code !== 'cash')
  if (!v) return <a className="small" onClick={() => setV({ amount: '', op_date: lastMonday(), cash: false, receipt: '', acc: (bank[0] || d.accounts[0])?.code })}>Уже платил раньше?</a>
  const go = () => { setBusy(true); setE('')
    api('/fin/weekly/pay', { method: 'POST', dedupe: true, body: { client_uid: uuid(), payee_id: r.payee_id, account: v.cash ? 'cash' : v.acc, op_date: v.op_date, amount: +v.amount,
      earlier: true, receipt: v.cash ? null : v.receipt || null } }).then(() => { setV(null); done() }, err(setE)).finally(() => setBusy(false)) }
  const rest = Math.max(0, Math.round(r.total - (+v.amount || 0)))
  return <div className="dealedit earlier">
    <p className="small muted">Выплата, которую сделали мимо приложения. Закроет самое старое; остаток останется к выплате.</p>
    <input type="date" value={v.op_date} max={today()} onChange={x => setV({ ...v, op_date: x.target.value })} />
    <input inputMode="numeric" value={v.amount} onChange={x => setV({ ...v, amount: x.target.value.replace(/\D/g, '') })} placeholder={`Сколько заплатили, ₸ (не больше ${money(r.total)})`} />
    {+v.amount > 0 && <p className="small">Останется к выплате: <b>{money(rest)}</b></p>}
    <div className="seg"><button className={v.cash ? 'ghost' : ''} onClick={() => setV({ ...v, cash: false })}>Переводом</button>
      {hasCash && <button className={v.cash ? '' : 'ghost'} onClick={() => setV({ ...v, cash: true, receipt: '' })}>Наличными</button>}</div>
    {!v.cash && bank.length > 1 && <select value={v.acc} onChange={x => setV({ ...v, acc: x.target.value })}>{bank.map(a => <option key={a.code} value={a.code}>Со счёта: {a.title}</option>)}</select>}
    {!v.cash && <Receipt value={v.receipt} pick={async f => setV({ ...v, receipt: await shrink(f) })} />}
    {e && <p className="small why">{e}</p>}
    <div className="seg"><button disabled={busy || !(+v.amount > 0) || +v.amount > r.total + 0.5} onClick={go}>Внести выплату</button>
      <button className="ghost" onClick={() => setV(null)}>Отмена</button></div>
  </div>
}

// Расшифровка «К выплате» (HEAD 16.11: «чёткий список кому и за что, чтобы мы произвели оплату»): смены и каждый чек с фото
const dmy = t => new Date(t).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })
function WeeklyDetail({ id }) {
  const [d, setD] = useState(null)
  const [open, setOpen] = useState(false)
  const [e, setE] = useState('')
  const flip = () => { setOpen(!open); if (!d) api(`/fin/weekly/${id}/detail`).then(setD, x => setE(x.message)) }
  return <div className="wdetail">
    <a className="small" onClick={flip}>{open ? '▴ скрыть' : '▾ за что'}</a>
    {open && (e ? <p className="small why">{e}</p> : !d ? <p className="small muted">Загрузка…</p> : d.months.map(m => <div key={m.ym}>
      {m.shifts.length > 0 && <><div className="small muted">Смены за {m.ym.slice(5)}.{m.ym.slice(0, 4)} · {m.shifts.length} · {money(m.shifts_sum)}</div>
        {m.shifts.map(s => <div key={s.id} className="wline small"><span>{dmy(s.started_at)} · {s.object_title || 'без объекта'}{s.kind === 'road' ? ' · дорога' : ''}{s.hours ? ` · ${s.hours} ч` : ''}</span><b>{money(s.pay)}</b></div>)}</>}
      {m.checks.length > 0 && <><div className="small muted">Чеки «свои деньги» · {m.checks.length} · {money(m.checks_sum)}</div>
        {m.checks.map(c => <div key={c.id} className="wline small"><span>{dmy(c.created_at)} · {c.category}{c.object_title ? ` · ${c.object_title}` : ''}{c.note ? ` · ${c.note}` : ''}
          {c.receipt_url ? <> · <a href={c.receipt_url} target="_blank" rel="noreferrer">чек</a></> : ' · без чека'}
          {c.receipt_check?.status === 'warn' && <span className="why"> · ⚠ {c.receipt_check.flags.join(' · ')}</span>}</span><b>{money(c.amount)}</b></div>)}</>}
      {m.paid_before > 0 && <div className="wline small muted"><span>Уже выплачено за месяц</span><b>−{money(m.paid_before)}</b></div>}
      {Math.abs(m.shifts_sum + m.checks_sum - m.paid_before - m.due) >= 1 && <div className="wline small muted"><span>Прочее по ФОТ (бонусы, командировочные, доплаты)</span>
        <b>{money(m.due - m.shifts_sum - m.checks_sum + m.paid_before)}</b></div>}
      <div className="wline small"><span>К выплате за месяц</span><b>{money(m.due)}</b></div>
    </div>))}
  </div>
}

const SCHEME = { shifts: 'смены × ставка', salary: 'оклад', mop: 'оклад + % МОП', manual: 'вручную' }
function Payees({ d }) {
  const [rows, setRows] = useState(null)
  const [v, set] = useState(null)
  const [e, setE] = useState('')
  const load = () => api('/fin/payees').then(setRows, err(setE))
  useEffect(() => { load() }, [])
  const save = () => api(v.id ? `/fin/payees/${v.id}` : '/fin/payees', { method: 'POST',
    body: { name: v.name, grp: v.grp, scheme: v.scheme, amount: v.amount === '' || v.amount == null ? null : +v.amount, amount_key: v.amount_key || null, pay_rule: v.pay_rule, note: v.note || null, status: v.status } })
    .then(() => { set(null); load() }, err(setE))
  return <div className="card">
    <div className="head"><h3>Кому платим</h3>{!v && <button className="mini" onClick={() => set({ name: '', grp: 'office', scheme: 'salary', amount: '', amount_key: '', pay_rule: 'month', note: '', status: 'active' })}>+ Получатель</button>}</div>
    <p className="small muted">Команда из приложения добавляется сама. Сюда — бухгалтер, SMM, подрядчики и все, кого нет в приложении.</p>
    {v && <div className="dealedit">
      <input value={v.name} onChange={e => set({ ...v, name: e.target.value })} placeholder="Имя или компания" disabled={!!v.person_id} />
      <select value={v.grp} onChange={e => set({ ...v, grp: e.target.value })}>{Object.entries(d.groups).map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
      <select value={v.scheme} onChange={e => set({ ...v, scheme: e.target.value })}>{Object.entries(SCHEME).map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
      {['salary', 'shifts'].includes(v.scheme) && <><input inputMode="numeric" value={v.amount ?? ''} onChange={e => set({ ...v, amount: e.target.value.replace(/\D/g, '') })} placeholder={v.scheme === 'shifts' ? 'Оклад сверх смен, ₸ (если есть)' : 'Оклад в месяц, ₸'} />
        <input value={v.amount_key || ''} onChange={e => set({ ...v, amount_key: e.target.value })} placeholder="или ключ в «Значениях» (pay.accountant.month)" /></>}
      <div className="segf"><button className={v.pay_rule === 'month' ? 'on' : ''} onClick={() => set({ ...v, pay_rule: 'month' })}>Аванс + расчёт</button>
        <button className={v.pay_rule === 'weekly' ? 'on' : ''} onClick={() => set({ ...v, pay_rule: 'weekly' })}>Еженедельно</button></div>
      <input value={v.note || ''} onChange={e => set({ ...v, note: e.target.value })} placeholder="Заметка" />
      {e && <p className="small why">{e}</p>}
      <div className="dealbtns"><button disabled={v.name.trim().length < 2} onClick={save}>Сохранить</button>
        {v.id && <button className="ghost" onClick={() => { set({ ...v, status: v.status === 'active' ? 'archived' : 'active' }) }}>{v.status === 'active' ? 'В архив' : 'Вернуть'}</button>}
        <button className="ghost" onClick={() => set(null)}>Отмена</button></div></div>}
    <Tidy rows={rows} reload={load} />
    {rows?.filter(x => x.status === 'active').map(x => <PayeeLine key={x.id} x={x} d={d} pick={() => set({ ...x, amount: x.amount ?? '' })} />)}
    {rows?.some(x => x.status !== 'active') && <details className="paidlog"><summary className="small">Архив · {rows.filter(x => x.status !== 'active').length}</summary>
      <p className="small muted">Не в списках выплат. Нажми на человека → «Вернуть», если снова работает.</p>
      {rows.filter(x => x.status !== 'active').map(x => <PayeeLine key={x.id} x={x} d={d} pick={() => set({ ...x, amount: x.amount ?? '' })} />)}</details>}
  </div>
}

const PayeeLine = ({ x, d, pick }) => <div className="row" onClick={pick} style={{ cursor: 'pointer', opacity: x.status === 'active' ? 1 : .5 }}>
  <span>{x.name}<div className="small muted">{d.groups[x.grp]} · {SCHEME[x.scheme]}{x.amount ? ' ' + money(+x.amount) : x.amount_key ? ' · ' + x.amount_key : ''}</div></span>
  <span className="small muted">{x.person_id ? (x.role_code ? 'в приложении' : 'нет в команде') : ''}</span></div>

// HEAD 20.11: «этих можно убрать, оставить только актуальных» — кого нет в команде приложения: список с галочками → в архив
function Tidy({ rows, reload }) {
  const old = (rows || []).filter(x => x.status === 'active' && (x.person_id ? !x.role_code || x.person_active === false : x.grp === 'core'))
  const [on, setOn] = useState(null)
  const [e, setE] = useState('')
  if (!old.length) return null
  if (!on) return <p className="small"><a onClick={() => setOn(old.map(x => x.id))}>Убрать в архив тех, кого нет в команде · {old.length}</a></p>
  const go = () => api('/fin/payees/archive', { method: 'POST', body: { ids: on } }).then(() => { setOn(null); reload() }, err(setE))
  return <div className="dealedit tidy">
    <p className="small muted">Их нет в команде приложения. В архиве они не пропадут: история выплат сохранится, вернуть можно в любой момент.</p>
    {old.map(x => <label key={x.id} className="check"><input type="checkbox" checked={on.includes(x.id)} onChange={() => setOn(on.includes(x.id) ? on.filter(i => i !== x.id) : [...on, x.id])} /> {x.name}</label>)}
    {e && <p className="small why">{e}</p>}
    <div className="seg"><button disabled={!on.length} onClick={go}>В архив · {on.length}</button><button className="ghost" onClick={() => setOn(null)}>Отмена</button></div>
  </div>
}

// «Обзор» (HEAD 09.11: «с диаграммами, графиками — как в артефакте финансов»): год графиками, тап по месяцу — его цифры
const COSTS = [['payroll', 'ФОТ', '#E60041'], ['project', 'На объекты', '#3DDC97'], ['materials', 'Материалы', '#5CD3E6'], ['stock', 'Склад', '#F3C38A'],
  ['canvas', 'Мастерская', '#C58CFF'], ['sales', 'Отдел продаж', '#7FA8FF'], ['fixed', 'Постоянные', '#9C97A0'], ['variable', 'Переменные', '#FF8A5C']]
export function Overview({ openMonth }) {
  const [y, setY] = useState(new Date().getFullYear())
  const [d, setD] = useState(null)
  const [e, setE] = useState('')
  const [pick, setPick] = useState(null)
  useEffect(() => { setD(null); setE(''); api('/fin/year?y=' + y).then(setD, err(setE)) }, [y])
  if (e) return <div className="card"><p className="small muted">{e}</p></div>
  if (!d) return <div className="card muted">Считаю год…</div>
  const ms = d.months.map(m => ({ ...m, spent: Object.values(m.costs).reduce((a, x) => a + (x || 0), 0) }))
  const sum = k => ms.reduce((a, m) => a + (m[k] || 0), 0)
  const net = sum('net'), gross = sum('gross'), spent = sum('spent'), profit = sum('profit'), deals = sum('deals')
  const pm = ms.find(m => m.month === pick) || ms[ms.length - 1]
  const costs = COSTS.map(([k, t, c]) => ({ t, c, v: ms.reduce((a, m) => a + (m.costs[k] || 0), 0) })).sort((a, b) => b.v - a.v)
  const best = [...ms].sort((a, b) => (b.net || 0) - (a.net || 0))[0]
  const MN = m => new Date(m + '-01').toLocaleDateString('ru-RU', { month: 'long' })
  return <>
    <div className="card dark fin-hero">
      <div className="head"><button className="ghost mini" onClick={() => setY(y - 1)}>‹</button><b>{y} год</b>
        <button className="ghost mini" disabled={y >= new Date().getFullYear()} onClick={() => setY(y + 1)}>›</button></div>
      <div className="kpis">
        <div><span>Выручка с НДС</span><b>{mln(gross)}</b></div>
        <div><span>Без НДС</span><b>{mln(net)}</b></div>
        <div><span>Прибыль до ИПН</span><b className={profit < 0 ? 'neg' : 'pos'}>{mln(profit)}</b></div>
        <div><span>Маржа</span><b>{net ? Math.round(profit / net * 100) + '%' : '—'}</b></div>
        <div><span>Сделок сдано</span><b>{deals || '—'}</b></div>
        <div><span>Средний чек</span><b>{deals ? mln(gross / deals) : '—'}</b></div>
      </div></div>
    <div className="card"><h3>Выручка и прибыль по месяцам</h3>
      <MonthBars months={ms} picked={pm?.month} onPick={setPick} />
      <div className="legend"><span><i style={{ background: 'var(--text)' }} />Выручка без НДС</span><span><i style={{ background: '#4A4652' }} />Расходы</span>
        <span><i style={{ background: 'var(--accent)' }} />Прибыль</span>{ms.some(m => m.estimate) && <span><i style={{ background: 'var(--muted)' }} />до ноября — история</span>}</div>
      {pm && <div className="fin-month">
        <div className="head"><b>{MN(pm.month)}</b>{openMonth && <button className="ghost mini" onClick={() => openMonth(pm.month)}>Сводка месяца ›</button>}</div>
        <div className="kpis">
          <div><span>Выручка без НДС</span><b>{mln(pm.net)}</b></div><div><span>Расходы</span><b>{mln(pm.spent)}</b></div>
          <div><span>Прибыль</span><b className={pm.profit < 0 ? 'neg' : 'pos'}>{mln(pm.profit)}</b></div><div><span>Сделок</span><b>{pm.deals}</b></div>
        </div></div>}
      <p className="small muted">Тапните месяц на графике — ниже его цифры. {best?.net ? `Лучший месяц — ${MN(best.month)}, ${mln(best.net)}.` : ''}</p></div>
    <div className="card"><h3>Куда уходят деньги · {y}</h3><Donut parts={costs} label="расходы" /></div>
    {d.cities.length > 0 && <div className="card"><h3>Выручка по городам</h3><HBars rows={d.cities.slice(0, 8).map(c => ({ t: c.city, v: c.sum }))} /></div>}
    <div className="card"><h3>Деньги: пришло и ушло</h3>
      <HBars rows={[{ t: 'Пришло', v: sum('cash_in'), c: '#3DDC97' }, { t: 'Ушло', v: sum('cash_out'), c: '#E60041' }]} />
      <p className="small muted">По журналу денег с ноября: оплаты Битрикса подтягиваются сами, остальное — «Деньги».</p></div>
  </>
}

export function Finance({ initial }) {
  const [m, setM] = useState(ym())
  const [t, setT] = useState(initial || 'over')
  const [d, setD] = useState(null)
  const [e, setE] = useState('')
  useEffect(() => { api('/fin/dict').then(setD, err(setE)) }, [])
  if (e) return <div className="card"><p className="muted">{e}</p></div>
  if (!d) return <div className="card muted">Загрузка…</div>
  return <>
    <div className="card">{t !== 'over' && <MonthBar m={m} setM={setM} />}
      <div className="segf">{[['over', 'Обзор'], ['sum', 'Месяц'], ['cash', 'Деньги'], ['pay', 'ФОТ'], ['buy', 'Закупки'], ['who', 'Люди']].map(([k, n]) =>
        <button key={k} className={t === k ? 'on' : ''} onClick={() => setT(k)}>{n}</button>)}</div></div>
    {t === 'over' ? <Overview openMonth={x => { setM(x); setT('sum') }} /> : t === 'sum' ? <Summary m={m} d={d} /> : t === 'cash' ? <Ledger m={m} d={d} /> : t === 'pay' ? <Payroll m={m} d={d} /> : t === 'buy' ? <StockSpend /> : <Payees d={d} />}
  </>
}

// ---------- закупки на склад: все роли, по каталогу журнала закупок (HEAD 06.11) ----------
// Ориентир цены задаёт HEAD, потолок = ориентир + допуск из «Значений». В пределах потолка — принято само,
// выше потолка или без ориентира — ждёт HEAD. Лимитов нет. Деньги — в финансы, статья «Склад» / «Мастерская холстов».

const FL = { ok: ['🟢', 'в норме'], above_ref: ['🟡', 'выше ориентира'], over_cap: ['🔴', 'выше потолка — к HEAD'], no_ref: ['⚪', 'нет ориентира — к HEAD'] }
const flagOf = (unit, it) => it?.ref_price == null ? 'no_ref' : unit > it.cap_price + .005 ? 'over_cap' : unit > it.ref_price + .005 ? 'above_ref' : 'ok'
const num = s => s.replace(',', '.').replace(/[^\d.]/g, '')

function PurchaseForm({ cat, done, cancel }) {
  const [dept, setDept] = useState(cat.home)
  const [q, setQ] = useState('')
  const [lines, setLines] = useState([])          // { key, item_code?, name, qty, amount }
  const [v, set] = useState({ paid_by: 'own', note: '', deal_id: '', receipt: '' })
  const [busy, setBusy] = useState(false)
  // HEAD 03.12: «автоматически список составлять, что пришло» — фото накладной → строки; человек проверяет и записывает
  const [ai, setAi] = useState({ busy: false, note: '', err: '' })
  const parse = () => { setAi({ busy: true, note: '', err: '' })
    api('/stock/parse', { method: 'POST', body: { dept, receipt: v.receipt } }).then(r => {
      const ref = Object.fromEntries(cat.items.map(i => [i.code, i]))
      setLines(r.lines.map((x, i) => ({ key: 'ai' + i, item_code: x.item_code || undefined, name: x.item_code ? ref[x.item_code].name : x.name + (x.unit ? `, ${x.unit}` : ''),
        qty: String(x.qty), amount: String(x.amount) })))
      if (!v.note && (r.supplier || r.doc_no)) set(o => ({ ...o, note: [r.supplier, r.doc_no && `накладная ${r.doc_no}`].filter(Boolean).join(', ') }))
      setAi({ busy: false, note: r.lines.length ? `Разобрано строк: ${r.lines.length}. Проверьте количество и суммы. ${r.note}` : 'В фото не нашлось строк — впишите суммой.', err: '' })
    }, x => setAi({ busy: false, note: '', err: x.message || String(x) })) }
  const items = cat.items.filter(i => i.active && i.dept === dept && (!q || i.name.toLowerCase().includes(q.toLowerCase())))
  const byCode = Object.fromEntries(cat.items.map(i => [i.code, i]))
  const add = it => setLines(l => l.some(x => x.item_code === it.code) ? l : [...l, { key: it.code, item_code: it.code, name: it.name, qty: '1', amount: it.ref_price ? String(it.ref_price) : '' }])
  const own = () => setLines(l => [...l, { key: 'own' + Date.now(), name: q, qty: '1', amount: '' }])
  const upd = (k, f) => setLines(l => l.map(x => x.key === k ? { ...x, ...f } : x))
  const flags = lines.map(x => +x.qty > 0 && +x.amount > 0 ? flagOf(+x.amount / +x.qty, x.item_code && byCode[x.item_code]) : null)
  const total = lines.reduce((s, x) => s + (+x.amount || 0), 0)
  // HEAD 01.12 («почему не могу добавить цифру расхода»): накладная на много позиций — можно одной суммой по чеку, без выбора из списка
  const [one, setOne] = useState({ name: '', amount: '' })
  const oneOk = !lines.length && +one.amount > 0
  const ready = (oneOk || (lines.length && lines.every(x => +x.qty > 0 && +x.amount > 0 && (x.item_code || x.name.trim())))) && v.receipt
  const why = ready || busy ? '' : !lines.length && !(+one.amount > 0) ? 'Чтобы записать: впишите сумму по чеку или выберите позиции из списка.'
    : !v.receipt ? 'Чтобы записать: приложите чек.' : 'Чтобы записать: у каждой позиции — количество и сумма.'
  const toHead = !cat.head && (oneOk || flags.some(f => f === 'over_cap' || f === 'no_ref'))
  const send = async () => {
    setBusy(true)
    const n = await enqueue('/stock/purchase', { dept, paid_by: v.paid_by, receipt: v.receipt, note: v.note || null, deal_id: +v.deal_id || null,
      lines: oneOk ? [{ item_code: null, name: one.name.trim() || 'Покупка по чеку', qty: 1, amount: +one.amount }]
        : lines.map(x => ({ item_code: x.item_code || null, name: x.item_code ? null : x.name.trim(), qty: +x.qty, amount: +x.amount })) })
    setBusy(false)
    done(n ? 'Сохранено на телефоне, отправится, когда будет сеть.' : toHead ? 'Покупка ушла на одобрение HEAD.' : 'Покупка записана.')
  }
  let sec = null
  return <div className="dealedit">
    <div className="chips scroll">{cat.depts.map(d => <button key={d.code} className={dept === d.code ? 'on' : ''} onClick={() => { setDept(d.code); setLines([]) }}>{d.title}</button>)}</div>
    <input value={q} onChange={e => setQ(e.target.value)} placeholder="Найти позицию" />
    <div className="catlist">{items.map(it => {
      const head = it.section !== sec ? (sec = it.section) : null
      const inCart = lines.some(x => x.item_code === it.code)
      return <React.Fragment key={it.code}>{head && <div className="catsec">{head}</div>}
        <button className={'catitem' + (inCart ? ' on' : '')} onClick={() => add(it)}>
          <span>{it.name}<small>{[it.unit, it.where_buy].filter(Boolean).join(' · ')}</small></span>
          <b>{it.ref_price != null ? money(it.ref_price) : '—'}{it.cap_price != null && <small>до {money(it.cap_price)}</small>}</b></button></React.Fragment>
    })}
      {!items.length && <p className="small muted">Ничего не нашлось.</p>}
      <button className="ghost mini" onClick={own}>+ Нет в списке{q ? `: «${q}»` : ''}</button></div>
    {lines.length > 0 && <div className="cart"><b>Купил</b>
      {lines.map((x, i) => { const it = x.item_code && byCode[x.item_code]; const f = flags[i]
        return <div key={x.key} className="cartline">
          {x.item_code ? <div>{x.name}<span className="small muted"> · {it?.unit || 'ед.'}{it?.ref_price != null ? ` · ориентир ${money(it.ref_price)}, потолок ${money(it.cap_price)}` : ' · ориентира нет'}</span></div>
            : <input value={x.name} onChange={e => upd(x.key, { name: e.target.value })} placeholder="Что купил" />}
          <div className="cartnums small muted"><span>Сколько, {it?.unit || 'ед.'}</span><span>Сумма по чеку, ₸</span><i style={{ width: 40 }} /></div>
          <div className="cartnums">
            <input inputMode="decimal" value={x.qty} onChange={e => upd(x.key, { qty: num(e.target.value) })} placeholder="Кол-во" aria-label="Количество" />
            <input inputMode="numeric" value={x.amount} onChange={e => upd(x.key, { amount: e.target.value.replace(/\D/g, '') })} placeholder="Сумма, ₸" aria-label="Сумма" />
            <button className="ghost mini" onClick={() => setLines(l => l.filter(y => y.key !== x.key))} aria-label="Убрать">✕</button></div>
          {f && <div className="small">{FL[f][0]} {money(Math.round(+x.amount / +x.qty))} за ед. — {FL[f][1]}</div>}</div> })}
      <div className="row"><span>Итого по чеку</span><b>{money(total)}</b></div></div>}
    {!lines.length && <div className="cart"><b>Или одной суммой по чеку</b>
      <p className="small muted">Если в чеке много позиций — не выбирайте каждую, впишите итог.</p>
      <input value={one.name} onChange={e => setOne({ ...one, name: e.target.value })} placeholder="Что купили (например: расходники, накладная ЦВА-73613)" />
      <input inputMode="numeric" value={one.amount} onChange={e => setOne({ ...one, amount: e.target.value.replace(/\D/g, '') })} placeholder="Сумма по чеку, ₸" aria-label="Сумма по чеку" /></div>}
    <div className="segf"><button className={v.paid_by === 'own' ? 'on' : ''} onClick={() => set({ ...v, paid_by: 'own' })}>Свои деньги</button>
      <button className={v.paid_by === 'company' ? 'on' : ''} onClick={() => set({ ...v, paid_by: 'company' })}>Деньги компании</button></div>
    <input value={v.note} onChange={e => set({ ...v, note: e.target.value })} placeholder="Комментарий (магазин, зачем срочно)" />
    <input inputMode="numeric" value={v.deal_id} onChange={e => set({ ...v, deal_id: e.target.value.replace(/\D/g, '') })} placeholder="№ сделки, если под проект (не обязательно)" />
    <Receipt value={v.receipt} need pick={async f => set({ ...v, receipt: await shrink(f) })} />
    {cat.ai && v.receipt && <button className="ghost" disabled={ai.busy} onClick={parse}>{ai.busy ? 'Читаю накладную…' : '✨ Разобрать накладную по фото'}</button>}
    {ai.note && <p className="small muted">{ai.note}</p>}
    {ai.err && <p className="small why">{ai.err}</p>}
    {(lines.length > 0 || oneOk) && <p className={'small ' + (toHead ? 'why' : 'muted')}>{toHead ? (oneOk ? 'Одной суммой — покупка уйдёт на одобрение HEAD.' : 'Есть цена выше потолка или позиция без ориентира — покупка уйдёт на одобрение HEAD.') : oneOk ? 'Покупка примется сразу.' : 'Все цены в пределах потолка — покупка примется сразу.'}</p>}
    {why && <p className="small why">{why}</p>}
    <div className="dealbtns"><button disabled={busy || !ready} onClick={send}>Записать покупку</button>
      <button className="ghost" onClick={cancel}>Отмена</button></div>
  </div>
}

// HEAD: ориентиры цен и позиции каталога. Потолок считается сам из допуска в «Значениях».
function Catalog({ cat, reload }) {
  const [dept, setDept] = useState(cat.home === 'household' ? cat.depts[0]?.code : cat.home)
  const [ed, setEd] = useState(null)
  const [e, setE] = useState('')
  const save = () => api(ed.code ? '/stock/items/' + encodeURIComponent(ed.code) : '/stock/items', { method: 'POST',
    body: { dept: ed.dept, name: ed.name, section: ed.section || null, unit: ed.unit || null, ref_price: ed.ref_price === '' || ed.ref_price == null ? null : +ed.ref_price,
      where_buy: ed.where_buy || null, norm: ed.norm || null, active: ed.active } }).then(() => { setEd(null); setE(''); reload() }, err(setE))
  return <>
    <p className="small muted">Допуск над ориентиром: {cat.tolerance != null ? cat.tolerance + ' %' : 'не задан в «Значениях» (stock.price_tolerance_pct) — потолок = ориентир'}.</p>
    <div className="chips scroll">{cat.depts.map(d => <button key={d.code} className={dept === d.code ? 'on' : ''} onClick={() => setDept(d.code)}>{d.title}</button>)}</div>
    {ed ? <div className="dealedit">
      <input value={ed.name} onChange={x => setEd({ ...ed, name: x.target.value })} placeholder="Позиция" />
      <input value={ed.section || ''} onChange={x => setEd({ ...ed, section: x.target.value })} placeholder="Раздел" />
      <input value={ed.unit || ''} onChange={x => setEd({ ...ed, unit: x.target.value })} placeholder="Единица (шт, уп. 10 шт)" />
      <input inputMode="numeric" value={ed.ref_price ?? ''} onChange={x => setEd({ ...ed, ref_price: x.target.value.replace(/\D/g, '') })} placeholder="Ориентир за единицу, ₸" />
      <input value={ed.where_buy || ''} onChange={x => setEd({ ...ed, where_buy: x.target.value })} placeholder="Где брать" />
      <input value={ed.norm || ''} onChange={x => setEd({ ...ed, norm: x.target.value })} placeholder="Норма склада" />
      {e && <p className="small why">{e}</p>}
      <div className="dealbtns"><button disabled={!ed.name.trim()} onClick={save}>Сохранить</button>
        {ed.code && <button className="ghost" onClick={() => setEd({ ...ed, active: !ed.active })}>{ed.active ? 'Выключить' : 'Включить'}</button>}
        <button className="ghost" onClick={() => setEd(null)}>Отмена</button></div></div>
      : <button className="ghost mini" onClick={() => setEd({ dept, name: '', active: true })}>+ Позиция</button>}
    {cat.items.filter(i => i.dept === dept).map(i => <div key={i.code} className="row" style={{ cursor: 'pointer', opacity: i.active ? 1 : .45 }}
      onClick={() => setEd({ ...i, ref_price: i.ref_price ?? '' })}>
      <span>{i.name}<div className="small muted">{[i.code, i.unit, i.where_buy, i.fact_price != null && 'факт ' + money(i.fact_price)].filter(Boolean).join(' · ')}</div></span>
      <b className={i.ref_price == null ? 'muted' : ''}>{i.ref_price != null ? money(i.ref_price) : 'нет'}</b></div>)}
  </>
}

export function StockSpend() {
  const [m, setM] = useState(null)
  const [cat, setCat] = useState(null)
  const [e, setE] = useState('')
  const [form, setForm] = useState(false)
  const [view, setView] = useState('buy')
  const [msg, setMsg] = useState('')
  const load = () => api('/stock/expenses').then(setM, err(setE))
  const loadCat = () => api('/stock/catalog').then(setCat, err(setE))
  // ошиблись разделом (такси — это «Траты», не «Склад») — отменить свою покупку, пока не выплачено
  const drop = x => confirm(`Отменить покупку на ${money(+x.amount)}? Она уйдёт из лимита и возмещения.`) &&
    api(`/stock/expenses/${x.id}/cancel`, { method: 'POST' }).then(() => { setMsg('Покупка отменена.'); load(); loadCat() }, ex => setMsg('Не отменилось: ' + ex.message))
  useEffect(() => { load(); loadCat(); const f = () => load(); window.addEventListener('artgame:queue', f); return () => window.removeEventListener('artgame:queue', f) }, [])
  if (e) return <div className="card"><h3>Склад</h3><p className="small muted">{e}</p></div>
  if (!m || !cat) return <div className="card muted">Загрузка…</div>
  return <div className="card">
    <div className="head"><h3>{m.all ? 'Закупки на склад' : 'Склад'} {m.total > 0 && <span className="muted small">{money(m.total)} за месяц</span>}</h3>
      {!form && view === 'buy' && <button className="mini" onClick={() => { setForm(true); setMsg('') }}>+ Покупка</button>}</div>
    {cat.head && <div className="segf"><button className={view === 'buy' ? 'on' : ''} onClick={() => setView('buy')}>Покупки</button>
      <button className={view === 'cat' ? 'on' : ''} onClick={() => { setView('cat'); setForm(false) }}>Каталог и цены</button></div>}
    {view === 'cat' ? <Catalog cat={cat} reload={loadCat} /> : <>
    {!form && <p className="small muted">Купил что-то на склад — отметь здесь: что, сколько, за сколько, и фото чека. Цена в пределах потолка — принято сразу, выше — решает HEAD.</p>}
    {m.waiting > 0 && m.all && <p className="small why">Ждут одобрения: {m.waiting} — во вкладке «Проверка».</p>}
    {form && <PurchaseForm cat={cat} cancel={() => setForm(false)} done={t => { setForm(false); setMsg(t); load(); loadCat() }} />}
    {msg && <p className="small muted">{msg}</p>}
    {pending() > 0 && <p className="small muted">Ждут сети: {pending()}</p>}
    {m.items.map(x => <div key={x.id} className="row">
      <div><b>{money(+x.amount)}</b> {x.category_title}{m.all ? ' · ' + x.person : ''}
        <div className="small muted">{[new Date(x.created_at).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }), x.note, x.deal_id && `сделка № ${x.deal_id}`,
          x.paid_by === 'company' ? 'деньги компании' : x.payout_status === 'to_pay' ? 'к выплате' : x.payout_status === 'paid' ? 'выплачено' : ''].filter(Boolean).join(' · ')}
          {x.receipt_url && <> · <a href={x.receipt_url} target="_blank" rel="noreferrer">чек</a></>}</div>
        {x.reason && x.status === 'rejected' && <div className="small">Причина: {x.reason}</div>}</div>
      <div className="qbtns"><span className={'tag st-' + x.status}>{ST[x.status] || x.status}</span>
        {(x.person_id === m.me || m.all) && ['submitted', 'approved'].includes(x.status) && x.payout_status !== 'paid' &&
          <button className="ghost mini" onClick={() => drop(x)}>Отменить</button>}</div>
    </div>)}
    {!m.items.length && !form && <p className="small muted">В этом месяце покупок нет.</p>}</>}
  </div>
}

// ---------- мои выплаты: каждый видит только своё ----------

const LINE = { piece: 'Смены', bonus: 'Бонус', topup: 'Доплата до минимума', salary: 'Оклад', mop_pct: '% от выручки', mop_bonus: 'Бонус за план',
  reimburse: 'Возмещение чеков', manual: 'Начисление HEAD', design_units: 'Единицы дизайна сверх нормы', catalog: 'Каталог референсов', reels: 'Рилс (утверждены HEAD)', trip_food: 'Командировочные', prod_hold: 'Заморожено до продакшна', overtime: 'Сверхурочные'}
// Запросить аванс (HEAD 13.12: «в любое время, но не более того, что они уже наработали»): сумма ≤ «можно», решение HEAD — кнопками
const AST = { asked: 'ждёт решения HEAD', approved: '✓ одобрен, ждёт выплаты', paid: '✓ выплачен', rejected: 'не одобрен', cancelled: 'отменён' }
function AskAdvance() {
  const [a, setA] = useState(null)
  const [form, setForm] = useState(null)   // {amount, note}
  const [e, setE] = useState('')
  const [busy, setBusy] = useState(false)
  const load = () => api('/advance/my').then(setA, () => setA(false))
  useEffect(() => { load() }, [])
  if (!a || !a.in_pay) return null
  const open = a.requests.find(x => x.status === 'asked' || x.status === 'approved')
  const last = a.requests[a.requests.length - 1]
  const send = () => {
    setBusy(true); setE('')
    api('/advance/ask', { method: 'POST', dedupe: true, body: { client_uid: form.uid, amount: +form.amount, note: form.note || null } })
      .then(() => { setForm(null); load() }, err(setE)).finally(() => setBusy(false))
  }
  const cancel = q => { if (!confirm(`Отменить запрос аванса ${money(q.amount)}?`)) return
    api(`/advance/${q.id}/cancel`, { method: 'POST' }).then(load, err(setE)) }
  return <div className="advask">
    <div className="row"><div><b>Аванс</b><div className="small muted">Можно запросить до <b>{a.can > 0 ? money(a.can) : '0 ₸'}</b> — наработано за месяц и ещё не выплачено</div></div>
      {!open && !form && a.can > 0 && <button className="mini" onClick={() => { setE(''); setForm({ amount: '', note: '', uid: uuid() }) }}>Запросить аванс</button>}</div>
    {a.salary_part > 0 && <p className="small muted">Оклад — за прошедшие дни: {money(a.salary_part)} из {money(a.salary_month)}.</p>}
    {a.review_shifts > 0 && <p className="small muted">Ещё на проверке смен: {a.review_shifts} — добавятся, когда их примут.</p>}
    {open && <p className="small">Запрос {money(open.amount)} · <b className={open.status === 'approved' ? 'okc' : ''}>{AST[open.status]}</b>
      {open.status === 'asked' && <> · <a onClick={() => cancel(open)}>отменить</a></>}</p>}
    {!open && last && !form && ['rejected', 'paid'].includes(last.status) && <p className="small muted">Последний запрос {money(last.amount)}: {AST[last.status]}{last.reason ? ` — «${last.reason}»` : ''}</p>}
    {form && <div className="dealedit">
      <input inputMode="numeric" autoFocus value={form.amount} onChange={x => setForm({ ...form, amount: x.target.value.replace(/\D/g, '') })} placeholder={`Сумма, ₸ (до ${money(a.can)})`} />
      {+form.amount > a.can && <p className="small why">Больше, чем наработано: до {money(a.can)}.</p>}
      <input value={form.note} maxLength={300} onChange={x => setForm({ ...form, note: x.target.value })} placeholder="Комментарий для HEAD (необязательно)" />
      <div className="seg"><button disabled={busy || !(+form.amount > 0) || +form.amount > a.can} onClick={send}>{busy ? 'Отправляю…' : 'Отправить HEAD'}</button>
        <button className="ghost" onClick={() => setForm(null)}>Отмена</button></div>
      <p className="small muted">HEAD получит запрос в бот. Когда одобрит и выплатит — придёт сообщение, аванс вычтется из расчёта за месяц.</p></div>}
    {e && <p className="small why">{e}</p>}
  </div>
}

export function MyPay() {
  const [m, setM] = useState(ym())
  const [p, setP] = useState(null)
  useEffect(() => { setP(null); api('/fin/my?ym=' + m).then(setP, () => setP({ lines: [], accrued: 0, paid: 0, left: 0 })) }, [m])
  return <div className="card"><h3>Мои выплаты</h3><MonthBar m={m} setM={setM} />
    {p && <><div className="kv"><div><span className="muted small">Начислено</span><b>{money(p.accrued)}</b></div>
      <div><span className="muted small">Выплачено</span><b>{money(p.paid)}</b></div>{p.left <= -1 ? <div><span className="muted small">Переплата</span><b>{money(-p.left)}</b></div>
        : <div><span className="muted small">Осталось</span><b>{money(p.left)}</b></div>}</div>
      {p.note && <p className="small paynote">📝 {p.note}</p>}
      {m === ym() && <AskAdvance />}
      {p.lines.map((a, i) => <div key={i} className="row small"><span>{a.detail || LINE[a.kind]}</span><b>{money(+a.amount)}</b></div>)}
      {p.pending?.map((a, i) => <div key={'p' + i} className="row small muted"><span>{a.detail || LINE[a.kind]}</span><span>{money(+a.amount)}</span></div>)}
      {!p.lines.length && <p className="small muted">{p.live ? 'Принятых смен за этот месяц пока нет. Как только смену примут — сумма появится здесь сразу.' : 'За этот месяц начислений пока нет.'}</p>}
      {p.live && p.lines.length > 0 && <p className="small muted">Считается сразу по принятым сменам. Окончательно — когда HEAD закроет месяц.</p>}
      {p.payments?.length > 0 && <><h3 style={{ marginTop: 14 }}>Выплаты</h3>
        {p.payments.map(x => <div key={x.id} className="row small"><div><b>{money(+x.amount)}</b>{x.advance && ' · аванс'}
          <div className="muted">{new Date(x.op_date + 'T12:00').toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })} · {x.account}
            {x.receipt_url && <> · <a href={x.receipt_url}>чек</a></>}{x.ack_at && ' · получил ' + new Date(x.ack_at).toLocaleDateString('ru-RU')}</div></div>
          {!x.ack_at && <button className="mini" onClick={() => api('/fin/my/ack/' + x.id, { method: 'POST' }).then(() => setP({ ...p,
            payments: p.payments.map(y => y.id === x.id ? { ...y, ack_at: new Date().toISOString() } : y) }))}>Получил</button>}</div>)}
        <p className="small muted">Нажми «Получил», когда деньги пришли (особенно наличные).</p></>}
      {p.rate?.length > 0 && <><h3 style={{ marginTop: 14 }}>Моя ставка</h3>
        {p.rate.map((r, i) => <div key={i} className="row small"><span>{r.label}</span><b>{money(r.amount)}</b></div>)}
        <p className="small muted">По листу «Значения». Изменения ставок утверждает HEAD.</p></>}</>}
  </div>
}
