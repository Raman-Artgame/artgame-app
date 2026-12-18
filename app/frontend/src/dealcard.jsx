import React, { useEffect, useRef, useState } from 'react'
import { api, uuid } from './api.js'
import { enqueue } from './queue.js'
import { SalesSpend } from './salesexp.jsx'
import { Tools } from './places.jsx'
import { CityPicker, Copy, Receipt, Sheet, WaitSheet, cityBase, useWide } from './ui.jsx'
import { shrink } from './work.jsx'
import { CallOutcome, Contact, Feed, Skeleton, bxLink, cleanTitle, dt, money, strip, usePortal } from './crm.jsx'
import { leftText } from './projects.jsx'
import { FillBar, FillSheet, LOCK_DOCS, LOCK_KP, Locked, anketaKey, lockFor, missingFor } from './fill.jsx'
import { ClosePanel, DealGipPick, DocsVia, READY } from './closing.jsx'
import { ClientSheet, DOC_FIELDS, DocsBox } from './mopforms.jsx'
import { DealDesign } from './designtasks.jsx'
import { DealPath, ProductionSheet } from './relay.jsx'
import { CatalogSend } from './catalogs.jsx'
import { ReplyBox, takeReply } from './reply.jsx'
import { STEP_SCR } from './steplines.jsx'
import { FromTalks } from './fromtalks.jsx'
import { MeasureBox, MeasureSheet } from './measure.jsx'

// Карточка сделки = единственное рабочее поле МОП (HEAD 06.11, вариант А). Тёмная шапка с шагами, нажатие на шаг открывает
// его панель: Клиент → Расчёт → КП → Договор → Оплата → В работе. Расчёт считает сервер по «Значениям» и пишет в Битрикс;
// КП и документы — панель рабочего места с подставленной сделкой и расчётом; скрипты и заметки — во всплывающих окнах.
const LEVELS = { easy: 'Лёгкий', medium: 'Средний', hard: 'Сложный', author: 'Авторский' }
const FIX = { lite: 'Лёгкий', hard: 'Сложный', excl: 'Эксклюзив' }
const SERVICES = [['mural', 'Роспись'], ['print', 'Печать'], ['fix', 'Фикс-прайс'], ['bulk', 'Покраска']]
const EXTRAS = [['urgent', 'Срочность'], ['height', 'Высота'], ['night', 'Ночь'], ['lacquer', 'Лак']]
const DESIGNS = ['XS', 'S', 'M', 'L', 'XL']
const PLACES = [['base', 'Астана / Шымкент'], ['near', '150–200 км'], ['far', 'Другой город']]
const POSTPONED = 'UC_VCP4VO'
const KP_ON = new Set(['PREPARATION', 'UC_VZFPUP', 'UC_YV66BV', 'UC_1EXUAC', 'FINAL_INVOICE', 'UC_AV00QK', 'UC_BMKDS4'])
const DOG_ON = new Set(['FINAL_INVOICE', 'UC_AV00QK', 'UC_BMKDS4'])
const WORK_ON = new Set(['UC_AV00QK', 'UC_BMKDS4', 'WON'])
const STEPS = [['client', 'Клиент'], ['calc', 'Расчёт'], ['kp', 'КП'], ['docs', 'Договор'], ['pay', 'Оплата'], ['work', 'В работе'], ['close', 'Закрытие']]
const PANEL_ALGO = { client: ['01', '03'], calc: ['05'], kp: ['06'], docs: ['09', '07'], pay: ['09'], work: ['12'], close: ['12'], hist: ['12'] }
const tomorrow = () => new Date(Date.now() + 86400000).toLocaleDateString('sv-SE', { timeZone: 'Asia/Almaty' })   // день по Алматы, не по UTC
const autoDesign = m2 => m2 < 30 ? 'S' : m2 < 200 ? 'M' : m2 < 1000 ? 'L' : 'XL'
const MAT = [['ARTGAME_Price_2026_phone.pdf', 'Прайс 2026', 'для WhatsApp'], ['ARTGAME_Price_paintings_2026_phone.pdf', 'Прайс картин', 'для WhatsApp'],
  ['ARTGAME_Catalog_FixPrice_2026_phone.pdf', 'Каталог фикс-прайса', 'рисунки 01–32'], ['ARTGAME_Object_requirements_phone.pdf', 'Подготовка объекта', 'стены, доступ, условия'],
  ['ARTGAME_Warranty_care_phone.pdf', 'Гарантия и уход', 'срок, что покрывает'], ['ARTGAME_Company_card.pdf', 'Карточка компании', 'наши реквизиты']]

// Шаг сделки — по стадии в Битриксе (HEAD 01.12 «каждый день вопросы»): у старых сделок расчёт делали не в приложении, и карточка
// всегда открывалась на «Расчёте», даже у сделки в работе, — МОП не находил, куда грузить счёт и АВР. Теперь всё, что до самого
// дальнего пройденного шага, считается пройденным (третье значение — «пропущен»: стадия ушла дальше, а в приложении не заполнено).
export function steps(d, calc) {
  const has = t => d.files.some(f => f.title.startsWith(t))
  const raw = [['client', !!(d.client?.phone || d.client?.name)], ['calc', !!(calc?.out?.total) || !!d.norm.shifts || !!d.kp_agreed], ['kp', KP_ON.has(d.stage) || has('КП')],
    ['docs', DOG_ON.has(d.stage) || has('Договор')], ['pay', d.pay.received > 0], ['work', WORK_ON.has(d.stage)], ['close', d.stage === 'WON']]
  // считаем только с «Договора»: на стадии КП без расчёта честно ведём на «Расчёт» — без него КП не собрать
  const last = Math.max(-1, ...raw.map((x, i) => x[1] && i >= 3 ? i : -1))
  return raw.map(([k, ok], i) => [k, ok || i < last, !ok && i < last])
}


// «Ответить клиенту» (HEAD 26.11): в реплики подставляются данные сделки — имя клиента, имя МОП, площадь, сумма, срок, объект.
// Чего в сделке нет, остаётся в [скобках] и подсвечено — МОП дописывает сам. Суммы — из согласованного КП, иначе из расчёта, иначе ориентир.
const num = n => n ? Math.round(n).toLocaleString('ru-RU') : ''
const first = s => (s || '').replace(/^(ТОО|ИП|АО)\s*«[^»]*»\s*·?\s*/, '').trim().split(/\s+/)[0] || ''
export function scriptCtx(d, calc) {
  const c = d.client || {}
  const r = calc?.out, area = +calc?.in?.area || d.area || 0
  const total = d.kp_agreed?.total || r?.total || d.sum || 0
  const days = r?.norm?.client || d.norm?.term
  const obj = d.object || cleanTitle(d.title, d.id)
  const name = first(c.type === 'Физлицо' || !d.contact ? c.name : d.contact)
  const v = { name, me: first(d.manager), area: area ? num(area) : '', size: area ? num(area) + ' м²' : '', sum: num(total), dsum: num(r?.dprice),
    days: days ? days + ' раб. дн.' : '', daysKz: days ? days + ' жұмыс күні' : '', obj, objCity: [obj, d.city].filter(Boolean).join(', ') }
  return {
    '[Имя]': v.name, '[Есімі]': v.name, '[Ваше имя]': v.me, '[Атыңыз]': v.me,
    '[площадь]': v.area, '[аудан]': v.area, '[размер]': v.size, '[өлшем]': v.size,
    '[сумма]': v.sum, '[сома]': v.sum, '[дни]': v.days, '[күндер]': v.daysKz,
    '[объект]': v.obj, '[нысан]': v.obj, '[объект, город]': v.objCity, '[нысан, қала]': v.objCity,
    _design: v.dsum,   // Д4/Д5: [сумма] — цена дизайна, не проекта
  }
}


