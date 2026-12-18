import React, { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Sheet } from './ui.jsx'
import { ClientBriefPage } from './brief.jsx'
import { MeasureView } from './measure.jsx'
import { cleanTitle, loadToday } from './crm.jsx'
import { Gallery, Viewer, uploadBig } from './objects.jsx'
import { CamLabel } from './camera.jsx'
import { ProjectDesigners } from './projects.jsx'
import { AiDrafts, AiBar } from './aisketch.jsx'

// Задачи на дизайн при сделке (HEAD 25.11 «в целом норм, давай попробуем»): МОП жмёт «Нужен дизайн» в карточке сделки —
// сделка остаётся на своей стадии, у дизайнера карточка во вкладке «Дизайн» с его привычными стадиями.
// Единица одна за весь проект, но видна прямо в задаче (HEAD 28.11). Переписка с клиентом — в Битриксе, кнопкой из задачи.
const openUrl = u => { const t = window.Telegram?.WebApp; if (t?.openLink && t.initData) t.openLink(u); else window.open(u, '_blank', 'noopener') }
const dm = s => s ? `${s.slice(8, 10)}.${s.slice(5, 7)}` : ''
const today = () => new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Almaty' })   // день по Алматы: toISOString давал UTC, с 0 до 5 утра срок сбивался на день
const tone = st => st === 'done' ? ' okt' : st === 'urgent' ? ' hott' : st === 'new' || st === 'drop' ? ' none' : ''
// снятое «Неактуально» (HEAD 30.11) и утверждённое — уже не в работе
const closed = t => t.stage === 'done' || t.stage === 'drop'
const who = t => [t.designer || 'дизайнер не назначен', t.deadline ? 'эскиз к ' + dm(t.deadline) : '', t.start_on ? 'старт ' + dm(t.start_on) : ''].filter(Boolean).join(' · ')
const left = s => s ? Math.round((new Date(s) - new Date(today())) / 864e5) : null
const days = n => `${n} ${n % 10 === 1 && n % 100 !== 11 ? 'день' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'дня' : 'дней'}`
// Срок на карточке (HEAD 26.11): «осталось 2 дня», просроченное горит; на паузе «жду клиента» срок не горит.
function dueOf(t) {
  if (closed(t)) return null
  if (t.stage === 'wait') return { text: 'пауза', cls: ' wait' }
  const n = left(t.deadline)
  if (n == null) return null
  return n < 0 ? { text: n === -1 ? 'срок вчера' : `просрочено ${days(-n)}`, cls: ' late' } : n === 0 ? { text: 'сегодня', cls: ' late' }
    : n === 1 ? { text: 'завтра', cls: ' soon' } : { text: days(n), cls: n <= 2 ? ' soon' : '' }
}
const num = n => String(+n).replace('.', ',')
// Единицы в задаче (HEAD 28.11): сколько даст проект по размеру; засчитывается, когда проект ушёл в производство
const unitText = t => t.unit_got ? `${num(t.unit)} ед. засчитано` : t.unit ? `${num(t.unit)} ед.` : ''
// Канбан на компьютере (HEAD 28.11): пять колонок вместо восьми стадий; перенос ставит первую стадию колонки
const COLS = [['new', 'Новые', ['urgent', 'new']], ['work', 'В работе', ['work', 'info']], ['wait', 'Жду клиента', ['wait', 'mop']], ['fix', 'Правки', ['fix']], ['done', 'Утверждено', ['done']]]
const SUB = { urgent: 'срочно', info: 'сбор информации', mop: 'у менеджера' }
// «Неактуально» (HEAD 30.11): отдельная свёрнутая колонка справа — сюда тянут слившихся клиентов и неактуальные сделки
const dropWhy = t => t.drop ? (t.drop.reason === 'other' ? t.drop.note : t.drop.reason_name + (t.drop.note ? ' · ' + t.drop.note : '')) : ''
function useWide() {
  const q = '(min-width: 1100px)'
  const [w, setW] = useState(() => window.matchMedia(q).matches)
  useEffect(() => { const m = window.matchMedia(q), f = () => setW(m.matches); m.addEventListener('change', f); return () => m.removeEventListener('change', f) }, [])
  return w
}
const burns = t => !closed(t) && t.stage !== 'wait' && (t.stage === 'urgent' || (left(t.deadline) != null && left(t.deadline) <= 1) || t.rounds >= 2)
// Лёгкий бриф (HEAD 26.11): МОП отвечает нажатиями. Те же варианты проверяет сервер (designtasks.BRIEF).
const BRIEF = [['who', 'Для кого', ['Дети', 'Взрослые', 'Сотрудники', 'Гости']],
  ['style', 'Стиль', ['Графика', 'Реализм', 'Минимализм', 'Абстракция', 'Граффити', 'Каллиграфия']],
  ['mood', 'Настроение', ['Энергия', 'Уют', 'Премиум', 'Детское', 'Спокойное']]]
// Ответы клиента из брифа по ссылке: подписи для дизайнера и МОП
// Бриф-игра (01.12): отрасль → стены → стили свайпом → цвет и сюжет → «не надо», бюджет, срок. Старые ключи — для прежних ответов.
const CLIENT = [['cat', 'Отрасль'], ['walls', 'Стены'], ['where', 'Где'], ['same', 'Разные стены'], ['surf', 'Из чего стены'], ['obst', 'На стенах'],
  ['likes', 'Нравится ♥'], ['nos', 'Не нравится'], ['pal', 'Палитра'], ['subj', 'Что нарисовать'], ['ttext', 'Надпись'], ['tlang', 'Язык надписи'],
  ['mood', 'Настроение'], ['who', 'Для кого'], ['skip', 'Чего не надо'], ['budget', 'Бюджет клиента'], ['when', 'Эскиз нужен'],
  ['place', 'Объект'], ['size', 'Размер'], ['style', 'Стиль'], ['colors', 'Цвета'],
  ['idea', 'Идея, пожелания'], ['must', 'Обязательно'], ['avoid', 'Не надо'], ['name', 'Утверждает'], ['phone', 'Телефон']]
const filled = cb => CLIENT.filter(([k]) => cb?.[k]).length
const join = v => Array.isArray(v) ? v.join(', ') : v
function cbValue(cb, k) {
  if (k === 'cat') return join(cb.cat) + (cb.sub ? ' → ' + join(cb.sub) : '')
  if (k === 'walls') return cb.walls.map((w, i) => `${i + 1}) ${[w.zone, w.size].filter(Boolean).join(', ')}`).join('; ')
  return join(cb[k])
}

