import React, { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { CityPicker, WaitSheet, cityBase } from './ui.jsx'
import { NewLeadSheet } from './mopforms.jsx'
import { JobReply } from './jobreply.jsx'
import { ReplyBox, takeReply, wantReply } from './reply.jsx'
import { STEP_SCR } from './steplines.jsx'
import './hrbase.css'
import { FromTalks } from './fromtalks.jsx'
import { HotStrip } from './hot.jsx'

// Общие куски блока МОП (HEAD 05.11): полоска месяца, связь с клиентом, итог звонка, лента, лиды, «Сегодня» очередью.
export const money = n => n ? Math.round(n).toLocaleString('ru-RU') + ' ₸' : '—'
const mln = n => n >= 1e6 ? (n / 1e6).toLocaleString('ru-RU', { maximumFractionDigits: 1 }) + ' млн' : Math.round(n / 1000) + ' тыс.'
export const dt = s => s ? new Date(s).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''
export const strip = s => (s || '').replace(/<[^>]+>/g, '').replace(/\[\/?[A-Za-z]+[^\]]*\]/g, '')
// Названия сделок из Битрикса часто капсом («КАФЕ — АСТАНА») — приводим к обычному регистру, аббревиатуры (ТОО, КП) не трогаем.
export const nice = t => /[а-яa-z]/.test(t || '') ? t : (t || '').toLowerCase().replace(/(^|[\s«(—-])(\S)/g, (m, a, b) => a + b.toUpperCase()).replace(/\b(тоо|ип|ао|кп|жк|тц|трц|бц|vip)\b/gi, w => w.toUpperCase())
export const cleanTitle = (title, id) => nice((title || '').replace(new RegExp(`^№?\\s*${id}\\s*·?\\s*`), ''))
export const ageDays = s => s ? Math.floor((Date.now() - new Date(s).getTime()) / 86400000) : 0
const tomorrow = () => new Date(Date.now() + 86400000).toISOString().slice(0, 10)

// Полоска месяца сверху: сколько закрыла компания и сколько до следующей ступени %. Один запрос на сеанс.
let monthCache = null
// реплики лида: первый контакт и квалификация (шаги 01 и 03 алгоритма); в реплику подставляются имя клиента и МОП
const leadScr = () => [...new Set([...STEP_SCR['01'], ...STEP_SCR['03']])]
const leadCtx = l => { const n = (l.name || '').trim().split(/\s+/)[0] || '', me = (l.manager || '').trim().split(/\s+/)[0] || ''
  return { '[Имя]': n, '[Есімі]': n, '[Ваше имя]': me, '[Атыңыз]': me } }

export function MonthStrip({ onOpen }) {
  const [m, setM] = useState(monthCache)
  useEffect(() => { if (!monthCache) api('/bx/month').then(r => { monthCache = r; setM(r) }, () => {}) }, [])
  if (!m) return null
  const co = m.company
  const steps = m.steps.filter(s => s.from)
  const target = co.next ? co.next.from : steps.length ? steps[steps.length - 1].from : 0
  const pct = target ? Math.min(100, Math.round(co.net / target * 100)) : 100
  return <div className="strip" onClick={onOpen}>
    <div className="strip-top"><span>Месяц: <b>{mln(co.net)}</b>{target ? <span className="muted"> из {mln(target)}</span> : null}</span>
      <span className="muted small">{co.step ? `${co.pct}%` : 'ступени нет'}{co.next ? ` · до ${steps[co.next.step - 1]?.pct}% ещё ${mln(co.next.left)}` : ''}</span></div>
    <div className="bar"><i style={{ width: pct + '%' }} /></div>
  </div>
}

// Связь с клиентом. Главная кнопка — карточка в Битриксе: там телефония и чат WhatsApp (Wazzup) с записью в сделку.
// Звонок и WhatsApp — только в карточке Битрикса (телефония и Wazzup там), решение HEAD 05.11.
let portalCache = null
export function usePortal() {
  const [p, setP] = useState(portalCache)
  useEffect(() => { if (portalCache === null) api('/bx/status').then(s => { portalCache = s.portal || ''; setP(portalCache); try { localStorage.setItem('artgame.bx.portal', portalCache) } catch { /* без памяти */ } }, () => setP('')) }, [])
  return p || ''
}
export const bxLink = (portal, entity, id) => portal ? `${portal}/crm/${entity}/details/${id}/` : ''
export function Contact({ phone, name, entity, id }) {
  const portal = usePortal()
  const link = bxLink(portal, entity, id)
  useEffect(() => { try { if (link) localStorage.setItem('artgame.bx.last', JSON.stringify({ entity, id, link, t: Date.now() })) } catch { /* без памяти */ } }, [link])
  return <div className="contact">
    <div><b>{name || '—'}</b><div className="small muted">{phone || 'телефона нет — добавьте в «Клиент и реквизиты»'}</div></div>
    {/* HEAD 14.11: звонок и WhatsApp — двумя кнопками; обе ведут в карточку Битрикса (телефония и Wazzup там, решение 05.11) */}
    {link && <><div className="dealbtns callbtns">
      <a className="btn ghost" href={link} target="_blank" rel="noreferrer">Позвонить</a>
      <a className="btn ghost" href={link} target="_blank" rel="noreferrer">WhatsApp</a>
    </div><p className="small muted callnote">Откроется карточка в Битриксе: звонок и переписка сразу запишутся в сделку.</p></>}
  </div>
}

const RESULTS = [['reached', 'Дозвонился'], ['no_answer', 'Не дозвонился'], ['callback', 'Перезвонить'], ['chat', 'Написал'], ['wait', 'Жду ответа']]
const inDays = n => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10)
// Итог звонка: в ленту Битрикса; «Перезвонить» — задача с датой и напоминание бота.
export function CallOutcome({ path, done, auto }) {
  const [f, setF] = useState(auto ? { result: 'reached', text: '', next: '' } : null)
  const [msg, setMsg] = useState('')
  const send = () => api(`${path}/call`, { method: 'POST', body: { result: f.result, text: f.text, next: f.next || null } })
    .then(r => { setF(null); setMsg(r.bx === 'off' ? 'Сохранено в журнал, в Битрикс не записано.' : 'Записано в Битрикс' + (r.task ? ', задача поставлена.' : '.')); done && done() },
      e => setMsg('Не записалось: ' + e.message))
  if (!f) return <>{msg && <p className="small muted">{msg}</p>}
    <button className="ghost" onClick={() => { setMsg(''); setF({ result: 'reached', text: '', next: '' }) }}>Итог звонка</button></>
  return <div className="dealedit">
    <div className="seg grid2">{RESULTS.map(([k, t]) => <button key={k} className={f.result === k ? '' : 'ghost'}
      onClick={() => setF({ ...f, result: k, next: k === 'callback' && !f.next ? tomorrow() : k === 'wait' && !f.next ? inDays(2) : f.next })}>{t}</button>)}</div>
    <input value={f.text} onChange={e => setF({ ...f, text: e.target.value })} placeholder="О чём договорились" />
    {f.result === 'wait' && <p className="small muted">До этой даты не горит — в этот день сам поднимется в «Сегодня».</p>}
    <label>{f.result === 'wait' ? 'Ждём до' : 'Перезвонить'}<input type="date" value={f.next} min={new Date().toISOString().slice(0, 10)} onChange={e => setF({ ...f, next: e.target.value })} /></label>
    <div className="dealbtns"><button disabled={f.result === 'wait' && !f.next} onClick={send}>Записать</button><button className="ghost" onClick={() => setF(null)}>Отмена</button></div>
  </div>
}

