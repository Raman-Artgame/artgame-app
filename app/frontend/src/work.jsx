import { ProgressFix, ShiftSliders, STAGES, partsBody, partsM2 } from './tabel.jsx'
import { Vid } from './vid.jsx'
import React, { useEffect, useRef, useState } from 'react'
import { StatusMark, Receipt } from './ui.jsx'
import { api, testAs, uuid, viewAs } from './api.js'
import { clearFailed, draftDel, draftGet, draftPut, enqueue, failed, flush, pending, queueInfo, queued, unsaved } from './queue.js'
import { startViewAs } from './head.jsx'
import { BOSS, HINT_TITLE, hintsFor } from './hints.js'
import { MoveShift, MoveExpense, Moves, ObjSearch } from './shiftmove.jsx'
import { CamLabel } from './camera.jsx'
import { MAX_WALLS, VideoSnap, VideoTips, WallShot, hasVid, sendVideo, tiny, wallReady } from './shotvideo.jsx'
import { DesignReport, reportBody, reportOk } from './designday.jsx'
import { FbFiles } from './feedback.jsx'
import { ProdReview } from './production.jsx'
import { Quick, QuickHome } from './quick.jsx'

const ZONE = { mural: 'Роспись', print: 'Печать', design: 'Дизайн', sales: 'Продажи' }
const PRINT_ROLES = ['print_master', 'print_operator']
// HEAD 08.12 (Арслан Бектемир): зона смены — по роли. Зоны идут по алфавиту (mural раньше print), и оператор принтера
// с второй ролью саппорта начинал смену в «Росписи»: этапы и норма как у художника. Роль печати → «Печать», остальные → «Роспись».
const zoneOf = (d, role) => { const z = PRINT_ROLES.includes(role) ? 'print' : 'mural'; return d.zones.includes(z) ? z : d.zones[0] }
const ROLE_T = { support: 'Саппорт', artist: 'Художник', artist_pro: 'Художник Про', lead_artist: 'Главный художник',
  print_operator: 'Оператор печати', print_master: 'Мастер печати' }
const ST = { open: 'идёт', submitted: 'на проверке', approved: 'принято', rejected: 'отказ', cancelled: 'отменено' }
const local = d => { const x = new Date(d); x.setMinutes(x.getMinutes() - x.getTimezoneOffset()); return x.toISOString().slice(0, 16) }
const iso = v => new Date(v).toISOString()
const money = n => Number(n).toLocaleString('ru-RU') + ' ₸'

// Чек сжимаем на телефоне (до 1600 px, JPEG): быстрее уходит при плохой сети и помещается в офлайн-очередь.
export function shrink(file) {
  return new Promise((ok, fail) => {
    const img = new Image()
    img.onload = () => {
      const k = Math.min(1, 1600 / Math.max(img.width, img.height))
      const c = document.createElement('canvas'); c.width = img.width * k; c.height = img.height * k
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height)
      URL.revokeObjectURL(img.src); ok(c.toDataURL('image/jpeg', 0.75))
    }
    img.onerror = fail
    img.src = URL.createObjectURL(file)
  })
}

function useDict() {
  const [d, setD] = useState(null)
  useEffect(() => { api('/work/dict').then(d => { setD(d); localStorage.setItem('artgame.dict', JSON.stringify(d)) },
    () => setD(JSON.parse(localStorage.getItem('artgame.dict') || 'null'))) }, [])
  return d
}

function Common({ d, v, set }) {
  return <>
    <label className="muted">Объект</label>
    <select value={v.object_id} onChange={e => set({ ...v, object_id: +e.target.value })}>
      {d.objects.map(o => <option key={o.id} value={o.id}>{o.id ? `№${o.id} · ` : ''}{o.title}{o.city ? ` — ${o.city}` : ''}</option>)}
    </select>
    {d.zones.length > 1 && <>
      <label className="muted">Зона</label>
      <select value={v.zone_code} onChange={e => set({ ...v, zone_code: e.target.value })}>
        {d.zones.map(z => <option key={z} value={z}>{ZONE[z]}</option>)}
      </select></>}
  </>
}

const CX = [['easy', 'Лёгкий'], ['medium', 'Средний'], ['hard', 'Сложный'], ['author', 'Авторский']]
const pct = k => Math.round(k * 100) + '%'
// «7 нояб., 09:00–18:00» — без секунд, с концом смены
export const when = (a, b) => new Date(a).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) +
  (b ? '–' + new Date(b).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' }) +
    (new Date(b).toDateString() !== new Date(a).toDateString() ? ' след. дня' : '') + ` · ${Math.round((new Date(b) - new Date(a)) / 36e5 * 10) / 10} ч` : '')
const m2 = x => Number(x).toLocaleString('ru-RU', { maximumFractionDigits: 2 })


const LKEY = 'artgame.shift.open'

// Черновик формы смены на телефоне (Маликов 05.12: свернул приложение — снятые видео и фото стен обнулились).
// Пишем в IndexedDB через секунду после изменения и сразу при сворачивании; при открытии возвращаем. Ссылка на видео
// (blob:) после перезапуска не живёт — показываем само видео из data:. «Проверяю общий план…» на середине — «не проверено».
const fixWall = w => ({ ...w, ...(w.vid?.data ? { vid: { data: w.vid.data, url: w.vid.data } } : w.vid?.big ? { vid: { ...w.vid, url: URL.createObjectURL(w.vid.big) } } : {}), ...(w.frame === 'checking' ? { frame: 'unchecked' } : {}) })
function useDraft(key, value, restore) {
  const [back, setBack] = useState(false)   // черновик возвращён
  const loaded = useRef(false)
  const cur = useRef(value)
  cur.current = value
  useEffect(() => {
    if (!key) return
    loaded.current = false
    draftGet(key).then(x => { if (x?.val && Date.now() - (x.at || 0) < 16 * 3600e3) { restore(x.val); setBack(true) } }).finally(() => { loaded.current = true })
  }, [key])
  useEffect(() => {
    if (!key || !loaded.current) return
    const t = setTimeout(() => draftPut(key, { at: Date.now(), val: value }), 1000)
    return () => clearTimeout(t)
  }, [key, value])
  useEffect(() => {
    if (!key) return
    const hide = () => { if (document.visibilityState === 'hidden' && loaded.current) draftPut(key, { at: Date.now(), val: cur.current }) }
    document.addEventListener('visibilitychange', hide); window.addEventListener('pagehide', hide)
    return () => { document.removeEventListener('visibilitychange', hide); window.removeEventListener('pagehide', hide) }
  }, [key])
  return back
}
const Back = ({ on }) => on ? <p className="small okline">↩︎ Вернул снятое до сворачивания приложения — фото и видео на месте.</p> : null
const loadOpen = () => { try { return JSON.parse(localStorage.getItem(LKEY) || 'null') } catch { return null } }
const saveOpen = v => { try { v ? localStorage.setItem(LKEY, JSON.stringify(v)) : localStorage.removeItem(LKEY) } catch { /* без памяти */ } }
const hm = ms => { const m = Math.max(0, Math.floor(ms / 60000)); return `${Math.floor(m / 60)} ч ${String(m % 60).padStart(2, '0')} мин` }
const LV = Object.fromEntries(CX)

// Живая карточка объекта (HEAD 08.11): что предстоит — условия из сделки (без выбора), сложность по сумме, если МОП не указал,
// эскизы с Диска (утверждённые первыми), карта, ход работ по сменам, этапы, фото «до / после». Тап по картинке — на весь экран.
const SRC = { calc: 'из расчёта МОП', price: 'оценка по сумме сделки' }
export function Promo({ id, zone, compact, onData, role }) {
  const [got, setGot] = useState(null)   // { key, c } — карточка вместе с тем, чья она
  const [big, setBig] = useState(null)
  useEffect(() => { if (!big) return; const k = e => { if (e.key === 'Escape') setBig(null) }; document.addEventListener('keydown', k); return () => document.removeEventListener('keydown', k) }, [big])   // Esc закрывает (HEAD 03.12)
  const [ba, setBa] = useState(50)
  // Маликов 23.12 «выбираю Косшы, отображается Якудза»: на слабой сети оставалась карточка прежнего объекта, а его поздний ответ
  // затирал новую. Показываем только карточку выбранного объекта, ответ по прежнему не берём, условия («Дорога») тоже сбрасываем.
  const key = `${id}|${zone || 'mural'}`
  useEffect(() => {
    if (!id) return
    let live = true
    onData?.({})
    api(`/work/object/${id}?zone=${zone || 'mural'}`).then(x => { if (live) { setGot({ key, c: x }); onData?.(x) } }, () => { if (live) setGot({ key, c: null }) })
    return () => { live = false }
  }, [id, zone])
  const c = got?.key === key ? got.c : null
  if (id && !compact && got?.key !== key) return <div className="card dark promo live-card muted">Загружаю карточку объекта…</div>
  if (!id || !c) return null
  const conds = [['at_height', 'На высоте'], ['outdoor', 'Улица'], ['hard_surface', 'Сложная поверхность']]
  const cover = c.sketches.find(f => f.thumb)
  const last = c.feed?.[0]
  return <div className="card dark promo live-card">
    {cover && !compact && <div className="lc-cover" style={{ backgroundImage: `linear-gradient(180deg, rgba(0,0,0,.05), rgba(11,11,13,.92)), url(${cover.thumb})` }}
      onClick={() => setBig(cover)}>
      {cover.approved && <span className="badge ok">утверждённый эскиз</span>}
    </div>}
    <div className="promo-top"><span className="kick">Что предстоит</span>{c.now.length > 0 && <span className="small live-now">● сейчас: {c.now.map(n => n.split(' ')[0]).join(', ')}</span>}</div>
    {!compact && <h2>{c.title}</h2>}
    <div className="lc-addr">
      <p className="small muted">{[c.city, c.address, c.area ? `${m2(c.area)} м²` : ''].filter(Boolean).join(' · ') || 'адрес не указан в сделке'}</p>
      {c.map && <a className="btn mini ghost" href={c.map} target="_blank" rel="noreferrer">Карта 2ГИС</a>}
    </div>
    {zone !== 'print' && <>
      <div className="promo-lvl"><span>Сложность</span><b>{c.complexity ? LV[c.complexity] : 'не указана'}</b>{c.complexity_src && SRC[c.complexity_src] && <i>{SRC[c.complexity_src]}</i>}</div>
      <div className="conds">{conds.map(([k, t]) => <span key={k} className={c[k] ? 'on' : ''}>{c[k] ? '● ' : ''}{t}</span>)}</div></>}
    {c.area ? <div className="lc-prog"><div className="lc-prog-top"><span>Сделано</span><b>{m2(c.done_m2 || 0)} из {m2(c.area)} м²{c.pct != null ? ` · ${c.pct}%` : ''}</b></div>
      <div className="bar"><i style={{ width: (c.pct || 0) + '%' }} /></div></div> : null}
    {c.plan_m2 ? <p className="small">Норма на твою смену — <b>{m2(c.plan_m2)} м²</b></p> : null}
    {/* этапы росписи (грунт, лак…) печати не показываем (HEAD 01.12) */}
    {c.stages && zone !== 'print' && <div className="lc-stages">{c.stages.map((s, i) => <span key={s.key} className={s.done ? 'done' : ''}><i>{s.done ? '✓' : i + 1}</i>{s.title}</span>)}</div>}
    {c.sketches.length > 0 && <><h3>Эскизы</h3><div className="sketches">{c.sketches.map(f => f.thumb ?
      <button key={f.id} className={'sk' + (f.approved ? ' ok' : '')} onClick={() => setBig(f)}><img src={f.thumb} alt={f.name} loading="lazy" /></button> :
      <a key={f.id} className="sk pdf" href={f.url} target="_blank" rel="noreferrer">PDF<span>{f.name}</span></a>)}</div></>}
    {!c.sketches.length && <p className="small muted">Эскизов пока нет: они появятся здесь сами, когда дизайнер загрузит их в приложении.</p>}
    {last && (last.before || last.after) && !compact && <><h3>До и после · {last.who.split(' ')[0]}, {new Date(last.at).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })}</h3>
      {last.before && last.after ? <div className="ba">
        <img src={last.after} alt="после" />
        <div className="ba-before" style={{ width: ba + '%' }}><img src={last.before} alt="до" /></div>
        <input type="range" min="0" max="100" value={ba} onChange={e => setBa(+e.target.value)} aria-label="до / после" />
        <span className="ba-l">до</span><span className="ba-r">после</span>
      </div> : <img className="before" src={last.after || last.before} alt="фото смены" />}
      {last.work_done && <p className="small muted">«{last.work_done}»</p>}</>}
    {c.feed?.length > 1 && !compact && <div className="lc-feed">{c.feed.slice(1).map(f => <button key={f.id} onClick={() => setBig({ thumb: f.after || f.before, url: f.after_full || f.before_full, name: f.work_done })}>
      <img src={f.after || f.before} alt="" loading="lazy" /><span>{new Date(f.at).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })}</span></button>)}</div>}
    {c.trip && <p className="small trip-note">✈ Командировка: день дороги — кнопкой «Дорога», командировочные начислятся сами.</p>}
    <p className="small muted">Условия — из сделки. Не так на объекте — скажи {BOSS[role] || 'Главному художнику'}.</p>
    {big && <div className="lightbox" onClick={() => setBig(null)}><img src={big.url && big.mime?.startsWith('image/') ? big.url : big.thumb} alt={big.name || ''} />
      {big.name && <p>{big.name}{big.path ? ` · ${big.path}` : ''}</p>}<button className="ghost mini">Закрыть</button></div>}
  </div>
}

// Подсказки смены — интерактивный чек-лист: тап отмечает, отметки живут на телефоне до конца смены.
export function Hints({ step, role, cond, v, uid }) {
  const items = hintsFor(step, role, cond, v)
  const key = `artgame.hints.${uid || 'new'}.${step}`
  const [done, setDone] = useState(() => { try { return JSON.parse(localStorage.getItem(key) || '[]') } catch { return [] } })
  const [open, setOpen] = useState(step !== 'run')
  if (!items.length) return null
  const toggle = i => { const n = done.includes(i) ? done.filter(x => x !== i) : [...done, i]; setDone(n); try { localStorage.setItem(key, JSON.stringify(n)) } catch { /* без памяти */ } }
  const n = items.filter((_, i) => done.includes(i)).length
  return <div className={'card hints' + (n === items.length ? ' all' : '')}>
    <button className="hints-head" onClick={() => setOpen(!open)}><span>💡 {HINT_TITLE[step]}</span><b>{n} из {items.length}</b><i>{open ? '▴' : '▾'}</i></button>
    {open && items.map((t, i) => <button key={i} className={'hint' + (done.includes(i) ? ' on' : '')} onClick={() => toggle(i)}><span className="box">{done.includes(i) ? '✓' : ''}</span>{t}</button>)}
  </div>
}

