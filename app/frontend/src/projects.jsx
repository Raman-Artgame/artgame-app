import React, { useEffect, useState } from 'react'
import { DealPath } from './relay.jsx'
import { Receipt, StatusMark, openCard } from './ui.jsx'
import { api, uuid } from './api.js'
import { Skeleton, cleanTitle, money } from './crm.jsx'
import { Gallery, ProdTips } from './objects.jsx'
import { UpList, isImg, isVid, useUpQueue } from './upq.jsx'
import { ExpenseForm, More, shrink } from './work.jsx'
import { DoneBox, WallsLine, normText } from './closing.jsx'
import { ProjChat } from './dm.jsx'
import { ShootRoom } from './shootroom.jsx'
import { MoveShift, MoveExpense, Moves } from './shiftmove.jsx'
import { NeedPeople } from './staffing.jsx'
import { MeasureView } from './measure.jsx'
import { TalentBase } from './hrbase.jsx'

// «Проекты» — общая вкладка (HEAD 06.11): кто где находится и сколько дней осталось до сдачи. Данные — сделки в работе
// из Битрикса (срок из расчёта или договора) и смены из приложения (сделано, кто был на объекте последние дни).
const STATE = { late: ['Просрочен', 'hot'], today: ['Сдача сегодня', 'warn'], quiet: ['Тихо 3+ дня', 'warn'], idle: ['Смен ещё нет', ''], ok: ['Идёт', 'ok'], soon: ['Старт скоро', ''], closing: ['Сдан · ждём оплату и акты', ''] }
const dmy = s => s ? s.split('-').reverse().slice(0, 2).join('.') : ''
const plural = (n, a, b, c) => { const m = n % 10, h = n % 100; return h >= 11 && h <= 14 ? c : m === 1 ? a : m >= 2 && m <= 4 ? b : c }
export const leftText = x => x.left == null ? (x.working ? 'срок не задан' : 'ждёт старта') : x.left < 0 ? `просрочен на ${-x.left} ${plural(-x.left, 'день', 'дня', 'дней')}`
  : x.left === 0 ? 'сдача сегодня' : `осталось ${x.left} ${plural(x.left, 'день', 'дня', 'дней')}`

const COND = [['at_height', 'Высота'], ['outdoor', 'Улица'], ['hard_surface', 'Сложная поверхность']]
const initials = n => n.split(' ').slice(0, 2).map(w => w[0]).join('')

// «Проекты» (HEAD 08.11): один раздел вместо «Проектов» и «Объектов». Карточки с эскизом, сроком и командой;
// внутри — что за объект, условия, ход работ, эскизы, фото с объекта и продакшн.
export function Projects({ openDeal, me, focus, onFocus }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [seg, setSeg] = useState('work')
  const [open, setOpen] = useState(null)
  useEffect(() => { openCard('proj', open?.id) }, [open])
  useEffect(() => () => openCard('proj', null), [])
  const [co, setCo] = useState(false), [coOk, setCoOk] = useState(false)   // «Подрядчики» для кураторов, Главных, Про, МОП (HEAD 28.11)
  useEffect(() => { if (me && me.role_code !== 'head') api('/hr/base/co/meta').then(x => setCoOk(x.ok), () => {}) }, [])
  const load = fresh => { setBusy(true); setErr(''); return api(`/bx/projects${fresh ? '?fresh=1' : ''}`).then(setD, e => setErr(e.message)).finally(() => setBusy(false)) }
  useEffect(() => { load(false) }, [])
  useEffect(() => { const x = focus && d?.projects.find(y => y.id === focus); if (x) { setOpen(x); onFocus?.() } }, [d])   // из карточки сделки — сразу проект
  if (err && !d) return <div className="card"><h2>Проекты</h2><p className="muted">{err}</p></div>
  if (!d) return <Skeleton n={4} />
  if (open) return <ProjectCard x={open} me={me} back={() => setOpen(null)} openDeal={openDeal} />
  if (co) return <><button className="ghost mini tbback" onClick={() => setCo(false)}>← Проекты</button><TalentBase kind="contractor" head={false} /></>
  // свои объекты куратора ГИП и где человек в команде — первыми (HEAD 01.12)
  const mineP = x => me && (x.gip?.id === me.id || x.gip2?.id === me.id)
  const list = d.projects.filter(x => seg === 'all' || (seg === 'work' ? x.working : seg === 'closing' ? x.closing : x.state === 'soon'))
    .map((x, i) => [x, i]).sort((a, b) => (mineP(b[0]) - mineP(a[0])) || a[1] - b[1]).map(a => a[0])
  return <>
    {me && me.role_code !== 'marketer' && <MyShoots />}
    {me?.role_code === 'head' && <BxSync />}
    <div className="card">
      <div className="head"><div><h2>Проекты</h2><div className="small muted">в работе {d.counts.work}{d.counts.late ? <span className="badge hot">{d.counts.late} просрочено</span> : null}</div></div>
        <div className="seg">{coOk && <button className="mini pcobtn" onClick={() => setCo(true)}>Подрядчики</button>}
          <button className="ghost mini" disabled={busy} onClick={() => load(true)}>{busy ? '…' : 'Обновить'}</button></div></div>
      <div className="segf">
        <button className={seg === 'work' ? 'on' : ''} onClick={() => setSeg('work')}>В работе <span>{d.counts.work}</span></button>
        <button className={seg === 'soon' ? 'on' : ''} onClick={() => setSeg('soon')}>Скоро <span>{d.counts.soon}</span></button>
        <button className={seg === 'closing' ? 'on' : ''} onClick={() => setSeg('closing')}>Закрытие <span>{d.counts.closing || 0}</span></button>
        <button className={seg === 'all' ? 'on' : ''} onClick={() => setSeg('all')}>Все <span>{d.projects.length}</span></button>
      </div>
      {!list.length && <p className="muted">{seg === 'work' ? 'Сейчас объектов в работе нет.' : 'Пусто.'}</p>}
    </div>
    <div className="pcards">{list.map(x => <PCard key={x.id} x={x} mine={mineP(x)} onOpen={() => setOpen(x)} />)}</div>
  </>
}

const pct = x => x.progress != null ? x.progress : x.working && x.norm.term && x.left != null ? Math.min(100, Math.max(0, Math.round((1 - x.left / x.norm.term) * 100))) : 0

function PCard({ x, onOpen, mine }) {
  const [st, cls] = STATE[x.state]
  return <div className="pcard" onClick={onOpen} role="button" tabIndex={0}>
    <div className="cover" style={x.cover ? { backgroundImage: `url(${x.cover})` } : undefined}>
      {!x.cover && <span className="num">№{x.id}</span>}
      <span className={'badge ' + cls}>{st}</span>
      {x.now?.length > 0 && <span className="live">● на объекте {x.now.length}</span>}
      <span className={'left ' + (x.state === 'late' ? 'late' : x.left != null && x.left <= 2 ? 'soon' : '')}>{x.left == null ? '—' : x.left < 0 ? `−${-x.left} дн.` : `${x.left} дн.`}</span>
    </div>
    <div className="pbody">
      {mine && <span className="badge ok pmine">ты куратор</span>}<b>{cleanTitle(x.title, x.id)}</b>{x.gip && <span className="small muted"> · ГИП {gipNames(x, true)}</span>}
      <div className="meta">{[`№ ${x.id}`, x.city, x.area ? `${x.area} м²` : '', x.level].filter(Boolean).join(' · ')}</div>
      {x.working && <div className={'prog ' + (x.state === 'late' ? 'late' : x.progress >= 100 ? 'ok' : '')}><i style={{ width: pct(x) + '%' }} /></div>}
      <div className="pfoot">
        <span className="avas">{x.people.slice(0, 4).map(n => <i key={n} title={n}>{initials(n)}</i>)}{x.people.length > 4 && <i>+{x.people.length - 4}</i>}</span>
        <span className="small muted">{x.files?.design ? `эскизов ${x.files.design}` : 'эскиза нет'}{x.files?.media ? ` · фото ${x.files.media}` : ''}</span>
      </div>
    </div>
  </div>
}