// Перевод стадии: отказ — только с причиной из списка (HEAD 06.11, 8 причин) и строкой комментария; «Отложено» — с датой возврата.
// lose (МОП Ануар 30.11 «как закрыть сделку неуспешно?»): та же форма, сразу на стадии отказа, без выбора стадии.
function StageSheet({ d, stages, onClose, onDone, onFill, lose, code0 = '', said = '' }) {
  const [stage, setStage] = useState(lose ? loseStage(stages) : d.stage)
  const [code, setCode] = useState(code0)
  const [reason, setReason] = useState(said ? 'Клиент: ' + said.slice(0, 200) : '')
  const [until, setUntil] = useState('')
  const [reasons, setReasons] = useState([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { api('/bx/reasons').then(setReasons, () => {}) }, [])
  const sel = stages.find(s => s.id === stage)
  const fail = ['failure', 'apology'].includes(sel?.semantic)
  const miss = !fail && stage !== d.stage && stage !== POSTPONED ? missingFor(d.fill, d.stage, stage) : []
  const ok = stage !== d.stage && (!fail || code) && (stage !== POSTPONED || until) && !miss.length
  const send = () => { setBusy(true); api(`/bx/deals/${d.id}/stage`, { method: 'POST', body: { stage, reason: reason || null, reason_code: fail ? code : null, until: stage === POSTPONED ? until : null } })
    .then(r => onDone(r.bx === 'off' ? 'Сохранено в журнал, в Битрикс не записано.' : 'Стадия записана в Битрикс.'), e => { setErr(e.message); setBusy(false) }) }
  return <Sheet title={lose ? 'Закрыть неуспешно' : 'Стадия сделки'} onClose={onClose}>
    {lose ? <p className="small muted">Сделка закроется в Битриксе как проигранная. Выберите, почему клиент отказался. Вернуть её в работу можно через «Ещё действия» → «Стадия».</p>
    : <select value={stage} onChange={e => setStage(e.target.value)}>{stages.filter(s => s.id !== 'WON' || s.id === d.stage).map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
    {!lose && (d.stage === READY || d.stage === 'UC_AV00QK') && <p className="small muted">«Оплата получена» — через шаг «Закрытие»: «На закрытие», дальше решает HEAD. Стадию для этого менять не нужно.</p>}
    {fail && <>
      <p className="small muted">Причина отказа — одна из списка, к ней строка комментария. «Прочее» нет нарочно: так отчёт покажет, что чинить.</p>
      <div className="chips">{reasons.map(r => <button key={r.code} className={code === r.code ? 'on' : ''} onClick={() => setCode(r.code)}>{r.name}</button>)}</div>
      <input value={reason} onChange={e => setReason(e.target.value)} placeholder="Комментарий: что именно сказал клиент" />
    </>}
    {stage === POSTPONED && <>
      <label>Вернуться к сделке<input type="date" value={until} min={tomorrow()} onChange={e => setUntil(e.target.value)} /></label>
      <input value={reason} onChange={e => setReason(e.target.value)} placeholder="Почему отложили" />
      <p className="small muted">В Битриксе появится задача с этой датой, бот напомнит утром.</p></>}
    {!fail && stage !== POSTPONED && stage !== d.stage && <input value={reason} onChange={e => setReason(e.target.value)} placeholder="Комментарий (по желанию)" />}
    {!!miss.length && <div className="lockbox"><b>🔒 На эту стадию нельзя, пока не заполнено:</b>
      <div>{miss.map(m => <span key={m} className="miss">{m}</span>)}</div>
      <button className="mini" onClick={onFill}>Заполнить карточку</button></div>}
    {err && <p className="small" style={{ color: 'var(--hot)' }}>{err}</p>}
    <button disabled={!ok || busy} onClick={send}>{lose ? 'Закрыть неуспешно' : 'Перевести'}</button>
  </Sheet>
}

// Стадия отказа воронки: LOSE, иначе первая «failure».
const loseStage = stages => (stages.find(s => s.id === 'LOSE') || stages.find(s => s.semantic === 'failure') || {}).id || 'LOSE'
const isLost = (d, stages) => d.stage === 'LOSE' || ['failure', 'apology'].includes(stages.find(s => s.id === d.stage)?.semantic)

// «МОП сделки» (HEAD 30.11): в Битриксе смену ответственного держат обязательные поля стадии (дизайн), из приложения — без них.
function ManagerSheet({ d, onClose, onDone }) {
  const [list, setList] = useState(null)
  const [bxId, setBx] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { api('/bx/managers').then(setList, e => setErr(e.message)) }, [])
  const send = () => { setBusy(true); api(`/bx/deals/${d.id}/manager`, { method: 'POST', body: { bx: +bxId } })
    .then(r => onDone(r.bx === 'off' ? 'Сохранено в журнал, в Битрикс не записано.' : 'МОП сделки записан в Битрикс.'), e => { setErr(e.message); setBusy(false) }) }
  return <Sheet title="МОП сделки" onClose={onClose}>
    <p className="small muted">Сейчас: {d.manager || '—'}. Поля дизайна для этого заполнять не нужно.</p>
    {!list && !err && <Skeleton n={1} />}
    {list && <select value={bxId} onChange={e => setBx(e.target.value)}><option value="">Выберите, кто ведёт сделку</option>
      {list.map(m => <option key={m.bx} value={m.bx}>{m.name}{m.bx_only ? ' · из Битрикса' : ''}{m.name === d.manager ? ' · сейчас' : ''}</option>)}</select>}
    {list && !list.length && <p className="small muted">В «Команде» нет МОП со связью с Битриксом.</p>}
    <p className="small muted">В списке — МОП из «Команды» и все HEAD (из «Команды» и из Битрикса).</p>
    {err && <p className="small" style={{ color: 'var(--hot)' }}>{err}</p>}
    <button disabled={!bxId || busy} onClick={send}>Записать</button>
  </Sheet>
}

function NoteSheet({ d, onClose, onDone, initial = '' }) {
  const [text, setText] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const send = () => { setBusy(true); api(`/bx/deals/${d.id}/note`, { method: 'POST', body: { text } }).then(r => onDone(r.bx === 'off' ? 'Сохранено в журнал, в Битрикс не записано.' : 'Заметка записана в ленту сделки.'), e => { setErr(e.message); setBusy(false) }) }
  return <Sheet title="Заметка в сделку" onClose={onClose}>
    <textarea rows={4} value={text} onChange={e => setText(e.target.value)} placeholder="Что важно помнить по этой сделке" autoFocus />
    {err && <p className="small" style={{ color: 'var(--hot)' }}>{err}</p>}
    <button disabled={!text.trim() || busy} onClick={send}>Записать</button>
  </Sheet>
}

// Объединённый расчёт: цена клиенту + срок и состав одной формой. Считает сервер (POST /price), «Записать в сделку» — /price/save.
// Командировка (HEAD 08.11): по умолчанию — сама по городу сотрудника и объекта; МОП может поправить. Только в приложении.
function Trip({ id }) {
  const [t, setT] = useState(undefined)
  const [msg, setMsg] = useState('')
  useEffect(() => { api(`/objects/${id}/trip`).then(o => setT(o.trip), () => setT('none')) }, [id])
  if (t === undefined) return null
  if (t === 'none') return <p className="small muted">Командировка: объект появится в приложении со стадии «Отправка счёта», тогда можно отметить.</p>
  const put = v => api(`/objects/${id}/trip`, { method: 'POST', body: { trip: v } }).then(o => { setT(o.trip); setMsg('') }, e => setMsg(e.message))
  return <><label>Командировка <span className="muted">· командировочные и дорога команде считаются сами</span></label>
    <div className="chips">{[[null, 'По городу'], [true, 'Да, выезд'], [false, 'Нет, в городе']].map(([v, n]) => <button key={String(v)} className={t === v ? 'on' : ''} onClick={() => put(v)}>{n}</button>)}</div>
    {msg && <p className="small why">{msg}</p>}</>
}

// Сумма сделки рядом с оплатами: видно, совпадает ли итог с поступившим (ФОК Атырау 30.11: переплата из-за суммы калькулятора)
function SumLine({ d }) {
  const over = d.pay?.overpaid > 0
  return <p className={'small ' + (over ? 'why' : 'muted')}>Сумма сделки {money(d.sum)}{over ? ` · переплата ${money(d.pay.overpaid)}: если с клиентом договорились на другую сумму — «Итог с клиентом» ниже` : ''}</p>
}

// «Итог с клиентом» (HEAD 30.11: «расчёт в калькуляторе ориентировочный, итог почти всегда другой — зачем так жёстко связывать»).
// Сумма сделки = итог, согласованный с клиентом: МОП вписывает его сам (подставлен расчёт или сумма сделки). Совпал с расчётом —
// просто закрепляется; другой — нужна причина, HEAD видит её в паспорте при закрытии. Калькулятор после этого сумму не трогает.
function KpAgree({ d, saved, onDone }) {
  const [undo, setUndo] = useState(null)
  const [edit, setEdit] = useState(false)
  const [sum, setSum] = useState('')
  const [why, setWhy] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const a = d.kp_agreed
  const calcTotal = Math.round(saved?.out?.total || 0)
  const n = Math.round(+String(sum).replace(/[^\d]/g, '') || 0)
  const differs = !calcTotal || n !== calcTotal
  const go = (path, body, t) => { setBusy(true); setErr(''); api(`/bx/deals/${d.id}/${path}`, { method: 'POST', body }).then(() => { setEdit(false); setUndo(null); onDone(t) }, e => setErr(e.message)).finally(() => setBusy(false)) }
  const start = () => { setSum(String(Math.round(a?.total || calcTotal || d.sum || 0) || '')); setWhy(''); setEdit(true) }
  const form = <>
    <label>Итог с клиентом, ₸ <span className="muted">· с НДС, как в договоре</span></label>
    <input inputMode="numeric" value={sum ? Number(String(sum).replace(/\D/g, '')).toLocaleString('ru-RU') : ''} onChange={e => setSum(e.target.value.replace(/\D/g, ''))} placeholder="Введите сумму из договора" autoFocus />
    {calcTotal > 0 && <p className="small muted">Калькулятор (ориентир): {money(calcTotal)}{n && n !== calcTotal ? ` · разница ${money(n - calcTotal)}` : ''}</p>}
    {differs && <><label>Почему другая сумма</label>
      <input value={why} onChange={e => setWhy(e.target.value)} placeholder="Напишите причину: скидка, другой объём…" /></>}
    <div className="dealbtns wrapbtns"><button className="mini" disabled={busy || !n || (differs && why.trim().length < 5)} onClick={() => go('sum-manual', { total: n, reason: why.trim() }, `Итог с клиентом ${money(n)} — в сделке и закреплён.`)}>Записать {n ? money(n) : ''}</button>
      <button className="ghost mini" onClick={() => setEdit(false)}>Отмена</button></div>
    {err && <p className="small why">{err}</p>}
  </>
  if (a) return <div className="kpagree on">
    <div><b>Итог с клиентом: {money(a.total)}</b><span className="small muted">{dt(a.at)} · {a.by}
      {a.calc_total && Math.round(a.calc_total) !== Math.round(a.total) ? ` · калькулятор давал ${money(a.calc_total)}` : ''}{a.reason ? ` · ${a.reason}` : ''}. Калькулятор эту сумму не меняет.</span></div>
    {edit ? form : undo === null ? <div className="dealbtns wrapbtns"><button className="ghost mini" onClick={start}>Поменять итог</button><button className="ghost mini" onClick={() => setUndo('')}>Снять</button></div>
      : <><input value={undo} onChange={e => setUndo(e.target.value)} placeholder="Почему: клиент передумал…" />
        <div className="dealbtns wrapbtns"><button className="mini" disabled={busy || undo.trim().length < 3} onClick={() => go('kp-agreed/undo', { reason: undo.trim() }, 'Итог снят — сумму снова ставит расчёт.')}>Снять</button>
          <button className="ghost mini" onClick={() => setUndo(null)}>Отмена</button></div></>}
    {!edit && err && <p className="small why">{err}</p>}
  </div>
  return <div className="kpagree">
    {edit ? form : <><button disabled={busy} onClick={start}>Итог с клиентом</button>
      <span className="small muted">Когда клиент согласился на цену — впишите итог. Расчёт калькулятора — только ориентир; сумма сделки, договор, счёт и сверка оплат пойдут от итога.</span></>}
  </div>
}

// Расчёт (HEAD 26.11 «у нас есть полноценный блок — какого он в учебнике»): в шаге — тот же калькулятор, что в блоке
// «Расчёт · КП · Документы · Скрипты», данные сделки подставлены. «Записать в сделку» под итогом → сервер пересчитывает
// по «Значениям» и пишет сумму, площадь, нормы в Битрикс; ниже — что записано и что увидит команда.
const TAB_SVC = { paint: 'mural', print: 'print', fix: 'fix', bulk: 'bulk' }
const SVC_TAB = { mural: 'paint', print: 'print', fix: 'fix', bulk: 'bulk' }
const byVal = (m, v) => Object.keys(m).find(k => m[k] === v)
function calcState(d, saved) {
  const i = saved?.in || {}, svc = i.service || (/печат/i.test(d.service || '') ? 'print' : 'mural'), m2 = +(i.area || d.area || 0)
  const ex = i.extras || [], st = { tab: SVC_TAB[svc] || 'paint', place: i.place || 'base', cash: +i.cash || 0,
    ex: { urgent: ex.includes('urgent'), height: ex.includes('height'), night: ex.includes('night'), lac: ex.includes('lacquer') },
    dx: { urgent: !!i.design_urgent, concept: !!i.design_concept, extra: +i.design_extra || 0 } }
  const design = i.design || (m2 ? autoDesign(m2) : undefined)
  if (m2) { st.paint = { m2, level: LEVELS[svc === 'mural' && i.level ? i.level : d.level || 'medium'] || 'Средний', ...(design ? { design } : {}) }
    st.print = { m2, ...(design ? { design } : {}) }; st.bulk = { m2 } }
  if (svc === 'fix') st.fix = { level: FIX[i.level] || 'Лёгкий', qty: +i.qty || 1 }
  return st
}
function priceIn(S, team) {
  const t = S.tab, area = +((t === 'paint' ? S.paint : t === 'print' ? S.print : t === 'bulk' ? S.bulk : null)?.m2 || 0)
  return { service: TAB_SVC[t], area, level: t === 'fix' ? byVal(FIX, S.fix?.level) || 'lite' : byVal(LEVELS, S.paint?.level) || 'medium',
    design: t === 'paint' ? S.paint?.design || null : t === 'print' ? S.print?.design || null : null,
    extras: ['urgent', 'height', 'night'].filter(k => S.ex?.[k]).concat(S.ex?.lac ? ['lacquer'] : []),
    place: S.place || 'base', cash: +S.cash || 0, qty: +S.fix?.qty || 1, design_urgent: !!S.dx?.urgent, design_concept: !!S.dx?.concept,
    design_extra: +S.dx?.extra || 0, outdoor: team.outdoor, surface: team.surface }
}
// Шаг «Расчёт» в карточке — только итог; сам расчёт — в блоке «Расчёт и КП» окном поверх сделки (HEAD 26.11, вариант «окно из сделки»)
function CalcSum({ d, saved, open, onDone }) {
  const r = saved?.out, n = r?.norm || {}
  return <div className="card calcsum">
    <div className="panelhead"><h3>Расчёт</h3><span className="small muted">{saved ? `записан ${dt(saved.at)}` : 'ещё не считали'}</span></div>
    {r ? <div className="kv">
      <div><span className="muted small">{r.no_vat ? 'Итого по акции, без НДС' : 'Итого с НДС'}</span><b>{money(r.total)}</b></div>
      <div><span className="muted small">Аванс {r.pay.prepay_pct}%</span><b>{money(r.pay.prepay)}</b></div>
      {r.dprice ? <div><span className="muted small">Дизайн {r.design}, 100% вперёд</span><b>{money(r.dprice)}</b></div> : null}
      {n.shifts ? <><div><span className="muted small">Смен по норме</span><b>{n.shifts}</b></div>
        <div><span className="muted small">Художников</span><b>{n.crew}</b></div>
        <div><span className="muted small">Срок клиенту</span><b>{n.client} раб. дн.</b></div></> : null}
    </div> : <p className="small muted">Посчитайте в блоке «Расчёт и КП»: услуга и площадь сделки там уже стоят. «Записать в сделку» под итогом — и сумма, аванс, смены и срок появятся здесь.</p>}
    <div className="dealbtns wrapbtns">
      <button onClick={() => open('calc')}>{r ? 'Пересчитать в «Расчёт и КП»' : 'Открыть «Расчёт и КП»'}</button>
      {r && <Copy text={r.client_text} label="Скопировать текст клиенту" />}
    </div>
    {onDone && <KpAgree d={d} saved={saved} onDone={onDone} />}
    <Trip id={d.id} />
  </div>
}

// Квалификация клиента (шаг «Клиент»): город, услуга, площадь, адрес → в сделку.
function Qualify({ d, onDone }) {
  const [dict, setDict] = useState(null)
  const [f, setF] = useState({ cityName: d.city || '', city: '', service: '', area: d.area || '', address: d.address || '' })
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  useEffect(() => { api('/bx/dict').then(x => { setDict(x); const s = x.services.find(s => s.name === d.service); setF(v => ({ ...v, service: s?.id || '' })) }, () => setDict({ cities: [], services: [] })) }, [])
  const changed = (f.city && f.cityName !== d.city) || (+f.area || 0) !== (d.area || 0) || (f.address || '') !== (d.address || '') || (f.service && (dict?.services.find(s => s.id === f.service)?.name || '') !== (d.service || ''))
  const save = () => { setBusy(true); api(`/bx/deals/${d.id}/fields`, { method: 'POST', body: { city: f.city || null, service: f.service || null, area: +f.area || null, address: f.address || null } })
    .then(r => { setMsg(r.bx === 'off' ? 'Сохранено в журнал, в Битрикс не записано.' : 'Записано в Битрикс.'); onDone() }, e => setMsg('Не записалось: ' + e.message)).finally(() => setBusy(false)) }
  return <>
    <h3>Что нужно для расчёта</h3>
    <CityPicker cities={dict?.cities || []} value={f.city || (dict?.cities || []).find(c => c.name === d.city)?.id || ''} need={!d.city && !f.city} onPick={(id, name) => setF({ ...f, city: id, cityName: name })} />
    <label>Услуга<select value={f.service} onChange={e => setF({ ...f, service: e.target.value })}><option value="">—</option>{(dict?.services || []).map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
    <label>Площадь, м²<input type="number" min="1" inputMode="decimal" value={f.area} onChange={e => setF({ ...f, area: e.target.value })} /></label>
    <label>Адрес объекта<input value={f.address} onChange={e => setF({ ...f, address: e.target.value })} placeholder="Город, улица, дом" /></label>
    <button className="ghost" disabled={!changed || busy} onClick={save}>Сохранить в Битрикс</button>
    {msg && <p className="small muted">{msg}</p>}
  </>
}

function Materials({ place, d, portal }) {
  if (!place) return null
  const base = place.url.replace(/index\.html$/, '')
  const bx = bxLink(portal, 'deal', d.id)
  const send = f => { window.open(base + 'files/' + f, '_blank', 'noopener'); if (bx) setTimeout(() => window.open(bx, '_blank', 'noopener'), 300) }
  return <div className="card"><h3>Материалы клиенту</h3>
    <p className="small muted">«Отправить» скачивает файл и открывает карточку клиента в Битриксе — прикрепите его в чат. С личных номеров не пишем.</p>
    {MAT.map(([f, title, sub]) => <div key={f} className="mat"><div><b>{title}</b><div className="small muted">{sub}</div></div>
      <div className="dealbtns"><button className="mini" onClick={() => send(f)}>Отправить</button><a className="btn ghost mini" href={base + 'files/' + f} target="_blank" rel="noreferrer" aria-label="Скачать">↓</a></div></div>)}
  </div>
}

// «В работе» (HEAD 01.12 «почему не можем переместить в выполнение? начали без аванса, смены уже были»): здесь прямо
// написано, чего не хватает и какую кнопку нажать. МОП передаёт в производство с заполненной карточкой, авансом и договором;
// HEAD — и без этого: «Начать без аванса», в ленте Битрикса отметка «начали без аванса — решение HEAD».
const LOST_ST = new Set(['LOSE', 'APOLOGY'])
function WorkPanel({ d, portal, onProd, onFill }) {
  const [p, setP] = useState(null)
  useEffect(() => { api('/bx/projects').then(r => setP(r.projects.find(x => x.id === d.id) || false), () => setP(false)) }, [d.id])
  const inWork = WORK_ON.has(d.stage)
  const head = !!d.fill?.free
  const miss = inWork ? [] : missingFor({ ...d.fill, free: false }, d.stage, 'UC_AV00QK').filter(m => !/^Старт|^Сдача/.test(m))   // старт и сдачу даёт само окно
  const noPay = !(d.pay.received > 0)
  return <div className="card"><h3>В работе</h3>
    {!inWork && !LOST_ST.has(d.stage) && <div className="towork">
      <p className="small">Сделка ещё не в работе — проекта нет у команды во вкладке «Проекты». Переводит кнопка «В производство»: куратор ГИП, старт и сдача — стадия станет «Выполнение проекта», куратор получит сообщение.</p>
      {miss.length > 0 && <div className="lockbox"><b>{head ? 'Не хватает (HEAD может передать и так):' : '🔒 «В производство» откроется, когда есть:'}</b>
        <div>{miss.map(m => <span key={m} className="miss">{m}</span>)}</div>
        {!head && <p className="small muted">Работы начали без аванса? Передать в производство может HEAD — кнопкой «Начать без аванса» в этом шаге.</p>}
        {!head && onFill && <button className="ghost mini" onClick={onFill}>Заполнить карточку</button>}</div>}
      {(head || !miss.length) && <button className="mini" onClick={() => onProd(head && noPay)}>{head && noPay ? 'Начать без аванса' : 'В производство'}</button>}
    </div>}
    {p === null && <Skeleton n={1} />}
    {p === false && inWork && <p className="small muted">Проект пока не виден во вкладке «Проекты».</p>}
    {p && <>
      <div className="kv">
        <div><span className="muted small">Старт</span><b>{p.start ? p.start.split('-').reverse().join('.') : '—'}</b></div>
        <div><span className="muted small">Сдача</span><b>{p.due ? p.due.split('-').reverse().join('.') : 'срок не задан'}</b></div>
        <div><span className="muted small">Осталось</span><b className={p.state === 'late' ? 'left late' : ''}>{leftText(p)}</b></div>
        <div><span className="muted small">Смен</span><b>{String(p.done.shifts).replace('.', ',')}{p.norm.shifts ? ` из ${String(p.norm.shifts).replace('.', ',')}` : ''}</b></div>
      </div>
      {p.people.length ? <p className="small">На объекте: {p.people.join(', ')}</p> : <p className="small muted">Смен за последние дни не отмечено.</p>}
    </>}
    {inWork && <button className="mini ghost" onClick={() => onProd(false)}>ГИП и сроки</button>}
    <p className="small muted">ГИП получает сообщение сам и ставит людей на объект. Дата старта называется клиенту только после подтверждения загрузки (скрипт С23).</p>
  </div>
}

// Название сделки (HEAD 06.11): не пишется руками — собирается из «Объекта» и «Города»: «1237 · ШКОЛА №12 — ШАХТИНСК».
function TitleSheet({ d, onClose, onDone }) {
  const [dict, setDict] = useState(null)
  const [obj, setObj] = useState(d.object || '')
  const [city, setCity] = useState({ id: '', name: d.city || '' })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { api('/bx/dict').then(x => { setDict(x); const c = x.cities.find(c => c.name === d.city); if (c) setCity({ id: c.id, name: c.name }) }, () => setDict({ cities: [] })) }, [])
  const cityId = city.id && city.name !== d.city ? city.id : null
  const ok = obj.trim() && (obj.trim() !== (d.object || '') || cityId)
  const preview = `${d.id} · ${obj.trim().toUpperCase()}${city.name ? ' — ' + cityBase(city.name).toUpperCase() : ''}`
  const send = () => { setBusy(true); api(`/bx/deals/${d.id}/fields`, { method: 'POST', body: { object: obj.trim(), city: cityId } })
    .then(r => onDone(r.bx === 'off' ? 'Сохранено в журнал, в Битрикс не записано.' : 'Название записано в Битрикс.'), e => { setErr(e.message); setBusy(false) }) }
  return <Sheet title="Название сделки" onClose={onClose}>
    <p className="small muted">Название собирается само из объекта и города — так сделку найдёт любой в Битриксе и в папках Диска.</p>
    <label>Объект<input value={obj} onChange={e => setObj(e.target.value)} placeholder="«Школа №12», «Кофейня Daily»" autoFocus /></label>
    {dict ? <CityPicker cities={dict.cities} value={city.id} onPick={(id, name) => setCity({ id, name })} need={!city.name} /> : <Skeleton n={1} />}
    {obj.trim() && <div className="titleprev">Будет: <b>{preview}</b></div>}
    {err && <p className="small" style={{ color: 'var(--hot)' }}>{err}</p>}
    <button disabled={!ok || busy} onClick={send}>{busy ? 'Записываю…' : 'Записать'}</button>
  </Sheet>
}

// Несколько контактов сделки (Ануар, «да» HEAD 03.12): в Битриксе у сделки их бывает несколько — директор, завхоз,
// дизайнер клиента. Основной — сверху (звонок и WhatsApp), остальные — списком; «+ Контакт» добавляет ещё одного в Битрикс.
function MoreContacts({ d, onDone }) {
  const portal = usePortal()
  const more = (d.contacts || []).filter(x => !x.main)
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ name: '', phone: '', post: '' })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  if (d.client?.no_contact) return null
  const ok = f.name.trim() && f.phone.replace(/\D/g, '').length >= 10
  const send = () => { setBusy(true); setErr(''); api(`/bx/deals/${d.id}/contacts`, { method: 'POST', body: { name: f.name.trim(), phone: f.phone.trim(), post: f.post.trim() || null } })
    .then(r => { setOpen(false); setBusy(false); setF({ name: '', phone: '', post: '' })
      onDone(r.found ? 'Такой номер уже был в Битриксе — этот контакт привязан к сделке.' : 'Контакт добавлен в сделку в Битриксе.') }, e => { setErr(e.message); setBusy(false) }) }
  return <div className="morecont">
    {more.length > 0 && <><div className="small muted">Ещё контакты · {more.length}</div>
      {more.map(x => <div key={x.id} className="mcrow">
        <div><b>{x.name}</b>{x.post && <span className="small muted"> · {x.post}</span>}<div className="small muted">{x.phone || 'без телефона'}</div></div>
        {portal && <a className="btn ghost mini" href={bxLink(portal, 'contact', x.id)} target="_blank" rel="noreferrer">Открыть</a>}
      </div>)}</>}
    {!open ? <button className="ghost mini" onClick={() => setOpen(true)}>+ Контакт</button>
      : <div className="dealedit">
        <input value={f.name} onChange={e => setF({ ...f, name: e.target.value })} placeholder="Имя" autoFocus />
        <input value={f.phone} type="tel" inputMode="tel" onChange={e => setF({ ...f, phone: e.target.value })} placeholder="+7 7__ ___ __ __" />
        <input value={f.post} onChange={e => setF({ ...f, post: e.target.value })} placeholder="Кто он: директор, завхоз, дизайнер…" />
        <div className="dealbtns"><button className="mini" disabled={busy || !ok} onClick={send}>{busy ? 'Добавляю…' : 'Добавить в сделку'}</button>
          <button className="ghost mini" onClick={() => { setOpen(false); setErr('') }}>Отмена</button></div></div>}
    {err && <p className="small" style={{ color: 'var(--hot)' }}>{err}</p>}
  </div>
}