// HEAD 16.11: «у Самсунга — только галерея, с айфона — только камера». Атрибут capture на iPhone даёт только камеру,
// без него Android в Telegram — только галерея. Две кнопки: «Камера» (camera.jsx: на Android своя камера, на iPhone capture) и «Галерея».
const fileIn = (cam, multi, onFiles) => <input type="file" accept="image/*" {...(multi ? { multiple: true } : {})} hidden
  onChange={e => { const f = [...e.target.files]; e.target.value = ''; f.length && onFiles(f) }} />
function Snap({ value, set, label }) {
  const one = async f => set(await shrink(f[0]))
  return <div className={'photo snap' + (value ? ' has' : '')}>
    {value ? <img src={value} alt={label} /> : <span>📷 {label}</span>}
    <div className="seg snapbtns"><CamLabel className="btnlike" onFiles={one}>📷 Камера</CamLabel>
      <label className="btnlike ghost">🖼 Галерея{fileIn(false, false, one)}</label></div>
  </div>
}
// Несколько фото: камерой по одному или сразу пачкой из галереи (HEAD 16.11)
export const PICS_MAX = 10   // HEAD 04.12: «фотографий можно делать и загружать до 10 шт»
export function MultiPick({ pics, setPics, label, max = PICS_MAX }) {
  const [over, setOver] = useState(false)
  const add = async files => {
    const fs = [...files], room = Math.max(0, max - pics.length)
    setOver(fs.length > room)
    for (const f of fs.slice(0, room)) { const x = await shrink(f); setPics(a => a.length >= max ? a : [...a, x]) }
  }
  return <>
    {label && <label className="muted">{label} · {pics.length ? `выбрано ${pics.length} из ${max}` : `до ${max}`}</label>}
    <div className="pics">{pics.map((x, i) => <span key={i}><img src={x} alt="" /><button className="ghost mini" onClick={() => { setOver(false); setPics(a => a.filter((_, j) => j !== i)) }}>✕</button></span>)}</div>
    {pics.length < max ? <div className="seg snapbtns"><CamLabel multi className="btnlike" onFiles={add}>📷 Камера</CamLabel>
      <label className="btnlike ghost">🖼 Галерея{fileIn(false, true, add)}</label></div>
      : <p className="small muted">Это {max} фото — больше не нужно. Лишнее можно убрать ✕.</p>}
    {over && <p className="small why">Взял первые {max} фото — больше {max} не отправить.</p>}
  </>
}

// Смена по шагам (HEAD 08.11): «Начать» с фото стены до → смена идёт → «Закончить» с фото в конце, м² и «что сделал».
export function ShiftForm({ done }) {
  const d = useDict()
  const [open, setOpen] = useState(loadOpen)
  const [checked, setChecked] = useState(false)
  useEffect(() => {
    let late = false   // ответа нет 8 с — даём начать смену; поздний ответ «смены нет» уже ничего не закрывает
    const t = setTimeout(() => { late = true; setChecked(true) }, 8000)
    api('/shifts/open').then(r => {
      if (late && !r.shift) return
      if (r.shift && queued('/shifts/finish', r.shift.client_uid)) { saveOpen(null); setOpen(null) }   // «Закончить» ещё в очереди телефона — смену заново не открываем
      else if (r.shift) { const o = { client_uid: r.shift.client_uid, object_id: r.shift.object_id, object_title: r.shift.object_title,
        zone_code: r.shift.zone_code, role: r.shift.role_code, started_at: r.shift.started_at, before: r.shift.photo_before_url,
        workshop: r.shift.kind === 'workshop' ? (r.shift.task || 'Мастерская') : null }; saveOpen(o); setOpen(o) }
      else if (!pending()) { saveOpen(null); setOpen(null) }   // закрыта на сервере, а в очереди ничего нет
    }, () => {}).finally(() => { clearTimeout(t); setChecked(true) })
    return () => clearTimeout(t)
  }, [])
  if (!d) return <div className="card muted">Загрузка…</div>
  // HEAD 11.11: «Прошлая смена» — и когда текущая идёт (Ажар не могла внести прошлый день); пересекаться по времени сервер не даст
  if (open) return <><QueueStatus /><Running o={open} d={d} done={t => { saveOpen(null); setOpen(null); done(t) }} />
    {d.backfill?.open && !d.no_shift && <PastShift d={d} done={done} />}</>
  if (d.no_shift) return <><QueueStatus /><div className="card"><h2>Смена</h2><p className="muted">Смену у дизайнеров убрали — отмечать день больше не нужно.</p></div></>   // HEAD 22.12
  // Маликов 23.12: форма открывалась до ответа сервера — человек выбирал объект, а экран перескакивал на незакрытую смену другого
  if (!checked) return <><QueueStatus /><div className="card muted">Проверяю, нет ли незакрытой смены…</div></>
  return <><QueueStatus /><StartShift d={d} onStarted={o => { saveOpen(o); setOpen(o) }} onRoad={done} />
    {d.backfill?.open && <PastShift d={d} done={done} />}</>
}

// «Прошлая смена» (HEAD 09.11: «чтобы ребята всё заполнили с 1 ноября»): дата, объект (и сданные), часы, м², что сделал,
// фото по возможности → сразу на проверку с пометкой «задним числом». Открыто до даты из настроек сервера.
const dm = x => new Date(x).toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' })
const yday = () => { const t = new Date(); t.setDate(t.getDate() - 1); return t.toISOString().slice(0, 10) }
const tday = () => { const t = new Date(); return new Date(t - t.getTimezoneOffset() * 6e4).toISOString().slice(0, 10) }
function PastShift({ d, done }) {
  const b = d.backfill
  const [open, setOpen] = useState(false)
  const [v, set] = useState({ object_id: '', zone_code: zoneOf(d, d.role), day: '', start_time: '09:00', end_time: '19:00', plus: '', area_m2: '', work_done: '', workshop: '' })
  const shop = !!v.workshop   // мастерская без проекта (печать, HEAD 09.11)
  const [pics, setPics] = useState([])     // сколько угодно фото из галереи (HEAD 09.11)
  const [busy, setBusy] = useState(false)
  const [prog, setProg] = useState('')
  const [err, setErr] = useState('')
  // Часы считаем из «начали» и «закончили» (Диана 11.11 ввела конец «1930» в поле часов)
  const hm = t => { const m = String(t || '').trim().match(/^(\d{1,2})(?:[:.\s,-]?(\d{2}))?$/); return m && +m[1] < 24 && +(m[2] || 0) < 60 ? +m[1] * 60 + +(m[2] || 0) : null }
  const a = hm(v.start_time), z = hm(v.end_time)
  const late = v.plus === '' ? (a != null && z != null && z <= a ? 1 : 0) : +v.plus   // конец раньше начала — значит, на следующий день
  const hours = a == null || z == null ? 0 : Math.round((z - a + late * 1440) / 6) / 10
  const tooLong = hours > 48
  const send = async () => {
    if (tooLong) { setErr('Одной записью — до 48 часов. Дольше — внесите по дням.'); return }
    setBusy(true); setErr('')
    try {
      const sh = await api('/shifts/past', { method: 'POST', body: { client_uid: uuid(), ...v, ...(shop ? { object_id: 0, zone_code: d.workshop_zone || 'print' } : { workshop: null }),
        hours, end_time: undefined, plus: undefined, area_m2: v.area_m2 === '' || shop ? null : +v.area_m2, photo_after: shop ? null : pics[0] || null } })
      const rest = shop ? [] : pics.slice(1)
      let bad = 0
      for (let i = 0; i < rest.length; i++) {
        setProg(`Фото ${i + 2} из ${pics.length}…`)
        try { await api(`/shifts/${sh.id}/photos`, { method: 'POST', body: { client_uid: uuid(), photo: rest[i] } }) } catch { bad++ }
      }
      done(`Смена за ${dm(v.day)} ушла на проверку${pics.length && !shop ? `, фото: ${pics.length - bad}` : ''}.${bad ? ` Не загрузилось ${bad} — добавь их в «Кабинете» → «Мои смены».` : ''}`)
    } catch (e) { setErr(e.message || String(e)) } finally { setBusy(false); setProg('') }
  }
  return <div className="card past">
    <div className="head" onClick={() => setOpen(!open)} style={{ cursor: 'pointer' }}>
      <div><h3>Прошлая смена</h3><p className="small muted">Смены за дни с {dm(b.from)} по сегодня — если смена уже закончилась. Вносить можно до {dm(b.until)} включительно.</p></div>
      <button className="ghost mini">{open ? 'Свернуть' : 'Внести'}</button></div>
    {open && <>
      <label className="muted">Дата</label><input type="date" min={b.from} max={tday()} value={v.day} onChange={e => set({ ...v, day: e.target.value })} />
      {d.workshop && <div className="segf"><button className={shop ? '' : 'on'} onClick={() => set({ ...v, workshop: '' })}>На объекте</button>
        <button className={shop ? 'on' : ''} onClick={() => set({ ...v, workshop: d.workshop[0] })}>{shopLabel(d)}</button></div>}
      {shop ? <><label className="muted">Что делал</label>
        <div className="chips">{d.workshop.map(t => <button key={t} className={v.workshop === t ? 'on' : ''} onClick={() => set({ ...v, workshop: t })}>{t}</button>)}</div></> : <>
      <label className="muted">Объект</label>
      <select value={v.object_id} onChange={e => set({ ...v, object_id: +e.target.value || '' })}>
        <option value="">— выберите объект —</option>
        {b.objects.map(o => <option key={o.id} value={o.id}>№{o.id} · {o.title}{o.city ? ` — ${o.city}` : ''}</option>)}
      </select>
      {d.zones.length > 1 && <div className="segf">{d.zones.map(z => <button key={z} className={v.zone_code === z ? 'on' : ''} onClick={() => set({ ...v, zone_code: z })}>{ZONE[z]}</button>)}</div>}</>}
      <div className="pair"><div><label className="muted">Начали в</label><input type="time" value={v.start_time} onChange={e => set({ ...v, start_time: e.target.value })} /></div>
        <div><label className="muted">Закончили в</label><input type="time" value={v.end_time} onChange={e => set({ ...v, end_time: e.target.value })} /></div></div>
      <div className="segf">{['тот же день', 'следующий', 'через день'].map((t, i) => <button key={i} className={late === i ? 'on' : ''} onClick={() => set({ ...v, plus: String(i) })}>{t}</button>)}</div>
      <p className={'small ' + (tooLong || !hours ? 'why' : 'muted')}>{a == null || z == null ? 'Укажите время начала и конца, например 09:00 и 19:30.' : !hours ? 'Конец совпадает с началом — проверьте время.' : `Получается ${String(hours).replace('.', ',')} ч.${tooLong ? ' Одной записью — до 48 часов, дольше — внесите по дням.' : ''}`}</p>
      <p className="small muted">Был на двух объектах за день — внеси каждую смену отдельно, со своим временем.</p>
      <p className="small muted">Сверх {d.shift_hours || 10} ч — по часовой ставке, ночные часы ({d.night || '22:00–6:00'}) — +{d.night_pct ?? 10}% к часу. Посчитается само.</p>
      {!shop && <><label className="muted">Сделано, м²</label><input inputMode="decimal" value={v.area_m2} onChange={e => set({ ...v, area_m2: e.target.value.replace(',', '.').replace(/[^\d.]/g, '') })} /></>}
      <label className="muted">Что сделал</label><textarea value={v.work_done} onChange={e => set({ ...v, work_done: e.target.value })} placeholder="Фон, контур, детали…" />
      {!shop && <MultiPick pics={pics} setPics={setPics} label="Фото работы" />}
      {prog && <p className="small muted">{prog}</p>}
      <button disabled={busy || !v.day || (!shop && !v.object_id) || !hours || tooLong || v.work_done.trim().length < 3} onClick={send}>{busy ? 'Отправляю…' : 'Отправить на проверку'}</button>
      {err && <p className="small why">{err}</p>}
    </>}
  </div>
}

// День дороги в командировку (HEAD 08.11): одна кнопка; оплата — как смена по ставке роли, суточные — сами (pay.trip_food).
function Road({ obj, zone, done }) {
  const [dir, setDir] = useState('there')
  const [ticket, setTicket] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    setBusy(true); setErr('')
    try {
      const was = failed().length
      const left = await enqueue('/shifts/road', { object_id: obj.id, zone_code: zone, day: new Date().toISOString(), direction: dir, ticket: ticket || null })
      const f = failed()
      if (f.length > was && f[0].path === '/shifts/road') { setErr(`Сервер не принял: ${f[0].error}`); return }
      done(left ? 'Дорога сохранена на телефоне, отправится, когда будет сеть.' : 'День дороги отмечен и ушёл на проверку.')
    } catch (e) { setErr(e.message || String(e)) } finally { setBusy(false) }
  }
  return <div className="card road">
    <h3>✈ Сегодня в дороге?</h3>
    <p className="small muted">Объект в другом городе — день дороги оплачивается как смена, командировочные начисляются сами.</p>
    <div className="segf"><button className={dir === 'there' ? 'on' : ''} onClick={() => setDir('there')}>На объект</button>
      <button className={dir === 'back' ? 'on' : ''} onClick={() => setDir('back')}>Обратно</button></div>
    <Snap value={ticket} set={setTicket} label="Билет или чек (по желанию)" />
    <button className="dark" disabled={busy} onClick={go}>{busy ? 'Отмечаю…' : 'Отметить день дороги'}</button>
    {err && <p className="small why">{err}</p>}
  </div>
}