// «Дозаписать в Битрикс» (HEAD 30.11 «всё, что в приложении заполняем, так же было и в битрикс»): куратор ГИП, люди на объекте
// и «Работы сданы» старых проектов, которых нет в сделке. Список — что поменяется; кнопку жмёт HEAD, это и есть «да».
function BxSync() {
  const [x, setX] = useState(null)
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false), [msg, setMsg] = useState('')
  const load = () => api('/head/bx-sync').then(setX, () => setX(null))
  useEffect(() => { load() }, [])
  if (!x || (!x.todo && !msg)) return null
  const rows = x.rows.filter(r => r.changes.length)
  const go = () => {
    setBusy(true); setMsg('')
    api('/head/bx-sync', { method: 'POST', body: { ids: rows.map(r => r.deal_id) } }).then(r => {
      setMsg(`Записано в Битрикс: ${r.ok}` + (r.same ? `, уже совпадало: ${r.same}` : '') + (r.error.length ? `. Не записались: № ${r.error.join(', ')} — повторите позже` : '.'))
      setOpen(false); load()
    }, e => setMsg('Не записалось: ' + e.message)).finally(() => setBusy(false))
  }
  return <div className="card bxsync">
    <div className="head"><div><h3>В Битриксе не хватает данных из приложения</h3>
      <div className="small muted">{x.todo ? `Проектов: ${x.todo} — куратор ГИП, люди на объекте, дата сдачи` : 'всё совпадает'}</div></div>
      {x.todo > 0 && <button className="ghost mini" onClick={() => setOpen(!open)}>{open ? 'Скрыть' : 'Посмотреть'}</button>}</div>
    {msg && <p className="small">{msg}</p>}
    {open && <>
      {rows.map(r => <div key={r.deal_id} className="bxrow"><b>№ {r.deal_id} · {cleanTitle(r.title, r.deal_id)}</b>
        {r.changes.map(c => <div key={c.field} className="small"><span className="muted">{c.field}:</span> {c.was} → <b>{c.will}</b></div>)}
        {r.no_bx.length > 0 && <div className="small muted">нет в Битриксе: {r.no_bx.join(', ')}</div>}</div>)}
      <button disabled={busy} onClick={go}>{busy ? 'Записываю…' : `Дозаписать в Битрикс (${rows.length})`}</button>
    </>}
  </div>
}

// Продакшн объекта (HEAD 30.11 «давим на куратора ГИП, бригаде — пряник»): сколько ждём после сдачи, загрузка от любого из бригады,
// куратор подтверждает. У Главного, Про, Мастера печати и Главного дизайнера своя вкладка «Продакшн» — здесь только ожидание и подтверждение.
const PROD_ROLES = new Set(['lead_artist', 'artist_pro', 'print_master', 'lead_designer', 'head'])
// HEAD 10.12: «за продакшн отвечает куратор ГИП, он выбирает файлы из отчётов ребят и добавляет в продакшн».
// Кадры отчётов смен по стенам; ★ — сразу в норму (HEAD видит в «Проверке» → «В Продакшн» и может вернуть).
const TAG = { before: 'до', after: 'после' }
function ReportPick({ id, onChange }) {
  const [d, setD] = useState(null)
  const [busy, setBusy] = useState(0)
  const [err, setErr] = useState('')
  const load = () => api(`/objects/${id}/report-pick`).then(setD, e => setErr(e.message))
  useEffect(() => { load() }, [id])
  if (err && !d) return <p className="small why">{err}</p>
  if (!d) return <p className="small muted">Загружаю кадры отчётов…</p>
  if (!d.items.length) return <p className="small muted">В отчётах смен этого объекта пока нет фото и видео.</p>
  const tap = f => {
    if (busy || f.review === 'approved' || f.review === 'rejected') return
    if (f.not_ready && !f.picked) return setErr('Фото «до» и процесс остаются в отчётах — в Продакшн только готовое (HEAD 14.12).')
    setBusy(f.id); setErr('')
    api(`/files/${f.id}/to-prod${f.picked ? '/off' : ''}`, { method: 'POST' })
      .then(() => { load(); onChange && onChange(); window.dispatchEvent(new Event('artgame:prod')) }, e => setErr(e.message)).finally(() => setBusy(0))
  }
  const n = d.norm, per = n && n.walls ? [n.need_photo / n.walls, n.need_video / n.walls] : null
  const walls = [...new Set(d.items.map(f => f.wall || 0))].sort((a, b) => (a || 99) - (b || 99))
  return <div className="rpick">
    <p className="small muted">Нажми на кадр — ★ он в Продакшне и сразу идёт в норму. Нажми ещё раз — убрать. HEAD видит выбор и может вернуть. В Продакшн — только готовое: «до» и процесс остаются в отчётах.</p>
    {walls.map(w => {
      const its = d.items.filter(f => (f.wall || 0) === w)
      const ph = its.filter(f => f.picked && f.media_type !== 'video').length, vi = its.filter(f => f.picked && f.media_type === 'video').length
      return <div key={w}>
        <p className="small"><b>{w ? `Стена ${w}` : 'Другие кадры'}</b>{w && per ? <span className={ph >= per[0] && vi >= per[1] ? ' ok' : ' muted'}> · фото {ph} из {per[0]} · видео {vi} из {per[1]}</span> : ''}</p>
        <div className="rgrid">{its.map(f => <button key={f.id} className={'rtile' + (f.picked ? ' on' : '') + (f.review === 'rejected' || (f.not_ready && !f.picked) ? ' off' : '')} onClick={() => tap(f)} disabled={busy === f.id}>
          {f.thumb ? <img src={f.thumb} alt="" loading="lazy" /> : f.poster ? <img src={f.poster} alt="" loading="lazy" onError={e => { e.target.style.display = 'none' }} /> : null}
          {f.media_type === 'video' && <i className="rplay">▶</i>}
          <span className="rtag">{[TAG[f.tag], f.by?.split(' ')[0]].filter(Boolean).join(' · ')}</span>
          {f.picked && <i className="rstar">{f.review === 'approved' ? '✓' : '★'}</i>}
          {f.review === 'rejected' && <i className="rstar">✕</i>}
        </button>)}</div>
      </div>
    })}
    {err && <p className="small why">{err}</p>}
  </div>
}

function ProdBox({ id, me }) {
  const [x, setX] = useState(null)
  const [busy, setBusy] = useState('')
  const [pick, setPick] = useState(false)
  const load = () => api(`/objects/${id}/prod-wait`).then(setX, () => setX(null))
  const uq = useUpQueue(q => { if (q.some(i => i.st === 'ok')) { setBusy(PROD_ROLES.has(me?.role_code) ? '' : 'Загруженное ждёт подтверждения куратора ГИП.'); load() } })
  useEffect(() => { load(); window.addEventListener('artgame:prod', load); return () => window.removeEventListener('artgame:prod', load) }, [id])
  if (!x) return null
  const st = x.state || {}
  const senior = PROD_ROLES.has(me?.role_code)   // их загрузка подтверждения не ждёт; вне ожидания грузят во вкладке «Продакшн»
  const up = x.can_upload && !me?._view_as && (!senior || st.waiting)
  if (!st.waiting && !x.files.length && !up && !busy && !uq.q.length && !x.can_ok) return null
  // HEAD 07.12: «в продакшн загружать сразу много видео» — пачкой, очередью с полосками; фото и видео одной кнопкой
  const add = files => uq.add([...files].map(f => ({ file: f, obj: id, type: isImg(f) ? 'photo' : 'video', err: isImg(f) || isVid(f) ? '' : 'не фото и не видео' })))
  const ok = fid => api(`/files/${fid}/gip-ok`, { method: 'POST' }).then(r => { setBusy(r.bonus ? `Подтверждено. Бонус бригаде записан: ${r.bonus} чел.` : 'Подтверждено.'); load() }, e => setBusy(e.message))
  return <div className="card prodbox">
    <h3>Продакшн</h3>
    {st.waiting && <p className={'small' + (st.late ? ' prodwarn' : '')}><b>Ждём продакшн · {Math.floor(st.hours)} ч после сдачи</b>{st.gip ? ` · куратор ГИП ${st.gip}` : ''}
      {st.norm && <><br />Норма: {normText(st.norm)}</>}
      {st.frozen && <><br />Начисления за смены куратора на этом объекте заморожены — снимутся сами после загрузки нормы.</>}</p>}
    {!st.waiting && up && <p className="small muted">Фото и видео готового объекта: загрузить может любой из бригады, куратор ГИП подтверждает.</p>}
    {up && <div className="seg snapbtns">
      <label className="btnlike">📷 Фото в Продакшн<input type="file" accept="image/*" multiple hidden onChange={e => { const f = [...e.target.files]; e.target.value = ''; f.length && add(f) }} /></label>
      <label className="btnlike ghost">🎥 Видео<input type="file" accept="video/*" multiple hidden onChange={e => { const f = [...e.target.files]; e.target.value = ''; f.length && add(f) }} /></label></div>}
    {up && <p className="small muted">Можно выбрать сразу много — загрузятся по очереди.</p>}
    <UpList uq={uq} />
    {x.can_ok && !me?._view_as && (pick ? <><button className="ghost mini" onClick={() => setPick(false)}>Свернуть кадры отчётов</button><ReportPick id={id} onChange={load} /></>
      : <button className="ghost" onClick={() => setPick(true)}>★ Выбрать из отчётов смен</button>)}
    {(up || st.waiting) && <ProdTips open={!!st.waiting} />}
    {x.files.length > 0 && <div className="prodwait">
      <p className="small muted">Ждут куратора ГИП: {x.files.length}</p>
      {x.files.map(f => <div key={f.id} className="srow"><span className="small">{f.media_type === 'video' ? '▶ ' : ''}{f.name} · {f.by}</span>
        {x.can_ok && <button className="mini" onClick={() => ok(f.id)}>Подтвердить</button>}</div>)}</div>}
    {busy && <p className="small">{busy}</p>}
  </div>
}