// Сделка без «Контакта» (перевели в Битриксе «Сделка» без «Контакт»): телефон берём из лида, контакт создаём одной кнопкой.
function ContactFix({ d, onDone }) {
  const c = d.client || {}
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ name: c.name || '', phone: c.phone || '' })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  if (!c.no_contact) return null
  const send = body => { setBusy(true); setErr(''); api(`/bx/deals/${d.id}/contact`, { method: 'POST', body })
    .then(r => onDone(r.bx === 'off' ? 'Сохранено в журнал, в Битрикс не записано.' : 'Контакт создан и привязан к сделке.'), e => { setErr(e.message); setBusy(false) }) }
  return <div className="warnbox">
    <b>У сделки нет контакта{c.phone_from === 'lead' ? ' — телефон взят из лида' : ''}.</b>
    <p className="small">Без контакта звонок и WhatsApp из сделки не работают, а в договор не попадёт клиент.</p>
    {!open ? <div className="dealbtns wrapbtns">
      <button className="mini" disabled={busy} onClick={() => c.phone ? send({ name: c.name || null, phone: c.phone }) : setOpen(true)}>{busy ? 'Создаю…' : c.phone ? `Создать контакт (${c.phone})` : 'Создать контакт'}</button>
      {c.phone && <button className="ghost mini" onClick={() => setOpen(true)}>Другой номер</button>}</div>
      : <div className="dealedit">
        <input value={f.name} onChange={e => setF({ ...f, name: e.target.value })} placeholder="Имя клиента" />
        <input value={f.phone} type="tel" inputMode="tel" onChange={e => setF({ ...f, phone: e.target.value })} placeholder="+7 7__ ___ __ __" />
        <div className="dealbtns"><button className="mini" disabled={busy || f.phone.replace(/\D/g, '').length < 10} onClick={() => send({ name: f.name.trim() || null, phone: f.phone.trim() })}>Создать контакт</button>
          <button className="ghost mini" onClick={() => setOpen(false)}>Отмена</button></div></div>}
    {err && <p className="small" style={{ color: 'var(--hot)' }}>{err}</p>}
  </div>
}