const KIND = { comment: ['💬', 'комментарий'], call: ['📞', 'звонок'], chat: ['🟢', 'чат'], email: ['✉️', 'письмо'],
  task: ['✅', 'задача'], meeting: ['🤝', 'встреча'], activity: ['•', 'дело'] }
export function Feed({ items, title = 'История', limit = 0, more }) {
  const shown = limit ? items.slice(0, limit) : items
  return <div className={'card' + (limit ? ' feedshort' : '')}><h3>{title}</h3>
    {!items.length && <p className="muted small">Пока пусто.</p>}
    {shown.map((f, i) => { const [ic, name] = KIND[f.kind] || KIND.activity
      return <div key={i} className="feed"><span className="ic">{ic}</span><div>
        <div className="small muted">{name}{f.lead ? <span className="fromlead">из лида</span> : null}{f.dir === 'in' ? ' · входящий' : f.dir === 'out' ? ' · исходящий' : ''}{f.who ? ' · ' + f.who : ''} · {dt(f.at)}</div>
        <div>{strip(f.text).slice(0, 400) || '—'}</div></div></div> })}
    {more && items.length > shown.length && <button className="ghost mini" onClick={more}>Вся история ({items.length})</button>}
  </div>
}

// ---------- «Сегодня»: очередь дня ----------
// Один запрос на сеанс: экран «Сегодня» и счётчики в меню читают один и тот же ответ.
let todayCache = null
let todayLoading = null   // экран и счётчики меню открываются вместе — один запрос на двоих
const todayWatchers = new Set()
export function loadToday(fresh) {
  if (todayLoading && !fresh) return todayLoading
  const p = api(`/bx/today${fresh ? '?fresh=1' : ''}`).then(r => { todayCache = r; todayWatchers.forEach(f => f(r)); return r })
    .finally(() => { if (todayLoading === p) todayLoading = null })
  todayLoading = p
  return p
}
export function useToday(enabled = true) {
  const [t, setT] = useState(todayCache)
  useEffect(() => {
    if (!enabled) return undefined
    todayWatchers.add(setT)
    if (!todayCache) loadToday(false).catch(() => {})
    return () => todayWatchers.delete(setT)
  }, [enabled])
  return enabled ? t : null
}