function ProjectCard({ x, me, back, openDeal }) {
  const [chat, setChat] = useState(false)
  const [prodKey, setProdKey] = useState(0)   // «Работы сданы» → блок «Продакшн» перечитывается сразу
  const [st, cls] = STATE[x.state]
  const mkt = me?.role_code === 'marketer'   // маркетингу — только контент и съёмки (HEAD 14.11)
  const c = x.cond || {}
  const kv = [['Город', x.city], ...(mkt ? [['ГИП', gipNames(x) || 'не назначен']] : []), ['Площадь', x.area ? `${x.area} м²` : ''], ['Сложность', x.level || 'МОП ещё не указал'],
    ['Старт', x.start ? dmy(x.start) : ''], ['Сдача', x.due ? dmy(x.due) : ''], ['Смены', (x.norm.shifts ? `${x.done.shifts} из ${x.norm.shifts}` : x.done.shifts ? String(x.done.shifts) : '').replace(/\./g, ',')],
    ['Состав по норме', x.norm.crew ? `${x.norm.crew} чел.` : ''], ['МОП', x.manager]].filter(([, v]) => v)
  if (chat) return <ProjChat id={x.id} back={() => { setChat(false); if (x.chat) x.chat.unread = 0 }} backText={'← ' + cleanTitle(x.title, x.id)} />
  return <>
    <div className="phero" style={x.cover ? { backgroundImage: `linear-gradient(180deg, rgba(11,11,13,.15), rgba(11,11,13,.85)), url(${x.cover})` } : undefined}>
      <button className="ghost mini back" onClick={back}>← Проекты</button>
      <div><span className={'badge ' + cls}>{st}</span><h1>{cleanTitle(x.title, x.id)}</h1>
        <p className="small">№ {x.id} · {leftText(x)}</p></div>
    </div>
    {x.chat && <button className="pchatbtn" onClick={() => setChat(true)}>
      <b>💬 Чат проекта{+x.chat.unread > 0 && <i className="cnt dmcnt">{x.chat.unread}</i>}</b>
      <span>{x.chat.open ? 'бригада, ГИП, МОП и HEAD' : 'только чтение'} ›</span></button>}
    <div className="card">
      {x.id > 0 && !mkt && <DealPath dealId={x.id} />}
      {x.working && <div className={'prog ' + (x.state === 'late' ? 'late' : x.progress >= 100 ? 'ok' : '')}><i style={{ width: pct(x) + '%' }} /></div>}
      <div className="conds light">{COND.map(([k, t]) => <span key={k} className={c[k] ? 'on' : ''}>{c[k] ? '● ' : ''}{t}</span>)}</div>
      {x.address && <a className="route" onClick={() => openUrl(route(x))}>📍 {x.address}<i className="small">Маршрут в 2ГИС ›</i></a>}
      {x.id > 0 && x.contact && <SiteContact id={x.id} c={x.contact} />}
      {!mkt && <Plan x={x} />}
      <div className="kvgrid">{kv.map(([k, v]) => <div key={k}><span>{k}</span><b>{v}</b></div>)}</div>
      {openDeal && <button className="ghost" onClick={() => openDeal(x.id)}>Открыть сделку</button>}
    </div>
    {!mkt && <TeamBox x={x} me={me} />}
    {/* HEAD 01.12: «Сдача объекта» и «Продакшн» — рядом, одним шагом: отметил сдачу — кнопки «Фото» и «Видео» тут же */}
    {!mkt && me && x.id > 0 && (x.working || x.closing) && <DoneBox id={x.id} onSaved={() => setProdKey(k => k + 1)} />}
    {!mkt && x.id > 0 && <ProdBox key={prodKey} id={x.id} me={me} />}
    {me && x.id > 0 && (mkt || me.role_code === 'head' || isGip(x, me)) && <ShootsBox id={x.id} />}
    {!mkt && <>
    {me && x.id > 0 && <MeasureView dealId={x.id} card />}
    {me && x.id > 0 && <DesignBox id={x.id} me={me} obj={{ id: x.id, title: x.title }} />}
    {me && x.id > 0 && <MaterialsBox id={x.id} head={me.role_code === 'head' && !me._view_as} />}
    {me && x.id > 0 && <TripBox id={x.id} />}
    {me && x.id > 0 && MONEY.has(me.role_code) && <MoneyBox id={x.id} />}</>}
    <Gallery obj={{ id: x.id, title: x.title }} me={me} start="photo" skip={['design']} top={x.id > 0 && <PromoLine id={x.id} />} />
    {!mkt && me && (SEE_ALL.has(me.role_code) || isGip(x, me)) && <History id={x.id} mine={isGip(x, me)} head={me.role_code === 'head'} />}
  </>
}

// План по дням (HEAD 14.11): сколько м² должно быть к сегодняшнему дню при равномерной работе и сколько сделано.
// Срок — рабочие дни (сб и вс не считаем), как в «Проектах».
const workdays = (a, b) => { let n = 0; const d = new Date(a); while (d < b) { d.setDate(d.getDate() + 1); if (d.getDay() % 6) n++ } return n }
function Plan({ x }) {
  if (!x.working || !x.start || !x.area) return null
  const term = x.norm.term || 0
  const days = Math.min(term, workdays(new Date(x.start + 'T00:00'), new Date()))
  const need = term ? Math.round(x.area * days / term) : 0
  const got = Math.round(x.done.m2 || 0)
  const late = term && got < need
  return <div className={'plan' + (late ? ' late' : '')}>
    <b>{term ? `План на сегодня ${need} м² · сделано ${got} м²` : `Сделано ${got} м² из ${x.area}`}</b>
    <span className="small">{!term ? 'срок в сделке не указан' : late ? `отстаём на ${need - got} м²` : got >= x.area ? 'площадь закрыта' : 'идём по плану'} · всего {x.area} м², {term} раб. дн.</span>
  </div>
}

// Команда проекта (HEAD 14.11): ГИП, кто назначен и кто сейчас на смене — одним блоком.
function TeamBox({ x, me }) {
  const gip = me && ASSIGN.has(me.role_code)
  const live = x.now || [], was = x.people.filter(n => !live.includes(n))
  return <div className="card team">
    <h3>Команда</h3>
    {gip ? <GipPick x={x} /> : <p className="small"><span className="muted">ГИП: </span><b>{gipNames(x) || 'не назначен'}</b></p>}
    {me && x.id > 0 && <Crew id={x.id} />}
    {(live.length > 0 || was.length > 0) && <><label className="muted">На смене и были на объекте</label><div className="who">
      {live.map(n => <span key={'n' + n} className="live">● {n}</span>)}
      {was.map(n => <span key={n}>{n}</span>)}</div>
      <p className="small muted">● — смена идёт сейчас; остальные были последние 4 дня.</p></>}
  </div>
}