// «Начал раньше?» / «Закончил раньше?» (HEAD 11.11): своё время вместо нажатия. Сдвиг больше 30 мин — пометка «время поправлено»
// у куратора и HEAD. Время — сегодня; если оно позже «сейчас», значит вчера (смена через полночь). after — не раньше этого момента.
const pickAt = (hhmm, after) => {
  const [h, m] = hhmm.split(':').map(Number)
  const t = new Date(); t.setHours(h, m, 0, 0)
  if (t > new Date()) t.setDate(t.getDate() - 1)
  return after && t <= new Date(after) ? null : t
}
function TimePick({ label, value, set, after }) {
  if (value === null) return <p className="small"><a onClick={() => set(new Date().toTimeString().slice(0, 5))}>{label}</a></p>
  const t = pickAt(value, after)
  const mins = t ? Math.round((Date.now() - t) / 6e4) : 0
  return <div className="fixbox">
    <div className="pair"><div><label className="muted small">{label.replace(' раньше?', '')} в</label><input type="time" value={value} onChange={e => set(e.target.value)} /></div>
      <div className="small muted" style={{ alignSelf: 'end' }}><a onClick={() => set(null)}>как нажал</a></div></div>
    <p className={'small ' + (t ? 'muted' : 'why')}>{!t ? 'Раньше начала смены — так нельзя.' : mins > 30 ? `${t.toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })} — у смены будет пометка «время поправлено», её видят куратор и HEAD.` : 'Почти как нажатие — без пометки.'}</p>
  </div>
}

// «Мастерская» без проекта (HEAD 09.11): печать — ТО принтера, ремонт, тест печати, обучение. Без фото, оплата по часам.
// «Без объекта» у всех художников (HEAD 11.11): подготовка, картины, эскизы, сбор, обучение.
const shopLabel = d => d.workshop_zone === 'mural' ? 'Без объекта' : d.workshop_zone === 'design' ? 'Рабочий день' : 'Мастерская · без проекта'
function Workshop({ d, onStarted, back }) {
  const [task, setTask] = useState(d.workshop[0])
  const [own, setOwn] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const zone = d.workshop_zone || (d.zones.includes('print') ? 'print' : d.zones[0])
  const t = d.workshop_title || 'Мастерская'
  const start = async () => {
    setBusy(true); setErr('')
    try {
      const pressed = new Date().toISOString()
      const o = { client_uid: uuid(), object_id: 0, object_title: task === t ? t : t + ' · ' + task, zone_code: zone, started_at: own ? pickAt(own).toISOString() : pressed, workshop: task }
      const was = failed().length
      await soon(enqueue('/shifts/start', { client_uid: o.client_uid, object_id: 0, zone_code: zone, started_at: o.started_at, pressed_at: pressed, workshop: task }))
      const f = failed()
      if (f.length > was && f[0].path === '/shifts/start') { setErr(`Сервер не принял: ${f[0].error}`); return }
      onStarted(o)
    } catch (e) { setErr(`Не получилось начать: ${e.message || e}`) } finally { setBusy(false) }
  }
  return <div className="card workshop">
    <div className="steps"><span className="on">1 Начало</span><span>2 Работа</span><span>3 Конец смены</span></div>
    <h2>{zone === 'print' ? 'Смена в мастерской' : zone === 'design' ? 'Рабочий день' : 'Смена без объекта'}</h2>
    <p className="small muted">{zone === 'design' ? (d.role === 'lead_designer' ? 'Отметь начало и конец дня. Оклад — за рабочий день, часы сверх него — сверхурочные (условия — в «Кабинете» → «Правила игры»). ' : 'Отметь начало и конец дня. ')
        + 'В конце дня — короткий отчёт: на что ушли часы, и скрин работы. Утверждает HEAD.'
      : <>Без проекта: оплачивается как смена по часам, без плана и бонуса. {zone === 'print' ? 'Оценивает Мастер печати' : 'Оценивает Главный художник'}, утверждает HEAD.</>}</p>
    <label className="muted">Что делаешь</label>
    <div className="chips">{d.workshop.map(t => <button key={t} className={task === t ? 'on' : ''} onClick={() => setTask(t)}>{t}</button>)}</div>
    <TimePick label="Начал раньше?" value={own} set={setOwn} />
    <button disabled={busy} onClick={start}>{busy ? 'Начинаю…' : zone === 'print' ? 'Начать смену в мастерской' : zone === 'design' ? 'Начать рабочий день' : 'Начать смену без объекта'}</button>
    {err && <p className="small why">{err}</p>}
    {back && <p className="small"><a onClick={back}>← на объект</a></p>}
  </div>
}

function StartShift(props) {
  const { d } = props
  const [mode, setMode] = useState('obj')
  if (!d.workshop) return <StartObject {...props} />
  if (d.workshop_zone === 'design') return <Workshop d={d} onStarted={props.onStarted} />   // Главный дизайнер (HEAD 05.12): только «Рабочий день»
  return <>
    <div className="segf"><button className={mode === 'obj' ? 'on' : ''} onClick={() => setMode('obj')}>На объекте</button>
      <button className={mode === 'shop' ? 'on' : ''} onClick={() => setMode('shop')}>{shopLabel(d)}</button></div>
    {mode === 'shop' ? <Workshop d={d} onStarted={props.onStarted} /> : <StartObject {...props} />}
  </>
}

function StartObject({ d, onStarted, onRoad }) {
  const objs = d.objects.filter(o => o.id)
  const [v, set] = useState({ object_id: objs[0]?.id, zone_code: zoneOf(d, d.role), own: null })
  // HEAD 03.12: по каждой стене — фото общим планом + видео «до» (или «Не могу снять»); стена 1 — фото «до» самой смены
  const [walls, setWalls] = useState([{}])
  const photo = walls[0].photo || ''
  const [plan, setPlan] = useState('')   // HEAD 03.12: «в начале смены кратко писали план работ»
  const [pics, setPics] = useState([])   // HEAD 04.12: ещё фото «до» — до 10, по желанию
  const ready = walls.every(w => wallReady(w, false)) && plan.trim().length >= 5
  const [busy, setBusy] = useState(false)
  const [cond, setCond] = useState({})
  const [err, setErr] = useState('')
  const back = useDraft('start', { v, walls, plan, pics }, x => { if (x.v) set(x.v); if (x.walls?.length) setWalls(x.walls.map(fixWall)); setPlan(x.plan || ''); setPics(x.pics || []) })
  const looking = viewAs() && !testAs()   // HEAD смотрит как сотрудник: только просмотр — предложить тест
  // HEAD 30.11: саппорт выходит только на объект, куда его поставил куратор ГИП
  if (!objs.length && d.crew_only) return <div className="card"><h2>Смена</h2><p className="muted">Тебя пока не поставили ни на один объект. Смену можно начать только там, куда тебя добавил куратор ГИП. Напиши ему, он поставит тебя в команду, и объект появится здесь.</p></div>
  if (!objs.length) return <div className="card"><h2>Смена</h2><p className="muted">Сейчас нет объектов в работе. Когда МОП переведёт сделку в «Выполнение проекта», объект появится здесь.{d.workshop ? ` Работа без проекта — «${d.workshop_title || 'Мастерская'}».` : ''}</p></div>
  const obj = objs.find(o => o.id === v.object_id) || objs[0]
  // две роли (HEAD 08.11): роль смены — по зоне объекта (печать → роль печати, роспись → роль художника), можно сменить
  const roles = d.roles || [d.role]
  const auto = (() => { const p = roles.filter(r => PRINT_ROLES.includes(r) === (v.zone_code === 'print')); return p.includes(d.role) || !p.length ? d.role : p[0] })()
  const role = v.role && roles.includes(v.role) ? v.role : auto
  // геолокация не держит кнопку дольше 5 с (в Telegram запрос доступа может не ответить вовсе)
  const where = () => new Promise(r => {
    const t = setTimeout(() => r(null), 5000)
    try { navigator.geolocation ? navigator.geolocation.getCurrentPosition(p => { clearTimeout(t); r(p.coords) }, () => { clearTimeout(t); r(null) }, { timeout: 4000 }) : r(null) }
    catch { clearTimeout(t); r(null) }
  })
  const start = async () => {
    setBusy(true); setErr('')
    try {
      const geo = await where()
      const pressed = new Date().toISOString()
      const o = { client_uid: uuid(), object_id: obj.id, object_title: obj.title, zone_code: v.zone_code, started_at: v.own ? pickAt(v.own).toISOString() : pressed, before: photo, role,
        walls: await Promise.all(walls.map(w => tiny(w.photo))) }
      const was = failed().length
      await soon(enqueue('/shifts/start', { client_uid: o.client_uid, object_id: o.object_id, zone_code: o.zone_code, started_at: o.started_at, pressed_at: pressed, photo_before: photo, plan: plan.trim(),
        geo_lat: geo?.latitude ?? null, geo_lon: geo?.longitude ?? null, ...(roles.length > 1 ? { role } : {}) }))
      const f = failed()
      if (f.length > was && f[0].path === '/shifts/start') { setErr(`Сервер не принял: ${f[0].error}`); return }   // 4xx — не делаем вид, что смена идёт
      // HEAD 03.12: видео «до» — следом в очередь (уйдёт после «Начать», без сети — когда появится); смену не держит
      walls.forEach((w, i) => {
        if (i) enqueue(`/shifts/by-uid/${o.client_uid}/wall-photo`, { client_uid: uuid(), wall: i + 1, tag: 'before', photo: w.photo }).catch(() => {})
        if (hasVid(w.vid) || w.frame === 'kept') sendVideo(o.client_uid, { wall: i + 1, tag: 'before', close_kept: w.frame === 'kept', reason: 'видео «до» не снимал' },
          hasVid(w.vid) ? w.vid : null).catch(() => {})
      })
      for (const x of pics) enqueue(`/shifts/by-uid/${o.client_uid}/photos`, { client_uid: uuid(), photo: x, tag: 'before' }).catch(() => {})
      draftDel('start')
      onStarted(o)
    } catch (e) {
      setErr(e.status === 403 && looking ? 'Это режим просмотра — смену отсюда не начать.' : `Не получилось начать: ${e.message || e}`)
    } finally { setBusy(false) }
  }
  return <>
    <div className="card">
      <div className="steps"><span className="on">1 Начало</span><span>2 Работа</span><span>3 Конец смены</span></div>
      <h2>Начать смену</h2>
      <label className="muted">Объект</label>
      <div className="objpick">{objs.map(o => <button key={o.id} className={o.id === obj.id ? 'on' : ''} onClick={() => set({ ...v, object_id: o.id })}>
        <b>№{o.id}</b> {o.title}{o.city ? <span> · {o.city}</span> : null}</button>)}</div>
      {d.zones.length > 1 && <div className="segf">{d.zones.map(z => <button key={z} className={v.zone_code === z ? 'on' : ''} onClick={() => set({ ...v, zone_code: z, role: null })}>{ZONE[z]}</button>)}</div>}
      {roles.length > 1 && <><label className="muted">Роль на смене — по ней ставка</label>
        <div className="chips">{roles.map(r => <button key={r} className={role === r ? 'on' : ''} onClick={() => set({ ...v, role: r, zone_code: zoneOf(d, r) })}>{ROLE_T[r] || r}</button>)}</div>
        {role === auto && <p className="small muted">Подставлено по объекту: {ZONE[v.zone_code]}.</p>}</>}
    </div>
    <Promo id={obj.id} zone={v.zone_code} compact={false} onData={setCond} role={role} />
    {cond.trip && <Road obj={obj} zone={v.zone_code} done={onRoad} />}
    <Hints step="start" role={role} cond={cond} v={d.safety || {}} uid={'start-' + obj.id} />
    <div className="card">
      <h3>Сними «до»: фото общим планом</h3>
      <Back on={back} />
      <VideoTips tag="before" />
      {walls.map((w, i) => <WallShot key={i} n={i + 1} many={walls.length > 1} tag="before" w={w} Photo={Snap} api={api}
        set={x => setWalls(a => a.map((y, j) => j !== i ? y : typeof x === 'function' ? x(y) : x))}
        onRemove={i ? () => setWalls(a => a.filter((_, j) => j !== i)) : null} />)}
      {walls.length < MAX_WALLS && <button className="ghost addwall" onClick={() => setWalls(a => [...a, {}])}>+ Ещё стена — работаю сегодня на нескольких</button>}
      <MultiPick pics={pics} setPics={setPics} label="Ещё фото «до» по желанию — детали, подготовка" />
      {looking && <div className="warnbox">Вы смотрите как сотрудник — это только просмотр, смена не начнётся.
        {d.role && <button className="mini" style={{ marginTop: 8 }} onClick={() => startViewAs('test:' + d.role)}>Пройти как сотрудник · тест</button>}</div>}
      <TimePick label="Начал раньше?" value={v.own} set={x => set({ ...v, own: x })} />
      <label className="muted">План на смену — что сегодня сделаешь</label>
      <textarea className="planin" rows="2" value={plan} onChange={e => setPlan(e.target.value)} placeholder="Например: фон левой стены, контур зебры, подготовить правую стену под грунт" />
      <button disabled={!ready || busy} onClick={start}>{busy ? 'Начинаю…' : 'Начать смену'}</button>
      {err && <p className="small why">{err}</p>}
      {!ready && <p className="small muted">Нужно фото общим планом по каждой стене и план на смену: по ним куратор видит, что задумано и что сделано за день.</p>}
    </div>
  </>
}