// Оплаты сделки (HEAD 10.11): журнал приложения — внесённые здесь, из полей «Поступление» и HEAD; ниже — история из полей сделки
// год — только у прошлогодних оплат: «10 нояб.», но «5 дек. 2025»
const pdate = x => { if (!x) return 'без даты'; const t = new Date(x); return t.toLocaleDateString('ru-RU', { day: 'numeric', month: 'short', ...(t.getFullYear() !== new Date().getFullYear() && { year: 'numeric' }) }) }
// slot — оплата из поля «Поступление N» сделки без даты (так вносили до 10.11): «Дата и чек» заменяет её оплатой с датой и чеком
export function Payments({ pay, onDate }) {
  const rows = [...(pay.items || []), ...(pay.history || []).map(h => ({ ...h, hist: true, op_date: h.date }))]
  if (!rows.length) return <p className="small muted">Оплат по сделке ещё нет.</p>
  return <div className="paylist">{rows.map((x, i) => <div key={x.id || 'h' + i} className="row" style={x.status === 'cancelled' ? { opacity: .45, textDecoration: 'line-through' } : null}>
    <div><b>{money(x.amount)}</b> <span className="small muted">{x.hist ? 'из поля сделки' : x.account_title}</span>
      <div className="small muted">{[x.slot ? 'без даты' : pdate(x.op_date), !x.hist && (x.source === 'bitrix' ? 'из поля «Поступление»' : x.author), x.status === 'cancelled' && 'отменено HEAD'].filter(Boolean).join(' · ')}
        {x.receipt_url ? <> · <a href={x.receipt_url} target="_blank" rel="noreferrer">чек</a></> : x.source === 'app' && ' · без чека'}</div></div>
    {x.on_check && <span className="tag draft">на сверке</span>}
    {x.slot && onDate && <button className="mini" onClick={() => onDate(x)}>Дата и чек</button>}
  </div>)}</div>
}

// «Внести оплату»: сумма, дата (сегодня), счёт, фото чека (наличными — по желанию). Нет сети — запись ждёт на телефоне и уходит сама.
// Оплата до 01.11.2026 (нашли задним числом) — в счёт «История»: долг сделки уменьшает, в деньги ноября не входит.
const START = '2026-11-01'
// slot — «Дата и чек» к оплате из поля «Поступление N» без даты: сумма уже стоит, оплата заменит поле, двойного счёта нет.
export function PaySheet({ d, slot, onClose, onDone }) {
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Almaty' })
  const accounts = d.pay.accounts || []
  // счёт выбирают сами, без подстановки (HEAD 11.11: два ИП — Яковлев и Артамонов, ошибка в счёте = ошибка в налогах)
  const [v, set] = useState({ amount: slot ? String(Math.round(slot.amount)) : '', op_date: today, account: '', note: '', receipt: '', cash: false })
  const fits = (a, day) => !a.valid_until || day <= a.valid_until   // «ИП Артамонов» — только оплаты по 31.12.2026
  const accs = accounts.filter(a => fits(a, v.op_date))
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const hist = !!v.op_date && v.op_date < START
  const cash = hist ? v.cash : v.account === 'cash'   // наличными — фото расписки по желанию (HEAD 10.11)
  const undated = slot ? [] : [...(d.pay.items || []), ...(d.pay.history || [])].filter(x => x.slot)
  const send = async () => {
    const path = `/bx/deals/${d.id}/payment`
    const body = { client_uid: uuid(), amount: +v.amount, op_date: v.op_date, account: hist ? 'hist' : v.account, note: v.note.trim() || null, receipt: v.receipt || null,
      ...(slot && { slot: slot.slot }), ...(hist && cash && { cash: true }) }
    setBusy(true); setErr('')
    try {
      await api(path, { method: 'POST', body })
      onDone(slot ? 'Дата и чек сохранены: оплата заменила поле сделки, HEAD сверит.' : d.pay.count_unchecked ? 'Оплата внесена: «Поступило» обновлено, HEAD сверит чек.' : 'Оплата внесена: войдёт в «Поступило» после сверки HEAD.')
    } catch (e) {
      if (!e.status || e.status >= 500) { await enqueue(path, body); onDone('Нет связи с сервером: оплата сохранена на телефоне и уйдёт сама.') }
      else setErr(e.message)
    } finally { setBusy(false) }
  }
  return <Sheet title={slot ? 'Дата и чек к оплате' : 'Внести оплату'} onClose={onClose}>
    <div className="dealedit">
      {slot && <p className="small muted">Оплата {money(slot.amount)} из поля «Поступление {slot.slot}» без даты. Укажите дату и фото чека: она заменит поле, двойного счёта не будет.</p>}
      {!!undated.length && <p className="small why">В сделке есть оплата без даты: {undated.map(x => money(x.amount)).join(', ')}. Если вносите её, закройте это окно и нажмите «Дата и чек» у неё в списке, иначе она задвоится.</p>}
      <input inputMode="numeric" value={v.amount} onChange={e => set({ ...v, amount: e.target.value.replace(/\D/g, '') })} placeholder="Сумма, ₸" />
      <label className="small muted">Дата оплаты <input type="date" value={v.op_date} min="2025-01-01" max={today} onChange={e => { const day = e.target.value; set({ ...v, op_date: day, account: accounts.some(a => a.code === v.account && fits(a, day)) ? v.account : '' }) }} /></label>
      {hist ? <>
        <p className="small why">Оплата до ноября уйдёт в «Историю»: долг сделки уменьшит, в деньги ноября не войдёт.</p>
        <div className="chips"><button className={v.cash ? 'on' : ''} onClick={() => set({ ...v, cash: !v.cash })}>Наличные</button></div>
      </> : <>
        <div className="chips">{accs.map(a => <button key={a.code} className={v.account === a.code ? 'on' : ''} onClick={() => set({ ...v, account: a.code })}>{a.title}</button>)}</div>
        {!v.account && <p className="small muted">Выберите счёт, куда пришли деньги.</p>}
      </>}
      <input value={v.note} onChange={e => set({ ...v, note: e.target.value })} placeholder="Комментарий, например «аванс 50%»" />
      <Receipt value={v.receipt} need={!cash} pick={async f => set({ ...v, receipt: await shrink(f) })} />
      {cash && !v.receipt && <p className="small muted">Наличные: добавьте фото расписки, если она есть. Без фото HEAD сверит сам.</p>}
      {err && <p className="small why">{err}</p>}
      <div className="dealbtns"><button disabled={busy || !(+v.amount > 0) || !(v.receipt || cash) || !v.op_date || !(hist || v.account)} onClick={send}>{busy ? 'Отправляю…' : `${slot ? 'Сохранить' : 'Внести'} ${+v.amount > 0 ? money(+v.amount) : ''}`}</button>
        <button className="ghost" onClick={onClose}>Отмена</button></div>
    </div>
  </Sheet>
}