// Материалы (HEAD 14.11): что взяли по «Сбору» и что купили по чекам на объект. Видят ГИП, главные, МОП и HEAD.
const ZONE = { mural: 'Роспись', print: 'Печать' }
const qty = n => String(+(+n).toFixed(2)).replace('.', ',')
function MaterialsBox({ id, head }) {
  const [m, setM] = useState(null)
  const [add, setAdd] = useState(false)   // HEAD 15.11: расход на проект (доставка и т. п.) — прямо здесь, сразу «принято»
  const [msg, setMsg] = useState('')
  const load = () => api(`/objects/${id}/materials`).then(setM, () => setM(false))
  useEffect(() => { load() }, [id])
  if (!m) return null
  return <div className="card mats">
    <div className="head"><h3>Материалы и расходы</h3>{m.buys_total > 0 && <b className="nowrap">{money(m.buys_total)}</b>}</div>
    {!m.kits.length && <p className="small muted">«Сбор на объект» ещё не заполняли.</p>}
    {m.kits.map(k => <div key={k.zone}>
      <label className="muted">Сбор · {ZONE[k.zone]} · {k.closed ? 'сдан' : 'на объекте'}</label>
      {k.rows.map(r => <div key={r.title} className="row"><span>{r.title}</span>
        <b className="nowrap">{qty(r.taken)} {r.unit}{r.used != null ? ` · ушло ${qty(r.used)}` : ''}</b></div>)}
      {!k.rows.length && <p className="small muted">Материалы не отмечены.</p>}
      <p className="small muted">Оборудования взято: {k.tools}{k.lost ? ` · не вернули: ${k.lost}` : ''}</p>
    </div>)}
    <label className="muted">Куплено по чекам на объект</label>
    {!m.buys.length && <p className="small muted">Покупок пока нет.</p>}
    {m.buys.map(b => <div key={b.id} className="row"><div><b>{b.title}</b><div className="small muted">{[b.person, new Date(b.created_at).toLocaleDateString('ru-RU'), b.note].filter(Boolean).join(' · ')}</div></div>
      <div className="qbtns"><b className="nowrap">{money(b.amount)}</b>{b.status === 'submitted' && <span className="small muted">на проверке</span>}</div></div>)}
    {head && (add ? <ExpenseForm obj={id} head cancel={() => setAdd(false)} done={t => { setAdd(false); setMsg(t); load() }} />
      : <><button className="ghost" onClick={() => { setMsg(''); setAdd(true) }}>+ Расход на проект</button>
        <p className="small muted">{msg || 'Доставка, такси, докупка — сумма, категория и чек. Ваш расход сразу принят, без проверки.'}</p></>)}
  </div>
}

// Строка маркетинга над фото (HEAD 14.11): что утверждено в Продакшн и разрешил ли клиент публикацию (отмечают МОП и HEAD).
const PUB = { true: 'можно', false: 'нельзя показывать', null: 'можно (по умолчанию)' }   // HEAD 03.12: по умолчанию можно
function PromoLine({ id }) {
  const [d, setD] = useState(null)
  useEffect(() => {
    const get = () => api(`/objects/${id}/promo`).then(setD, () => {})
    get(); window.addEventListener('artgame:prod', get)   // загрузили в «Продакшн» (07.12) — счётчики обновятся
    return () => window.removeEventListener('artgame:prod', get)
  }, [id])
  if (!d) return null
  const set = ok => api(`/objects/${id}/publish`, { method: 'POST', body: { ok } }).then(r => setD({ ...d, publish: r.publish }))
  return <div className="promo">
    <span className="small">Утверждено в Продакшн: фото {d.photo} · видео {d.video} · рилс {d.reels}{d.wait ? ` · ждут HEAD ${d.wait}` : ''}</span>
    {d.norm && <span className={'small ' + (d.norm.ok ? 'ok' : 'why')}>Норма по стенам{d.wait ? " (с ждущими HEAD)" : ""}: {normText(d.norm)}</span>}
    {d.norm && <WallsLine id={id} n={d.norm} can={d.can_walls} onDone={n => { setD({ ...d, norm: n }); window.dispatchEvent(new Event('artgame:prod')) }} />}
    <span className="small">Клиент на публикацию: <b className={d.publish === false ? 'why' : 'ok'}>{PUB[d.publish]}</b></span>
    {d.can_set && <div className="chips">{[[null, 'Можно'], [false, 'Нельзя']].map(([v, t]) =>
      <button key={t} className={(d.publish === false) === (v === false) ? 'on' : 'ghost'} onClick={() => set(v)}>{t}</button>)}</div>}
  </div>
}

// Съёмки по проекту (HEAD 14.11): маркетинг предлагает дату, ГИП объекта подтверждает или предлагает другую.
// Подтверждённая съёмка — в «Маркетинг → Съёмки».
const dmy2 = d => String(d).slice(0, 10).split('-').reverse().slice(0, 2).join('.')
function ShootsBox({ id }) {
  const [d, setD] = useState(null)
  const [room, setRoom] = useState(null)   // HEAD 22.12: сценарии и переписка по съёмке — здесь же
  const [f, setF] = useState(null)
  const [alt, setAlt] = useState(null)
  const [msg, setMsg] = useState('')
  const load = () => api(`/objects/${id}/shoots`).then(setD, () => setD(false))
  useEffect(() => { load() }, [id])
  if (!d) return null
  const done = r => { setF(null); setAlt(null); setMsg(r?.status === 'proposed' ? (d.gip ? 'Отправлено ГИП на подтверждение.' : 'ГИП не назначен — подтвердит HEAD.') : ''); load() }
  const err = e => setMsg(e.message)
  const propose = () => api(`/objects/${id}/shoots`, { method: 'POST', body: f }).then(done, err)
  const answer = (sid, body) => api(`/shoots/${sid}/answer`, { method: 'POST', body }).then(done, err)
  const accept = sid => api(`/shoots/${sid}/accept`, { method: 'POST' }).then(done, err)
  return <div className="card shoots">
    <div className="head"><h3>Съёмки</h3>{d.can_propose && !f && <button className="mini" onClick={() => setF({ shoot_date: '', at_time: '', title: '', note: '' })}>+ Предложить съёмку</button>}</div>
    {d.hint && <p className="small"><b>Что снять · {d.hint.label}:</b> {d.hint.what}</p>}
    {f && <div className="warnbox">
      <div className="pair"><input type="date" value={f.shoot_date} onChange={e => setF({ ...f, shoot_date: e.target.value })} />
        <input placeholder="Время, напр. 10:00" value={f.at_time} onChange={e => setF({ ...f, at_time: e.target.value })} /></div>
      <input placeholder="Что снимаем: процесс, готовый объект, интервью…" value={f.title} onChange={e => setF({ ...f, title: e.target.value })} />
      <textarea rows="2" placeholder="Что нужно от бригады (по желанию)" value={f.note} onChange={e => setF({ ...f, note: e.target.value })} />
      <div className="seg"><button className="ghost" onClick={() => setF(null)}>Отмена</button>
        <button disabled={!f.shoot_date || f.title.trim().length < 2} onClick={propose}>{d.can_confirm ? 'Поставить' : 'Отправить ГИП'}</button></div>
    </div>}
    {msg && <p className="small muted">{msg}</p>}
    {!d.items.length && !f && <p className="small muted">{d.can_propose ? 'Съёмок по проекту пока нет. Предложите дату — ГИП подтвердит.' : 'Съёмок по проекту пока нет.'}</p>}
    {d.items.map(x => <div key={x.id} className="shoot">
      <div className="row"><div><b>{dmy2(x.shoot_date)}{x.at_time ? ' · ' + x.at_time : ''} · {x.title}</b>
        <div className="small muted">{[x.author, x.note].filter(Boolean).join(' · ')}</div>
        {x.alt_date && <div className="small why">ГИП предлагает {dmy2(x.alt_date)}{x.alt_note ? ': ' + x.alt_note : ''}</div>}
        <ShooterLine x={x} /></div>
        <span className={'small nowrap ' + (x.status === 'proposed' || (x.status === 'planned' && !x.ready) ? 'muted' : 'ok')}>{x.status === 'proposed' ? 'ждёт ГИП' : x.status === 'done' ? 'снято' : x.ready ? 'принято ✅' : 'ждём «Принято»'}</span></div>
      {x.status === 'proposed' && d.can_confirm && !x.alt_date && (alt === x.id
        ? <div className="altd"><input type="date" onChange={e => (x._d = e.target.value)} /><input placeholder="Почему другая дата" onChange={e => (x._n = e.target.value)} />
            <div className="seg"><button className="ghost" onClick={() => setAlt(null)}>Отмена</button>
              <button onClick={() => answer(x.id, { ok: false, alt_date: x._d || null, note: x._n || null })}>Предложить дату</button></div></div>
        : <CuratorPick x={x} setRoom={setRoom} onDone={load} onErr={setMsg} alt={() => setAlt(x.id)} />)}
      {pickNeeded(x) && d.can_confirm && <CuratorPick x={x} setRoom={setRoom} onDone={load} onErr={setMsg} />}
      {x.status === 'proposed' && x.alt_date && d.can_propose && <div className="seg"><button onClick={() => accept(x.id)}>Принять {dmy2(x.alt_date)}</button></div>}
      <RoomToggle x={x} room={room} setRoom={setRoom} />
      {isOpen(x, room) && <ShootRoom id={x.id} onChanged={load} />}
    </div>)}
  </div>
}