function Running({ o, d, done }) {
  const [now, setNow] = useState(Date.now())
  const [v, set] = useState({ area_m2: '', work_done: '', note: '', printer: d.printer || '', stages: [], own: null, parts: {}, ready_pct: null, works: [] })
  const [lastReady, setLastReady] = useState(null)
  const [pics, setPics] = useState([])   // HEAD 16.11: несколько фото в конце смены — первое «после», остальные к смене
  // HEAD 03.12: по каждой стене, где работал, — фото общим планом + видео «после»; утреннее «до» просвечивает
  const [walls, setWalls] = useState(() => (o.walls?.length ? o.walls : [o.before || '']).map(g => ({ ghost: g || o.before || '' })))
  const photo = walls[0].photo || ''
  const [busy, setBusy] = useState(false)
  const [cond, setCond] = useState({})
  const [rep, setRep] = useState({ rows: [], shots: [] })   // дизайн (HEAD 05.12): отчёт дня строками + скрины
  const back = useDraft(o.client_uid, { v, walls, pics, rep }, x => { if (x.v) set(x.v); if (x.walls?.length) setWalls(x.walls.map(fixWall)); setPics(x.pics || []); if (x.rep) setRep(x.rep) })
  const stages = d.stages || []
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 30000); return () => clearInterval(t) }, [])
  const print = o.zone_code === 'print'
  const shop = !!o.workshop
  const dz = shop && o.zone_code === 'design'
  const mural = o.zone_code === 'mural' && !shop
  const sliders = !shop && !!STAGES[o.zone_code]   // этапы ползунками — роспись и печать (HEAD 01.12)
  useEffect(() => { if (sliders) api(`/shift-progress/last?object_id=${o.object_id}&zone=${o.zone_code}`).then(r => setLastReady(r.ready_pct), () => {}) }, [o.object_id])
  const area = mural ? partsM2(v.parts) : v.area_m2 === '' ? null : +v.area_m2   // роспись: м² = сумма ≈ м² по этапам
  const endAt = v.own ? pickAt(v.own, o.started_at) : null
  const dayH = ((endAt ? endAt.getTime() : now) - new Date(o.started_at).getTime()) / 3600000
  const workDone = dz ? rep.rows.map(r => `${r.title || (r.ref ? '№' + r.ref : '')} ${r.note}`.trim()).join('; ').slice(0, 2000) : v.work_done.trim()
  const ok = (shop || walls.every((w, i) => wallReady(w, i === 0))) && workDone.length >= 3 && (!v.own || endAt) && (!dz || reportOk(rep, dayH))
  const finish = async () => {
    setBusy(true)
    try {
      const pressed = new Date().toISOString()
      // HEAD 05.12: без сети / на слабой сети — всё ложится в очередь телефона и не держит кнопку; догрузится само, когда будет сеть.
      // Очередь шлёт по порядку: сначала «Закончить», потом фото и видео (video_wait — сколько видео «после» идёт следом).
      const q = { wait: false }
      await enqueue('/shifts/finish', { client_uid: o.client_uid, ended_at: endAt ? endAt.toISOString() : pressed, pressed_at: pressed, area_m2: area,
        work_done: workDone, ...(dz ? reportBody(rep) : {}), photo_after: photo || null, note: v.note || null, printer: print ? v.printer || null : null, stages: v.stages,
        ...(sliders ? { parts: partsBody(v.parts), ready_pct: v.ready_pct ?? lastReady, works: v.works } : {}), ...(shop ? {} : { video_wait: 1 }) }, q)   // HEAD 12.12: одно видео «после» на смену
      for (const x of pics) await enqueue(`/shifts/by-uid/${o.client_uid}/photos`, { client_uid: uuid(), photo: x, tag: 'after' }, q)
      if (!shop) for (const [i, w] of walls.entries()) {   // по стенам: фото (2…) и видео «после»
        if (i) await enqueue(`/shifts/by-uid/${o.client_uid}/wall-photo`, { client_uid: uuid(), wall: i + 1, tag: 'after', photo: w.photo }, q)
        if (!i) await sendVideo(o.client_uid, { wall: 1, tag: 'after', close_kept: w.frame === 'kept' }, w.vid, q)
        else if (w.frame === 'kept') await sendVideo(o.client_uid, { wall: i + 1, tag: 'after', close_kept: true, reason: 'одно видео на смену' }, null, q)   // большой оригинал — частями (HEAD 10.12)
      }
      // дать очереди 8 с: при хорошей сети всё уходит сразу, при плохой — не держим человека
      draftDel(o.client_uid)
      const left = await Promise.race([flush(), new Promise(ok => setTimeout(() => ok(pending()), 8000))])
      done(left && unsaved() ? 'Смена закрыта, но память телефона заполнена. Не закрывай приложение, пока фото и видео не уйдут. Статус — в «Кабинете».' : left ? 'Смена закрыта. Фото и видео сохранены на телефоне и догрузятся сами, когда будет интернет. Статус — в «Кабинете».' : 'Смена закончена и ушла на проверку.')
    } catch { setBusy(false) }
  }
  const cancel = () => { if (confirm('Отменить смену? Она не уйдёт на проверку.')) api('/shifts/open').then(r => r.shift && api(`/shift/${r.shift.id}/cancel`, { method: 'POST' })).finally(() => done('Смена отменена.')) }
  return <>
    <div className="card dark live">
      <div className="steps dark"><span className="done">1 Начало</span><span className="on">2 Работа</span><span>3 Конец смены</span></div>
      <span className="kick">Смена идёт</span>
      <div className="timer">{hm(now - new Date(o.started_at).getTime())}</div>
      <p className="small muted">с {new Date(o.started_at).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })} · {shop ? o.object_title : `№${o.object_id} ${o.object_title} · ${ZONE[o.zone_code]}`}</p>
      {o.before && <img className="before" src={o.before} alt="стена до" />}
    </div>
    {!shop && <Promo id={o.object_id} zone={o.zone_code} compact onData={setCond} role={o.role || d.role} />}
    {!shop && <Hints step="run" role={o.role || d.role} cond={cond} v={d.safety || {}} uid={o.client_uid} />}
    <div className="card">
      <h2>Закончить смену</h2>
      {print && <><label className="muted">Напечатано, м²</label>
      <input inputMode="decimal" value={v.area_m2} onChange={e => set({ ...v, area_m2: e.target.value.replace(',', '.') })} placeholder="например, 4,5" /></>}
      {dz ? <DesignReport total={dayH} value={rep} onChange={setRep} /> : <><label className="muted">Что сделал за смену</label>
      <textarea rows="3" value={v.work_done} onChange={e => set({ ...v, work_done: e.target.value })} placeholder={shop && o.zone_code === 'design' ? 'Например: эскиз по сделке 1765, файлы в печать для 1723, замер в ТРЦ' : shop ? 'Например: прочистка головы, замена демпферов, тест-печать' : print ? 'Например: напечатал левую стену, переставил принтер к входу' : 'Например: загрунтовал стену, перенёс эскиз, прописал фон слева'} /></>}
      {sliders && <ShiftSliders zone={o.zone_code} v={v} set={set} last={lastReady} />}
      {print && <><label className="muted">Принтер</label><input value={v.printer} onChange={e => set({ ...v, printer: e.target.value })} placeholder="Название принтера" /></>}
      <input placeholder="Комментарий (по желанию)" value={v.note} onChange={e => set({ ...v, note: e.target.value })} />
      {!print && !shop && stages.length > 0 && <><label className="muted">Какие этапы закрыл сегодня · можно несколько</label>
        <div className="chips stagepick">{stages.map(s => { const on = v.stages.includes(s.key); return <button key={s.key} aria-pressed={on} className={on ? 'on' : 'ghost'} onClick={() => set({ ...v, stages: on ? v.stages.filter(x => x !== s.key) : [...v.stages, s.key] })}>{on ? '✓ ' : ''}{s.title}</button> })}</div></>}
      {!shop && <><Hints step="finish" role={o.role || d.role} cond={{ ...cond, handover: v.stages.includes('handover') }} v={d.safety || {}} uid={o.client_uid} />
      <h3>Сними «после»: фото и видео</h3>
      <Back on={back} />
      <VideoTips tag="after" />
      {o.before && <p className="small muted vsame"><img src={o.before} alt="до" /> Утром снимал отсюда — встань туда же.</p>}
      {walls.map((w, i) => <WallShot key={i} n={i + 1} many={walls.length > 1} tag="after" w={w} Photo={Snap} api={api}
        set={x => setWalls(a => a.map((y, j) => j !== i ? y : typeof x === 'function' ? x(y) : x))}
        onRemove={i && !o.walls?.[i] ? () => setWalls(a => a.filter((_, j) => j !== i)) : null} />)}
      {walls.length < MAX_WALLS && <button className="ghost addwall" onClick={() => setWalls(a => [...a, {}])}>+ Ещё стена</button>}
      <MultiPick pics={pics} setPics={setPics} label="Ещё фото «после» по желанию — детали, процесс" /></>}
      <TimePick label="Закончил раньше?" value={v.own} set={x => set({ ...v, own: x })} after={o.started_at} />
      <button disabled={!ok || busy} onClick={finish}>{busy ? 'Отправляю…' : 'Закончить и отправить на проверку'}</button>
      {!ok && <p className="small muted">{dz ? 'Распиши все часы дня (с подписью к каждой строке) и добавь хотя бы один скрин.' : shop ? 'Напиши пару слов, что сделано.' : 'Нужно фото общим планом по каждой стене, одно видео «после» за смену и пара слов, что сделано.'}</p>}
      <p className="small"><a onClick={cancel}>Отменить смену</a></p>
    </div>
  </>
}

// obj — расход сразу на этот проект (HEAD 15.11: «где мне с моего аккаунта добавить расход доставки на проект?»): из карточки проекта
export function ExpenseForm({ done, obj, cancel, head }) {
  const d = useDict()
  const [v, set] = useState(null)
  const [busy, setBusy] = useState(false)
  const [uid] = useState(uuid)   // один расход = один client_uid: повторное нажатие не создаёт дубль (Звягина 10.11)
  useEffect(() => { if (d) set({ object_id: obj || d.objects[0]?.id, zone_code: obj && d.zones.includes('mural') ? 'mural' : d.zones[0], category: d.categories[0]?.code, amount: '', paid_by: 'own', note: '' }) }, [d])
  if (!d || !v) return <div className="card muted">Загрузка…</div>
  const past = !!v.day
  const objs = past ? d.backfill.objects : d.objects
  const send = async () => {
    if (busy) return
    setBusy(true)
    try {
      const left = await enqueue('/expenses', { ...v, client_uid: uid, amount: +v.amount, day: v.day || null })
      done(left ? 'Сохранено на телефоне, отправится, когда будет сеть.' : head ? 'Расход записан на проект.' : 'Расход отправлен на проверку.')
    } catch (e) { setBusy(false); throw e }
  }
  return <div className={obj ? 'expinline' : 'card'}>
    {obj ? null : <h2>Расход</h2>}
    {d.backfill?.open && <><div className="segf"><button className={past ? '' : 'on'} onClick={() => set({ ...v, day: '', object_id: obj || d.objects[0]?.id })}>Сегодня</button>
      <button className={past ? 'on' : ''} onClick={() => set({ ...v, day: yday(), object_id: obj || d.backfill.objects[0]?.id })}>Прошлая дата</button></div>
      {past && <><p className="small muted">Расходы с {dm(d.backfill.from)} можно внести до {dm(d.backfill.until)}.</p>
        <input type="date" min={d.backfill.from} max={yday()} value={v.day} onChange={e => set({ ...v, day: e.target.value })} /></>}</>}
    {obj ? (d.zones.length > 1 && <><label className="muted">Зона</label>
      <select value={v.zone_code} onChange={e => set({ ...v, zone_code: e.target.value })}>{d.zones.map(z => <option key={z} value={z}>{ZONE[z]}</option>)}</select></>)
      : <Common d={{ ...d, objects: objs }} v={v} set={set} />}
    <label className="muted">Категория</label>
    <select value={v.category} onChange={e => set({ ...v, category: e.target.value })}>
      {d.categories.map(c => <option key={c.code} value={c.code}>{c.title}</option>)}
    </select>
    <label className="muted">Сумма, ₸</label><input inputMode="numeric" value={v.amount} onChange={e => set({ ...v, amount: e.target.value.replace(/\D/g, '') })} />
    <div className="seg">
      <button className={v.paid_by === 'own' ? '' : 'ghost'} onClick={() => set({ ...v, paid_by: 'own' })}>Свои деньги</button>
      <button className={v.paid_by === 'company' ? '' : 'ghost'} onClick={() => set({ ...v, paid_by: 'company' })}>Компании</button>
    </div>
    <TaxiLimit t={d.taxi} v={v} past={past} />
    <p className="small muted">{v.paid_by === 'own' ? 'Свои деньги: после одобрения чек «к выплате», возвращаем в понедельник вместе с выплатами.' : 'Деньги компании: платили картой или наличными компании, тебе возвращать нечего.'}</p>
    <label className="muted">На что потрачено</label>
    <input placeholder="Например: краска белая, 2 ведра" value={v.note} onChange={e => set({ ...v, note: e.target.value })} />
    <Receipt need value={v.receipt} pick={async f => set({ ...v, receipt: await shrink(f) })} />
    {(!v.amount || v.note.trim().length < 3 || !v.receipt) && <p className="small why">Чтобы отправить, нужны: {[!v.amount && 'сумма', v.note.trim().length < 3 && 'на что потрачено', !v.receipt && 'чек'].filter(Boolean).join(', ')}.</p>}
    <div className="seg">{cancel && <button className="ghost" onClick={cancel}>Отмена</button>}
      <button disabled={!v.amount || v.note.trim().length < 3 || !v.receipt || busy} onClick={send}>{busy ? 'Отправляю…' : 'Отправить расход'}</button></div>
  </div>
}

// Доп. фото отчёта задним числом (HEAD 09.11)
export function More({ x }) {
  if (!x.photos?.length) return null
  return <div className="pics view">{x.photos.map((f, i) => <a key={i} href={f.full} target="_blank" rel="noreferrer"><img src={f.url} alt="" /></a>)}</div>
}

// Добавить ещё фото к отчёту задним числом, пока он на проверке
function AddPics({ id, done }) {
  const [msg, setMsg] = useState('')
  const up = async files => {
    let ok = 0
    for (const f of [...files]) {
      setMsg(`Загружаю ${ok + 1} из ${files.length}…`)
      try { await api(`/shifts/${id}/photos`, { method: 'POST', body: { client_uid: uuid(), photo: await shrink(f) } }); ok++ } catch { /* следующее */ }
    }
    setMsg(`Добавлено фото: ${ok}`); done()
  }
  return <div className="small addpics"><CamLabel multi className="linkbtn" onFiles={up}><a>📷 Снять ещё</a></CamLabel> · <label><a>🖼 Добавить из галереи</a>{fileIn(false, true, up)}</label>{msg && <span className="muted"> {msg}</span>}</div>
}

// HEAD 05.12: на слабой сети не держим кнопку дольше 10 с — запись уже на телефоне и уйдёт сама (раньше «Начать» ждал всю очередь,
// включая вчерашние видео)
const soon = p => Promise.race([p, new Promise(ok => setTimeout(() => ok(pending()), 10000))])