function BriefChips({ value, onChange }) {
  const flip = (k, o) => { const cur = value[k] || []; onChange({ ...value, [k]: cur.includes(o) ? cur.filter(x => x !== o) : [...cur, o] }) }
  return <>{BRIEF.map(([k, name, opts]) => <div key={k} className="dtq"><span className="small muted">{name}</span>
    <div className="chips sub">{opts.map(o => <button key={o} type="button" className={(value[k] || []).includes(o) ? 'on' : ''} onClick={() => flip(k, o)}>{o}</button>)}</div></div>)}</>
}
const briefTags = b => BRIEF.flatMap(([k]) => b?.[k] || [])

// Материалы к ТЗ (HEAD 26.11): фото стен, развёртки, примеры, логотип — пачкой. Ложатся в папку сделки «ДИЗАЙН / Фото объекта».
const ROLE = { wall: 'Стена', logo: 'Логотип', ref: 'Пример' }
export function Materials({ dealId, canAdd, onCount }) {
  const [list, setList] = useState(null)
  const [busy, setBusy] = useState('')
  const [open, setOpen] = useState(null)
  const [all, setAll] = useState(false)
  const load = () => api(`/objects/${dealId}/files?kind=brief`).then(x => { setList(x); onCount?.(x.length) }, () => setList([]))
  useEffect(() => { api(`/design/deal/${dealId}/object`, { method: 'POST' }).then(load, () => setList([])) }, [dealId])
  const add = async files => {
    let bad = ''
    for (const [i, f] of [...files].entries()) {
      setBusy(`Загружаю ${i + 1} из ${files.length}: ${f.name}`)
      try { await uploadBig(dealId, 'brief', f, p => setBusy(`Загружаю ${i + 1} из ${files.length}: ${Math.round(p * 100)}%`)) } catch (e) { bad = `Не загрузилось «${f.name}»: ${e.message}` }
    }
    setBusy(bad); load()
  }
  const rows = list || []
  const [edit, setEdit] = useState(false)   // HEAD 04.12: метки «Стена / Логотип / Пример» и «Убрать»
  const [gone, setGone] = useState(0)
  const mark = (f, role) => api(`/design/files/${f.id}/role`, { method: 'POST', body: { role } }).then(load, e => setBusy(e.message))
  const drop = f => api(`/design/files/${f.id}/archive`, { method: 'POST' }).then(() => { setGone(0); load() }, e => setBusy(e.message))
  return <div className="dtmat">
    {canAdd && <div className="seg snapbtns"><CamLabel multi className="btnlike" onFiles={add}>📷 Снять</CamLabel>
      <label className="btnlike ghost">📎 Файлы пачкой
        <input type="file" multiple hidden onChange={e => { const f = [...e.target.files]; e.target.value = ''; f.length && add(f) }} /></label></div>}
    {busy && <p className="small muted">{busy}</p>}
    {!!rows.length && <div className="dtstrip">{(all || edit ? rows : rows.slice(0, 4)).map(f => <div key={f.id} className={'dtmi' + (edit ? ' on' : '')}>
      <button type="button" className="dtthumb" title={f.name} onClick={() => setOpen(f)}>
        {f.thumb ? <img src={f.thumb} alt="" loading="lazy" onError={e => { e.target.style.visibility = 'hidden' }} /> : <span>{(f.name.split('.').pop() || 'файл').slice(0, 4).toUpperCase()}</span>}
        {f.brief_role && <i className={'dtrole ' + f.brief_role}>{ROLE[f.brief_role]}</i>}</button>
      {edit && <div className="dtmiact">
        {(f.mime || '').startsWith('image/') && <select value={f.brief_role || ''} onChange={e => mark(f, e.target.value || null)}>
          <option value="">Метка…</option>{Object.entries(ROLE).map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select>}
        {gone === f.id ? <button type="button" className="mini" onClick={() => drop(f)}>Убрать?</button>
          : <button type="button" className="ghost mini" onClick={() => setGone(f.id)}>✕</button>}</div>}</div>)}
      {!all && !edit && rows.length > 4 && <button type="button" className="dtthumb more" onClick={() => setAll(true)}>+{rows.length - 4}</button>}</div>}
    {canAdd && !!rows.length && <p className="small muted dtmihint">{edit ? <>«Стена» — на ней ИИ рисует; «Логотип» — переносит как есть; «Пример» — образец манеры. «Убрать» — из задания и из ИИ, файл остаётся в архиве сделки. <a onClick={() => { setEdit(false); setGone(0) }}>Готово</a></>
      : <><a onClick={() => setEdit(true)}>Отметить стену и логотип · убрать лишнее</a>{rows.some(f => f.brief_role) ? '' : ' — без меток ИИ берёт за стену последнее фото'}</>}</p>}
    {list && !rows.length && !canAdd && <p className="small muted">Материалов пока нет.</p>}
    <Viewer f={open} onClose={() => setOpen(null)} list={rows.length > 1 ? rows : null} onNav={setOpen} />
  </div>
}

// Бриф клиенту ссылкой (HEAD 26.11): отправляют и МОП, и дизайнер — ссылка одна, ответы ложатся в эту же задачу.
// Без задания (HEAD 01.12): task = { dealId } — ссылка от сделки, задание дизайнеру заведётся, когда клиент ответит.
export function BriefLink({ task, onClose }) {
  const [url, setUrl] = useState('')
  const [msg, setMsg] = useState('')
  const draft = !task.id || task.status === 'brief'
  const path = draft ? `/bx/deals/${task.dealId || task.deal_id}/brief-link` : `/design/tasks/${task.id}/brief-link`
  useEffect(() => { api(path, { method: 'POST' }).then(r => setUrl(r.url), e => setMsg(e.message)) }, [path])
  const text = `Здравствуйте! Чтобы дизайнер ARTGAME точнее попал в ваш запрос, пройдите, пожалуйста, короткий бриф: 5 шагов, пара минут, только нажатия — стили выбираете по картинкам-примерам, можно сразу приложить фото стены: ${url}`
  const [self, setSelf] = useState(false)   // HEAD 04.12: заполнить бриф самим, если клиент не заполнил
  const token = url ? new URL(url, location.origin).searchParams.get('brief') : ''
  if (self && token) return <div className="cbover"><ClientBriefPage token={token} team onClose={() => { setSelf(false); onClose() }} /></div>
  const copy = () => navigator.clipboard?.writeText(text).then(() => setMsg('Скопировано — вставьте клиенту в переписку.'), () => setMsg('Не скопировалось — выделите текст и скопируйте вручную.'))
  return <Sheet title="Бриф клиенту" onClose={onClose}>
    <p className="small muted">Клиент открывает ссылку без входа, на русском или казахском, и отвечает нажатиями. {draft ? 'Задания на дизайн ещё нет: оно заведётся само, когда клиент ответит, срок — по ответу клиента. Фото стены лягут в папку сделки.' : `Ответы и фото стены сами попадут в задачу «${task.title}».`}</p>
    {url ? <><div className="dtlink">{text}</div>
      <button onClick={copy}>Скопировать сообщение</button>
      {navigator.share && <button className="ghost" onClick={() => navigator.share({ text }).catch(() => {})}>Поделиться…</button>}
      <p className="small muted">Клиент не заполняет? Ответь за него сам — по брифу точнее рисует ИИ.</p>
      <button className="ghost" onClick={() => setSelf(true)}>✍️ Заполнить бриф самим</button></> : !msg && <p className="muted small">Готовлю ссылку…</p>}
    {msg && <p className="small why">{msg}</p>}
  </Sheet>
}

// Что ответил клиент в брифе по ссылке
export function ClientBrief({ t }) {
  const cb = t.client_brief
  if (!cb) return t.brief_sent ? <p className="small muted">Бриф клиенту отправлен — ответа пока нет.</p> : null
  return <div className="dtbox"><p className="dtcap">{cb.by === 'team' ? 'Бриф · заполнила команда' : 'Бриф клиента'} · {dm(t.client_brief_at)}{cb.lang === 'kk' ? ' · қаз' : ''}</p>
    {CLIENT.filter(([k]) => cb[k]).map(([k, name]) => <div key={k} className="dtkv"><span className="muted">{name}</span><b>{cbValue(cb, k)}</b></div>)}
    {cb.cat && <p className="small muted">Отрасль клиент выбрал сам — те же категории, что «Категория проекта» в сделке. В Битрикс она сама не пишется: МОП ставит её в «Заполнить недостающее».</p>}</div>
}

// Вопросы дизайнера и ответы МОП по задаче
function Msgs({ t }) {
  if (!t.msgs?.length) return null
  return <div className="dtmsgs">{t.msgs.map(m => <div key={m.id} className={'dtmsg ' + m.kind}><span className="small muted">{m.by} · {dm(m.at)}</span><p>{m.text}</p></div>)}</div>
}



// Эскизы и материалы сделки (HEAD 26.11: «как выгрузить материал?»): дизайнер грузит файл прямо здесь, он сам ложится
// в папку сделки ДИЗАЙН на Диске. Ссылок руками нет. У сделки до стадии работы папки ещё нет — сервер заводит её сам.
export function DealFiles({ dealId, me }) {
  const [ok, setOk] = useState(null)
  useEffect(() => { api(`/design/deal/${dealId}/object`, { method: 'POST' }).then(() => setOk(true), () => setOk(false)) }, [dealId])
  if (ok === null) return <p className="muted small">Загрузка…</p>
  if (!ok) return <p className="small why">Не удалось открыть папку сделки. Обновите страницу; не поможет — напишите HEAD.</p>
  return <Gallery obj={{ id: dealId }} me={me} only={['design']} bare />
}

// То же для МОП, только посмотреть: что дизайнер уже загрузил.
function SeeFiles({ dealId }) {
  const [list, setList] = useState([])
  const [open, setOpen] = useState(null)
  const [all, setAll] = useState(false)
  useEffect(() => { api(`/objects/${dealId}/files?kind=design`).then(setList, () => setList([])) }, [dealId])
  if (!list.length) return null
  return <><p className="dtcap dtfiles">Эскизы · {list.length}</p>
    {(all ? list : list.slice(0, 3)).map(f => <div key={f.id} className="dtrow click" onClick={() => setOpen(f)}>
      {f.thumb ? <img className="dtthumb" src={f.thumb} alt="" /> : <span className="dtthumb">📄</span>}
      <div className="dtmain"><b>{f.name}</b><span className="small muted">{f.by} · {new Date(f.created_at).toLocaleDateString('ru-RU')}</span></div>
    </div>)}
    {list.length > 3 && <button className="ghost mini" onClick={() => setAll(!all)}>{all ? 'Свернуть ▴' : `Показать все ${list.length} ▾`}</button>}
    <Viewer f={open} onClose={() => setOpen(null)} /></>
}

// Окно «Нужен дизайн» (HEAD 26.11): ОДИН экран — что делаем, срок, материалы пачкой, лёгкий бриф кнопками и текст.
// Обязательны только название и срок эскиза; что МОП не знает — пропускает.
// HEAD 04.12: «нечаянно вылетел — чтобы введённые данные не терялись»: черновик на устройстве по сделке, пишется на каждое изменение,
// возвращается при повторном открытии, стирается после «Отправить». Материалы и так сразу в папке сделки.
const EMPTY = { title: '', deadline: '', start_on: '', urgent: false, brief: {}, note: '' }
const draftKey = id => 'artgame.needdesign.' + id
const readDraft = id => { try { const x = JSON.parse(localStorage.getItem(draftKey(id)) || 'null'); return x && typeof x === 'object' ? { ...EMPTY, ...x } : null } catch { return null } }
function NeedSheet({ dealId, onClose, onDone }) {
  const [saved] = useState(() => readDraft(dealId))
  const [v, setV0] = useState(saved || EMPTY)
  const setV = x => { setV0(x); try { localStorage.setItem(draftKey(dealId), JSON.stringify(x)) } catch { /* */ } }
  const clear = () => { try { localStorage.removeItem(draftKey(dealId)) } catch { /* */ } }
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const ready = v.title.trim().length >= 2 && !!v.deadline
  const send = link => { setErr(''); setBusy(true)
    api(`/bx/deals/${dealId}/design-tasks`, { method: 'POST', body: { title: v.title.trim(), note: v.note.trim() || null, urgent: v.urgent,
      deadline: v.deadline, start_on: v.start_on || null, brief: v.brief } })
      .then(t => { clear(); onDone(link ? t : null) }, e => { setErr(e.message); setBusy(false) }) }
  return <Sheet title="Нужен дизайн" onClose={onClose}>
    {saved && <p className="small muted">Вернул черновик, который ты не отправил. <a onClick={() => { clear(); setV0(EMPTY) }}>Начать заново</a></p>}
    <label>Что делаем</label>
    <input value={v.title} maxLength={120} placeholder="Например: школа, коридоры и столовая" onChange={e => setV({ ...v, title: e.target.value })} />
    <div className="dttwo"><div><label>Эскиз к</label><input type="date" min={today()} value={v.deadline} onChange={e => setV({ ...v, deadline: e.target.value })} /></div>
      <div><label>Старт работ</label><input type="date" min={today()} value={v.start_on} onChange={e => setV({ ...v, start_on: e.target.value })} /></div></div>
    <label className="dtcheck"><input type="checkbox" checked={v.urgent} onChange={e => setV({ ...v, urgent: e.target.checked })} /> Срочно</label>
    <h3 className="dth">Материалы</h3>
    <p className="small muted">Фото стен, развёртки, примеры, логотип — сколько угодно сразу. Лягут в папку сделки.</p>
    <Materials dealId={dealId} canAdd />
    <h3 className="dth">Лёгкий бриф · что знаешь</h3>
    <BriefChips value={v.brief} onChange={brief => setV({ ...v, brief })} />
    <label>Задача дизайнеру</label>
    <textarea rows={3} value={v.note} maxLength={2000} placeholder="Размеры стен, тема, пожелания клиента, чего не надо" onChange={e => setV({ ...v, note: e.target.value })} />
    {err && <p className="small why">{err}</p>}
    {!ready && <p className="small muted">Нужны название и срок эскиза — остальное по желанию.</p>}
    <button className="ghost" disabled={!ready || busy} onClick={() => send(true)}>🔗 Отправить и дать клиенту бриф ссылкой</button>
    <button disabled={!ready || busy} onClick={() => send(false)}>Отправить дизайнеру</button>
  </Sheet>
}

// Блок «Дизайн» в карточке сделки (МОП и HEAD): задачи, срок, вопросы дизайнера, бриф клиента. МОП ничего не утверждает.
export function DealDesign({ dealId }) {
  const [d, setD] = useState(null)
  const [add, setAdd] = useState(false)
  const [link, setLink] = useState(null)
  const [ans, setAns] = useState({})
  const [err, setErr] = useState('')
  const load = () => api(`/bx/deals/${dealId}/design-tasks`).then(setD, () => setD({ items: [], can_add: false, off: true }))
  useEffect(() => { load() }, [dealId])
  if (!d || d.off || (!d.can_add && !d.items.length)) return null
  const drop = t => api(`/design/tasks/${t.id}/cancel`, { method: 'POST' }).then(load, e => setErr(e.message))
  const act = (t, what) => api(`/design/tasks/${t.id}/${what}`, { method: 'POST' }).then(() => { load(); loadToday(true).catch(() => {}) }, e => setErr(e.message))
  const reply = t => { setErr(''); api(`/bx/deals/${dealId}/design-tasks/${t.id}/answer`, { method: 'POST', body: { text: (ans[t.id] || '').trim() } })
    .then(() => { setAns({ ...ans, [t.id]: '' }); load(); loadToday(true).catch(() => {}) }, e => setErr(e.message)) }
  return <div className="card dtdeal">
    <div className="head"><h3>Дизайн</h3>{!!d.items.length && <span className="badge">{d.items.length}</span>}</div>
    {d.items.map(t => { const due = dueOf(t); const q = t.ask_open && t.msgs[t.msgs.length - 1]
      return <div key={t.id} className="dttask">
        <div className="dtrow">
          <div className="dtmain"><b>{t.title}</b><span className="small muted">{who(t)}</span></div>
          {due && due.cls && <span className={'due' + due.cls}>{due.text}</span>}
          <span className={'tag' + tone(t.stage)}>{t.stage_name}</span>
          {d.can_add && t.stage === 'new' && <button className="pencil" aria-label="Убрать задачу" onClick={() => drop(t)}>✕</button>}
        </div>
        {t.drop && <div className="dtask dtdrop"><p className="dtcap">Дизайнер снял задание · {t.drop.by} · {dm(t.drop.at.slice(0, 10))}</p><p>{dropWhy(t)}</p>
          {d.can_add && <div className="dttwo">{!t.drop.seen ? <button className="ghost mini" onClick={() => act(t, 'seen')}>Понял</button> : <span className="small muted">Отмечено. Сделку закройте сами, если клиент ушёл.</span>}
            <button className="mini" onClick={() => act(t, 'revive')}>Снова нужен дизайн</button></div>}</div>}
        {t.client_brief && <details className="dtcb"><summary className="small">{t.client_brief.by === 'team' ? 'Бриф (заполнила команда) ▾' : 'Ответы клиента ▾'}</summary><ClientBrief t={t} /></details>}
        {(t.client_brief || t.sketches > 0) && <p className="small muted dtsub">{[t.client_brief ? `${t.client_brief.by === 'team' ? 'бриф заполнила команда' : 'клиент заполнил бриф'} ${dm(t.client_brief_at)} · ${filled(t.client_brief)} ответов` : '',
          t.sketches ? `эскизы: утверждено ${t.sketches_ok} из ${t.sketches}` : ''].filter(Boolean).join(' · ')}</p>}
        {q && <div className="dtask"><p className="dtcap">Вопрос от дизайнера · {q.by}</p><p>«{q.text}»</p>
          {d.can_add && <><textarea rows={2} maxLength={1000} placeholder="Ответ дизайнеру" value={ans[t.id] || ''} onChange={e => setAns({ ...ans, [t.id]: e.target.value })} />
            <button className="mini" disabled={(ans[t.id] || '').trim().length < 2} onClick={() => reply(t)}>Ответить</button></>}</div>}
        {d.can_add && !closed(t) && !t.client_brief && <button className="ghost mini dtbl" onClick={() => setLink(t)}>🔗 {t.brief_sent ? 'Ссылка на бриф клиенту' : 'Бриф клиенту ссылкой'}</button>}
      </div> })}
    {!d.items.length && <p className="small muted">Задач на дизайн по этой сделке пока нет. Бриф клиенту можно отправить и без задачи.</p>}
    <SeeFiles dealId={dealId} />
    {d.can_add && <button onClick={() => setAdd(true)}>+ Нужен дизайн</button>}
    {d.can_add && !d.items.some(t => t.status === 'active' || t.status === 'brief') && <button className="ghost" onClick={() => setLink({ dealId })}>🔗 Бриф клиенту ссылкой</button>}
    {d.can_add && <p className="small muted">Сделка остаётся на своей стадии. Эскизы утверждает дизайнер у себя — здесь видны срок, статус и вопросы.</p>}
    {err && <p className="small why">{err}</p>}
    {add && <NeedSheet dealId={dealId} onClose={() => { setAdd(false); load() }} onDone={t => { setAdd(false); load(); t && setLink(t) }} />}
    {link && <BriefLink task={link} onClose={() => { setLink(null); load() }} />}
  </div>
}

// Сколько открытых задач у дизайнера — чтобы «Дизайн» сразу открывал доску, когда на ней что-то есть.
export function useTaskCount() {
  const [n, setN] = useState(null)
  useEffect(() => { api('/design/tasks').then(d => setN(d.items.filter(t => !closed(t)).length), () => setN(0)) }, [])
  return n
}

const fresh = s => s && (Date.now() - new Date(s)) < 3 * 864e5
// «Ответили»: МОП ответил на вопрос или клиент заполнил бриф за последние три дня
const answered = t => !closed(t) && ((t.msgs?.length && t.msgs[t.msgs.length - 1].kind === 'answer' && fresh(t.msgs[t.msgs.length - 1].at)) || fresh(t.client_brief_at))

// «Кому написать» (HEAD 30.11: «дизайнер сам общается с клиентом, не усложняй»): подсказки в «Сегодня» дизайнера
// с готовым текстом клиенту. Кнопка копирует текст и открывает переписку сделки в Битриксе. Считается здесь же из задач.
const since = s => s ? Math.floor((Date.now() - new Date(s)) / 864e5) : 0
const objName = t => cleanTitle(t.deal_title, t.deal_id) || t.title
function nudgesOf(rows) {
  const out = []
  for (const t of rows) {
    const n = left(t.deadline), quiet = since(t.updated)
    if (t.stage === 'wait' && quiet >= 3)
      out.push({ t, why: `клиент молчит ${days(quiet)}`, text: `Здравствуйте! Это дизайнер ARTGAME по проекту «${objName(t)}». Подскажите, пожалуйста, удалось посмотреть эскиз? Если есть правки — пришлите одним сообщением, я сразу внесу.` })
    else if (t.stage === 'fix' && t.rounds >= 3)
      out.push({ t, why: `уже ${t.rounds}-й круг правок`, text: `Здравствуйте! Чтобы быстрее выйти на финальный вариант по «${objName(t)}», соберите, пожалуйста, все оставшиеся правки одним списком — внесу их за один раз.` })
    else if (['new', 'urgent', 'work', 'info'].includes(t.stage) && !t.client_brief && !t.brief_sent && !t.materials && !t.note)
      out.push({ t, why: 'нет ТЗ и материалов', brief: true })
    else if (['new', 'urgent', 'work', 'fix'].includes(t.stage) && n != null && n >= 0 && n <= 1 && !t.sketches)
      out.push({ t, why: `эскиз нужен ${n ? 'завтра' : 'сегодня'}, файла ещё нет`, text: `Здравствуйте! Это дизайнер ARTGAME. Эскиз по «${objName(t)}» пришлю ${n ? 'завтра' : 'сегодня до конца дня'}. Если появились пожелания — напишите, учту.` })
  }
  return out
}
function Nudges({ rows, onBrief }) {
  const [all, setAll] = useState(false)
  const [msg, setMsg] = useState('')
  const list = nudgesOf(rows)
  if (!list.length) return null
  const send = x => (navigator.clipboard?.writeText(x.text) || Promise.reject()).then(() => { setMsg(`Текст для № ${x.t.deal_id} скопирован — вставьте клиенту.`); x.t.bitrix && openUrl(x.t.bitrix) },
    () => setMsg('Не скопировалось — выделите текст и скопируйте вручную.'))
  return <div className="card dtnudge"><p className="dtcap">Кому написать · {list.length}</p>
    {(all ? list : list.slice(0, 4)).map(x => <div key={x.t.id} className="dtnrow">
      <div className="dtmain"><b>№ {x.t.deal_id} {objName(x.t)} · {x.t.title}</b><span className="small why">{x.why}</span>
        {x.text && <span className="small muted dtntext">«{x.text}»</span>}</div>
      {x.brief ? <button className="ghost mini" onClick={() => onBrief(x.t)}>Бриф клиенту</button>
        : <button className="mini" onClick={() => send(x)}>Скопировать и открыть переписку</button>}
    </div>)}
    {!all && list.length > 4 && <button className="ghost mini" onClick={() => setAll(true)}>Ещё {list.length - 4}</button>}
    {msg && <p className="small ok">{msg}</p>}
  </div>
}

// Место дизайнера (HEAD 26.11): сверху «Сегодня» — что горит, кого ждём, новые, единицы месяца; ниже доска со сроками.
// Дизайнер видит свои и неразобранные, Главный и HEAD — все.
export function TaskBoard({ team, me, onUnits }) {
  const [d, setD] = useState(null)
  const [u, setU] = useState(null)
  const [err, setErr] = useState('')
  const [only, setOnly] = useState('')
  const [open, setOpen] = useState(null)
  const [over, setOver] = useState('')
  const [msg, setMsg] = useState('')
  const [showDrop, setShowDrop] = useState(false)
  const [briefFor, setBriefFor] = useState(null)
  const [dropAsk, setDropAsk] = useState(null)   // перенос в «Неактуально» мышью — сперва причина
  const drag = useRef(null), wide = useWide()
  // открытая карточка берёт свежие данные с доски (дизайнер проекта сменился — исполнитель задания тоже)
  const load = () => { api('/design/units').then(setU, () => setU(null)); return api('/design/tasks').then(x => { setD(x); setOpen(o => o && (x.items.find(t => t.id === o.id) || o)) }, e => setErr(e.message)) }
  useEffect(() => { load() }, [])
  if (err) return <div className="card"><p className="small why">{err}</p></div>
  if (!d) return <div className="card"><p className="muted">Загружаю…</p></div>
  const live = d.items.filter(t => !closed(t)), gone = d.items.filter(t => t.stage === 'drop')
  const mine = live.filter(t => t.designer_id === d.me || (t.co_ids || []).includes(d.me)), free = live.filter(t => !t.designer_id)
  const scope = only === 'mine' ? mine : only === 'free' ? free : only === 'wait' ? live.filter(t => t.stage === 'wait') : only === 'new' ? live.filter(t => t.stage === 'new' || t.stage === 'urgent') : d.items.filter(t => t.stage !== 'drop')
  const order = ['urgent', 'work', 'fix', 'info', 'new', 'wait', 'mop', 'done']
  const name = Object.fromEntries(d.stages.map(s => [s.id, s.name]))
  const groups = order.map(k => [k, scope.filter(t => t.stage === k)]).filter(([, rows]) => rows.length)
  const hot = live.filter(burns), back = live.filter(answered)
  // загрузка по дизайнерам — Главному и HEAD: сколько задач и сколько просрочено
  const loadBy = Object.entries(live.reduce((a, t) => { const n = t.designer ? t.designer.split(' ')[0] : 'не назначен'; a[n] = a[n] || [0, 0]; a[n][0]++; if (dueOf(t)?.cls === ' late') a[n][1]++; return a }, {}))
    .map(([n, [c, l]]) => [n, c, l]).sort((a, b) => b[1] - a[1])
  const canMove = t => d.all || !t.designer_id || t.designer_id === d.me
  const drop = col => { const t = d.items.find(x => x.id === drag.current); drag.current = null; setOver('')
    const [id, title, stages] = [...COLS, ['drop', 'Неактуально', ['drop']]].find(c => c[0] === col)
    if (!t || stages.includes(t.stage)) return
    if (id === 'drop') { if (t.stage !== 'done') setDropAsk(t); return }
    if (t.stage === 'drop') { setOpen(t); return }    // из «Неактуально» возвращают кнопкой в карточке
    if (id === 'done' && !window.confirm(`№ ${t.deal_id}: дизайн утверждён клиентом?`)) return
    api(`/design/tasks/${t.id}`, { method: 'POST', body: { stage: id } }).then(() => { setMsg(`№ ${t.deal_id} → «${title}»`); load() }, e => setMsg(`№ ${t.deal_id} не перенесена: ${e.message}`)) }
  const waitN = live.filter(t => t.stage === 'wait').length, newN = live.filter(t => t.stage === 'new' || t.stage === 'urgent').length
  const Row = ({ t, k, tag }) => { const due = dueOf(t)
    return <div className="dtrow click" onClick={() => setOpen(t)}>
      <div className="dtmain"><b>№ {t.deal_id} {cleanTitle(t.deal_title, t.deal_id)} · {t.title}</b>
        <span className="small muted">{[t.city, [t.size ? t.size.toUpperCase() : '', unitText(t)].filter(Boolean).join(' · '), t.deadline ? 'эскиз к ' + dm(t.deadline) : 'без срока', t.rounds ? `правки, круг ${t.rounds}` : '',
          t.sketches ? `эскизы ${t.sketches_ok} из ${t.sketches}` : '', t.client_brief ? 'бриф клиента ✓' : '', t.materials ? `материалы ${t.materials}` : '',
          d.all ? (t.designer || 'не назначен') : !t.designer_id ? 'свободна' : t.designer_id !== d.me && (t.co_ids || []).includes(d.me) ? `второй дизайнер, ведёт ${t.designer}` : ''].filter(Boolean).join(' · ')}</span></div>
      {tag ? <span className="tag none">{tag}</span> : t.ask_open ? <span className="due wait">ждём МОП</span> : due ? <span className={'due' + due.cls}>{due.text}</span> : k === 'new' ? <span className="tag none">взять</span> : null}
    </div> }
  return <>
    <div className="card dttoday">
      <div className="head"><h2>Сегодня{me?.full_name ? ', ' + me.full_name.split(' ')[0] : ''}</h2><button className="ghost mini" onClick={() => { setD(null); load() }}>Обновить</button></div>
      <div className="tiles">
        <button className={'dttile' + (hot.length ? ' hot' : '')} onClick={() => setOnly('')}><b>{hot.length}</b><span>горит срок</span></button>
        <button className={'dttile' + (only === 'wait' ? ' on' : '')} onClick={() => setOnly(only === 'wait' ? '' : 'wait')}><b>{waitN}</b><span>жду клиента</span></button>
        <button className={'dttile' + (only === 'new' ? ' on' : '')} onClick={() => setOnly(only === 'new' ? '' : 'new')}><b>{newN}</b><span>{newN === 1 ? 'новая' : 'новые'}</span></button>
      </div>
      {u && <p className="small muted dtunits">Мои единицы за месяц: <b>{num(u.mine || 0)}</b>{u.norm ? ` из ${num(u.norm)}` : ''} · в работе ещё <b>{num(mine.filter(t => !t.unit_got).reduce((a, t) => a + (t.unit || 0), 0))}</b>
        {onUnits && <button className="ghost mini dtmore" onClick={onUnits}>Подробнее</button>}</p>}
      <div className="dtbtns aibar"><AiBar head={d.all} /></div>
      {d.all && !!loadBy.length && <p className="small muted dtload">Загрузка: {loadBy.map(([n, c, l], i) => <span key={n}>{i ? ' · ' : ''}{n} <b>{c}</b>{l ? <i> просрочено {l}</i> : null}</span>)}</p>}
    </div>
    {!only && <Nudges rows={live.filter(t => t.designer_id === d.me || (!d.all && !t.designer_id))} onBrief={setBriefFor} />}
    {!!hot.length && !only && !wide && <div className="card dtstage urgent dthot"><p className="dtcap">Горит · {hot.length}</p>{hot.map(t => <Row key={t.id} t={t} />)}</div>}
    {!!back.length && !only && <div className="card dtstage dtback"><p className="dtcap">Ответили · {back.length}</p>{back.map(t => <Row key={t.id} t={t} tag={fresh(t.client_brief_at) ? 'бриф клиента' : 'ответ МОП'} />)}</div>}
    <div className="chips scroll">
      <button className={!only ? 'on' : ''} onClick={() => setOnly('')}>Все <span>{live.length}</span></button>
      <button className={only === 'mine' ? 'on' : ''} onClick={() => setOnly(only === 'mine' ? '' : 'mine')}>Мои <span>{mine.length}</span></button>
      <button className={only === 'free' ? 'on' : ''} onClick={() => setOnly(only === 'free' ? '' : 'free')}>Свободные <span>{free.length}</span></button>
    </div>
    {wide ? <>
      {msg && <div className="toast kbmsg">{msg}</div>}
      <div className="kb dtkb">{COLS.map(([id, title, stages]) => { const rows = scope.filter(t => stages.includes(t.stage))
        return <div key={id} className={'kcol dtcol ' + id + (over === id ? ' over' : '') + (rows.length ? '' : ' empty')}
          onDragOver={e => { e.preventDefault(); if (over !== id) setOver(id) }} onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget)) setOver('') }}
          onDrop={e => { e.preventDefault(); drop(id) }}>
          <div className="khead"><span>{title}</span><b>{rows.length}</b></div>
          {rows.map(t => { const due = dueOf(t)
            return <div key={t.id} className={'kc' + (burns(t) ? ' hotc' : '')} draggable={canMove(t)} onClick={() => setOpen(t)}
              onDragStart={e => { drag.current = t.id; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(t.id)) }} onDragEnd={() => setOver('')}>
              <div className="kn">№ {t.deal_id}{t.city ? ` · ${t.city}` : ''}</div>
              <div className="kt">{cleanTitle(t.deal_title, t.deal_id)} · {t.title}</div>
              <div className="dtkmeta">{t.size && <span className="tag">{t.size.toUpperCase()}{unitText(t) ? ' · ' + unitText(t) : ''}</span>}
                {SUB[t.stage] && <span className={'tag' + (t.stage === 'urgent' ? ' hott' : '')}>{SUB[t.stage]}</span>}
                {t.ask_open ? <span className="due wait">ждём МОП</span> : due ? <span className={'due' + due.cls}>{due.text}</span> : null}</div>
              <div className="kw">{[t.deadline ? 'эскиз к ' + dm(t.deadline) : '', t.rounds ? `круг ${t.rounds}` : '', t.sketches ? `эскизы ${t.sketches_ok} из ${t.sketches}` : '',
                d.all ? (t.designer ? t.designer.split(' ')[0] : 'не назначен') : (t.designer_id ? '' : 'свободна')].filter(Boolean).join(' · ')}</div>
            </div> })}
          {!rows.length && <div className="kempty">Пусто</div>}
        </div> })}
        <div className={'kcol dtcol drop' + (over === 'drop' ? ' over' : '') + (showDrop ? '' : ' fold')}
          onDragOver={e => { e.preventDefault(); if (over !== 'drop') setOver('drop') }} onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget)) setOver('') }}
          onDrop={e => { e.preventDefault(); drop('drop') }}>
          <button className="khead dtfold" onClick={() => setShowDrop(!showDrop)} title="Слившиеся клиенты и неактуальные сделки"><span>Неактуально</span><b>{gone.length}</b></button>
          {showDrop ? gone.map(t => <div key={t.id} className="kc gone" onClick={() => setOpen(t)}>
            <div className="kn">№ {t.deal_id}{t.city ? ` · ${t.city}` : ''}</div>
            <div className="kt">{cleanTitle(t.deal_title, t.deal_id)} · {t.title}</div>
            <div className="kw">{dropWhy(t)}</div></div>) : <div className="kempty">{over === 'drop' ? 'Отпустите — спрошу причину' : 'Сюда — слившихся'}</div>}
        </div></div>
      <p className="small muted kbhint">Карточку тяните мышью в другую колонку. «Утверждено» спросит подтверждение, «Неактуально» — причину; задание вернётся МОП. На телефоне эта доска — списком.</p>
    </> : groups.map(([k, rows]) => <div key={k} className={'card dtstage ' + k}>
      <p className="dtcap">{name[k]} · {rows.length}</p>
      {rows.map(t => <Row key={t.id} t={t} k={k} />)}
    </div>)}
    {!wide && !!gone.length && !only && <div className="card dtstage drop">
      <button className="dtcap dtfold" onClick={() => setShowDrop(!showDrop)}>Неактуально · {gone.length} {showDrop ? '▾' : '▸'}</button>
      {showDrop && gone.map(t => <Row key={t.id} t={t} tag="снято" />)}</div>}
    {!scope.length && <div className="card"><p className="small muted">{d.items.length ? 'Здесь пусто.' : 'Задач пока нет. Они появятся здесь, когда МОП нажмёт «Нужен дизайн» в карточке сделки.'}</p></div>}
    {open && <TaskSheet t={open} d={d} team={team} me={me} onClose={() => setOpen(null)} onDone={x => { setOpen(x || null); load() }} />}
    {briefFor && <BriefLink task={briefFor} onClose={() => { setBriefFor(null); load() }} />}
    {dropAsk && <DropSheet t={dropAsk} reasons={d.drop_reasons} onClose={() => setDropAsk(null)} onDone={() => { setMsg(`№ ${dropAsk.deal_id} → «Неактуально», МОП увидит`); setDropAsk(null); load() }} />}
  </>
}