// HEAD 24.12: кто снимается, решает Куратор ГИП — сам или назначает человека с объекта (выбор — в карточке съёмки)
const ShooterLine = ({ x }) => x.shooter_id ? <div className={'small ' + (x.shooter_answer === 'no' ? 'why' : x.shooter_answer === 'yes' ? 'okc' : 'muted')}>
  🎥 Снимается: {x.shooter}{x.shooter_answer === 'yes' ? ' ✅' : x.shooter_answer === 'no' ? ' — не сможет, нужен другой' : ' — ждём ответ'}</div>
  : x.wish ? <div className="small muted">Агентство хочет снять: {x.wish}</div> : null
const pickNeeded = x => x.status === 'planned' && (!x.shooter_id || x.shooter_answer === 'no')
const CuratorPick = ({ x, setRoom, onDone, onErr, alt }) => <div className="seg">
  <button onClick={() => api(`/shoots/${x.id}/assign`, { method: 'POST', body: {} }).then(onDone, e => onErr(e.message))}>Снимаюсь сам</button>
  <button className="ghost" onClick={() => setRoom(x.id)}>Назначить…</button>
  {alt && <button className="ghost" onClick={alt}>Другая дата</button>}</div>

// Зарина 22.12: ТЗ и переписка видны сразу — ссылка на ТЗ прямо в строке, карточка открыта, если есть ТЗ или сообщения
const isOpen = (x, room) => room === x.id || (room !== -x.id && (x.doc_url || x.msgs > 0) && x.status !== 'done')
const RoomToggle = ({ x, room, setRoom }) => <div className="seg">
  {x.doc_url && <button className="ghost mini" onClick={() => openUrl(x.doc_url)}>📄 Открыть ТЗ</button>}
  <button className="ghost mini" onClick={() => setRoom(isOpen(x, room) ? -x.id : x.id)}>{isOpen(x, room) ? 'Свернуть' : `💬 Сценарии и переписка${x.msgs ? ' · ' + x.msgs : ''}`}</button></div>

// «Съёмки на моих объектах» (HEAD 26.11): календарь Куратора ГИП — агентство предлагает дату, ГИП отвечает здесь, без HEAD.
// HEAD видит объекты без Куратора ГИП. Пусто — блока нет.
function MyShoots() {
  const [d, setD] = useState(null)
  const [room, setRoom] = useState(null)
  const [alt, setAlt] = useState(null)
  const [msg, setMsg] = useState('')
  const load = () => api('/shoots/mine').then(setD, () => setD(false))
  useEffect(() => { load() }, [])
  if (!d || !d.items.length) return null
  const answer = (sid, body) => api(`/shoots/${sid}/answer`, { method: 'POST', body }).then(() => { setAlt(null); setMsg(''); load() }, e => setMsg(e.message))
  return <div className="card shoots">
    <div className="head"><h3>Съёмки на моих объектах</h3>{d.waiting > 0 && <span className="badge warn">ждут ответа {d.waiting}</span>}</div>
    {msg && <p className="small muted">{msg}</p>}
    {d.items.map(x => <div key={x.id} className="shoot">
      <div className="row"><div><b>{dmy2(x.shoot_date)}{x.at_time ? ' · ' + x.at_time : ''} · {x.title}</b>
        <div className="small muted">{[`№ ${x.object_id} ${cleanTitle(x.object_title, x.object_id)}`, x.author, x.note].filter(Boolean).join(' · ')}</div>
        {x.alt_date && <div className="small why">Вы предложили {dmy2(x.alt_date)}{x.alt_note ? ': ' + x.alt_note : ''} — ждём ответа маркетинга</div>}
        <ShooterLine x={x} /></div>
        <span className={'small nowrap ' + (x.status === 'proposed' || x.need_ack ? 'muted' : 'ok')}>{x.status === 'proposed' || x.need_ack ? 'ждёт вас' : 'принято ✅'}</span></div>
      {pickNeeded(x) && <CuratorPick x={x} setRoom={setRoom} onDone={load} onErr={setMsg} />}
      {x.need_ack && !pickNeeded(x) && <div className="seg"><button onClick={() => api(`/shoots/${x.id}/ack`, { method: 'POST' }).then(load, e => setMsg(e.message))}>👌 Принято: ТЗ прочитал, всё согласовано</button></div>}
      {x.status === 'proposed' && !x.alt_date && (alt === x.id
        ? <div className="altd"><input type="date" onChange={e => (x._d = e.target.value)} /><input placeholder="Почему другая дата" onChange={e => (x._n = e.target.value)} />
            <div className="seg"><button className="ghost" onClick={() => setAlt(null)}>Отмена</button>
              <button onClick={() => answer(x.id, { ok: false, alt_date: x._d || null, note: x._n || null })}>Предложить дату</button></div></div>
        : <CuratorPick x={x} setRoom={setRoom} onDone={load} onErr={setMsg} alt={() => setAlt(x.id)} />)}
      <RoomToggle x={x} room={room} setRoom={setRoom} />
      {isOpen(x, room) && <ShootRoom id={x.id} onChanged={load} />}
    </div>)}
  </div>
}

// Ссылку из мини-приложения Telegram открываем через openLink — обычная там может не открыться
export const openUrl = u => { const t = window.Telegram?.WebApp; if (t?.openLink && t.initData) t.openLink(u); else window.open(u, '_blank', 'noopener') }
const route = x => 'https://2gis.kz/search/' + encodeURIComponent([x.city, x.address].filter(Boolean).join(', '))

// Кто встречает на объекте (HEAD 14.11): имя видят все, телефон и правку — ГИП, МОП и HEAD
function SiteContact({ id, c }) {
  const [v, setV] = useState(c)
  const [f, setF] = useState(null)
  const [msg, setMsg] = useState('')
  const save = () => api(`/objects/${id}/contact`, { method: 'POST', body: f }).then(r => { const n = { ...v, ...r }; Object.assign(c, n); setV(n); setF(null); setMsg('') }, e => setMsg(e.message))
  if (!v.edit && !v.name) return null
  if (f) return <div className="sitec edit">
    <input placeholder="Кто встречает: имя, должность" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} />
    <input placeholder="Телефон" inputMode="tel" value={f.phone} onChange={e => setF({ ...f, phone: e.target.value })} />
    {msg && <p className="small why">{msg}</p>}
    <div className="seg"><button className="ghost" onClick={() => setF(null)}>Отмена</button><button onClick={save}>Сохранить</button></div>
  </div>
  return <div className="sitec">
    <div><span className="small muted">Встречает на объекте</span><b>{v.name || 'не указано'}</b></div>
    {v.phone && <a className="mini btnlink" href={'tel:' + v.phone.replace(/[^\d+]/g, '')}>📞 {v.phone}</a>}
    {v.edit && <button className="ghost mini" onClick={() => setF({ name: v.name || '', phone: v.phone || '' })}>{v.name ? 'Изменить' : '+ Указать'}</button>}
  </div>
}

// Деньги проекта (HEAD 14.11) — только HEAD и МОП: сколько стоит, сколько пришло, сколько потратили и что остаётся.
// Оплаты вносятся в сделке; здесь только итог.
const MONEY = new Set(['head', 'mop', 'mop_vip'])
function MoneyBox({ id }) {
  const [m, setM] = useState(null)
  const [open, setOpen] = useState(false)
  useEffect(() => { api(`/objects/${id}/money`).then(setM, () => setM(false)) }, [id])
  if (!m) return null
  const t = n => Math.round(n || 0).toLocaleString('ru-RU') + ' ₸'
  const pct = m.margin == null ? '' : String(m.margin).replace('.', ',') + '%'
  return <div className="card pmoney">
    <h3>Деньги проекта</h3>
    <div className="kvgrid">
      <div><span>Сумма</span><b>{t(m.sum)}</b></div>
      <div><span>Поступило</span><b>{t(m.received)}</b></div>
      <div><span>Долг</span><b className={m.debt > 0 ? 'why' : 'ok'}>{t(m.debt)}</b></div>
      <div><span>Затраты</span><b>{t(m.costs_total)}</b></div>
      <div><span>Прибыль{m.vat_pct ? ' без НДС' : ''}</span><b className={m.profit < 0 ? 'why' : ''}>{t(m.profit)}</b></div>
      <div><span>Маржа</span><b>{pct || '—'}</b></div>
    </div>
    {m.on_check > 0 && <p className="small muted">На сверке у HEAD: {t(m.on_check)}</p>}
    <button className="ghost mini" onClick={() => setOpen(!open)}>{open ? 'Свернуть затраты' : 'Из чего затраты ›'}</button>
    {open && <>{m.costs.map(g => <div key={g.key} className="row"><span>{g.title}</span><b className="nowrap">{t(g.total)}</b></div>)}
      {m.warn.map(w => <p key={w} className="small why">{w}</p>)}</>}
    <p className="small muted">Оплаты вносятся в сделке, шаг «Оплата». Затраты — утверждённые смены и расходы.</p>
  </div>
}