// Что ещё не ушло с телефона (HEAD 05.12: «без интернета — сохранить, появится — догрузить всё», с видимым статусом)
const plural = (n, a, b, c) => `${n} ${n % 10 === 1 && n % 100 !== 11 ? a : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20) ? b : c}`
export function QueueStatus() {
  const [q, setQ] = useState(queueInfo)
  const [was, setWas] = useState(0)   // было что-то в очереди — показать «✓ Всё догружено»
  useEffect(() => {
    const on = () => setQ(cur => { const n = queueInfo(); if (cur.total && !n.total) setWas(Date.now()); return n })
    window.addEventListener('artgame:queue', on); window.addEventListener('online', on); window.addEventListener('offline', on)
    const t = setInterval(on, 5000)
    return () => { window.removeEventListener('artgame:queue', on); window.removeEventListener('online', on); window.removeEventListener('offline', on); clearInterval(t) }
  }, [])
  if (!q.total) return was && Date.now() - was < 60000 ? <div className="card qstat ok">✓ Всё догружено — фото и видео смены на сервере.</div> : null
  const parts = [q.video && plural(q.video, 'видео', 'видео', 'видео'), q.photo && plural(q.photo, 'фото', 'фото', 'фото'), q.other && plural(q.other, 'запись', 'записи', 'записей')].filter(Boolean)
  const off = typeof navigator !== 'undefined' && navigator.onLine === false
  return <div className="card qstat">
    <b>⏳ Ждут загрузки: {parts.join(', ')}</b>
    <span className="small muted">{off ? 'Нет интернета. Всё сохранено на телефоне и догрузится само, когда появится сеть.'
      : q.busy ? (q.pct != null ? `Отправляю большое видео частями: ${q.pct}%. Оборвётся сеть — продолжу с этого места.` : 'Отправляю… На слабой сети видео идёт несколько минут.') : 'Сеть слабая — пробую снова каждые 15 секунд.'}</span>
    <span className="small muted">Закрыл приложение — просто открой его, когда будет интернет, догрузка продолжится.</span>
    {unsaved() && <b className="small why">Не закрывай приложение, пока не уйдёт: память телефона заполнена.</b>}
    {!off && !q.busy && <button className="ghost mini" onClick={() => flush()}>Отправить сейчас</button>}
  </div>
}

// HEAD 05.12 («Не могу прикрепить»): видео «после» не ушло со смены — дослать позже, из галереи или снять; без сети — в очередь
function LateVideo({ s }) {
  const [open, setOpen] = useState(null)   // номер стены
  const [vid, setVid] = useState(null)
  const [sent, setSent] = useState([])
  if (!s.video_req || s.kind !== 'work' || s.status === 'cancelled' || !s.client_uid) return null
  const vs = s.videos || []
  // HEAD 12.12: одно видео «после» на смену — есть хоть одно, дослать нечего (старые смены с видео по стенам — тоже)
  if (vs.some(v => v.tag === 'after' && v.url) || sent.length || s.video_wait) return sent.length ? <div className="small muted">Видео в очереди, догрузится само</div> : null
  const send = async () => {
    await sendVideo(s.client_uid, { wall: 1, tag: 'after' }, vid, { wait: false })
    URL.revokeObjectURL(vid.url); setSent([1]); setOpen(null); setVid(null)
  }
  if (open) return <div className="latevid">
    <b className="small">Видео «после» за смену</b>
    <VideoSnap value={vid} set={setVid} tag="after" optional title={`Снять видео «после» · от 8 с`} />
    <div className="seg">{hasVid(vid) && <button className="mini" onClick={send}>Отправить</button>}<a className="small" onClick={() => { setOpen(null); setVid(null) }}>Отмена</a></div>
  </div>
  return <div className="small">{s.video_hold && <div className="why">⏳ Ждём твоё видео «после» — без него смену не утвердят.</div>}
    <a className="linkbtn" onClick={() => setOpen(1)}>🎬 Дослать видео «после»</a>
  </div>
}

export function Mine() {
  const [m, setM] = useState(null)
  const [re, setRe] = useState(0)        // обращение подано — обновить список обращений
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const load = () => api('/my').then(x => { setErr(''); setM(x) }, e => setErr(e.message || 'нет связи'))
  useEffect(() => {
    flush(); load()
    window.addEventListener('artgame:queue', load)
    return () => window.removeEventListener('artgame:queue', load)
  }, [])
  if (!m) return <><QueueStatus /><div className="card muted">{err ? <>Мои смены и расходы не загрузились: {err} <button className="ghost mini" onClick={load}>Повторить</button></> : 'Загрузка…'}</div></>
  const cancel = (k, id) => api(`/${k}/${id}/cancel`, { method: 'POST' }).then(load)
  const restore = (k, id) => api(`/${k}/${id}/restore`, { method: 'POST' }).then(r => { setNote(r.status === 'open' ? 'Смена снова идёт — закончи её как обычно.' : 'Вернул — снова на проверке.'); load() }).catch(e => setNote(e.message || 'Не получилось вернуть'))
  return <>
    <QueueStatus />
    {failed().length > 0 && <div className="card"><h3>Не принято сервером</h3>
      {failed().map((x, i) => <div key={i} className="row"><div><b>{x.amount ? money(x.amount) : x.path}</b>{x.note ? ` · ${x.note}` : ''}
        <div className="small why">{x.error}</div></div></div>)}
      <button className="ghost mini" onClick={() => { clearFailed(); load() }}>Понятно, скрыть</button></div>}
    {note && <div className="card">{note}</div>}
    <Appeals reload={re} />
    <div className="card"><h2>Мои смены</h2>
      {m.shifts.length ? m.shifts.map(s => <div key={s.id} className="row">
        <div><b>{s.object_title}</b>{m.roles?.length > 1 && s.role_code && <span className="tag">{(m.roles.find(r => r[0] === s.role_code) || [])[1] || s.role_code}</span>}<br /><span className="muted small">{when(s.started_at, s.ended_at)}{s.area_m2 ? ` · ${+s.area_m2} м²` : ''}{s.backfill ? ' · задним числом' : ''}{s.time_edited ? ' · время поправлено' : ''}</span>
          {s.plan_m2 && <div className="small">{s.zone_code === 'print' ? 'План' : 'Норма'} {m2(s.plan_m2)} м²{s.kpd != null && <> · КПД <b>{pct(s.kpd)}</b></>}{+s.bonus > 0 && <> · бонус <b>{money(s.bonus)}</b></>}</div>}
          {s.pay > 0 && <div className="small okmark">Начислено <b>{money(s.pay)}</b>{m.weekly ? ' · к выплате в понедельник' : ' · в расчёте за месяц'}</div>}
          {s.work_done && <div className="small">Сделал: {s.work_done}</div>}
          {(s.photo_before_url || s.photo_after_url) && <div className="pair">{s.photo_before_url && <img src={s.photo_before_url} alt="до" />}{s.photo_after_url && <img src={s.photo_after_url} alt="после" />}</div>}
          <More x={s} />
          {s.backfill && s.status === 'submitted' && s.object_id ? <AddPics id={s.id} done={load} /> : null}
          <LateVideo s={s} />
          {s.reason && <div className="small">Причина: {s.reason}</div>}
          <CurMark x={s} />
          {['submitted', 'approved', 'rejected'].includes(s.status) && <FixAppeal k="shift" x={s} roles={m.roles} done={t => { setNote(t); setRe(n => n + 1) }} />}</div>
        <StatusMark status={s.status} />
        {s.status === 'submitted' && <a onClick={() => cancel('shift', s.id)}>отменить</a>}
        {s.status === 'cancelled' && <a onClick={() => restore('shift', s.id)}>вернуть</a>}
      </div>) : <p className="muted">Пока нет</p>}
    </div>
    <div className="card"><h2>Мои расходы</h2>
      {m.expenses.length ? m.expenses.map(e => <div key={e.id} className="row">
        <div><b>{money(e.amount)}</b> · {e.object_title}{e.backfill ? <span className="small muted"> · {new Date(e.created_at).toLocaleDateString('ru-RU')}, задним числом</span> : null}<br /><span className="muted small">{e.payout_status === 'to_pay' ? 'к выплате' : e.payout_status === 'paid' ? 'выплачено' : ''}</span>
          {e.receipt_url && <a href={e.receipt_url} target="_blank" rel="noreferrer"> чек</a>}
          {e.reason && <div className="small">Причина: {e.reason}</div>}
          <CurMark x={e} />
          {(e.status === 'rejected' || e.status === 'submitted' && !e.receipt_url) && <ReceiptFix e={e} done={t => { setNote(t); load() }} />}
          {['submitted', 'approved', 'rejected'].includes(e.status) && <FixAppeal k="expense" x={e} done={t => { setNote(t); setRe(n => n + 1) }} />}</div>
        <StatusMark status={e.status} />
        {e.status === 'submitted' && <a onClick={() => cancel('expense', e.id)}>отменить</a>}
        {e.status === 'cancelled' && <a onClick={() => restore('expense', e.id)}>вернуть</a>}
      </div>) : <p className="muted">Пока нет</p>}
    </div>
  </>
}

// Проверяющий сам правит смену до решения (HEAD 09.11): время начала, часы через полночь, «дорога» → «смена»
const clockAt = d => new Date(d).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Almaty' })
function FixShift({ x, done }) {
  const hrs = x.ended_at ? Math.round((new Date(x.ended_at) - new Date(x.started_at)) / 36e5 * 10) / 10 : 10
  const [open, setOpen] = useState(false)
  const [v, set] = useState({ start_time: clockAt(x.started_at), hours: String(hrs), kind: x.kind || 'work' })
  const [err, setErr] = useState('')
  if (!open) return <a className="small fixlink" onClick={() => setOpen(true)}>✎ Исправить время{x.kind === 'road' ? ' или тип' : ''}</a>
  const save = () => api(`/shift/${x.id}/fix`, { method: 'POST', body: { start_time: v.start_time, hours: +v.hours, kind: v.kind } })
    .then(() => { setOpen(false); done() }, e => setErr(e.message))
  return <div className="fixbox">
    <div className="pair"><div><label className="muted small">Начали в</label><input type="time" value={v.start_time} onChange={e => set({ ...v, start_time: e.target.value })} /></div>
      <div><label className="muted small">Часов (до 48)</label><input inputMode="decimal" value={v.hours} onChange={e => set({ ...v, hours: e.target.value.replace(',', '.').replace(/[^\d.]/g, '') })} /></div></div>
    {x.kind === 'road' && <div className="segf"><button className={v.kind === 'road' ? 'on' : ''} onClick={() => set({ ...v, kind: 'road' })}>Дорога</button>
      <button className={v.kind === 'work' ? 'on' : ''} onClick={() => set({ ...v, kind: 'work' })}>Рабочая смена</button></div>}
    <p className="small muted">Через полночь — просто больше часов: 9:00 + 18 ч = до 3:00. Ночь и переработка посчитаются сами.</p>
    {err && <p className="small why">{err}</p>}
    <div className="seg"><button className="mini" disabled={!(+v.hours > 0 && +v.hours <= 48)} onClick={save}>Сохранить</button><button className="ghost mini" onClick={() => setOpen(false)}>Отмена</button></div>
  </div>
}

// ---------- Проверка в две ступени и обращения (HEAD 11.11) ----------
// Куратор (ГИП объекта или старший по зоне) ставит 1–5★ и комментарий, расходу — «верно / есть вопрос». Утверждает HEAD.
const STARS = n => '★★★★★'.slice(0, n) + '☆☆☆☆☆'.slice(0, 5 - n)
// «Прикрепить чек и отправить снова» (30.11: траты отклонили без чека). Фото, скрин или PDF — квитанция Kaspi,
// история доставки. Трата снова уходит на проверку, прежняя причина отказа остаётся в журнале.
function ReceiptFix({ e, done }) {
  const [open, setOpen] = useState(false)
  const [file, setFile] = useState(null)   // {url, name, pdf}
  const [note, setNoteT] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const pick = f => { setErr('')
    if (!f) return
    if (f.type === 'application/pdf') {
      if (f.size > 8e6) return setErr('PDF больше 8 МБ — сделайте скриншот')
      const r = new FileReader(); r.onload = () => setFile({ url: r.result, name: f.name, pdf: true }); r.readAsDataURL(f)
    } else shrink(f).then(url => setFile({ url, name: f.name }), () => setErr('Не открылось фото — попробуйте скриншот'))
  }
  const send = () => { setBusy(true); setErr('')
    api(`/expenses/${e.id}/receipt`, { method: 'POST', body: { receipt: file.url, note: note.trim() || null } })
      .then(() => done(`Чек к трате ${money(e.amount)} прикреплён — снова на проверке.`), x => setErr(x.message)).finally(() => setBusy(false)) }
  if (!open) return <button className="mini" onClick={() => setOpen(true)}>🧾 Прикрепить чек и отправить снова</button>
  return <div className="receipt need">
    <div className="rhead"><b>🧾 ЧЕК</b>{file ? <span className="rok">✓ {file.pdf ? file.name : 'приложен'}</span> : <span className="rmust">обязательно</span>}</div>
    {file && !file.pdf && <img src={file.url} alt="чек" />}
    <label className="btnlike">{file ? 'Другой файл' : 'Фото, скрин или PDF'}<input type="file" accept="image/*,application/pdf" hidden onChange={ev => { const f = ev.target.files[0]; ev.target.value = ''; pick(f) }} /></label>
    <p className="small muted">Нет чека — квитанция или скрин из Kaspi (перешлите себе и сделайте скрин), история доставки, переписка с суммой.</p>
    <input value={note} onChange={ev => setNoteT(ev.target.value)} placeholder="Пояснение (по желанию): что это за трата" />
    {err && <p className="small why">{err}</p>}
    <div className="dealbtns"><button className="mini" disabled={!file || busy} onClick={send}>{busy ? 'Отправляю…' : 'Отправить снова'}</button>
      <button className="ghost mini" onClick={() => { setOpen(false); setFile(null) }}>Отмена</button></div>
  </div>
}