const BUCKETS = [['hot', 'Горит', 'Просрочено или ждёт ответа дольше нормы'], ['today', 'Сегодня', 'Сделать сегодня'], ['later', 'Можно позже', 'Без движения, задачи без срока']]
const KINDS = { lead: 'Лиды', deal: 'Сделки', task: 'Задачи' }
const initial = s => ((s || '?').trim()[0] || '?').toUpperCase()
const dayName = () => { const d = new Date().toLocaleDateString('ru-RU', { weekday: 'long', day: 'numeric', month: 'long' }); return d[0].toUpperCase() + d.slice(1) }
export function Today({ openDeal, openLead, openMonth }) {
  const t = useToday()
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [only, setOnly] = useState('')
  const [wait, setWait] = useState(null)
  const [note, setNote] = useState('')
  const [push, setPush] = useState([])   // «Дожать сегодня» — утренние подсказки ботов-аналитиков переписки (26.11)
  useEffect(() => { if (!t) loadToday(false).catch(e => setErr(e.message)); api('/bx/hints').then(h => setPush(h.items || []), () => {}) }, [])
  const reload = () => { setBusy(true); loadToday(true).catch(e => setErr(e.message)).finally(() => setBusy(false)) }
  if (err && !t) return <div className="card"><h2>Сегодня</h2><p className="muted">{err}</p></div>
  if (!t) return <Skeleton n={3} />
  const q = t.queue
  const open = x => x.entity === 'lead' ? openLead(x.id) : x.entity === 'deal' ? openDeal(x.id) : x.deal && openDeal(x.deal)
  // HEAD 30.11: «Ответить», «Позвонить», «Открыть» — карточка этой сделки или лида с готовым ответом клиенту сверху
  const reply = x => { if (x.entity === 'lead' || x.entity === 'deal') wantReply(x.entity, x.id); open(x) }
  const total = q.hot.length + q.today.length
  const row = x => <div key={x.entity + x.id + (x.action === 'design_q' ? 'q' : x.action === 'design_drop' ? 'x' : x.action === 'folder' ? 'f' : '')} className={'qrow ' + x.entity}>
    <span className={'ic ' + x.entity}>{x.entity === 'lead' ? initial(x.name || x.title) : x.entity === 'deal' ? '№' : '✓'}</span>
    <div className="qmain" onClick={() => reply(x)}>
      <div className="qt">{x.entity === 'task' ? x.title : x.entity === 'lead' ? <b>{x.name || x.title}</b> : <><b>№ {x.id}</b> {cleanTitle(x.title, x.id)}</>}</div>
      <div className="small why">{x.why}</div>
      {x.tip && <div className="small muted qtip">💡 {x.tip}</div>}
      {(x.stage || x.sum) ? <div className="small muted">{[x.stage, x.sum ? money(x.sum) : ''].filter(Boolean).join(' · ')}</div> : null}
    </div>
    <div className="qbtns">
      {(x.action === 'call' || x.action === 'chat') && x.entity !== 'task' ? <button className="mini" onClick={() => reply(x)}>{x.action === 'chat' ? 'Ответить' : 'Позвонить'}</button>
        : <button className="ghost mini" onClick={() => reply(x)}>Открыть</button>}
      {x.entity !== 'task' && !x.wait && <button className="ghost mini" onClick={() => setWait(x)}>Жду ответа</button>}
    </div>
  </div>
  return <>
    <HotStrip onOpen={x => x.entity === 'lead' ? openLead(x.id) : openDeal(x.id)} />
    <div className="card">
      <div className="head"><div><h2>Сегодня</h2><div className="small muted">{dayName()}</div></div>
        <button className="ghost mini" disabled={busy} onClick={reload}>{busy ? '…' : 'Обновить'}</button></div>
      <div className="tiles">{BUCKETS.map(([k, title]) => <button key={k} className={'tile ' + k + (only === k ? ' on' : '')} onClick={() => setOnly(only === k ? '' : k)}><b>{q[k].length}</b><span>{title}</span></button>)}</div>
      {t.warn ? <p className="small" style={{ color: 'var(--hot)' }}>{t.warn}</p> : null}
      {note && <p className="small ok">{note}</p>}
      {!total && !q.later.length && <p className="small muted">Срочного нет. Хороший момент позвонить тем, кто давно молчит.</p>}
    </div>
    {!only && push.length > 0 && <PushToday items={push} open={reply} />}
    {BUCKETS.filter(([k]) => !only || only === k).map(([k, title, hint]) => {
      const items = q[k]
      const kinds = Object.keys(KINDS).filter(e => items.some(x => x.entity === e))
      if (!items.length && !only) return null   // пустые разделы не показываем — плитки сверху уже говорят «0»
      return <div key={k} className={'card bucket ' + k}>
        <h3>{title} <span className="muted small">{items.length}</span></h3>
        <p className="small muted">{items.length ? hint : k === 'hot' ? 'Ничего не горит.' : 'Пусто.'}</p>
        {kinds.map(e => <div key={e}>
          {kinds.length > 1 && <div className="subhead">{KINDS[e]} · {items.filter(x => x.entity === e).length}</div>}
          {items.filter(x => x.entity === e).map(row)}
        </div>)}
      </div>
    })}
    <MonthStrip onOpen={openMonth} />
    {wait && <WaitSheet api={api} path={`/bx/${wait.entity === 'lead' ? 'leads' : 'deals'}/${wait.id}`} title={`Жду ответа: ${wait.entity === 'lead' ? wait.name || wait.title : '№ ' + wait.id}`}
      onClose={() => setWait(null)} onDone={m => { setWait(null); setNote(m); setTimeout(() => setNote(''), 6000); reload() }} />}
  </>
}