// Дизайн проекта на любой стадии (HEAD 14.11): сложность XS–XL и «+ Дизайн / правка / докидка» → HEAD утверждает → единицы дизайнеру.
const DZ_SEE = new Set(['head', 'lead_designer', 'designer_asst'])
const KIND = { design: 'Дизайн проекта', fix: 'Правка / докидка' }
const DST = { sent: 'у HEAD', approved: 'утверждено', returned: 'вернул' }
function DesignBox({ id, me, obj }) {
  const [d, setD] = useState(null)
  const [f, setF] = useState(null)
  const [msg, setMsg] = useState('')
  const [gone, setGone] = useState(false)   // объекта ещё нет в приложении (сделка только что пришла, синхронизация раз в 10 мин) — блок не показываем
  const load = () => api(`/design/object/${id}`).then(setD, e => e.status === 404 ? setGone(true) : setMsg(e.message))
  useEffect(() => { load() }, [id])
  if (gone) return null
  if (!d) return msg ? <div className="card"><p className="small why">{msg}</p></div> : null
  const units = z => String((d.sizes.find(s => s.code === z) || {}).units ?? '').replace('.', ',')
  const size = z => api(`/design/object/${id}/size`, { method: 'POST', body: { size: z } }).then(r => { setMsg(r.bx.startsWith('error') ? 'В Битрикс не записалось, попробуйте ещё раз' : ''); load() }, e => setMsg(e.message))
  const send = () => api(`/design/object/${id}/extra`, { method: 'POST', body: { ...f, person_id: +f.person_id } }).then(() => { setF(null); setMsg(''); load() }, e => setMsg(e.message))
  const dz = DZ_SEE.has(me.role_code)
  if (!dz) return <div className="card dzbox"><h3>Дизайн</h3><Gallery obj={obj} me={me} only={['design']} bare /></div>
  return <div className="card dzbox">
    <div className="head"><h3>Дизайн</h3>{d.can_edit && !f && <button className="mini" onClick={() => setF({ kind: d.rows.some(r => r.kind === 'design') ? 'fix' : 'design', size: 'xs', person_id: d.team[0]?.id || '', note: '', url: '' })}>+ Добавить</button>}</div>
    <label className="muted">Сложность дизайна</label>
    <div className="chips">{d.sizes.map(s => <button key={s.code} disabled={!d.can_edit} className={d.size === s.code ? 'on' : 'ghost'} onClick={() => size(s.code)}>{s.code.toUpperCase()}</button>)}</div>
    {!d.size && <p className="small muted">{d.can_edit ? 'Не указана — выберите размер.' : 'Главный дизайнер ещё не указал.'}</p>}
    <ProjectDesigners id={id} d={d} onSaved={load} />
    {f && <div className="warnbox">
      <div className="segf">{Object.entries(KIND).map(([k, t]) => <button key={k} className={f.kind === k ? 'on' : ''} onClick={() => setF({ ...f, kind: k })}>{t}</button>)}</div>
      <label className="muted">Кто делал</label>
      <select value={f.person_id} onChange={e => setF({ ...f, person_id: e.target.value })}>{d.team.map(t => <option key={t.id} value={t.id}>{t.full_name}</option>)}</select>
      <label className="muted">Размер работы</label>
      <div className="chips">{d.sizes.map(s => <button key={s.code} className={f.size === s.code ? 'on' : 'ghost'} onClick={() => setF({ ...f, size: s.code })}>{s.code.toUpperCase()} · {units(s.code)}</button>)}</div>
      <textarea rows="2" placeholder={f.kind === 'fix' ? 'Что поправили или докинули на объекте' : 'Что сделали: эскиз, файлы в печать…'} value={f.note} onChange={e => setF({ ...f, note: e.target.value })} />
      <input placeholder="Ссылка на файл или папку (по желанию)" value={f.url} onChange={e => setF({ ...f, url: e.target.value })} />
      <div className="seg"><button className="ghost" onClick={() => setF(null)}>Отмена</button><button disabled={f.note.trim().length < 3 || !f.person_id} onClick={send}>На утверждение HEAD</button></div>
    </div>}
    {msg && <p className="small why">{msg}</p>}
    {d.rows.map(r => <div key={r.id} className="row">
      <div><b>{KIND[r.kind]} · {r.size.toUpperCase()}</b>
        <div className="small muted">{[r.person_name, r.note].join(' · ')}</div>
        {r.reason && <div className="small why">HEAD: {r.reason}</div>}</div>
      <div className="qbtns"><span className={'small ' + (r.status === 'approved' ? 'ok' : r.status === 'returned' ? 'why' : 'muted')}>{DST[r.status]}{r.status === 'approved' ? ` · ${String(+r.units).replace('.', ',')} ед.` : ''}</span></div>
    </div>)}
    {d.can_edit && <p className="small muted">Правки и докидки на объекте вносите здесь. Единицы дизайнеру — после «утверждаю» HEAD.</p>}
    <h3 className="sub">Эскизы и файлы в печать</h3>
    <Gallery obj={obj} me={me} only={['design']} bare />
  </div>
}

// Дизайнер проекта и второй дизайнер (HEAD 30.11, пожелание дизайнеров): кто ведёт задачу и делает итоговые макеты,
// и с кем делится единица проекта — по умолчанию пополам. Ставят Главный дизайнер и HEAD, сумма долей — все единицы проекта.
const n1 = x => String(Math.round(x * 100) / 100).replace('.', ',')
// С 01.12 тот же блок в карточке задания дизайнера (Глеб: «два дизайнера и ползунок долей до „Утверждено“»); defLead — дизайнер задания
export function ProjectDesigners({ id, d, onSaved, defLead }) {
  const cur = d.designers || [], lead = cur.find(x => x.lead), sec = cur.find(x => !x.lead)
  const [f, setF] = useState(null)
  const [msg, setMsg] = useState('')
  const total = d.unit_total || 0
  const open = () => setF({ lead: lead?.id || defLead || d.team[0]?.id || '', second: sec?.id || '', share: sec ? lead.share : 0.5 })
  const save = () => api(`/design/object/${id}/designers`, { method: 'POST', body: { lead: +f.lead, second: +f.second || null, lead_share: f.share } })
    .then(r => { setF(null); setMsg(r.bx.startsWith('error') ? 'Сохранено, но в Битрикс не записалось — попробуйте ещё раз' : ''); onSaved() }, e => setMsg(e.message))
  const part = sh => total ? `${n1(total * sh)} ед.` : `${Math.round(sh * 100)}%`
  // доли — шагом в полединицы (или 25%, если размер не указан); у каждого не меньше шага
  const step = total ? 0.5 / total : 0.25, lo = Math.min(step, 0.5), hi = 1 - lo
  const move = dir => setF({ ...f, share: Math.max(lo, Math.min(hi, Math.round((f.share + dir * step) * 1e4) / 1e4)) })
  return <div className="dzdes">
    <label className="muted">Дизайнер проекта</label>
    {!f && <div className="row">
      <div>{lead ? <><b>{lead.full_name}</b>{sec && <span className="small muted"> · {part(lead.share)}</span>}</> : <span className="small muted">не назначен</span>}
        {sec && <div className="small"><span className="muted">Второй дизайнер:</span> <b>{sec.full_name}</b> <span className="muted">· {part(sec.share)}</span></div>}
        {total > 0 && <div className="small muted">За проект {n1(total)} ед.{d.unit_got ? ' · засчитано' : ' · засчитается, когда проект уйдёт в производство'}</div>}</div>
      {(d.can_designers ?? d.can_edit) && <button className="ghost mini" onClick={open}>{lead ? 'Изменить' : 'Назначить'}</button>}</div>}
    {f && <div className="warnbox">
      <label className="muted">Ведёт задачу и делает итоговые макеты</label>
      <select value={f.lead} onChange={e => setF({ ...f, lead: e.target.value, second: e.target.value === String(f.second) ? '' : f.second })}>{d.team.map(t => <option key={t.id} value={t.id}>{t.full_name}</option>)}</select>
      <label className="muted">Второй дизайнер (делит единицы)</label>
      <select value={f.second} onChange={e => setF({ ...f, second: e.target.value })}><option value="">— нет —</option>
        {d.team.filter(t => String(t.id) !== String(f.lead)).map(t => <option key={t.id} value={t.id}>{t.full_name}</option>)}</select>
      {!!f.second && <div className="dzsplit">
        <button className="ghost mini" aria-label="Меньше дизайнеру проекта" disabled={f.share <= lo} onClick={() => move(-1)}>−</button>
        <span>{(d.team.find(t => String(t.id) === String(f.lead))?.full_name || '').split(' ')[0]} <b>{part(f.share)}</b> · {(d.team.find(t => String(t.id) === String(f.second))?.full_name || '').split(' ')[0]} <b>{part(1 - f.share)}</b></span>
        <button className="ghost mini" aria-label="Больше дизайнеру проекта" disabled={f.share >= hi} onClick={() => move(1)}>+</button>
        <input type="range" aria-label="Доли единиц" min={lo} max={hi} step={step} value={f.share} onChange={e => setF({ ...f, share: Math.round(+e.target.value * 1e4) / 1e4 })} /></div>}
      <div className="seg"><button className="ghost" onClick={() => setF(null)}>Отмена</button><button disabled={!f.lead} onClick={save}>Сохранить</button></div>
    </div>}
    {msg && <p className="small why">{msg}</p>}
  </div>
}