// Боковой блок сделки на компьютере (HEAD 26.11): основные показатели одним столбиком и подсказки. Показатели шапки (сумма, площадь,
// услуга, город) на компьютере живут только здесь — в шапке они скрыты, чтобы не повторяться. Подсказки: сейчас — по данным сделки;
// d.hints — место под подсказки ботов-аналитиков переписки и звонков ([{text, at, from}] в /bx/deals/{id}/full, пока сервер их не отдаёт).
const DAY = 86400000
const daysAgo = at => at ? Math.max(0, Math.floor((Date.now() - new Date(at).getTime()) / DAY)) : null
const daysTxt = n => n === null ? '—' : n === 0 ? 'сегодня' : n + ' ' + (n % 10 === 1 && n % 100 !== 11 ? 'день' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20) ? 'дня' : 'дней')
function sideHints(d, calc, inStage, touch) {
  const out = [], early = !WORK_ON.has(d.stage) && d.stage !== 'LOSE'
  if (early && !calc && !d.kp_agreed) out.push('Нет расчёта — посчитайте в «Расчёт и КП», чтобы назвать клиенту цену и срок.')
  if (early && touch !== null && touch >= 3) out.push(`Клиент без касания ${daysTxt(touch)} — позвоните или напишите, договоритесь о следующем шаге.`)
  if (early && inStage !== null && inStage >= 7) out.push(`Сделка ${daysTxt(inStage)} на стадии «${d.stage_name}» — уточните, что мешает двигаться дальше.`)
  if (d.pay.debt > 0 && (d.pay.received > 0 || WORK_ON.has(d.stage))) out.push(`Долг ${money(d.pay.debt)} — напомните об оплате, скрипт в шаге «Оплата».`)
  if (calc && !d.kp_agreed && KP_ON.has(d.stage)) out.push('Когда клиент согласится с КП — нажмите «Клиент согласовал КП», сумма закрепится.')
  return out
}
function DealSide({ d, calc, openProject }) {
  const sold = d.kp_agreed ? '✓' : calc ? '' : '≈'
  const inStage = daysAgo(d.history?.[0]?.at)
  const touch = daysAgo(d.feed?.[0]?.at)
  const term = calc?.out?.norm?.client || d.norm?.term
  const rules = sideHints(d, calc, inStage, touch)
  const bots = Array.isArray(d.hints) ? d.hints : []
  const row = (k, v, cls = 'n') => <div className={'srow' + (cls ? ' ' + cls : '')}><span className="muted small">{k}</span><b>{v}</b></div>
  return <aside className="dealside">
    <div className="card">
      <h3>Показатели</h3>
      {row('Сумма', <>{sold && <em title={sold === '✓' ? 'согласовано клиентом' : 'ориентир'}>{sold}</em>} {money(d.sum)}</>)}
      {row('Поступило', money(d.pay.received))}
      {row(d.pay.lost ? 'Упущено' : 'Долг', money(d.pay.lost || d.pay.debt), (d.pay.debt > 0 && d.pay.received > 0) ? 'n warn' : 'n')}
      {calc && row('Аванс по расчёту', money(calc.out.pay.prepay))}
      {row('Площадь', d.area ? d.area + ' м²' : '—')}
      {row('Услуга', d.service || '—', ' ')}
      {row('Город', d.city || '—')}
      {row('Срок работ', term ? term + ' раб. дн.' : '—')}
      {row('На стадии', daysTxt(inStage))}
      {row('Последнее касание', touch === null ? '—' : touch === 0 ? 'сегодня' : daysTxt(touch) + ' назад', touch >= 3 && !WORK_ON.has(d.stage) ? 'n warn' : 'n')}
    </div>
    <DealProject d={d} openProject={openProject} />
    <div className="card hints">
      <h3>Подсказки</h3>
      {rules.map((t, i) => <p key={i} className="small">{t}</p>)}
      {!rules.length && !bots.length && <p className="small muted">По данным сделки всё в порядке.</p>}
      {bots.map((h, i) => <p key={'b' + i} className="small bot">{h.text}{(h.reason || h.at) && <span className="muted"><br />{[h.reason, h.at && 'клиент писал ' + new Date(h.at).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })].filter(Boolean).join(' · ')}</span>}</p>)}
      {!bots.length && <div className="botslot small muted">Здесь будут подсказки по переписке и звонкам: что клиент спросил, что мы обещали, риск отказа. Их пришлют боты-аналитики — по утрам.</div>}
    </div>
  </aside>
}

// Блок «Проект» (HEAD 30.11 «где тут вся информация: ГИП, продакшн… почему карточка урезанная»): кто ведёт объект, кто на нём,
// дизайнер, сроки, сдача и продакшн — то же, что в карточке проекта, коротко. До производства блока нет.
const dmy = s => s ? s.slice(8, 10) + '.' + s.slice(5, 7) + '.' + s.slice(0, 4) : ''
export function DealProject({ d, openProject }) {
  const [x, setX] = useState(null)
  useEffect(() => { api(`/bx/deals/${d.id}/project`).then(setX, () => setX(null)) }, [d])   // каждая перезагрузка карточки — свежий проект
  if (!x || (!x.exists && !WORK_ON.has(d.stage))) return null
  const row = (k, v, cls = '') => <div className={'srow' + (cls ? ' ' + cls : '')}><span className="muted small">{k}</span><b>{v}</b></div>
  const pr = x.prod || {}
  const media = [pr.photo && pr.photo + ' фото', pr.video && pr.video + ' видео', pr.reels && pr.reels + ' рилс'].filter(Boolean).join(' · ')
  const des = (x.designers || []).map(t => t.name + (x.designers.length > 1 ? ' ' + Math.round(t.share * 100) + '%' : '')).join(', ')
  return <div className="card dealproj">
    <div className="panelhead"><h3>Проект</h3>{openProject && x.exists && <button className="ghost mini" onClick={() => openProject(d.id)}>Открыть проект</button>}</div>
    {!x.exists && <p className="small muted">Проекта в приложении ещё нет: МОП жмёт «В производство» — там куратор ГИП, старт и сдача.</p>}
    {x.exists && <>
      {row('Куратор ГИП', x.gip ? x.gip + (x.gip2 ? ', ' + x.gip2 : '') : 'не назначен', x.gip ? '' : 'warn')}
      {!x.gip && <DealGipPick dealId={d.id} onSaved={() => api(`/bx/deals/${d.id}/project`).then(setX, () => {})} />}
      {row('На объекте', (x.crew || []).map(c => c.name).join(', ') || 'никого')}
      {row('Дизайнер', des || '—')}
      {row('Старт · сдача', x.start || x.end ? [dmy(x.start) || '—', dmy(x.end) || '—'].join(' → ') : '—')}
      {row('Смены', x.shifts ? x.shifts + (x.last_shift ? ' · последняя ' + dmy(x.last_shift) : '') : 'ещё не было')}
      {row('Работы сданы', x.done_on ? dmy(x.done_on) : 'нет')}
      {row('Продакшн', media || (x.wait?.waiting ? 'ждём от куратора ГИП' : 'нет фото и видео'), media ? '' : 'warn')}
      {x.wait?.late && <div className="prodlate"><b>Ждём продакшн от {x.wait.gip || 'куратора ГИП'}</b>
        <span className="small">{Math.floor(x.wait.hours)} ч после сдачи{x.wait.frozen ? ' · начисления за его смены на объекте заморожены' : ''}. Закрыть сделку это не мешает.</span></div>}
      {x.thumbs?.length > 0 && <div className="projthumbs">{x.thumbs.map(u => <img key={u} src={u} alt="" loading="lazy" />)}</div>}
      {!media && !x.wait?.late && WORK_ON.has(d.stage) && <p className="small muted">За продакшн отвечает куратор ГИП: загрузить может любой из бригады, куратор подтверждает. Закрыть сделку это не мешает.</p>}
    </>}
  </div>
}

// Данные сделки для блока «Расчёт · КП · Документы · Скрипты» — общие для карточки сделки и меню «Расчёт и документы» (HEAD 30.11)
function toolsData(d, calc, tm, saved) {
  let anketa = ''
  try { anketa = localStorage.getItem(anketaKey(d.id)) || '' } catch { /* без памяти */ }
  // HEAD 30.11: договор и счёт — от итога с клиентом, если он закреплён; иначе от расчёта
  const agreedSum = d?.kp_agreed?.total, advPct = calc?.out.pay?.prepay_pct
  const ds = calc || anketa || agreedSum ? { ...(calc ? { total: calc.out.total, area: +calc.in.area || 0, prepay: calc.out.pay?.prepay, adv: advPct, days: calc.out.norm?.client } : {}),
    ...(agreedSum ? { total: agreedSum, prepay: advPct ? Math.round(agreedSum * advPct / 100) : undefined } : {}), anketa } : null
  const onCalc = (m, reply) => {   // «Записать в сделку» из блока: сервер пересчитывает по «Значениям» и пишет в Битрикс
    if (d.kp_agreed) return reply(false, `КП согласовано клиентом на ${money(d.kp_agreed.total)}. Новую цену — после «Снять согласование» в шаге «КП».`)
    if (!TAB_SVC[m.state.tab]) return reply(false, 'Картины пока считаются здесь только для клиента: в сделку их запишем после обновления калькулятора картин.')
    api(`/bx/deals/${d.id}/price/save`, { method: 'POST', body: priceIn(m.state, tm) }).then(x => {
      const got = x.calc?.total || 0, diff = Math.round(got) !== Math.round(m.total)
      const text = (x.bx === 'off' ? 'Расчёт сохранён, в Битрикс не записан (ключ записи не задан).' : `Записано в сделку: ${money(got)}, площадь, смены и срок.`)
        + (diff ? ` Внимание: блок показал ${money(m.total)}, по «Значениям» на сервере — ${money(got)}; записано ${money(got)}. Скажите HEAD.` : '')
      reply(true, text); saved(text)
    }, e => reply(false, 'Не записалось: ' + e.message))
  }
  return { ds, onCalc }
}

const TeamBar = ({ tm, setTeam }) => <div className="calcteam"><span className="small muted">Для нормы смен:</span>
  <button className={'mini' + (tm.outdoor ? '' : ' ghost')} onClick={() => setTeam({ ...tm, outdoor: !tm.outdoor })}>Улица</button>
  <button className={'mini' + (tm.surface ? '' : ' ghost')} onClick={() => setTeam({ ...tm, surface: !tm.surface })}>Сложная поверхность</button></div>