export function CurMark({ x }) {
  if (!x.cur_at) return null
  const bad = x.cur_stars ? x.cur_stars <= 2 : x.cur_ok === false
  return <div className={'small curmark' + (bad ? ' why' : '')}><b className="stars">{x.cur_stars ? STARS(x.cur_stars) : x.cur_ok ? '✓ верно' : '⚠ есть вопрос'}</b>
    {' '}{x.cur_name || 'Куратор'}{x.cur_note ? `: ${x.cur_note}` : ''}</div>
}
function RateBox({ path, stars, done }) {
  const [v, set] = useState({ stars: 0, ok: null, note: '' })
  const [err, setErr] = useState('')
  // HEAD 09.12: «ребята ставят всем 5★ — завышено»: куратор при 5★ пишет, за что (у HEAD своя проверка — его не спрашиваем)
  const need = stars ? v.stars > 0 && (v.stars <= 2 || v.stars === 5) : v.ok === false
  const can = (stars ? v.stars > 0 : v.ok !== null) && (!need || v.note.trim())
  const send = () => api(path, { method: 'POST', body: stars ? { stars: v.stars, note: v.note } : { ok: v.ok, note: v.note } }).then(done, e => setErr(e.message))
  return <div className="ratebox">
    {stars ? <div className="starpick" role="group" aria-label="Оценка смены">{[1, 2, 3, 4, 5].map(n =>
      <button key={n} className={n <= v.stars ? 'on' : ''} aria-label={`${n} из 5`} onClick={() => set({ ...v, stars: n })}>★</button>)}</div>
      : <div className="segf"><button className={v.ok === true ? 'on' : ''} onClick={() => set({ ...v, ok: true })}>✓ Верно</button>
        <button className={v.ok === false ? 'on' : ''} onClick={() => set({ ...v, ok: false })}>⚠ Есть вопрос</button></div>}
    <textarea value={v.note} onChange={e => set({ ...v, note: e.target.value })} rows={2}
      placeholder={need ? (v.stars === 5 ? 'Обязательно: за что 5★ — что было лучше обычного' : 'Обязательно: что не так') : 'Комментарий для HEAD (по желанию)'} />
    {err && <p className="small why">{err}</p>}
    <button className="mini" disabled={!can} onClick={send}>Оценить</button>
  </div>
}

const AK = { shift_late: 'Не внёс смену', expense_late: 'Не внёс расход', shift_fix: 'Ошибка в смене', expense_fix: 'Ошибка в расходе' }
const FIELD = { object_id: 'объект', start_time: 'начало', hours: 'часов', area_m2: 'м²', work_done: 'сделал', amount: 'сумма', note: 'комментарий', role: 'тип работы' }
const fv = (k, x) => x == null || x === '' ? '—' : k === 'amount' ? money(x) : k === 'hours' ? String(x).replace('.', ',') + ' ч' : String(x)
const dshort = x => new Date(x).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })
export function AppealView({ a }) {
  const d = a.data || {}
  // HEAD 21.12: показываем только то, что правда меняется (было «Дорога на объект → Дорога на объект»)
  const nm = (k, x) => k === 'role' ? a.role_titles?.[x] || x : k === 'object_id' ? a.object_titles?.[x] || `№${x}` : fv(k, x)
  return <>
    <div><b>{AK[a.kind]}</b> · {dshort(a.day)} · {a.object_title}{a.closed && <span className="tag draft">месяц закрыт</span>}</div>
    <div className="small">Почему: {a.why}</div>
    {a.old ? <div className="small">{Object.keys(d).filter(k => String(a.old[k] ?? '') !== String(d[k] ?? '')).map(k => <div key={k}>{FIELD[k] || k}: <s className="muted">{nm(k, a.old[k])}</s> → <b>{nm(k, d[k])}</b></div>)}
      {a.old.status === 'rejected' && <div className="muted">запись была отклонена</div>}</div>
      : a.kind === 'shift_late' ? <div className="small">с {d.start_time}, {fv('hours', d.hours)}{d.area_m2 ? ` · ${d.area_m2} м²` : ''}{d.workshop ? ` · ${d.workshop}` : ''} · {d.work_done}</div>
      : <div className="small">{money(d.amount)} · {a.category_title || d.category} · {d.paid_by === 'own' ? 'свои' : 'компании'}{d.note ? ` · ${d.note}` : ''}
        {a.receipt_url ? <> · <a href={a.receipt_url} target="_blank" rel="noreferrer">чек</a></> : ' · без чека'}</div>}
    {a.photos?.length > 0 ? <div className="pics">{a.photos.map((x, i) => <span key={i}><a href={x.full} target="_blank" rel="noreferrer"><img src={x.url} alt="фото" /></a></span>)}</div>
      : a.photo_url && <div className="pair"><a href={a.photo_full} target="_blank" rel="noreferrer"><img src={a.photo_url} alt="фото" /></a></div>}
  </>
}

// «Ошибка? Обращение» у своей смены / расхода: что исправить + почему. Пока HEAD не утвердил, запись не меняется.
// Несколько ролей (HEAD 02.12): «Тип работы» — печать записал как роспись → выбрать верную роль; после одобрения меняются тип и ставка.
function FixAppeal({ k, x, done, roles = [] }) {
  const hrs = x.ended_at ? Math.round((new Date(x.ended_at) - new Date(x.started_at)) / 36e5 * 10) / 10 : ''
  const [open, setOpen] = useState(false)
  const [v, set] = useState(k === 'shift' ? { start_time: x.started_at ? clockAt(x.started_at) : '', hours: String(hrs), area_m2: x.area_m2 != null ? String(+x.area_m2) : '', work_done: x.work_done || '',
    role: x.role_code || (roles.find(([r]) => (r.startsWith('print_')) === (x.zone_code === 'print')) || [])[0] || '' }
    : { amount: String(+x.amount), note: x.note || '' })
  const [why, setWhy] = useState('')
  const [err, setErr] = useState('')
  const [objs, setObjs] = useState(null)   // HEAD 21.12: «не туда нажал» — верный объект из актуальных
  const [obj, setObj] = useState(null)
  const canObj = k === 'shift' && x.object_id && x.kind !== 'workshop'
  const pickObj = () => api('/work/dict').then(r => setObjs((r.backfill?.objects || []).filter(o => o.id && o.id !== x.object_id)), e => setErr(e.message))
  if (!open) return <a className="small fixlink" onClick={() => setOpen(true)}>Ошибка? Обращение</a>
  const num = t => t.replace(',', '.').replace(/[^\d.]/g, '')
  const send = () => {
    const body = k === 'shift' ? { start_time: v.start_time || null, hours: v.hours ? +v.hours : null, area_m2: v.area_m2 === '' ? null : +v.area_m2, work_done: v.work_done,
      role: v.role || null, to_object_id: obj?.id || null }
      : { amount: v.amount ? +v.amount : null, note: v.note }
    api('/appeals', { method: 'POST', body: { client_uid: uuid(), kind: k + '_fix', target_id: x.id, why, ...body } })
      .then(() => { setOpen(false); done('Обращение ушло: сначала куратору, потом HEAD.') }, e => setErr(e.message))
  }
  return <div className="fixbox">
    <p className="small muted">Напиши, как правильно. Пока HEAD не утвердит, запись не меняется.</p>
    {k === 'shift' ? <>
      {canObj ? <><label className="muted small">Объект</label>
        {objs ? <><ObjSearch list={objs} value={obj} onPick={setObj} />{!obj && <a className="small" onClick={() => setObjs(null)}>оставить {x.object_title}</a>}</>
          : <div className="movepick"><b>{x.object_title}</b><a className="small" onClick={pickObj}>не тот объект? выбрать верный</a></div>}</> : null}
      {roles.length > 1 && <><label className="muted small">Тип работы — за какую роль смена</label>
        <div className="chips rolepick">{roles.map(([r, t]) => <button key={r} className={v.role === r ? 'on' : ''} onClick={() => set({ ...v, role: r })}>{t}</button>)}</div></>}
      <div className="pair"><div><label className="muted small">Начали в</label><input type="time" value={v.start_time} onChange={e => set({ ...v, start_time: e.target.value })} /></div>
        <div><label className="muted small">Часов (до 48)</label><input inputMode="decimal" value={v.hours} onChange={e => set({ ...v, hours: num(e.target.value) })} /></div></div>
      {x.object_id ? <><label className="muted small">Сделано, м²</label><input inputMode="decimal" value={v.area_m2} onChange={e => set({ ...v, area_m2: num(e.target.value) })} /></> : null}
      <label className="muted small">Что сделал</label><textarea rows={2} value={v.work_done} onChange={e => set({ ...v, work_done: e.target.value })} />
    </> : <>
      <label className="muted small">Сумма, ₸</label><input inputMode="decimal" value={v.amount} onChange={e => set({ ...v, amount: num(e.target.value) })} />
      <label className="muted small">Комментарий</label><input value={v.note} onChange={e => set({ ...v, note: e.target.value })} />
    </>}
    <label className="muted small">Почему ошибся</label><textarea rows={2} value={why} onChange={e => setWhy(e.target.value)} placeholder="Например: работал до 21:00, а записал до 19:00" />
    {err && <p className="small why">{err}</p>}
    <div className="seg"><button className="mini" disabled={why.trim().length < 5} onClick={send}>Отправить</button><button className="ghost mini" onClick={() => setOpen(false)}>Отмена</button></div>
  </div>
}

// «Не внёс вовремя»: смена или расход за прошедший день (до 60 дней) — через обращение.
function LateAppeal({ d, done, close }) {
  const [kind, setKind] = useState(d.no_shift ? 'expense_late' : 'shift_late')   // у дизайнеров — только расход (HEAD 22.12)
  const objs = d.backfill?.objects?.length ? d.backfill.objects : d.objects.filter(o => o.id)
  const [v, set] = useState({ day: '', object_id: objs[0]?.id, zone_code: zoneOf(d, d.role), start_time: '09:00', hours: '10', area_m2: '', work_done: '',
    workshop: '', amount: '', category: d.categories[0]?.code, paid_by: 'own', note: '' })
  const [why, setWhy] = useState('')
  const [pic, setPic] = useState(null)
  const [pics, setPics] = useState([])   // HEAD 22.11: к забытой смене — несколько фото, а не одно
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const shop = kind === 'shift_late' && !!v.workshop
  const num = t => t.replace(',', '.').replace(/[^\d.]/g, '')
  const min = (() => { const t = new Date(); t.setDate(t.getDate() - 60); return t.toISOString().slice(0, 10) })()
  const ok = v.day && why.trim().length >= 5 && (kind === 'shift_late' ? +v.hours > 0 && +v.hours <= 48 && v.work_done.trim().length >= 3 && (shop || v.object_id) : +v.amount > 0 && v.note.trim().length >= 3 && !!pic)
  const send = async () => {
    setBusy(true); setErr('')
    const base = { client_uid: uuid(), kind, why, day: v.day, object_id: shop ? 0 : v.object_id, zone_code: shop ? d.workshop_zone || 'print' : v.zone_code }
    const body = kind === 'shift_late' ? { ...base, start_time: v.start_time, hours: +v.hours, area_m2: v.area_m2 === '' || shop ? null : +v.area_m2, work_done: v.work_done,
      workshop: shop ? v.workshop : null, photos: shop ? [] : pics } : { ...base, amount: +v.amount, category: v.category, paid_by: v.paid_by, note: v.note, receipt: pic }
    try { await api('/appeals', { method: 'POST', body }); done('Обращение ушло: сначала куратору, потом HEAD.') } catch (e) { setErr(e.message || String(e)) } finally { setBusy(false) }
  }
  return <div className="fixbox">
    {!d.no_shift && <div className="segf"><button className={kind === 'shift_late' ? 'on' : ''} onClick={() => setKind('shift_late')}>Смену</button>
      <button className={kind === 'expense_late' ? 'on' : ''} onClick={() => setKind('expense_late')}>Расход</button></div>}
    <label className="muted small">За какой день</label><input type="date" min={min} max={tday()} value={v.day} onChange={e => set({ ...v, day: e.target.value })} />
    {kind === 'shift_late' && d.workshop && <div className="segf"><button className={shop ? '' : 'on'} onClick={() => set({ ...v, workshop: '' })}>На объекте</button>
      <button className={shop ? 'on' : ''} onClick={() => set({ ...v, workshop: d.workshop[0] })}>{d.workshop_title || 'Мастерская'}</button></div>}
    {shop ? <div className="chips">{d.workshop.map(t => <button key={t} className={v.workshop === t ? 'on' : ''} onClick={() => set({ ...v, workshop: t })}>{t}</button>)}</div> : <>
      <label className="muted small">Объект</label>
      <select value={v.object_id} onChange={e => set({ ...v, object_id: +e.target.value })}>
        {(kind === 'expense_late' ? d.objects : objs).map(o => <option key={o.id} value={o.id}>{o.id ? `№${o.id} · ` : ''}{o.title}{o.city ? ` — ${o.city}` : ''}</option>)}</select>
      {d.zones.length > 1 && <div className="segf">{d.zones.map(z => <button key={z} className={v.zone_code === z ? 'on' : ''} onClick={() => set({ ...v, zone_code: z })}>{ZONE[z]}</button>)}</div>}</>}
    {kind === 'shift_late' ? <>
      <div className="pair"><div><label className="muted small">Начали в</label><input type="time" value={v.start_time} onChange={e => set({ ...v, start_time: e.target.value })} /></div>
        <div><label className="muted small">Часов (до 48)</label><input inputMode="decimal" value={v.hours} onChange={e => set({ ...v, hours: num(e.target.value) })} /></div></div>
      {!shop && <><label className="muted small">Сделано, м²</label><input inputMode="decimal" value={v.area_m2} onChange={e => set({ ...v, area_m2: num(e.target.value) })} /></>}
      <label className="muted small">Что сделал</label><textarea rows={2} value={v.work_done} onChange={e => set({ ...v, work_done: e.target.value })} />
      {!shop && <MultiPick pics={pics} setPics={setPics} label="Фото работы (по возможности)" />}
    </> : <>
      <label className="muted small">Категория</label>
      <select value={v.category} onChange={e => set({ ...v, category: e.target.value })}>{d.categories.map(c => <option key={c.code} value={c.code}>{c.title}</option>)}</select>
      <label className="muted small">Сумма, ₸</label><input inputMode="decimal" value={v.amount} onChange={e => set({ ...v, amount: num(e.target.value) })} />
      <div className="segf"><button className={v.paid_by === 'own' ? 'on' : ''} onClick={() => set({ ...v, paid_by: 'own' })}>Свои деньги</button>
        <button className={v.paid_by === 'company' ? 'on' : ''} onClick={() => set({ ...v, paid_by: 'company' })}>Компании</button></div>
      <label className="muted small">На что потрачено</label>
      <input placeholder="Например: краска белая, 2 ведра" value={v.note} onChange={e => set({ ...v, note: e.target.value })} />
      <Receipt need value={pic} pick={async f => setPic(await shrink(f))} />
    </>}
    <label className="muted small">Почему не внёс вовремя</label><textarea rows={2} value={why} onChange={e => setWhy(e.target.value)} placeholder="Например: не было связи на объекте" />
    {err && <p className="small why">{err}</p>}
    <div className="seg"><button className="mini" disabled={!ok || busy} onClick={send}>{busy ? 'Отправляю…' : 'Отправить'}</button><button className="ghost mini" onClick={close}>Отмена</button></div>
  </div>
}