// ГИП проекта (HEAD 09.11): назначают HEAD и МОП; ГИП — Главный художник, Про или Мастер печати (и «и.о.» этих ролей),
// а с 05.12 — и любой с галочкой «Может быть куратором ГИП» в «Команде» (Раман, Дима, Анна Тарапата).
const ASSIGN = new Set(['head', 'mop', 'mop_vip'])
const SEE_ALL = new Set(['head', 'artist_pro'])
// Кураторов ГИП на объекте может быть двое (HEAD 28.11), права одинаковые.
const isGip = (x, me) => !!me && (x.gip?.id === me.id || x.gip2?.id === me.id)
const gipNames = (x, short) => [x.gip, x.gip2].filter(Boolean).map(g => short ? g.name.split(' ')[0] : g.name).join(', ')
function GipPick({ x }) {
  const [list, setList] = useState(null)
  const [cur, setCur] = useState([x.gip?.id || 0, x.gip2?.id || 0])
  const [msg, setMsg] = useState('')
  useEffect(() => { api('/gip/candidates').then(setList, () => setList([])) }, [])
  const save = (slot, id) => api(`/objects/${x.id}/gip`, { method: 'POST', body: { person_id: id, slot } })
    .then(r => { setCur([r.gip_id || 0, r.gip2_id || 0])
      x.gip = r.gip_id ? { id: r.gip_id, name: r.gip_name } : null; x.gip2 = r.gip2_id ? { id: r.gip2_id, name: r.gip2_name } : null
      const nm = slot === 2 ? r.gip2_name : r.gip_name
      setMsg(id ? `${slot === 2 ? 'Второй куратор ГИП' : 'ГИП'} — ${nm}, ему пришло сообщение.` : slot === 2 ? 'Второй куратор снят.' : 'ГИП снят.') }, e => setMsg(e.message))
  const opt = p => <option key={p.id} value={p.id}>{p.full_name} · {p.acting ? 'и.о. ' : ''}{p.role_title}</option>
  return <div className="gippick"><label className="muted">ГИП проекта</label>
    <select value={cur[0]} onChange={e => save(1, +e.target.value)} disabled={!list}>
      <option value={0}>— не назначен —</option>
      {(list || []).map(opt)}
    </select>
    {!!cur[0] && <><label className="muted">Второй куратор ГИП</label>
      <select className="gip2" value={cur[1]} onChange={e => save(2, +e.target.value)} disabled={!list}>
        <option value={0}>— нет —</option>
        {(list || []).filter(p => p.id !== cur[0]).map(opt)}
      </select></>}
    {msg && <p className="small muted">{msg}</p>}</div>
}

// Команда объекта (HEAD 09.11: «Где главный художник назначает на объект?»): ставят ГИП, Главный, Про, Мастер печати, МОП и HEAD.
// Назначенному приходит сообщение бота, объект у него первым в «Смене».
function Crew({ id }) {
  const [d, setD] = useState(null)
  const [add, setAdd] = useState(0)
  const [msg, setMsg] = useState('')
  const [more, setMore] = useState(null)
  const load = () => api(`/objects/${id}/crew`).then(setD, () => setD({ crew: [], can_edit: false }))
  useEffect(() => { load() }, [id])
  if (!d || (!d.crew.length && !d.can_edit)) return null
  const set = (pid, on) => api(`/objects/${id}/crew`, { method: 'POST', body: { person_id: pid, on } })
    .then(r => { setD({ ...d, crew: r.crew, limit: r.limit || d.limit }); setAdd(0); setMsg(on ? 'Поставлен на объект, ему пришло сообщение.' : 'Снят с объекта.') }, e => setMsg(e.message))
  const free = (d.candidates || []).filter(c => !d.crew.some(x => x.id === c.id))
  // Лимит людей (HEAD 30.11): состав по норме из согласованного КП + одобренное HEAD; сверх лимита куратор просит «Нужно больше»
  const L = d.limit, full = !!L && L.limit != null && L.used >= L.limit && !d.head, num = n => String(n).replace('.', ',')
  const ask = () => api(`/objects/${id}/crew-more`, { method: 'POST', body: { n: more.n, reason: more.reason.trim() } })
    .then(() => { setMore(null); setMsg('Запрос ушёл HEAD. Ответ придёт в бот.'); load() }, e => setMsg(e.message))
  return <div className="crew"><label className="muted">Назначены на объект</label>
    {L && (d.can_edit || d.crew.length > 0) && <div className="crewlim">
      <span className={'tag' + (L.limit != null && L.used > L.limit ? ' hott' : full ? ' none' : '')}>Люди {L.used} из {L.limit ?? '—'}</span>
      {L.shifts.norm ? <span className={'tag' + (L.shifts.over ? ' hott' : '')}>Смены {num(L.shifts.done)} из {num(L.shifts.norm)}</span> : null}
      {L.extra > 0 && <span className="small muted">в том числе +{L.extra} одобрил HEAD</span>}
      {d.can_edit && <p className={'small crewnext' + (L.limit != null && L.used < L.limit ? ' why' : ' muted')}>{L.limit == null ? 'Лимит появится, когда МОП отметит «Клиент согласовал КП». Людей ставить уже можно.'
        : L.used > L.limit ? `На объекте на ${L.used - L.limit} больше нормы: кто-то вышел сам. Снимите лишнего или попросите больше.`
        : L.used < L.limit ? `Поставьте ещё ${L.limit - L.used} чел. Саппорт не начнёт смену, пока вы его не поставили.` : 'Команда набрана.'}</p>}</div>}
    {d.crew.length ? <div className="who">{d.crew.map(c => <span key={c.id}>{c.full_name} <i className="small muted">· {c.role_title}{c.self ? ' · вышел сам' : ''}</i>{c.off?.length > 0 && <i className="small crewoff"> · вых. {c.off.join(', ')}</i>}
      {d.can_edit && <a className="x" aria-label="снять" onClick={() => confirm(`Снять ${c.full_name} с объекта?`) && set(c.id, false)}> ✕</a>}</span>)}</div>
      : <p className="small muted">Пока никого не поставили.</p>}
    {d.can_edit && full && <div className="crewfull">
      {L.ask ? <p className="small">Запрос у HEAD: ещё {L.ask.n} чел. · {L.ask.reason}</p>
        : more ? <><label>Сколько ещё человек</label>
          <div className="chips">{[1, 2, 3, 4].map(n => <button key={n} className={more.n === n ? 'on' : ''} onClick={() => setMore({ ...more, n })}>{n}</button>)}</div>
          <textarea rows={2} maxLength={300} placeholder="Почему не хватает: срок сдвинули, площадь выросла…" value={more.reason} onChange={e => setMore({ ...more, reason: e.target.value })} />
          <div className="seg"><button className="ghost mini" onClick={() => setMore(null)}>Отмена</button><button className="mini" disabled={more.reason.trim().length < 5} onClick={ask}>Отправить HEAD</button></div></>
          : <><p className="small">Лимит людей на объекте набран. Больше поставить нельзя.</p>
            {L.last?.status === 'declined' && <p className="small why">HEAD отказал: {L.last.note}</p>}
            <button className="ghost mini" onClick={() => setMore({ n: 1, reason: '' })}>Нужно больше</button></>}</div>}
    {d.can_edit && !full && <div className="seg"><select value={add} onChange={e => setAdd(+e.target.value)}>
      <option value={0}>— кого поставить —</option>
      {free.map(c => <option key={c.id} value={c.id}>{c.full_name} · {c.role_title}{c.off?.length ? ` · вых. ${c.off.join(', ')}` : ''}</option>)}</select>
      <button className="mini" disabled={!add} onClick={() => set(add, true)}>Поставить</button></div>}
    {msg && <p className="small muted">{msg}</p>}
    {d.can_edit && !full && <NeedPeople id={id} reload={load} />}</div>
}