// «Дожать сегодня» (HEAD 26.11; 28.11 — все, по важности): подсказки по переписке и звонкам, их утром собирают боты-аналитики. Без оценок и красного —
// только что сделать и почему. Нажатие — карточка сделки или лида.
export function PushToday({ items, open, title = 'Дожать сегодня', showMop }) {
  return <div className="card push">
    <h3>{title} <span className="muted small">{items.length}</span></h3>
    <p className="small muted">Подсказки по переписке — собраны утром.</p>
    {items.map(x => <div key={x.entity + x.id} className={'qrow ' + x.entity} onClick={() => open(x)}>
      <span className={'ic ' + x.entity}>{x.entity === 'lead' ? initial(x.title) : '№'}</span>
      <div className="qmain">
        <div className="qt">{x.entity === 'lead' ? <b>{x.title || 'Лид ' + x.id}</b> : <><b>№ {x.id}</b> {cleanTitle(x.title, x.id)}</>}{showMop && x.mop ? <span className="muted small"> · {x.mop}</span> : null}</div>
        <div className="small">{x.hint}</div>
        {x.reason ? <div className="small muted">{x.reason}</div> : null}
      </div>
      <div className="qbtns"><button className="ghost mini">Открыть</button></div>
    </div>)}
  </div>
}

// Серые заготовки вместо «Загружаю…»: экран не прыгает, когда придут данные.
export const Skeleton = ({ n = 3 }) => <div className="card skel">{Array.from({ length: n }, (_, i) => <div key={i} className="skrow"><i /><div><b /><span /></div></div>)}</div>

// Телефон (HEAD 26.11 «на телефоне канбан неудобно»): вместо колонок — стадии кнопками сверху и карточки выбранной стадии во всю ширину.
// Компьютер и планшет шире 700 px — канбан. Общий для сделок и лидов.
const NARROW = '(max-width: 700px)'
export function useNarrow() {
  const [n, setN] = useState(() => window.matchMedia?.(NARROW).matches || false)
  useEffect(() => {
    const m = window.matchMedia?.(NARROW)
    if (!m) return
    const upd = () => setN(m.matches)
    m.addEventListener?.('change', upd)
    return () => m.removeEventListener?.('change', upd)
  }, [])
  return n
}

// ---------- Лиды ----------
// HEAD 28.11 «лиды так же нужно сделать канбаном»: на компьютере — колонки по статусам Битрикса (как сделки), карточку тянут
// мышью в другой статус; на телефоне — статусы кнопками сверху и список во всю ширину. Отказ — только из карточки лида (с причиной).

const leadWait = (l, newH, isNew = l.new) => { const h = Math.max(0, Math.round((Date.now() - new Date(l.created)) / 3600000))
  if (isNew) return { late: h >= newH, text: h ? `ждёт ${h < 24 ? h + ' ч' : Math.floor(h / 24) + ' дн.'}` : 'только что', key: h }
  const d = ageDays(l.modified); return { late: d >= 3, text: d ? `без движения ${d} дн.` : 'сегодня', key: d } }

// HEAD 01.12 «всё, что новое пишется, должно отображаться!!!»: на карточке — что клиент написал последним; свежие переписки
// наверху колонки; клиент написал в отказной лид или в сделку — полоса «Новые сообщения» над канбаном; список сам
// обновляется раз в минуту.
const agoT = s => { const m = Math.max(0, Math.round((Date.now() - new Date(s)) / 60000))
  return m < 1 ? 'только что' : m < 60 ? `${m} мин` : m < 1440 ? `${Math.floor(m / 60)} ч` : `${Math.floor(m / 1440)} дн.` }
const lastAt = l => Math.max(new Date(l.created || 0).getTime() || 0, l.chat?.client_at ? new Date(l.chat.client_at).getTime() : 0)
const ChatLine = ({ c }) => <div className={'kmsg' + (c.wait ? ' w' : '')}>{c.who === 'client' ? '💬 ' : '↩ '}{c.text}
  <span className="muted"> · {agoT(c.at)}</span></div>