// Меню «Расчёт и документы» (HEAD 30.11 «сделать это полноценным блоком»): выбрали сделку — блок открывается окном с её данными
// прямо здесь, без перехода в карточку; вкладки разделов — сверху в самом блоке
export function DealToolsWin({ id, place, view, close, openDeal }) {
  const [d, setD] = useState(null)
  const [calc, setCalc] = useState(undefined)
  const [team, setTeam] = useState(null)
  const [err, setErr] = useState('')
  const load = () => api(`/bx/deals/${id}/full?fresh=1`).then(setD, e => setErr(e.message))
  const loadCalc = () => api(`/bx/deals/${id}/calc`).then(c => setCalc(c && c.out ? c : null), () => setCalc(null))
  useEffect(() => { load(); loadCalc() }, [id])
  if (err) return <div className="toolsov"><div className="toolsbar"><button className="ghost mini" onClick={close}>← Назад</button><span className="muted">{err}</span></div></div>
  if (!d || calc === undefined) return <div className="toolsov"><div className="toolsbar"><button className="ghost mini" onClick={close}>← Назад</button><span className="muted small">Загружаю сделку № {id}…</span></div></div>
  const tm = team || { outdoor: !!calc?.in?.outdoor, surface: !!calc?.in?.surface }
  const { ds, onCalc } = toolsData(d, calc, tm, () => { loadCalc(); load() })
  const miss = [...new Set([...lockFor(d.fill, LOCK_KP), ...lockFor(d.fill, LOCK_DOCS)])]   // замок шагов карточки — здесь подсказкой
  return <Tools place={place} dealId={d.id} title={`№ ${d.id} · ${cleanTitle(d.title, d.id)}`} view={view} calc={calcState(d, calc)} kp={calc?.kp} ds={ds}
    onDoc={() => load()} onCalc={onCalc} close={close} back="← Без сделки"
    bar={<><TeamBar tm={tm} setTeam={setTeam} />
      {miss.length > 0 && <span className="small muted tdmiss">Для КП и договора в карточке не хватает: {miss.join(', ')}</span>}
      <button className="ghost mini" onClick={() => openDeal(d.id)}>Открыть сделку ›</button></>} />
}