export function Appeals({ reload }) {
  const [list, setList] = useState(null)
  const [d, setD] = useState(null)
  const [open, setOpen] = useState(false)
  const [msg, setMsg] = useState('')
  const load = () => api('/appeals/my').then(setList, () => setList([]))
  useEffect(() => { load() }, [reload])
  const start = () => { setMsg(''); d ? setOpen(true) : api('/work/dict').then(x => { setD(x); setOpen(true) }, e => setMsg(e.message)) }
  const cancel = id => api(`/appeals/${id}/cancel`, { method: 'POST' }).then(load)
  return <div className="card"><h2>Исправить или внести поздно</h2>
    <p className="small muted">Не внёс смену или расход вовремя, или ошибся? Подай обращение: сначала его смотрит куратор, утверждает HEAD.
      Ошибку в записи — кнопкой «Ошибка? Обращение» под ней в «Мои смены» и «Мои расходы».</p>
    {msg && <p className="small">{msg}</p>}
    {open && d ? <LateAppeal d={d} close={() => setOpen(false)} done={t => { setOpen(false); setMsg(t); load() }} />
      : <button className="ghost mini" onClick={start}>Не внёс вовремя</button>}
    {list?.map(a => <div key={a.id} className="row"><div><AppealView a={a} /><CurMark x={a} />{a.reason && <div className="small">HEAD: {a.reason}</div>}</div>
      <StatusMark status={a.status} />{a.status === 'submitted' && <a onClick={() => cancel(a.id)}>отменить</a>}</div>)}
  </div>
}

const EXP_STAGE = { rated: 'Проверил куратор', direct: 'Без куратора', late: 'Куратор не успел за 24 ч', wait: 'Ждут куратора' }
const STAGE = { rated: 'Оценил куратор', direct: 'Смены кураторов и без куратора', late: 'Без оценки: куратор не успел за 24 ч', wait: 'Ждут оценки куратора' }
// HEAD 03.12: проверка фото-отчёта (повторы + Claude). Ничего не блокирует — подсказка куратору и HEAD
// HEAD 05.12: лимит такси в день (taxi.day_max в «Значениях»): сколько осталось на сегодня; сверх — только с «да» HEAD
function TaxiLimit({ t, v, past }) {
  if (!t || past || v.category !== 'transport' || v.paid_by !== 'own') return null
  const over = +v.amount > t.left
  return <p className={'small ' + (over ? 'why' : 'muted')}>Лимит такси {money(t.limit)} в день · сегодня уже {money(t.spent)}.
    {over ? ' Эта поездка — сверх лимита: оплатят, только если HEAD одобрит.' : ` Осталось ${money(t.left)}.`}</p>
}

// HEAD 05.12: проверка чека — не чек, сумма/дата не совпали, повтор, лимит такси
export function ReceiptCheck({ c }) {
  if (!c) return null
  if (c.status === 'ok') return <div className="small muted">✓ Чек проверен</div>
  return <div className="small why photowarn">⚠ Чек: {c.flags.join(' · ')}</div>
}

// Чек крупно; PDF и то, что не открылось картинкой, — кнопкой
function QReceipt({ url }) {
  const [bad, setBad] = useState(false)
  if (!url) return <p className="why">Без чека</p>
  return <a className={bad ? 'receiptbtn' : 'qph'} href={url} target="_blank" rel="noreferrer">{bad ? '🧾 Открыть чек' : <img src={url} alt="чек" onError={() => setBad(true)} />}</a>
}

function PhotoCheck({ c }) {
  if (!c) return null
  if (c.status === 'ok') return <div className="small muted">✓ Фото проверены</div>
  return <div className="small why photowarn">⚠ Фото: {c.flags.join(' · ')}</div>
}

// HEAD 03.12: видео «до/после» смены рядом с фото; HEAD лучшее — «В Продакшн» (копия для маркетинга)
// HEAD 27.12: бот проверил обращение — что сходится и что нет; решает HEAD
function BotCheck({ b }) {
  if (!b) return null
  return <div className={'botcheck ' + b.status}>
    <b>{b.status === 'warn' ? 'Бот: есть вопросы' : b.status === 'wait' ? 'Бот: проверяю' : 'Бот: всё сходится'}</b>
    {b.flags.map(t => <div key={t} className="why">⚠ {t}</div>)}
    {b.wait && <div className="muted">⏳ {b.wait}</div>}
    {b.facts.map(t => <div key={t} className="muted">✓ {t}</div>)}
  </div>
}

function ShiftVideos({ x, head, reload }) {
  const [busy, setBusy] = useState(0)
  const vs = x.videos || [], wp = x.wall_photos || []
  if (!vs.length && !x.video_req && !wp.length) return null
  const prod = v => { setBusy(v.file_id); api(`/shift-media/${v.file_id}/prod`, { method: 'POST' }).then(reload, e => alert(e.message)).finally(() => setBusy(0)) }
  // HEAD 03.12: по каждой стене — фото «до/после» (стена 1 — в паре выше) и видео; «до» видео по желанию, «после» — обязательно
  const walls = [...new Set([1, ...vs.map(v => v.wall || 1), ...wp.map(w => w.wall)])].sort((a, b) => a - b)
  const many = walls.length > 1
  const vid = (n, tag) => {
    const v = vs.find(y => (y.wall || 1) === n && y.tag === tag)
    const t = tag === 'after' ? 'после' : 'до'
    if (n > 1 && !v?.url) return null   // HEAD 12.12: одно видео на смену — у первой стены
    if (!v) return tag === 'after' && x.video_req ? <div key={tag} className="svid none small muted">{x.video_wait ? `⏳ видео «${t}» ещё не пришло с телефона — дойдёт, когда будет сеть` : `🎬 видео «${t}» ещё не пришло`}</div> : null
    if (!v.url) return <div key={tag} className="svid none small why">🎬 без видео «{t}»: {v.reason}</div>
    return <div key={tag} className="svid"><Vid src={v.url} controls playsInline preload="metadata" />
      <div className="small"><span className="muted">видео «{t}»</span>{v.wide && <span className="why"> · ⚠ горизонтальное</span>}{head && (v.prod ? <span className="okc"> · ✓ в Продакшне</span>
        : <> · <a className="fixlink" onClick={() => prod(v)}>{busy === v.file_id ? 'Копирую…' : 'В Продакшн'}</a></>)}</div></div>
  }
  return <>{walls.map(n => {
    const ph = wp.filter(w => w.wall === n)
    return <div key={n} className="swall">
      {many && <div className="small"><b>Стена {n}</b></div>}
      {ph.length > 0 && <div className="pair">{ph.map(w => <a key={w.tag} href={w.full} target="_blank" rel="noreferrer"><img src={w.url} alt={w.tag === 'after' ? 'после' : 'до'} /></a>)}</div>}
      <div className="svids">{vid(n, 'before')}{vid(n, 'after')}</div>
    </div>
  })}</>
}