export function Leads({ openLead, openDeal }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const [pst, setPst] = useState(null)    // телефон: открытый статус | 'all'
  const [add, setAdd] = useState(false)   // «+ Заявка» по звонку (HEAD 25.11)
  const [job, setJob] = useState(false)   // «Работа в ARTGAME» — ответ со ссылкой на анкету (HEAD 28.11)
  const [moved, setMoved] = useState({})  // id → статус, пока Битрикс не подтвердил
  const [over, setOver] = useState('')
  const [msg, setMsg] = useState('')
  const [src, setSrc] = useState('')       // фильтр «откуда»
  const [mgr, setMgr] = useState('')       // HEAD: чей лид
  const drag = useRef(null)
  const narrow = useNarrow()
  const load = fresh => { setBusy(true); setErr(''); return api(`/bx/leads${fresh ? '?fresh=1' : ''}`).then(x => { setD(x); setMoved({}) }, e => setErr(e.message)).finally(() => setBusy(false)) }
  useEffect(() => { load(false) }, [])
  useEffect(() => { const t = setInterval(() => { if (!document.hidden) api('/bx/leads').then(x => setD(x), () => {}) }, 60000); return () => clearInterval(t) }, [])
  useEffect(() => { if (narrow) document.querySelector('.kstages button.on')?.scrollIntoView?.({ inline: 'center', block: 'nearest' }) }, [narrow, pst, d])
  if (err) return <div className="card"><h2>Лиды</h2><p className="muted">{err}</p></div>
  if (!d) return <Skeleton n={4} />
  const newH = d.new_hours || 4
  const stOf = l => moved[l.id] || l.status
  const fresh = l => d.new_ids ? d.new_ids.includes(stOf(l)) : l.new   // перенесли из «Нового» — уже не «ждёт»
  const wait = l => l.chat?.wait ? { late: true, text: `клиент ждёт ответа ${agoT(l.chat.wait)}`, key: 1e6 } : leadWait(l, newH, fresh(l))
  const s = q.trim().toLowerCase()
  const found = d.leads.filter(l => !s || (l.name + ' ' + l.title + ' ' + l.phone + ' ' + (l.manager || '') + ' ' + l.id).toLowerCase().includes(s))
  const count = (key, arr) => { const m = {}; arr.forEach(l => { const k = l[key] || ''; m[k] = (m[k] || 0) + 1 }); return Object.entries(m).sort((a, b) => b[1] - a[1]) }
  const byMgr = found.filter(l => !mgr || l.manager === mgr)
  const list = byMgr.filter(l => !src || (l.source || '') === src)
  const srcs = count('source', byMgr), mgrs = d.all ? count('manager', found).filter(([k]) => k) : []
  // колонки: рабочие статусы Битрикса по порядку; статус лида, которого нет в списке, — своей колонкой в конце
  const stages = [...(d.stages || [])]
  list.forEach(l => { if (!stages.some(x => x.id === stOf(l))) stages.push({ id: stOf(l), name: l.status_name || stOf(l) }) })
  const cols = stages.map(st => ({ ...st, items: list.filter(l => stOf(l) === st.id).sort((a, b) => lastAt(b) - lastAt(a)) }))
  const news = list.filter(fresh).length, late = list.filter(l => wait(l).late).length
  const pings = (d.pings || []).filter(x => !mgr || x.manager === mgr)
  const say = t => { setMsg(t); setTimeout(() => setMsg(m => m === t ? '' : m), 8000) }
  const drop = to => {
    const l = list.find(x => x.id === drag.current); drag.current = null; setOver('')
    if (!l || stOf(l) === to) return
    const was = stOf(l), name = stages.find(x => x.id === to)?.name || to
    setMoved(m => ({ ...m, [l.id]: to }))
    api(`/bx/leads/${l.id}/status`, { method: 'POST', body: { status: to } })
      .then(() => say(`${l.name} → «${name}»`), e => { setMoved(m => ({ ...m, [l.id]: was })); say(`${l.name}: не перенесён — ${e.message}`) })
  }
  const canDrag = !narrow && !s
  const card = l => { const w = wait(l)
    return <div key={l.id} className={'kc lc' + (fresh(l) ? ' fresh' : '')} draggable={canDrag}
      onDragStart={e => { drag.current = l.id; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(l.id)) }}
      onDragEnd={() => setOver('')} onClick={() => openLead(l.id)}>
      <div className="kn">{[l.source, l.city].filter(Boolean).join(' · ') || `Лид № ${l.id}`}</div>
      <div className="kt">{l.name}</div>
      {l.phone ? <div className="kw">{l.phone}</div> : null}
      {l.chat ? <ChatLine c={l.chat} /> : l.want || l.service ? <div className="kw kwant">{l.want || l.service}</div> : null}
      {!!l.missing.length && <div>{l.missing.map(m => <span key={m} className="miss">нет: {m}</span>)}</div>}
      <span className={'kr ' + (w.late ? 'wait' : 'idle')}>{w.text}</span>
      {d.all && l.manager ? <div className="kw">{l.manager.split(' ')[0]}</div> : null}
    </div> }
  const head = <div className="card lhead"><div className="head"><h2>{d.all ? 'Лиды' : 'Мои лиды'} <span className="muted small">{list.length}</span></h2>
      <div className="dealbtns"><button className="mini" onClick={() => setAdd(true)}>+ Заявка</button>
        <button className={'ghost mini' + (job ? ' on' : '')} onClick={() => setJob(!job)}>Работа в ARTGAME</button>
        <button className="ghost mini" disabled={busy} onClick={() => load(true)}>{busy ? '…' : 'Обновить'}</button></div></div>
    {job && <JobReply close={() => setJob(false)} />}
    <p className="small kbsplit">{news ? <span>новых: <b>{news}</b></span> : <span className="ok">новых нет</span>}{late ? <span className="warn">ждут ответа: {late}</span> : null}</p>
    {!!pings.length && <div className="lpings"><div className="small muted">Новые сообщения вне списка — клиент написал в закрытый лид или в сделку</div>
      {pings.map(x => <div key={x.entity + x.id} className={'lping' + (x.wait ? ' w' : '')} onClick={() => x.entity === 'lead' ? openLead(x.id) : openDeal && openDeal(x.id)}>
        <b>{x.name || (x.entity === 'lead' ? 'Лид' : 'Сделка') + ' № ' + x.id}</b>
        <span className="muted small"> · {[x.entity === 'lead' ? 'лид № ' + x.id : 'сделка № ' + x.id, x.channel, d.all && x.manager ? x.manager.split(' ')[0] : ''].filter(Boolean).join(' · ')}</span>
        <ChatLine c={x} /></div>)}</div>}
    {d.chat_warn ? <p className="small warn">{d.chat_warn}</p> : null}
    {srcs.length > 1 && <div className="chips scroll lsrc"><button className={!src ? 'on' : ''} onClick={() => setSrc('')}>Все <span>{byMgr.length}</span></button>
      {srcs.map(([k, n]) => <button key={k || '-'} className={src === k ? 'on' : ''} onClick={() => setSrc(src === k ? '' : k)}>{k || 'Без источника'} <span>{n}</span></button>)}</div>}
    {mgrs.length > 1 && <div className="chips sub"><button className={!mgr ? 'on' : ''} onClick={() => setMgr('')}>Все</button>
      {mgrs.map(([k]) => <button key={k} className={mgr === k ? 'on' : ''} onClick={() => setMgr(mgr === k ? '' : k)}>{k.split(' ')[0]}</button>)}</div>}
    <input value={q} onChange={e => setQ(e.target.value)} placeholder="Имя, телефон или номер лида" />
  </div>
  const sheet = add && <NewLeadSheet onClose={() => setAdd(false)} onDone={id => { setAdd(false); load(true); openLead(id) }} />
  if (narrow) {
    const cur = s ? 'all' : pst === 'all' || cols.some(c => c.id === pst) ? pst : (cols.find(c => c.items.some(fresh)) || cols.find(c => c.items.length) || { id: 'all' }).id
    const show = cur === 'all' ? cols.filter(c => c.items.length) : cols.filter(c => c.id === cur)
    return <>
      {head}
      <div className="chips scroll kstages">
        <button className={cur === 'all' ? 'on' : ''} onClick={() => setPst('all')}>Все <span>{list.length}</span></button>
        {cols.map(c => <button key={c.id} className={cur === c.id ? 'on' : ''} onClick={() => setPst(c.id)}>{c.name} <span>{c.items.length}</span>
          {c.items.some(l => wait(l).late) ? <i className="dot" /> : null}</button>)}
      </div>
      {show.map(c => <div key={c.id} className="kphone"><div className="kphead"><span>{c.name}</span><b>{c.items.length}</b></div>
        {c.items.map(card)}{!c.items.length && <p className="muted small kempty">В этом статусе лидов нет.</p>}</div>)}
      {!list.length && <p className="muted">{s ? 'Ничего не найдено.' : 'Лидов нет.'}</p>}
      <p className="small muted kbhint">Статусы — кнопками сверху. Статус лида меняют в его карточке. На компьютере лиды — канбаном.</p>
      {sheet}
    </>
  }
  return <>
    {head}
    {msg && <div className="toast kbmsg">{msg}</div>}
    <div className="kb leadsb">{cols.map(c => <div key={c.id} className={'kcol' + (over === c.id ? ' over' : '') + (c.items.length ? '' : ' empty')}
      onDragOver={e => { if (canDrag) { e.preventDefault(); if (over !== c.id) setOver(c.id) } }} onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget)) setOver('') }}
      onDrop={e => { e.preventDefault(); drop(c.id) }}>
      <div className="khead"><span>{c.name}</span><b>{c.items.length}</b></div>
      {c.items.map(card)}
      {!c.items.length && <div className="kempty">{canDrag ? 'Перетащите сюда лид' : 'Пусто'}</div>}
    </div>)}</div>
    {!list.length && <p className="muted">{s ? 'Ничего не найдено.' : 'Лидов нет.'}</p>}
    {canDrag && <p className="small muted kbhint">Карточку тяните мышью в другой статус. «В сделку» и отказ с причиной — в карточке лида.</p>}
    {sheet}
  </>
}