export function DealCard({ id, back, place, openTools, openProject }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  const [stages, setStages] = useState([])
  const [calc, setCalc] = useState(undefined)
  const [panel, setPanel] = useState(openTools && openTools !== 'calc' ? openTools : null)
  const [moreActs, setMoreActs] = useState(false)
  const [sheet, setSheet] = useState(null)   // {kind: call|stage|note|say, ...}
  // из меню «Расчёт» (HEAD 28.11): «Расчёт» — сразу окном; «КП» и «Договор» — шагом карточки, там замок «что заполнить»
  const [tools, setTools] = useState(openTools === 'calc' ? 'calc' : null)   // блок «Расчёт и КП» окном: 'calc' | 'kp' | 'docs'
  const [team, setTeam] = useState(null)     // для нормы смен: улица, сложная поверхность
  const [msg, setMsg] = useState('')
  const portal = usePortal()
  const wide = useWide()
  const [answer, setAnswer] = useState(() => takeReply('deal', id) ? 1 : 0)   // из «Сегодня» — сразу готовый ответ клиенту (HEAD 30.11)
  const load = fresh => api(`/bx/deals/${id}/full${fresh ? '?fresh=1' : ''}`).then(setD, e => setErr(e.message))
  const loadCalc = () => api(`/bx/deals/${id}/calc`).then(c => setCalc(c && c.out ? c : null), () => setCalc(null))
  useEffect(() => { load(false); loadCalc(); api('/bx/stages').then(setStages, () => {}) }, [id])
  const said = t => { setSheet(null); setMsg(t); load(true); setTimeout(() => setMsg(''), 5000) }
  if (err) return <div className="card"><a onClick={back}>← назад</a><p className="muted">{err}</p></div>
  if (!d || calc === undefined) return <Skeleton n={3} />
  const c = d.client || {}
  const st = steps(d, calc)
  const nextI = st.findIndex(x => !x[1])
  const cur = panel || (nextI >= 0 ? st[nextI][0] : 'work')
  const name = k => STEPS.find(s => s[0] === k)?.[1] || 'История'
  const NEXT = { client: 'Заполнить и позвонить', calc: 'Посчитать цену и срок', kp: 'Собрать КП', docs: 'Договор и счёт', pay: 'Оплата', work: 'Проект',
    close: 'Закрыть сделку ↓' }
  // МОП 03.12 (1709): «нажимаю „На закрытие“ — ничего не происходит» — кнопка «Следующий шаг» только открывала шаг.
  // Теперь ведёт к главной кнопке шага «Закрытие» (или к замку с тем, чего не хватает) и подсвечивает её.
  const goStep = k => { setPanel(k)
    if (k === 'close') setTimeout(() => { const el = document.querySelector('.closepanel .closego, .closepanel .lockbox') || document.querySelector('.closepanel')
      if (!el) return; el.scrollIntoView({ behavior: 'smooth', block: 'center' }); el.classList.add('flash'); setTimeout(() => el.classList.remove('flash'), 1800) }, 80) }
  const say = () => setAnswer(n => n + 1)   // «Что ответить» наверх карточки (30.11: вместо окна скриптов)
  const algo = PANEL_ALGO[cur] || ['01']
  const codes = [...new Set(algo.flatMap(n => STEP_SCR[n] || []))]
  const kpItem = calc?.kp
  const lockKP = lockFor(d.fill, LOCK_KP), lockDocs = lockFor(d.fill, LOCK_DOCS)
  const fillIt = () => setSheet({ kind: 'fill' })
  const onDoc = x => { load(true); if (x?.held?.length) { setMsg('Файл в сделке, но стадия не сменилась — не хватает: ' + x.held.join(', ')); setTimeout(() => setMsg(''), 8000) } }
  const tm = team || { outdoor: !!calc?.in?.outdoor, surface: !!calc?.in?.surface }
  const { ds, onCalc } = toolsData(d, calc, tm, text => { loadCalc(); load(true); setMsg(text); setTimeout(() => setMsg(''), 8000) })
  const titleH = <h2>№ {d.id} · {cleanTitle(d.title, d.id)} <button className="pencil" aria-label="Изменить название" onClick={() => setSheet({ kind: 'title' })}>✎</button></h2>
  // «Закрыть неуспешно» — в шапке, на первом экране (HEAD 30.11 «как тут закрыть сделку? это то, что Ануар спрашивал»)
  const canLose = d.stage !== 'WON' && !isLost(d, stages)
  // HEAD 01.12: у сделки с авансом или в работе красная кнопка в шапке пугает — она уходит в «Ещё действия»
  const paidOrWork = d.pay.received > 0 || WORK_ON.has(d.stage)
  const lose = (code, said) => setSheet({ kind: 'lose', code: typeof code === 'string' ? code : '', said: typeof said === 'string' ? said : '' })
  // МОП сделки — тегом в шапке; HEAD меняет прямо по нему (HEAD 01.12 «как мне МОП поменять?»), в «Ещё действия» — тоже
  const tags = <div className="dealtags"><span className="tag">{d.stage_name}</span>
    {d.can_manager ? <button className="tag mgrtag" title="Сменить МОП" onClick={() => setSheet({ kind: 'manager' })}>{d.manager || 'МОП не назначен'} ✎</button>
      : d.manager && <span className="tag">{d.manager}</span>}
    {canLose && !paidOrWork && <button className="ghost mini losebtn" onClick={lose}>Закрыть неуспешно</button>}</div>
  return <>
    {/* компьютер (HEAD 28.11 «красиво на весь экран»): шапка во всю ширину — название, стадия, сумма и два главных действия;
        под ней три колонки: шаги | шаг и лента | показатели и подсказки. Телефон — как был. */}
    {wide && <div className="dealtop">
      <div className="dtl"><a className="back" onClick={back}>← к сделкам</a>{titleH}{tags}</div>
      <div className="dtsum"><span className="muted small">{d.kp_agreed ? 'согласовано клиентом' : 'сумма сделки'}</span><b>{d.kp_agreed ? '✓ ' : d.sum ? '≈ ' : ''}{money(d.sum)}</b></div>
      <div className="dealbtns"><button onClick={() => setTools('calc')}>Расчёт и КП</button><button className="ghost" onClick={say}>Ответить клиенту</button></div>
    </div>}
    <div className="hero">
      {!wide && <><a className="back" onClick={back}>← к сделкам</a>{titleH}{tags}</>}
      <DealPath dealId={d.id} stage={d.stage} reload={d} noteOnly />
      <div className="kv">
        <div><span className="muted small">Сумма</span><b>{money(d.sum)}</b></div>
        <div><span className="muted small">Площадь</span><b>{d.area ? d.area + ' м²' : '—'}</b></div>
        <div><span className="muted small">Услуга</span><b>{d.service || '—'}</b></div>
        <div><span className="muted small">Город</span><b>{d.city || '—'}</b></div>
      </div>
      <Contact phone={c.phone} name={[c.name, d.contact && d.contact !== c.name ? d.contact : ''].filter(Boolean).join(' · ')} entity="deal" id={d.id} />
      <ContactFix key={d.modified} d={d} onDone={said} />
      <MoreContacts key={'mc' + d.modified} d={d} onDone={said} />
      {answer > 0 && <ReplyBox entity="deal" id={d.id} focus={answer} onClose={() => setAnswer(0)} onLose={canLose ? lose : null} scripts={{ codes, algoStep: algo[0], ctx: scriptCtx(d, calc) }} />}
      {wide && <div className="small muted stepscap">Шаги сделки</div>}
      <div className="steps">{st.map(([k, ok, skip], i) => <div key={k} className={(skip ? 'done skip' : ok ? 'done' : i === nextI ? 'next' : '') + (cur === k ? ' cur' : '')}
        title={skip ? 'Стадия в Битриксе уже дальше, в приложении не заполнено' : undefined} onClick={() => setPanel(k)}><i />{name(k)}</div>)}</div>
      <FillBar fill={d.fill} onOpen={() => setSheet({ kind: 'fill' })} />
      <div className="nextstep">{nextI >= 0 ? <><div><span className="small muted">Следующий шаг</span><b>{name(st[nextI][0])}</b></div>
        <button className="mini" onClick={() => goStep(st[nextI][0])}>{NEXT[st[nextI][0]]}</button></>
        : <div><b>Все шаги пройдены</b><span className="small muted">{d.stage === 'WON' ? 'сделка закрыта · оплата получена' : 'проект в работе'}</span></div>}</div>
      {/* HEAD 14.11 «максимально удобно и понятно»: на виду — три частых действия, редкие — под «Ещё действия» */}
      <div className="dealbtns wrapbtns">
        <button className="ghost" onClick={() => setSheet({ kind: 'call' })}>Итог звонка</button>
        <button className="ghost" onClick={() => setSheet({ kind: 'wait' })}>Жду ответа</button>
        {!wide && <button className="ghost" onClick={say}>Ответить клиенту</button>}
        <button className={'ghost morebtn' + (moreActs ? ' on' : '')} aria-expanded={moreActs} onClick={() => setMoreActs(!moreActs)}>Ещё действия {moreActs ? '▴' : '▾'}</button>
      </div>
      {moreActs && <div className="dealbtns wrapbtns moreacts">
        <button className="ghost" onClick={() => setSheet({ kind: 'fill' })}>Заполнить карточку</button>
        <button className="ghost" onClick={() => setSheet({ kind: 'client' })}>Клиент и реквизиты</button>
        <button className="ghost" onClick={() => setSheet({ kind: 'measure' })}>Замер</button>
        <button className="ghost" onClick={() => setSheet({ kind: 'note' })}>Заметка</button>
        <button className="ghost" onClick={() => setSheet({ kind: 'stage' })}>Стадия</button>
        {d.can_manager && <button className="ghost" onClick={() => setSheet({ kind: 'manager' })}>МОП сделки</button>}
        <button className={'ghost' + (cur === 'hist' ? ' on' : '')} onClick={() => setPanel('hist')}>История</button>
        {canLose && paidOrWork && <button className="ghost" onClick={lose}>Закрыть неуспешно</button>}
      </div>}
    </div>
    {wide ? <DealSide d={d} calc={calc} openProject={openProject} /> : <DealProject d={d} openProject={openProject} />}
    {msg && <div className="toast">{msg}</div>}
    {tools && <Tools place={place} dealId={d.id} title={`№ ${d.id} · ${cleanTitle(d.title, d.id)}`} view={tools} calc={calcState(d, calc)} kp={kpItem} ds={ds}
      onDoc={onDoc} onCalc={onCalc} close={() => { setTools(null); load(true); loadCalc() }} bar={<TeamBar tm={tm} setTeam={setTeam} />} />}
    <FromTalks entity="deal" id={d.id} onChange={() => load(true)} />
    <DealDesign dealId={d.id} />

    {cur === 'client' && <div className="card">
      <div className="panelhead"><h3>Клиент</h3><button className="ghost mini" onClick={say}>Что ответить</button></div>
      <div className="hint"><div><b>Шаг 1–3.</b> Ответить в течение 30 минут, узнать помещение, город, площадь и фото стены; назвать ориентир по лестнице цены; договориться о следующем касании.</div></div>
      <Qualify key={d.modified} d={d} onDone={() => load(true)} />
      <button className="ghost clientbtn" onClick={() => setSheet({ kind: 'client' })}>Клиент и реквизиты: {c.type || 'Физлицо'}{c.name ? ' · ' + c.name : ''}</button>
      {/* замер на объекте (HEAD 18.12): размеры по стенам, фото, поверхность, пожелания — видят дизайнер и бригада */}
      <MeasureBox key={'ms' + d.modified} d={d} onSaved={said} />
    </div>}
    {cur === 'client' && <CatalogSend d={d} portal={portal} />}
    {cur === 'calc' && <CalcSum d={d} saved={calc} open={setTools} onDone={said} />}
    {cur === 'kp' && <>
      <div className="card">
        <div className="panelhead"><h3>Коммерческое предложение</h3><button className="ghost mini" onClick={say}>Что ответить</button></div>
        {calc ? <p className="small muted">Позиция из расчёта ({money(calc.out.total)}) уже в КП, клиент и сделка подставлены. Проверьте, скачайте PDF — файл ляжет в сделку Битрикса, стадия сменится на «Отправка КП».</p>
          : <p className="small why">Сначала сделайте расчёт — тогда КП соберётся без ввода цифр. <a onClick={() => setPanel('calc')}>К расчёту</a></p>}
        {lockKP.length ? <Locked what="КП" miss={lockKP} onFill={fillIt} onCalc={() => setPanel('calc')} />
          : <div className="dealbtns wrapbtns"><button onClick={() => setTools('kp')}>Собрать КП в «Расчёт и КП»</button></div>}
        <KpAgree d={d} saved={calc} onDone={said} />
      </div>
      <Materials place={place} d={d} portal={portal} />
    </>}
    {cur === 'docs' && <>
      <div className="card">
        <div className="panelhead"><h3>Договор, счёт, акт</h3><button className="ghost mini" onClick={say}>Что ответить</button></div>
        <DocsVia id={d.id} onSaved={() => load(true)} />
        {d.no_docs ? <p className="small">Без ИП и документов: договор, счёт, АВР и реквизиты не нужны. Для закрытия — оплата с фото чека (шаг «Оплата») и Продакшн.</p> : <>
        <p className="small muted">{calc ? `Сумма ${money(calc.out.total)} и аванс ${money(calc.out.pay.prepay)} — из расчёта; ` : ''}клиент и реквизиты — из карточки клиента. Скачанный файл ложится в сделку, стадия — «Отправка счёта/договора».</p>
        <button className="ghost mini" onClick={() => setSheet({ kind: 'client' })}>{d.requisites?.cbin || c.type === 'Физлицо' ? 'Клиент и реквизиты' : 'Внести реквизиты клиента'}</button>
        {lockDocs.length ? <Locked what="Договор и счёт" miss={lockDocs} onFill={fillIt} onCalc={() => setPanel('calc')} />
          : <div className="dealbtns wrapbtns"><button onClick={() => setTools('docs')}>Договор, счёт, акт в «Расчёт и КП»</button></div>}</>}
      </div>
      {!d.no_docs && <DocsBox d={d} onDone={(r, t) => said(t)} />}
      {d.files.some(f => !DOC_FIELDS.includes(f.title)) && <div className="card"><h3>Другие файлы сделки</h3>
        {d.files.filter(f => !DOC_FIELDS.includes(f.title)).map((f, i) => <div key={i} className="row"><span>{f.title}</span>{f.url ? <a href={f.url} target="_blank" rel="noreferrer">открыть</a> : <span className="muted small">в Битриксе</span>}</div>)}</div>}
    </>}
    {cur === 'pay' && <>
      <div className="card"><h3>Оплата</h3>
        <div className="kv">
          <div><span className="muted small">Поступило</span><b>{money(d.pay.received)}</b></div>
          <div><span className="muted small">{d.pay.lost ? 'Упущено' : 'Долг'}</span><b>{money(d.pay.lost || d.pay.debt)}</b></div>
          {calc && <div><span className="muted small">Аванс по расчёту</span><b>{money(calc.out.pay.prepay)}</b></div>}
          {d.pay.next && <div><span className="muted small">Ближайший платёж</span><b>{d.pay.next.slice(0, 10)}</b></div>}
        </div>
        {d.pay.on_check > 0 && <p className="small why">На сверке у HEAD: {money(d.pay.on_check)}{d.pay.count_unchecked ? ' (уже в «Поступило»)' : ' (войдёт в «Поступило» после ✓ HEAD)'}.</p>}
        <Payments pay={d.pay} onDate={x => setSheet({ kind: 'pay', slot: x })} />
        <SumLine d={d} />
        <KpAgree d={d} saved={calc} onDone={said} />
        <p className="small muted">Оплату вносите здесь, с фото чека: чек ляжет в папку сделки «Приходы чеки», HEAD сверит, «Поступило» и «Долг» в Битриксе приложение запишет само. Когда аванс пришёл и договор подписан — «В производство»: стадия, ГИП и сроки одной кнопкой.</p>
        <div className="dealbtns wrapbtns">
          <button className="mini" onClick={() => setSheet({ kind: 'pay' })}>+ Внести оплату</button>
          {/* «В производство» — только когда аванс уже пришёл (HEAD 14.11: без лишних кнопок раньше времени); эстафета HEAD 26.11:
              одна кнопка вместо «Перевести в работу» и «Передать куратору ГИП» */}
          {(d.pay.received > 0 || d.pay.on_check > 0) && !WORK_ON.has(d.stage) &&
            <button className="mini" onClick={() => setSheet({ kind: 'prod' })}>В производство</button>}
          <button className="ghost mini" onClick={say}>Что ответить</button>
        </div>
      </div>
      {!d.no_docs && <DocsBox d={d} onDone={(r, t) => said(t)} />}
      <SalesSpend dealId={d.id} />
    </>}
    {cur === 'work' && <WorkPanel d={d} portal={portal} onProd={na => setSheet({ kind: 'prod', noAdvance: !!na })} onFill={fillIt} />}
    {cur === 'close' && <><ClosePanel d={d} onDone={said} onDocs={() => setPanel('docs')} />
      {/* HEAD 30.11 (Анна: «у других завершённых объектов нет этой функции»): итог с клиентом — и здесь, без перехода в «Расчёт» */}
      {d.stage !== 'WON' && <div className="card"><h3>Сумма сделки</h3><SumLine d={d} /><KpAgree d={d} saved={calc} onDone={said} /></div>}</>}
    {!answer && cur !== 'hist' && <ReplyBox entity="deal" id={d.id} scripts={{ codes, algoStep: algo[0], ctx: scriptCtx(d, calc) }} />}
    {wide && cur !== 'hist' && <Feed items={d.feed} title="Лента: звонки и переписка" limit={6} more={() => setPanel('hist')} />}
    {cur === 'hist' && <>
      {d.comments && <div className="card"><h3>Комментарий сделки</h3><p className="small">{strip(d.comments)}</p></div>}
      <Feed items={d.feed} />
      {!!d.history.length && <div className="card"><h3>Стадии</h3>
        {d.history.map((h, i) => <div key={i} className="row"><span>{h.stage}</span><span className="muted small">{dt(h.at)}</span></div>)}</div>}
      <SalesSpend dealId={d.id} />
    </>}

    {sheet?.kind === 'call' && <Sheet title="Итог звонка" onClose={() => setSheet(null)}><CallOutcome path={`/bx/deals/${id}`} auto done={() => said('Итог звонка записан.')} /></Sheet>}
    {sheet?.kind === 'title' && <TitleSheet d={d} onClose={() => setSheet(null)} onDone={said} />}
    {sheet?.kind === 'wait' && <WaitSheet api={api} path={`/bx/deals/${id}`} onClose={() => setSheet(null)} onDone={said} />}
    {sheet?.kind === 'manager' && <ManagerSheet d={d} onClose={() => setSheet(null)} onDone={said} />}
    {sheet?.kind === 'lose' && <StageSheet lose code0={sheet.code} said={sheet.said} d={d} stages={stages} onClose={() => setSheet(null)} onDone={said} onFill={() => setSheet({ kind: 'fill' })} />}
    {sheet?.kind === 'stage' && <StageSheet d={d} stages={stages} onClose={() => setSheet(null)} onDone={said} onFill={() => setSheet({ kind: 'fill' })} />}
    {sheet?.kind === 'client' && <ClientSheet dealId={d.id} onClose={() => setSheet(null)} onDone={said} />}
    {sheet?.kind === 'fill' && <FillSheet d={d} onClose={() => setSheet(null)} onDone={said}
      onClient={() => setSheet({ kind: 'client' })} onStep={k => { setSheet(null); setPanel(k) }} onProd={() => setSheet({ kind: 'prod' })}
      onDesign={() => { setSheet(null); setTimeout(() => document.querySelector('.dtdeal')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50) }} />}
    {sheet?.kind === 'prod' && <ProductionSheet dealId={d.id} noAdvance={sheet.noAdvance} onClose={() => setSheet(null)} onDone={said} onFill={() => setSheet({ kind: 'fill' })} />}
    {sheet?.kind === 'measure' && <MeasureSheet dealId={d.id} deal={d} onClose={() => setSheet(null)} onSaved={(r, t) => said(t)} />}
    {sheet?.kind === 'note' && <NoteSheet d={d} initial={sheet.text} onClose={() => setSheet(null)} onDone={said} />}
    {sheet?.kind === 'pay' && <PaySheet d={d} slot={sheet.slot} onClose={() => setSheet(null)} onDone={said} />}
  </>
}