const RKIND = { deal: 'Сделка', xtask: 'Доп. задание', head: 'Задача HEAD', other: 'Прочее' }   // отчёт дня дизайнера (05.12)
export function Review({ focus }) {
  const [sec, setSec] = useState(focus || 'all')   // HEAD 28.11: с Пульта открывается сразу свой раздел
  const [r, setR] = useState(null)
  const [pays, setPays] = useState(null)   // оплаты клиентов, которые внесли МОП (HEAD 10.11) — только у HEAD
  const load = () => api('/review').then(setR, () => setR({ shifts: [], expenses: [], appeals: [] }))
  const loadPays = () => api('/fin/payments/check').then(setPays, () => setPays(null))
  const [hs, setHs] = useState({})   // звёзды HEAD до ✓: { path: stars } — Главным и Про обязательно (HEAD 12.11)
  const notes = useRef({})            // комментарий — без перерисовки, чтобы поле не теряло фокус
  const [rp, setRp] = useState({})   // HEAD 03.12: тип работы в обращении «ошибка в смене» — { appealId: role }
  const [prodN, setProdN] = useState(0)   // HEAD 07.12: «В Продакшн» — ждут решения (загрузки, кадры из отчётов, подбор Claude)
  const [quick, setQuick] = useState('')  // HEAD 27.12: быстрая проверка — какой раздел открыт
  useEffect(() => { load(); loadPays(); api('/media/review/objects').then(x => setProdN(x.total), () => setProdN(null)) }, [])
  if (!r) return <div className="card muted">Загрузка…</div>
  const cur = r.curator
  const apps = r.appeals || []
  const pay = (id, ok) => (ok || confirm('Отменить оплату? Она останется в журнале зачёркнутой, «Поступило» в сделке уменьшится.')) &&
    api(`/fin/ledger/${id}/${ok ? 'check' : 'cancel'}`, { method: 'POST' }).then(loadPays, e => alert(e.message))
  const decide = (path, approve, need, extra = {}) => {
    const reason = approve ? null : prompt('Причина отказа')
    if (!approve && !reason) return
    const h = { stars: hs[path], note: notes.current[path] }
    if (approve && need && !h.stars) return alert('Сначала поставь оценку 1–5★')
    if (approve && h.stars && h.stars <= 2 && !(h.note || '').trim()) return alert('Оценка 1–2 — напиши, что не так')
    api(path, { method: 'POST', body: { approve, reason, ...(approve && h.stars ? { stars: h.stars, note: h.note } : {}), ...(approve ? extra : {}) } }).then(load, e => alert(e.message))
  }
  const HeadStars = ({ path, need }) => {
    const st = hs[path] || 0
    return <div className="ratebox">
      <div className="small muted">{need ? 'Оценка смены — обязательно' : 'Оценка смены — по желанию'}</div>
      <div className="starpick" role="group" aria-label="Оценка смены">{[1, 2, 3, 4, 5].map(n =>
        <button key={n} className={n <= st ? 'on' : ''} aria-label={`${n} из 5`} onClick={() => setHs(o => ({ ...o, [path]: n === st ? 0 : n }))}>★</button>)}</div>
      {st > 0 && <textarea defaultValue={notes.current[path] || ''} rows={2} onChange={e => { notes.current[path] = e.target.value }}
        placeholder={st <= 2 ? 'Обязательно: что не так' : 'Комментарий (по желанию)'} />}
    </div>
  }
  const flagged = x => x.photo_check?.status === 'warn'   // HEAD 03.12: смены с ⚠ по фото — только по одной
  const good = r.shifts.filter(x => x.cur_stars >= 4 && !flagged(x) && !x.video_hold).length
  const bulk = () => confirm(`Утвердить ${good} смен с оценкой куратора 4–5★? Смены с ⚠ по фото — отдельно.`) &&
    api('/review/bulk', { method: 'POST', body: { min_stars: 4 } }).then(load, e => alert(e.message))
  const Item = ({ k, x, children }) => <div className="row">
    <div><b>{x.person_name}</b>{x.person_guest && <span className="tag guesttag">Гость</span>} · {x.object_title}{x.backfill && <span className="tag draft">задним числом</span>}{x.time_edited && <span className="tag draft">время поправлено</span>}<br /><span className="muted small">{children}</span>
      {x.time_note && <div className="small why">{x.time_note}</div>}
      {x.plan && <div className="small muted">План: {x.plan}</div>}
      {x.report?.length ? <div className="dzdayrep">{x.report.map((r, j) => <div key={j} className="small"><b>{r.hours} ч</b> · {RKIND[r.kind]}{r.title ? ` · ${r.title}` : r.ref ? ` №${r.ref}` : ''} — {r.note}</div>)}<FbFiles files={x.report_files} /></div>
        : x.work_done && <div className="small">Сделал: {x.work_done}</div>}
      {(x.photo_before_url || x.photo_after_url) && <div className="pair">{x.photo_before_url && <a href={x.photo_before_full} target="_blank" rel="noreferrer"><img src={x.photo_before_url} alt="до" /></a>}
        {x.photo_after_url && <a href={x.photo_after_full} target="_blank" rel="noreferrer"><img src={x.photo_after_url} alt="после" /></a>}</div>}
      <More x={x} />
      {k === 'shift' && <ShiftVideos x={x} head={!cur} reload={load} />}
      {k === 'shift' && <PhotoCheck c={x.photo_check} />}
      {k === 'shift' && x.video_hold && <div className="vhold small"><b className="why">⏳ Обещал дослать видео — ждём</b>
        {!cur && <button className="mini ghost" onClick={() => confirm('Отпустить смену без видео? После этого её можно утвердить.') &&
          api(`/shift/${x.id}/video-release`, { method: 'POST' }).then(load, e => alert(e.message))}>Отпустить без видео</button>}</div>}
      {k === 'expense' && <ReceiptCheck c={x.receipt_check} />}
      {cur ? null : <CurMark x={x} />}
      {!cur && k === 'shift' && !x.cur_at && <HeadStars path={`/shift/${x.id}/review`} need={x.need_stars} />}
      {k === 'shift' && <ProgressFix x={x} done={load} />}
      {k === 'shift' && <FixShift x={x} done={load} />}
      {!cur && k === 'shift' && x.kind !== 'road' && x.object_id != null ? <MoveShift s={x} from={x.object_id} onMoved={load} /> : null}
      {k === 'expense' && <Moves moves={x.moves} />}
      {!cur && k === 'expense' && x.movable ? <MoveExpense path={`/expenses/${x.id}/move`} from={x.object_id} onMoved={load} /> : null}
      {cur && <RateBox path={`/${k}/${x.id}/rate`} stars={k === 'shift'} done={load} />}</div>
    {!cur && <div className="seg">{!x.video_hold && <button onClick={() => decide(`/${k}/${x.id}/review`, true, x.need_stars)}>✓</button>}<button className="ghost" onClick={() => decide(`/${k}/${x.id}/review`, false)}>✕</button></div>}
  </div>
  // HEAD 08.12: расход — карточкой, а не сплошным текстом: сумма крупно, дата, чек кнопкой, проверка бота и куратора, решение
  const ExpCard = ({ x }) => {
    const c = x.receipt_check
    const cat = x.category_title && !(x.object_title || '').includes(x.category_title) ? x.category_title : null
    return <div className={'expcard' + (c?.status === 'warn' ? ' warn' : '')}>
      <div className="exptop">
        <div><div className="expamt">{money(x.amount)}</div>
          <div className="small"><b className="expday">{expDay(x)}</b>{x.backfill && <span className="tag draft">задним числом</span>}</div></div>
        {x.receipt_url ? <a className="receiptbtn" href={x.receipt_url} target="_blank" rel="noreferrer">🧾 Открыть чек</a> : <span className="receiptbtn none">Без чека</span>}
      </div>
      <div className="expwho"><b>{x.person_name}</b>{x.person_guest && <span className="tag guesttag">Гость</span>} · {x.object_title}</div>
      <div className="chips expchips">{cat && <span>{cat}</span>}<span>{x.paid_by === 'own' ? 'свои деньги' : 'деньги компании'}</span></div>
      {x.note && <div className="expnote">{x.note}</div>}
      {c?.status === 'ok' ? <div className="small expok">✓ Бот: чек верный</div> : <ReceiptCheck c={c} />}
      {cur ? null : <CurMark x={x} />}
      <Moves moves={x.moves} />
      {!cur && x.movable ? <MoveExpense path={`/expenses/${x.id}/move`} from={x.object_id} onMoved={load} /> : null}
      {cur ? <RateBox path={`/expense/${x.id}/rate`} done={load} />
        : <div className="expact"><button onClick={() => decide(`/expense/${x.id}/review`, true)}>✓ Утвердить</button>
          <button className="ghost" onClick={() => decide(`/expense/${x.id}/review`, false)}>✕ Отклонить</button></div>}
    </div>
  }
  // HEAD 08.12: «все чеки, что проверены ботом, — утвердить пачкой» (✓ бота и без вопроса куратора)
  const botOk = r.expenses.filter(x => x.receipt_check?.status === 'ok' && x.receipt_url && x.cur_ok !== false)
  const botSum = botOk.reduce((a, x) => a + +x.amount, 0)
  const bulkExp = () => confirm(`Утвердить ${botOk.length} расходов на ${money(botSum)}? Это траты, где бот проверил чек и всё сошлось. Траты с ⚠ — отдельно, по одной.`) &&
    api('/review/expenses/bulk', { method: 'POST' }).then(load, e => alert(e.message))
  const RolePick = ({ a }) => !cur && a.roles?.length > 1 ? <><div className="small muted">Тип работы — какой будет у смены после ✓</div>
    <div className="chips rolepick">{a.roles.map(([r, t]) => <button key={r} className={(rp[a.id] || a.role_now) === r ? 'on' : ''} onClick={() => setRp(o => ({ ...o, [a.id]: r }))}>{t}</button>)}</div></> : null
  const AppealMove = ({ a }) => cur ? null : a.kind === 'expense_fix' || a.kind === 'expense_late' ? <MoveExpense path={`/appeals/${a.id}/move`} from={a.object_id} onMoved={load} />
    : (a.kind === 'shift_fix' || (a.kind === 'shift_late' && !a.data?.workshop)) && a.object_id ? <MoveExpense what={a.kind === 'shift_fix' ? 'смену и фото' : 'обращение и фото'} path={`/appeals/${a.id}/move`} from={a.object_id} onMoved={load} /> : null
  const Closed = ({ a }) => !cur && a.closed ? <div className="small muted">Месяц закрыт — сумма пойдёт в ФОТ текущего месяца, прошлый не меняется.</div> : null
  const Appeal = ({ a }) => <div className="row">
    <div><b>{a.person_name}</b><AppealView a={a} /><BotCheck b={a.bot} />
      {cur ? <RateBox path={`/appeals/${a.id}/rate`} stars={a.kind === 'shift_late'} done={load} /> : <CurMark x={a} />}
      {!cur && a.kind === 'shift_late' && !a.cur_at && <HeadStars path={`/appeals/${a.id}/decide`} need={a.need_stars} />}
      {RolePick({ a })}
      <Moves moves={a.moves} />
      {AppealMove({ a })}
      {Closed({ a })}</div>
    {!cur && <div className="seg"><button onClick={() => decide(`/appeals/${a.id}/decide`, true, a.need_stars, rp[a.id] ? { role: rp[a.id] } : {})}>✓</button><button className="ghost" onClick={() => decide(`/appeals/${a.id}/decide`, false)}>✕</button></div>}
  </div>
  const shiftLine = x => <>{when(x.started_at, x.ended_at)}{x.area_m2 ? ` · ${+x.area_m2} м²` : ''} · {ZONE[x.zone_code]}{x.plan_m2 ? ` · ${x.zone_code === 'print' ? 'план' : 'норма'} ${m2(x.plan_m2)} м²` : ''}{x.kpd != null ? ` · КПД ${pct(x.kpd)}` : ''}{x.printer ? ` · ${x.printer}` : ''}</>
  // HEAD 08.12: у расхода — дата траты; чек — крупной заметной кнопкой, сразу открывает
  const expDay = x => new Date(x.created_at).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
  const expLine = x => <><b className="expday">{expDay(x)}</b> · {money(x.amount)}{x.category_title && !(x.object_title || '').includes(x.category_title) ? ' · ' + x.category_title : ''} · {x.paid_by === 'own' ? 'свои' : 'компании'}{x.note ? ' · ' + x.note : ''}
    {x.receipt_url ? <a className="receiptbtn" href={x.receipt_url} target="_blank" rel="noreferrer">🧾 Открыть чек</a> : <span className="receiptbtn none">Без чека</span>}</>
  // HEAD: по этапам; «ждут куратора» — свёрнуто внизу, но утвердить можно и сразу
  const groups = (list, k, line) => {
    const by = st => list.filter(x => x.stage === st).sort((a, b) => (b.cur_stars || 0) - (a.cur_stars || 0))
    const one = x => k === 'expense' ? <ExpCard key={x.id} x={x} /> : <Item key={x.id} k={k} x={x}>{line(x)}</Item>
    const L = k === 'expense' ? EXP_STAGE : STAGE
    return <>{['rated', 'direct', 'late'].map(st => by(st).length ? <div key={st}><h3 className="small muted stagehd">{L[st]} · {by(st).length}</h3>
      {by(st).map(one)}</div> : null)}
      {by('wait').length ? <details className="how"><summary className="small muted">{L.wait} · {by('wait').length}</summary>
        {by('wait').map(one)}</details> : null}</>
  }
  if (cur) return <>
    <div className="card"><p className="small muted">Ты ставишь оценку и комментарий, утверждает HEAD. Не оценишь за 24 ч — запись уйдёт к HEAD без оценки.
      Смены кураторов идут сразу к HEAD.</p></div>
    <div className="card"><h2>Оценить смены</h2>
      {r.shifts.length ? r.shifts.map(x => <Item key={x.id} k="shift" x={x}>{shiftLine(x)}</Item>) : <p className="muted">Всё оценено</p>}</div>
    {apps.length > 0 && <div className="card"><h2>Обращения</h2>{apps.map(a => <Appeal key={a.id} a={a} />)}</div>}
    <div className="card"><h2>Проверить расходы</h2>
      {r.expenses.length ? r.expenses.map(x => <ExpCard key={x.id} x={x} />) : <p className="muted">Всё проверено</p>}</div>
  </>
  // HEAD 27.12: быстрая проверка — пачка и по одной; что ещё ждёт куратора, сюда не попадает
  const qq = {
    shifts: { pack: r.shifts.filter(x => x.quick?.pack), look: r.shifts.filter(x => x.quick && !x.quick.pack), all: r.shifts },
    appeals: { pack: [], look: apps.filter(a => a.stage !== 'wait'), all: apps },
    pays: { pack: [], look: pays || [], all: pays || [] },
    expenses: { pack: botOk, look: r.expenses.filter(x => x.stage !== 'wait' && !botOk.includes(x)), all: r.expenses },
  }
  const qn = k => qq[k].pack.length + qq[k].look.length
  const qNext = k => { const o = ['shifts', 'appeals', 'pays', 'expenses'], n = o.slice(o.indexOf(k) + 1).find(qn); return n && { k: n, n: qn(n) } }
  const qBtn = k => sec !== 'all' && qn(k) > 0 && <button className="qstart" onClick={() => setQuick(k)}>Быстрая проверка · {qn(k)}</button>
  const qPhotos = x => <>{[['photo_before', 'до'], ['photo_after', 'после']].map(([k, t]) => x[k + '_full'] && <a key={k} className="qph" href={x[k + '_full']} target="_blank" rel="noreferrer"><img src={x[k + '_full']} alt={t} /><span>{t}</span></a>)}</>
  const qBody = k => x => {
    if (k === 'shifts') return <>
      {x.quick?.why?.map(t => <p key={t} className="qwhy">{t}</p>)}
      {(x.photo_before_full || x.photo_after_full) && <div className="qphs">{qPhotos(x)}</div>}
      <More x={x} />
      <p>{shiftLine(x)}</p>
      {x.time_note && <p className="small why">{x.time_note}</p>}
      {x.plan && <p className="small muted">План: {x.plan}</p>}
      {x.work_done && <p>{x.work_done}</p>}
      {x.report?.length > 0 && <><div className="dzdayrep">{x.report.map((d, j) => <div key={j} className="small"><b>{d.hours} ч</b> · {RKIND[d.kind]}{d.title ? ` · ${d.title}` : d.ref ? ` №${d.ref}` : ''} — {d.note}</div>)}</div><FbFiles files={x.report_files} /></>}
      <CurMark x={x} />
      <ShiftVideos x={x} head reload={load} />
      <details className="how"><summary className="small muted">Поправить смену</summary>
        <ProgressFix x={x} done={load} /><FixShift x={x} done={load} />
        {x.kind !== 'road' && x.object_id != null ? <MoveShift s={x} from={x.object_id} onMoved={load} /> : null}</details></>
    if (k === 'expenses') return <>
      <ReceiptCheck c={x.receipt_check} />
      <div className="expamt">{money(x.amount)}</div>
      <p>{expDay(x)}{x.backfill ? ' · задним числом' : ''} · {x.object_title}</p>
      <p className="muted">{[x.category_title, x.paid_by === 'own' ? 'свои деньги' : 'деньги компании', x.note].filter(Boolean).join(' · ')}</p>
      <CurMark x={x} /><QReceipt url={x.receipt_url} /><Moves moves={x.moves} />
      {x.movable ? <MoveExpense path={`/expenses/${x.id}/move`} from={x.object_id} onMoved={load} /> : null}</>
    if (k === 'appeals') return <>
      <BotCheck b={x.bot} /><AppealView a={x} /><CurMark x={x} />
      {x.receipt_url && <QReceipt url={x.receipt_url} />}
      {RolePick({ a: x })}<Moves moves={x.moves} />{AppealMove({ a: x })}{Closed({ a: x })}</>
    return <><div className="expamt">{money(x.amount)}</div><p>{payLine(x)}</p><QReceipt url={x.receipt_url} />
      <p className="small muted">Деньги пришли, сумма и чек совпадают с выпиской?</p></>
  }
  const payLine = x => [new Date(x.op_date).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }), x.account_title, (x.note || '').replace(`${x.deal_id} · `, '')].filter(Boolean).join(' · ')
  const qName = k => x => k === 'pays' ? `Сделка № ${x.deal_id}` : k === 'shifts' ? `${x.person_name} · ${x.object_title}` : x.person_name
  const secs = [['all', 'Всё', r.shifts.length + apps.length + (pays?.length || 0) + r.expenses.length], ['shifts', 'Смены', r.shifts.length],
    ...(apps.length ? [['appeals', 'Правки', apps.length]] : []), ...(pays ? [['pays', 'Оплаты', pays.length]] : []), ['expenses', 'Расходы', r.expenses.length], ...(prodN !== null ? [['prod', 'В Продакшн', prodN]] : [])]
  const on = k => sec === 'all' || sec === k
  return <>
    <div className="card revsec"><div className="segf">{secs.map(([k, t, n]) =>
      <button key={k} className={sec === k ? 'on' : ''} onClick={() => setSec(k)}>{t}{n ? <span className="cnt"> {n}</span> : null}</button>)}</div></div>
    {sec === 'all' && <QuickHome q={qq} start={setQuick} prod={prodN} onProd={() => setSec('prod')} />}
    {quick && <Quick key={quick} kind={quick} q={qq[quick]} all={qq[quick].all} name={qName(quick)} body={qBody(quick)} role={quick === 'appeals' ? x => rp[x.id] : null}
      reload={() => Promise.all([load(), loadPays()])} onClose={() => setQuick('')} next={qNext(quick)} start={setQuick} />}
    {sec === 'prod' && <ProdReview onCount={setProdN} />}
    {on('shifts') && <div className="card"><h2>Смены на утверждение</h2>{qBtn('shifts')}
      {good > 0 && <button className="mini" onClick={bulk}>Утвердить все с оценкой 4–5★ · {good}</button>}
      {r.shifts.length ? groups(r.shifts, 'shift', shiftLine) : <p className="muted">Всё проверено</p>}
    </div>}
    {on('appeals') && apps.length > 0 && <div className="card"><h2>Обращения на правку</h2>{qBtn('appeals')}{apps.map(a => <Appeal key={a.id} a={a} />)}</div>}
    {on('pays') && pays && <div className="card"><h2>Оплаты клиентов на сверку</h2>{qBtn('pays')}
      {pays.length ? pays.map(x => <div key={x.id} className="row">
        <div><b>{money(x.amount)}</b> · сделка № {x.deal_id}<br /><span className="muted small">{[new Date(x.op_date).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }),
          x.account_title, (x.note || '').replace(`${x.deal_id} · `, '')].filter(Boolean).join(' · ')}{x.receipt_url ? <> · <a href={x.receipt_url} target="_blank" rel="noreferrer">чек</a></> : ' · без чека'}</span></div>
        <div className="seg"><button onClick={() => pay(x.id, true)}>✓</button><button className="ghost" onClick={() => pay(x.id, false)}>✕</button></div>
      </div>) : <p className="muted">Всё сверено</p>}
      <p className="small muted">✓ — деньги пришли, сумма и чек совпадают с выпиской. ✕ — ошибка: оплата отменяется, итог сделки в Битриксе пересчитается.</p>
    </div>}
    {on('expenses') && <div className="card"><h2>Расходы на утверждение</h2>{qBtn('expenses')}
      {botOk.length > 0 && <button className="mini bulkexp" onClick={bulkExp}>✓ Утвердить проверенные ботом · {botOk.length} на {money(botSum)}</button>}
      {r.expenses.length ? groups(r.expenses, 'expense', expLine) : <p className="muted">Всё проверено</p>}
    </div>}
  </>
}