export function LeadCard({ id, back, openDeal }) {
  const [l, setL] = useState(null)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [f, setF] = useState({ name: '', city: '', cityName: '', service: '', area: '', sum: '' })
  // HEAD 06.11 «пожестче», 07.11 «чтобы реально работало»: в сделку — одной кнопкой, без отдельного «Сохранить».
  // Обязательно: имя, телефон, город, услуга и объект (из объекта и города — название сделки). Площадь — перед КП.
  const convKey = `artgame.lead.conv.${id}`
  const blank = { service: '', area: '', address: '', object: '' }
  const [cv, setCv] = useState(() => { try { return { ...blank, ...(JSON.parse(localStorage.getItem(convKey)) || {}) } } catch { return blank } })
  const [dict, setDict] = useState({ services: [] })
  const [cities, setCities] = useState([])
  const [fail, setFail] = useState(null)
  const [vac, setVac] = useState(false)
  const [title, setTitle] = useState(null)   // правка названия лида
  const [wait, setWait] = useState(false)
  const [reasons, setReasons] = useState([])
  const [answer] = useState(() => takeReply('lead', id))   // пришли из «Сегодня» — сразу готовый ответ (HEAD 30.11)
  const load = fresh => api(`/bx/leads/${id}${fresh ? '?fresh=1' : ''}`).then(r => {
    setL(r); setF({ name: r.client_name || '', city: r.city_id, cityName: r.city, service: r.service_id, area: r.area || '', sum: r.sum || '' })
  }, e => setErr(e.message))
  useEffect(() => { load(false); api('/bx/leads/cities').then(setCities, () => {}); api('/bx/reasons').then(setReasons, () => {}); api('/bx/dict').then(setDict, () => {}) }, [id])
  if (err) return <div className="card"><a onClick={back}>← назад</a><p className="muted">{err}</p></div>
  if (!l) return <Skeleton n={2} />
  const setC = (k, v) => { const n = { ...cv, [k]: v }; setCv(n); try { localStorage.setItem(convKey, JSON.stringify(n)) } catch { /* без памяти */ } }
  const note = r => r.bx === 'off' ? 'Сохранено в журнал, в Битрикс не записано.' : 'Записано в Битрикс.'
  const say = p => p.then(r => { setMsg(note(r)); return load(true) }, e => setMsg('Не записалось: ' + e.message))
  const saveBody = { name: f.name.trim() !== (l.client_name || '') ? f.name.trim() : null, city: f.city !== l.city_id ? f.city || null : null,
    service: f.service !== l.service_id ? f.service || null : null, area: (+f.area || 0) !== (l.area || 0) ? +f.area || null : null, sum: (+f.sum || 0) !== (l.sum || 0) ? +f.sum || null : null }
  const changed = Object.values(saveBody).some(v => v !== null && v !== '')
  const save = () => say(api(`/bx/leads/${id}`, { method: 'POST', body: saveBody }))
  const svc = l.has.service ? f.service : cv.service
  const miss = [!f.name.trim() && 'имя клиента', l.missing.includes('телефон') && 'телефон', !f.city && 'город', !svc && 'услуга', !cv.object.trim() && 'объект', !l.source_id && !cv.source && 'источник'].filter(Boolean)
  const req = m => miss.includes(m) ? 'need' : ''
  const preview = cv.object.trim() ? `№ · ${cv.object.trim().toUpperCase()}${f.cityName ? ' — ' + cityBase(f.cityName).toUpperCase() : ''}` : ''
  const convert = async () => {
    setBusy(true); setMsg('')
    try {
      if (changed) await api(`/bx/leads/${id}`, { method: 'POST', body: saveBody })
      const r = await api(`/bx/leads/${id}/convert`, { method: 'POST', body: { service: l.has.service ? null : cv.service || null,
        area: l.has.area ? null : +cv.area || null, address: cv.address.trim() || null, object: cv.object.trim(), source: l.source_id ? null : cv.source || null } })
      try { localStorage.removeItem(convKey) } catch { /* ок */ }
      openDeal(r.deal)
    } catch (e) { setMsg('Не получилось: ' + e.message); load(true) } finally { setBusy(false) }
  }
  const setStatus = (status, extra = {}) => say(api(`/bx/leads/${id}/status`, { method: 'POST', body: { status, ...extra } }))
  return <>
    <div className="card">
      <a onClick={back}>← к лидам</a>
      {title === null ? <h2>{l.name} <span className="muted small">лид</span></h2>
        : <div className="titleedit"><input value={title} onChange={e => setTitle(e.target.value)} placeholder="Название лида" autoFocus />
          <button className="mini" disabled={!title.trim() || title.trim() === (l.title || '')} onClick={() => say(api(`/bx/leads/${id}`, { method: 'POST', body: { title } })).then(() => setTitle(null))}>Записать</button>
          <button className="ghost mini" onClick={() => setTitle(null)}>Отмена</button></div>}
      <span className="tag">{l.status_name}</span>{l.manager && <span className="tag">{l.manager}</span>}
      {title === null && <p className="small muted">{l.title && l.title !== l.name ? l.title : 'Название'} <button className="pencil" aria-label="Изменить название" onClick={() => setTitle(l.title || '')}>✎</button></p>}
      <Contact phone={l.phone} name={l.name} entity="lead" id={l.id} />
      <CallOutcome path={`/bx/leads/${id}`} done={() => load(true)} />
      <button className="ghost" onClick={() => setWait(true)}>Жду ответа</button>
    </div>
    {/* «Что ответить» у лида всегда (HEAD 30.11): готовый ответ + реплики первого контакта RU/KZ */}
    <ReplyBox entity="lead" id={id} focus={answer ? 1 : 0} scripts={{ codes: leadScr(), algoStep: '01', ctx: leadCtx(l) }} />
    <Origin id={id} origin={l.origin} done={() => load(false)} />
    <FromTalks entity="lead" id={id} onChange={() => load(true)} />
    <div className="card"><h3>В сделку</h3>
      {miss.length ? <p className="small">Не хватает: {miss.map(m => <span key={m} className="miss">{m}</span>)}</p> : <p className="small ok">Всё есть — можно в сделку.</p>}
      <div className="fillgrid">
        <label className={req('объект')} style={{ gridColumn: '1 / -1' }}><span>Объект</span><input value={cv.object} onChange={e => setC('object', e.target.value)} placeholder="Что за место: «Школа №12», «Кофейня Daily», «Квартира ЖК Highvill»" /></label>
        <CityPicker cities={cities} value={f.city} need={!f.city} onPick={(cid, name) => setF({ ...f, city: cid, cityName: name })} />
        <label className={req('имя клиента')}><span>Имя клиента</span><input value={f.name} onChange={e => setF({ ...f, name: e.target.value })} placeholder="Как обращаться" /></label>
        {l.has.service
          ? <label className={req('услуга')}><span>Услуга</span><select value={f.service} onChange={e => setF({ ...f, service: e.target.value })}>
            <option value="">—</option>{l.services.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
          : <label className={req('услуга')}><span>Услуга</span><select value={cv.service} onChange={e => setC('service', e.target.value)}>
            <option value="">—</option>{dict.services.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>}
        {l.has.area
          ? <label><span>Площадь, м² <i className="muted small">можно позже</i></span><input type="number" min="1" inputMode="decimal" value={f.area} onChange={e => setF({ ...f, area: e.target.value })} /></label>
          : <label><span>Площадь, м² <i className="muted small">можно позже</i></span><input type="number" min="1" inputMode="decimal" value={cv.area} onChange={e => setC('area', e.target.value)} /></label>}
        {!l.source_id && <label className={req('источник')}><span>Откуда клиент</span><select value={cv.source || ''} onChange={e => setC('source', e.target.value)}>
          <option value="">—</option>{(l.sources || []).map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>}
        <label><span>Адрес объекта</span><input value={cv.address} onChange={e => setC('address', e.target.value)} placeholder="Улица, дом" /></label>
        <label><span>Бюджет, ₸</span><input type="number" min="0" value={f.sum} onChange={e => setF({ ...f, sum: e.target.value })} /></label>
      </div>
      {preview && <div className="titleprev">Название сделки: <b>{preview}</b></div>}
      {l.missing.includes('телефон') && <p className="small">Телефона нет — добавьте его в карточке лида в Битриксе (кнопка выше), потом обновите.</p>}
      <button disabled={!!miss.length || busy} onClick={convert}>{busy ? 'Создаю сделку…' : 'В сделку'}</button>
      {!!miss.length && <p className="small muted">🔒 Заполните: {miss.join(', ')}.</p>}
      {changed && <button className="ghost" disabled={busy} onClick={save}>Только сохранить в лид</button>}
      {msg && <p className="small muted">{msg}</p>}
    </div>
    <div className="card"><h3>Не клиент</h3>
      <div className="dealbtns wrapbtns">
        <button className={'ghost' + (fail ? ' on' : '')} onClick={() => { setVac(false); setFail(fail ? null : { status: l.fail[0]?.id || '', code: '', reason: '' }) }}>Отказ</button>
        {!!l.vacancy?.length && <button className={'ghost' + (vac ? ' on' : '')} onClick={() => { setFail(null); setVac(!vac) }}>Это вакансия</button>}
      </div>
      {vac && <div className="dealedit">
        <p className="small muted">Пишет соискатель, а не клиент. Причина не нужна, в очереди МОП лида больше не будет.</p>
        {l.vacancy.map(v => <button key={v.id} className={v.keep ? '' : 'ghost'} onClick={() => setStatus(v.id).then(() => setVac(false))}>
          {v.keep ? 'Сохранить контакт' : 'Убрать'} <span className="small muted">· {v.name}</span></button>)}
      </div>}
      {fail && <div className="dealedit">
        <select value={fail.status} onChange={e => setFail({ ...fail, status: e.target.value })}>{l.fail.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <p className="small muted">Причина — одна из списка (HEAD 06.11), к ней строка комментария.</p>
        <div className="chips">{reasons.map(r => <button key={r.code} className={fail.code === r.code ? 'on' : ''} onClick={() => setFail({ ...fail, code: r.code })}>{r.name}</button>)}</div>
        <input value={fail.reason} onChange={e => setFail({ ...fail, reason: e.target.value })} placeholder="Комментарий: что сказал клиент" />
        <div className="dealbtns"><button disabled={!fail.code} onClick={() => setStatus(fail.status, { reason: fail.reason, reason_code: fail.code }).then(() => setFail(null))}>Закрыть лид</button>
          <button className="ghost" onClick={() => setFail(null)}>Отмена</button></div></div>}
    </div>
    <Feed items={l.feed} />
    {wait && <WaitSheet api={api} path={`/bx/leads/${id}`} onClose={() => setWait(false)} onDone={t => { setWait(false); setMsg(t); load(true); loadToday(true).catch(() => {}) }} />}
  </>
}


// «Откуда клиент» (HEAD 14.11): площадка лида для «Маркетинг → Реклама». Сама — по ссылке площадки; иначе спрашивает и отмечает МОП.
function Origin({ id, origin, done }) {
  const [list, setList] = useState(null)
  const [open, setOpen] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { api('/mkt/channels').then(setList, () => setList([])) }, [])
  if (!list || !list.length) return null
  const pick = c => api(`/bx/leads/${id}/origin`, { method: 'POST', body: { channel_id: c.id } }).then(() => { setOpen(false); done() }, e => setErr(e.message))
  return <div className="card origin"><h3>Откуда клиент</h3>
    {origin && !open ? <p><b>{origin.title}</b> <span className="small muted">{origin.auto ? '· определилось само по ссылке' : '· отмечено'}</span> <a onClick={() => setOpen(true)}>изменить</a></p>
      : <><p className="small muted">Спроси «Как вы о нас узнали?» и отметь. По этому видно, какая реклама приводит клиентов.</p>
        <div className="chips">{list.map(c => <button key={c.id} className={origin?.channel_id === c.id ? 'on' : ''} onClick={() => pick(c)}>{c.title}</button>)}</div></>}
    {err && <p className="small why">{err}</p>}
  </div>
}