// «Мой месяц»: сданные сделки месяца, выручка без НДС, ступень и % по «Значениям» (pay.mop.*) — у МОП по его сделкам (HEAD 29.11). HEAD видит всех.
const MONTHS = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь']
const ymName = ym => { const [y, m] = ym.split('-'); return `${MONTHS[+m - 1]} ${y}` }
const ymShift = (ym, k) => { const [y, m] = ym.split('-').map(Number); const d = new Date(y, m - 1 + k, 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}` }
// План месяца (HEAD 06.11): шкала до верхней ступени, отметки 2/7/15 млн из «Значений», темп к концу месяца.
const mln = x => x >= 1e6 ? `${(+(x / 1e6).toFixed(1)).toLocaleString('ru-RU')} млн` : money(x)
function Plan({ m }) {
  const co = m.company, steps = m.steps.filter(s => s.from)
  if (!steps.length) return <p className="small muted">Ступени процента МОП не заданы в «Значениях».</p>
  const top = steps[steps.length - 1].from * 1.15
  const w = x => `${Math.min(100, x / top * 100)}%`
  const pace = co.pace
  return <div className="plan">
    <div className="planhead"><b>{mln(co.net)}</b><span className="muted small">без НДС · {co.step ? `ступень ${co.step}, ${co.pct}%` : 'ступень ещё не взята'}</span></div>
    <div className="planbar">
      {pace && pace.net > co.net && <i className="pace" style={{ width: w(pace.net) }} />}
      <i className="fill" style={{ width: w(co.net) }} />
      {steps.map((s, i) => <span key={i} className={'tick' + (co.net > s.from ? ' got' : '')} style={{ left: w(s.from) }}><em>{mln(s.from)}</em><em>{s.pct}%</em></span>)}
    </div>
    {co.next ? <p className="small">До ступени {co.next.step} ({steps[co.next.step - 1]?.pct}%) — ещё <b>{money(co.next.left)}</b> без НДС.</p>
      : <p className="small">Верхняя ступень взята{m.bonus_plan ? `, бонус за план ${money(m.bonus_plan)}` : ''}.</p>}
    {pace && pace.day < pace.days && <p className="small muted">По темпу ({pace.day} из {pace.days} дней) к концу месяца ≈ {mln(pace.net)} → {pace.step ? `ступень ${pace.step}, ${pace.pct}%` : 'без ступени'}{pace.earn != null ? `, заработок ≈ ${money(pace.earn)}` : ''}.</p>}
  </div>
}

// Рекомендации в «Кабинете» МОП (HEAD 28.11 «может быть какие нибудь рекомендации добавим»): из его открытых сделок и месяца,
// без оценок и красного — что ближе всего к деньгам и кому напомнить.
const KP_WAIT = new Set(['PREPARATION', 'UC_VZFPUP', 'UC_YV66BV', 'UC_1EXUAC'])
const idleDays = d => { const t = d.active || d.modified; return t ? Math.floor((Date.now() - new Date(t).getTime()) / DAY) : 0 }
function MopRecs({ m, openDeal, cur }) {
  const [deals, setDeals] = useState(null)
  useEffect(() => { api('/bx/deals').then(x => setDeals((x.deals || []).filter(d => d.category === 0)), () => setDeals([])) }, [])
  if (!deals) return <div className="card recs"><h3>Рекомендации</h3><p className="small muted">Смотрю ваши сделки…</p></div>
  const sum = a => a.reduce((s, d) => s + (d.sum || 0), 0)
  const ids = a => <>{a.slice(0, 3).map((d, i) => <React.Fragment key={d.id}>{i ? ', ' : ''}<a onClick={() => openDeal(d.id)}>№ {d.id}</a></React.Fragment>)}{a.length > 3 ? ` и ещё ${a.length - 3}` : ''}</>
  const agreed = deals.filter(d => d.price === 'fact' && !WORK_ON.has(d.stage))
  const kpOld = deals.filter(d => KP_WAIT.has(d.stage) && d.price !== 'fact' && idleDays(d) >= 10).sort((a, b) => idleDays(b) - idleDays(a))
  const debt = deals.filter(d => WORK_ON.has(d.stage) && (d.debt || 0) > 0)
  const quiet = deals.filter(d => !WORK_ON.has(d.stage) && !KP_WAIT.has(d.stage) && idleDays(d) >= 3)
  const co = m.company, steps = m.steps.filter(s => s.from)
  const out = []
  if (cur && co.next) out.push(['up', <>До ступени {co.next.step} ({steps[co.next.step - 1]?.pct}%) — ещё <b>{money(co.next.left)}</b> без НДС по вашим сделкам.{agreed.length ? <> Ближе всего к деньгам — {agreed.length} {agreed.length === 1 ? 'сделка' : 'сделки'} с согласованным КП на {money(sum(agreed))}: {ids(agreed)}. Доведите до договора и аванса.</> : ''}</>])
  else if (agreed.length) out.push(['up', <>{agreed.length} с согласованным КП на {money(sum(agreed))}: {ids(agreed)} — доведите до договора и аванса.</>])
  if (kpOld.length) out.push(['wait', <>{kpOld.length} КП ждут ответа больше 10 дней: {ids(kpOld)}. Напомните о себе — скрипт «КП без ответа» в шаге «КП».</>])
  if (debt.length) out.push(['wait', <>Долг по проектам в работе — {money(debt.reduce((s, d) => s + (d.debt || 0), 0))}: {ids(debt)}. Напомните об оплате, скрипт в шаге «Оплата».</>])
  if (quiet.length) out.push(['idle', <>Без касания 3 дня и больше: {ids(quiet)}. Один звонок сегодня — и сделка снова движется.</>])
  if (m.mine?.count) out.push(['info', <>Средний чек месяца — {money(m.mine.net / m.mine.count)} без НДС ({m.mine.count} {m.mine.count === 1 ? 'сделка' : 'сделок'}).</>])
  return <div className="card recs"><h3>Рекомендации</h3>
    {out.map(([k, t], i) => <p key={i} className={'rec ' + k}>{t}</p>)}
    {!out.length && <p className="small muted">Всё движется. Новые заявки — в «Лидах», ответ в течение 30 минут.</p>}
  </div>
}

export function Month({ openDeal, cabinet }) {
  const now = new Date()
  const [ym, setYm] = useState(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`)
  const [m, setM] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => { setM(null); api(`/bx/month?ym=${ym}`).then(setM, e => setErr(e.message)) }, [ym])
  const cur = ym >= `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
  const nav = <div className="seg"><button className="ghost" disabled={ym <= '2026-11'} onClick={() => setYm(ymShift(ym, -1))}>←</button><button className="ghost" disabled>{ymName(ym)}</button><button className="ghost" disabled={cur} onClick={() => setYm(ymShift(ym, 1))}>→</button></div>
  const ttl = cabinet ? 'Деньги месяца' : 'Мой месяц'
  if (err) return <div className="card"><h2>{ttl}</h2>{nav}<p className="muted">{err}</p></div>
  if (!m) return <div className="card"><h2>{ttl}</h2>{nav}<p className="muted">Считаю…</p></div>
  const co = m.company
  const deals = (ds, showMgr) => ds.map(d => <div key={d.id} className="row" onClick={() => openDeal(d.id)}><div><b>№ {d.id}</b> {d.title.replace(new RegExp(`^№?\\s*${d.id}\\s*·?\\s*`), '')}<div className="muted small">{[d.closed.split('-').reverse().join('.'), d.city, showMgr && d.manager].filter(Boolean).join(' · ')}</div></div><b>{money(d.sum)}</b></div>)
  return <>
    <div className="card dark"><h2>{m.all ? 'Месяц команды' : ttl}</h2>{nav}
      <Plan m={m} />
      <div className="kv">
        {m.all ? <div><span className="muted small">Без НДС</span><b>{money(co.net)}</b></div>
          : <div><span className="muted small">{cur ? 'Заработок сейчас' : 'Заработок за месяц'}</span><b>{money(co.earn)}</b></div>}
        {m.all ? <div><span className="muted small">С НДС{m.vat ? ` ${m.vat}%` : ''}</span><b>{money(co.gross)}</b></div>
          : <div><span className="muted small">Мой вклад</span><b>{money(m.mine.net)}{m.mine.share ? <span className="muted small"> · {m.mine.share}%</span> : null}</b></div>}
      </div>
      {m.warn && <p className="small" style={{ color: 'var(--warn)' }}>{m.warn}</p>}
      <details className="how"><summary className="small muted">Как считается</summary>
        {!!m.salary && <p className="small muted">{m.all ? 'Заработок МОП' : 'Заработок'} = оклад {money(m.salary)} + {m.all ? 'процент ступени' : `${co.pct || 0}%`} от {m.all ? 'своих' : 'ваших'} сданных сделок без НДС{co.plan_bonus ? ` + бонус за план ${money(co.plan_bonus)}` : ''}. Ступень — по {m.all ? 'своей' : 'вашей'} выручке за месяц. НДС вычитается только у ИП Яковлев. Выплаты отмечает HEAD.</p>}
        <p className="small muted">{m.source === 'sheet' ? 'Выручка — по листу «Проекты» финансовой таблицы (дата завершения работ, с НДС).' : 'Выручка — по дате закрытия сделок в Битриксе (пока в листе «Проекты» нет строк за этот месяц).'}</p>
      </details>
    </div>
    {cabinet && !m.all && <MopRecs m={m} openDeal={openDeal} cur={cur} />}
    {cur && !cabinet && <SalesSpend won={co.count} />}
    {m.all && m.managers.map(x => <div key={x.id} className="card"><h3>{x.name} <span className="muted small">{x.count}</span></h3>
      <div className="kv"><div><span className="muted small">Без НДС</span><b>{money(x.net)}</b></div><div><span className="muted small">{x.step ? `Ступень ${x.step}, ${x.pct}%` : 'Ступень не взята'}</span><b>{money(x.bonus + (x.plan_bonus || 0))}</b></div></div>
      {deals(x.deals, false)}</div>)}
    {!m.all && <div className="card"><h3>Мои закрытые сделки <span className="muted small">{m.mine.count}</span></h3>
      <div className="kv"><div><span className="muted small">Без НДС</span><b>{money(m.mine.net)}</b></div><div><span className="muted small">С НДС</span><b>{money(m.mine.gross)}</b></div></div>
      {!m.mine.count && <p className="muted small">В этом месяце пока нет.</p>}
      {deals(m.mine.deals, false)}
    </div>}
    {cur && cabinet && <SalesSpend won={co.count} />}
  </>
}