// Командировка (HEAD 10.11): галочка в проекте → пункты расходов (проживание, дорога, транспорт на месте, прочее).
// Питание — само, pay.trip_food за каждый день смены или дороги каждого на объекте; при смене галочки смены пересчитываются.
function TripBox({ id }) {
  const [d, setD] = useState(null)
  const [add, setAdd] = useState(null)
  const [msg, setMsg] = useState('')
  useEffect(() => { api(`/objects/${id}/trip-costs`).then(setD, () => setD(false)) }, [id])
  if (!d || (!d.on && !d.can_edit)) return null
  const setTrip = v => api(`/objects/${id}/trip-set`, { method: 'POST', body: { trip: v } })
    .then(r => { setD(r); setMsg(r.retrip ? `Пересчитал смен: ${r.retrip}.` : '') }, e => setMsg(e.message))
  const save = () => api(`/objects/${id}/trip-costs`, { method: 'POST', body: { client_uid: uuid(), item: add.item, amount: +add.amount,
    note: add.note || null, paid_by: add.paid_by, receipt: add.receipt || null } }).then(r => { setD(r); setAdd(null); setMsg('Записано.') }, e => setMsg(e.message))
  const by = Object.fromEntries(d.items.map(i => [i.code, d.costs.filter(c => c.category === i.code)]))
  return <div className="card trip"><div className="head"><h3>Командировка</h3>{d.on && <b className="nowrap">{money(d.total)}</b>}</div>
    {d.can_edit && <div className="chips">{[[true, 'Да, выезд'], [false, 'Нет'], [null, 'По городу']].map(([v, t]) =>
      <button key={String(v)} className={d.trip === v ? 'on' : ''} onClick={() => setTrip(v)}>{t}</button>)}</div>}
    {!d.on ? <p className="small muted">Не командировка{d.trip === null ? ' (по городу сотрудников и объекта)' : ''}.</p> : <>
      <div className="row"><div><b>Питание</b><div className="small muted">{d.food.rate ? `${d.food.days} чел.-дней × ${money(d.food.rate)} — начисляется в ФОТ само` : 'Ставки питания нет в «Значениях»'}</div></div>{d.food.rate ? <b className="nowrap">{money(d.food.amount)}</b> : null}</div>
      {d.items.map(i => <div key={i.code} className="row"><div><b>{i.title}</b>
        {by[i.code].map(c => <div key={c.id} className="small muted">{money(+c.amount)} · {c.paid_by === 'company' ? 'компании' : 'свои'} · {c.person}{c.note ? ' · ' + c.note : ''}
          {c.status === 'submitted' ? ' · у HEAD' : c.status === 'rejected' ? ' · отклонено' : ''}{c.receipt_url ? <> · <a href={c.receipt_url}>чек</a></> : ''}</div>)}
        {!by[i.code].length && <div className="small muted">не внесено</div>}</div>
        {d.can_edit && <button className="ghost mini" onClick={() => setAdd({ item: i.code, amount: '', note: '', paid_by: 'company', receipt: '' })}>+ сумма</button>}</div>)}
      {add && <div className="dealedit"><b>{d.items.find(i => i.code === add.item).title}</b>
        <input inputMode="numeric" placeholder="Сумма, ₸" value={add.amount} onChange={e => setAdd({ ...add, amount: e.target.value.replace(/\D/g, '') })} />
        <input placeholder="На что: 3 ночи, билеты туда-обратно…" value={add.note} onChange={e => setAdd({ ...add, note: e.target.value })} />
        <div className="seg"><button className={add.paid_by === 'company' ? '' : 'ghost'} onClick={() => setAdd({ ...add, paid_by: 'company' })}>Компании</button>
          <button className={add.paid_by === 'own' ? '' : 'ghost'} onClick={() => setAdd({ ...add, paid_by: 'own' })}>Свои деньги</button></div>
        <Receipt need value={add.receipt} pick={async f => setAdd({ ...add, receipt: await shrink(f) })} />
        <div className="seg"><button disabled={!(+add.amount > 0) || add.note.trim().length < 3 || !add.receipt} onClick={save}>Записать</button><button className="ghost" onClick={() => setAdd(null)}>Отмена</button></div></div>}</>}
    {msg && <p className="small muted">{msg}</p>}
  </div>
}

const ST = { submitted: 'на проверке', approved: 'принято', rejected: 'отклонено', open: 'идёт' }
const dt = s => new Date(s).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })
const tm = s => new Date(s).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })
// Вся история проекта для ГИП: кто сколько, по дням — что сделал с фото, расходы с чеками.
function History({ id, mine, head }) {
  const [h, setH] = useState(null)
  const [err, setErr] = useState('')
  const load = () => api(`/objects/${id}/history`).then(setH, e => setErr(e.message))
  useEffect(() => { load() }, [id])
  if (err) return <div className="card muted">{err}</div>
  if (!h) return <div className="card muted">Загрузка истории…</div>
  return <div className="card history"><h3>{mine ? 'Ты ГИП · вся история проекта' : 'Вся история проекта'}</h3>
    {h.people.length ? <div className="hpeople">{h.people.map(x => <div key={x.name}><b>{x.name}</b>
      <span className="small muted">{x.shifts} смен · {x.hours} ч{x.m2 ? ` · ${x.m2} м²` : ''}</span></div>)}</div> : <p className="muted">Смен ещё нет.</p>}
    {h.shifts.length > 0 && <><h3>Смены</h3>{h.shifts.map(s => <div key={s.id} className="row">
      <div><b>{s.full_name}</b> · {dt(s.started_at)} {tm(s.started_at)}{s.ended_at ? '–' + tm(s.ended_at) : ''}{s.area_m2 ? ` · ${+s.area_m2} м²` : ''}{s.kind === 'road' ? ' · дорога' : ''}
        {s.backfill && <span className="tag draft">задним числом</span>}
        {s.work_done && <div className="small">Сделал: {s.work_done}</div>}
        {s.reason && <div className="small why">Причина: {s.reason}</div>}
        {(s.photo_before_url || s.photo_after_url) && <div className="pair">{s.photo_before_url && <a href={s.photo_before_full} target="_blank" rel="noreferrer"><img loading="lazy" src={s.photo_before_url} alt="до" /></a>}
          {s.photo_after_url && <a href={s.photo_after_full} target="_blank" rel="noreferrer"><img loading="lazy" src={s.photo_after_url} alt="после" /></a>}</div>}
        <More x={s} />
        {head && s.kind !== 'road' && <MoveShift s={s} from={id} onMoved={load} />}</div>
      <StatusMark status={s.status} /></div>)}</>}
    {h.expenses.length > 0 && <><h3>Расходы · {money(h.spent)}</h3>{h.expenses.map(e => <div key={e.id} className="row">
      <div><b>{money(e.amount)}</b> · {e.category} · {e.full_name}<br /><span className="small muted">{dt(e.created_at)}{e.note ? ' · ' + e.note : ''}</span>
        {e.receipt_url && <a href={e.receipt_url} target="_blank" rel="noreferrer"> чек</a>}
        <Moves moves={e.moves} />
        {head && <MoveExpense path={`/expenses/${e.id}/move`} from={id} onMoved={load} />}</div>
      <StatusMark status={e.status} /></div>)}</>}
  </div>
}