// Карточка задачи (HEAD 26.11): сверху всё ТЗ в одном месте — от МОП, от клиента, материалы, вопросы; ниже эскизы и решение.
// Два дизайнера на задании (Глеб 01.12): до «Утверждено» прямо в задании — второй дизайнер и доли единицы ползунком,
// тот же блок, что в карточке проекта. Ставят Главный дизайнер, HEAD и дизайнер этого задания.
function TaskDesigners({ t, onSaved }) {
  const [d, setD] = useState(null)
  const load = () => api(`/design/deal/${t.deal_id}/object`, { method: 'POST' }).then(() => api(`/design/object/${t.deal_id}`)).then(setD, () => setD(null))
  useEffect(() => { load() }, [t.deal_id])
  if (!d || (!d.can_designers && (d.designers || []).length < 2)) return null
  return <div className="dtbox"><ProjectDesigners id={t.deal_id} d={d} onSaved={() => { load(); onSaved?.() }} defLead={t.designer_id} /></div>
}

function TaskSheet({ t, d, team, me, onClose, onDone }) {
  const [err, setErr] = useState('')
  const [ask, setAsk] = useState(null)
  const [tz, setTz] = useState(null)
  const [link, setLink] = useState(false)
  const [off, setOff] = useState(false)
  const post = (path, body, close) => { setErr(''); return api(path, { method: 'POST', body }).then(x => { setAsk(null); setTz(null); onDone(close ? null : x) }, e => setErr(e.message)) }
  const save = (body, close) => post(`/design/tasks/${t.id}`, body, close)
  const mine = d.all || !t.designer_id || t.designer_id === d.me || (t.co_ids || []).includes(d.me)   // второй дизайнер проекта — тоже его
  if (t.stage === 'drop') return <Sheet title={`№ ${t.deal_id} · ${t.title}`} onClose={onClose}>
    <p className="small muted">{cleanTitle(t.deal_title, t.deal_id)} · задача от {t.by}</p>
    <div className="dtbox dtdrop"><p className="dtcap">Неактуально · {t.drop.by} · {dm(t.drop.at.slice(0, 10))}</p><p>{dropWhy(t)}</p>
      <p className="small muted">{t.drop.seen ? 'МОП видел.' : 'МОП видит это у себя в «Сегодня».'} Если клиент вернулся — верните задание на доску.</p></div>
    {err && <p className="small why">{err}</p>}
    {mine && <button onClick={() => post(`/design/tasks/${t.id}/revive`, {}, false)}>Вернуть в работу</button>}
  </Sheet>
  const due = dueOf(t), tags = briefTags(t.brief)
  return <Sheet title={`№ ${t.deal_id} · ${t.title}`} onClose={onClose}>
    <p className="small muted">{cleanTitle(t.deal_title, t.deal_id)}{t.city && !cleanTitle(t.deal_title, t.deal_id).includes(t.city) ? ' — ' + t.city : ''} · задача от {t.by}</p>
    <div className="dtmeta">{t.size && <span className="tag">{t.size.toUpperCase()}</span>}
      {t.unit_got ? <span className="tag okt">{num(t.unit)} ед. засчитано</span> : t.unit ? <span className="tag">за проект {num(t.unit)} ед.</span> : <span className="tag none">размер не указан — единиц 0</span>}
      <span className={'tag' + (due?.cls === ' late' ? ' hott' : '')}>{t.deadline ? 'эскиз к ' + dm(t.deadline) : 'срок не указан'}{due && t.stage !== 'wait' && left(t.deadline) > 1 ? ` · осталось ${due.text}` : due ? ` · ${due.text}` : ''}</span>
      {t.start_on && <span className="tag">старт {dm(t.start_on)}</span>}
      {t.rounds > 0 && <span className={'tag' + (t.rounds >= 2 ? ' hott' : '')}>правки, круг {t.rounds}</span>}</div>

    <div className="dtbox"><p className="dtcap">ТЗ от МОП · {t.by}</p>
      {!!tags.length && <div className="dtmeta">{tags.map(x => <span key={x} className="tag">{x}</span>)}</div>}
      {t.note ? <p className="dtnote">{t.note}</p> : !tags.length && <p className="small muted">МОП ничего не написал — спросите кнопкой «Вопрос МОП».</p>}
      {t.tz_by && <p className="small muted">дополнил(а) {t.tz_by}</p>}</div>
    <ClientBrief t={t} />
    <MeasureView dealId={t.deal_id} />
    <p className="dtcap dtfiles">Материалы{t.materials ? ` · ${t.materials}` : ''}</p>
    <Materials dealId={t.deal_id} canAdd={mine} />
    <AiDrafts t={t} mine={mine} />
    <Msgs t={t} />
    {ask != null ? <div className="dtbox"><label>Вопрос МОП</label>
      <textarea rows={2} autoFocus maxLength={1000} placeholder="Например: логотип есть в векторе?" value={ask} onChange={e => setAsk(e.target.value)} />
      <p className="small muted">МОП увидит вопрос у себя в «Сегодня». Задача уйдёт в «Сбор информации» и вернётся, когда он ответит.</p>
      <div className="dttwo"><button className="ghost" onClick={() => setAsk(null)}>Отмена</button><button disabled={ask.trim().length < 2} onClick={() => post(`/design/tasks/${t.id}/ask`, { text: ask.trim() })}>Спросить</button></div></div>
      : tz != null ? <div className="dtbox"><label>Дополнить ТЗ</label>
        <BriefChips value={tz.brief} onChange={brief => setTz({ ...tz, brief })} />
        <textarea rows={4} maxLength={2000} value={tz.note} placeholder="Что выяснили из переписки с клиентом" onChange={e => setTz({ ...tz, note: e.target.value })} />
        <div className="dttwo"><button className="ghost" onClick={() => setTz(null)}>Отмена</button><button onClick={() => save({ note: tz.note, brief: tz.brief })}>Сохранить ТЗ</button></div></div>
        : <div className="dtbtns">
          {t.bitrix && <button className="ghost mini" onClick={() => openUrl(t.bitrix)}>Переписка</button>}
          {mine && t.stage !== 'done' && <button className="ghost mini" onClick={() => setAsk('')}>Вопрос МОП</button>}
          {mine && <button className="ghost mini" onClick={() => setTz({ note: t.note, brief: t.brief || {} })}>Дополнить ТЗ</button>}
          {mine && t.stage !== 'done' && !t.client_brief && <button className="ghost mini" onClick={() => setLink(true)}>Бриф клиенту</button>}
        </div>}

    <h3 className="dth">Эскизы{t.sketches ? ` · утверждено ${t.sketches_ok} из ${t.sketches}` : ''}</h3>
    <p className="small muted">Загрузите файл — он сам ляжет в папку сделки «ДИЗАЙН». «В работу» у файла — этот эскиз увидят МОП, ГИП и бригада.</p>
    <DealFiles dealId={t.deal_id} me={me} />
    <label>Стадия</label>
    <select value={t.stage} disabled={!mine} onChange={e => save({ stage: e.target.value })}>{d.stages.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
    {/* HEAD 03.12: верхний выбор «Дизайнер» убран — исполнителя ставят в блоке «Дизайнер проекта» ниже (Назначить / Изменить) */}
    {!d.all && !t.designer_id && <button className="ghost" onClick={() => save({ designer_id: d.me, stage: t.stage === 'new' ? 'work' : t.stage })}>Беру в работу</button>}
    <div className="dttwo"><div><label>Размер</label>
      <select value={t.size} disabled={!mine} onChange={e => save({ size: e.target.value || null })}><option value="">—</option>{d.sizes.map(s => <option key={s} value={s}>{s.toUpperCase()}{d.units?.[s] ? ` · ${num(d.units[s])} ед.` : ''}</option>)}</select></div>
      <div><label>Срок</label><input type="date" value={t.deadline} disabled={!mine} onChange={e => save({ deadline: e.target.value || null })} /></div></div>
    <TaskDesigners t={t} onSaved={() => onDone(t)} />
    {err && <p className="small why">{err}</p>}
    {mine && t.stage !== 'done' && <div className="dttwo dtacts">
      {t.stage !== 'wait' ? <button className="ghost" onClick={() => save({ stage: 'wait' })}>Жду клиента</button> : <button className="ghost" onClick={() => save({ stage: 'work' })}>Клиент ответил</button>}
      {t.stage !== 'fix' ? <button className="ghost" onClick={() => save({ stage: 'fix' })}>Правки</button> : <span />}
    </div>}
    {mine && t.stage !== 'done' && <div className="dttwo dtacts"><button className="ghost" onClick={() => setOff(true)}>Неактуально</button>
      <button className="okbtn" onClick={() => save({ stage: 'done' }, true)}>Утверждено</button></div>}
    <p className="small muted">«Жду клиента» ставит срок на паузу. После «Утверждено» МОП видит строку «передай в производство». Единица одна за проект и засчитывается, когда проект ушёл в производство.</p>
    {link && <BriefLink task={t} onClose={() => { setLink(false); onDone(t) }} />}
    {off && <DropSheet t={t} reasons={d.drop_reasons} onClose={() => setOff(false)} onDone={() => { setOff(false); onDone(null) }} />}
  </Sheet>
}

// «Неактуально» (HEAD 30.11, пожелание дизайнеров): причина в одно касание; задание уходит с доски, МОП видит в «Сегодня»
function DropSheet({ t, reasons, onClose, onDone }) {
  const [why, setWhy] = useState('')
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const send = () => { setErr(''); api(`/design/tasks/${t.id}/drop`, { method: 'POST', body: { reason: why, note: note.trim() || null } }).then(onDone, e => setErr(e.message)) }
  return <Sheet title={`Неактуально · № ${t.deal_id}`} onClose={onClose}>
    <p className="small muted">{cleanTitle(t.deal_title, t.deal_id)} · {t.title}</p>
    <label>Почему</label>
    <div className="chips">{(reasons || []).map(r => <button key={r.id} type="button" className={why === r.id ? 'on' : ''} onClick={() => setWhy(r.id)}>{r.name}</button>)}</div>
    <textarea rows={2} maxLength={500} placeholder={why === 'other' ? 'Коротко, почему (обязательно)' : 'Комментарий для МОП (по желанию)'} value={note} onChange={e => setNote(e.target.value)} />
    <p className="small muted">Задание уйдёт в «Неактуально», МОП увидит строку в «Сегодня». Клиент вернулся — задание можно вернуть в работу.</p>
    {err && <p className="small why">{err}</p>}
    <button disabled={!why || (why === 'other' && note.trim().length < 3)} onClick={send}>Снять задание</button>
  </Sheet>
}
