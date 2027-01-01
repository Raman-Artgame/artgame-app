import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { ProdTips, Viewer, download, uploadBig } from './objects.jsx'
import { normText } from './closing.jsx'
import { ProdQuick } from './prodquick.jsx'
import { Sheet } from './ui.jsx'
import { UpList, isImg, isVid, useUpQueue } from './upq.jsx'

// «Продакшн» (HEAD 08.11): Главный художник, Художник-Про, Мастер настенной печати грузят полноценный материал с объекта —
// фото, видео, готовые рилс. Всё уходит в «МЕДИА / Отчёты» папки сделки; HEAD утверждает лучшее → копия в «МЕДИА / Продакшн / Фото» или «/ Видео» (рилс остаётся в «МЕДИА / Рилс»).
// Рилс после утверждения — плюсом к оплате (ставка и лимит в месяц — из «Значений»).
// HEAD 24.11: «очень не удобно и коряво, видео не загружаются… блок нужно полноценно доработать» — загрузка очередью с полосками
// и повтором (файл идёт частями, обрыв связи не рвёт загрузку), фото и видео одной кнопкой; у HEAD — плитки по проектам,
// просмотр с листанием и кнопками прямо в нём, «Утвердить все», возврат с готовыми причинами.
const TYPES = [['photo', 'Фото'], ['video', 'Видео'], ['reels', 'Рилс']]
const TNAME = Object.fromEntries(TYPES)
const RV = { pending: ['у HEAD', 'warn'], approved: ['в Продакшн', 'ok'], rejected: ['вернул', 'hot'] }
const money = n => Number(n || 0).toLocaleString('ru-RU') + ' ₸'
const first = n => (n || '').split(' ').slice(-1)[0]
const WHY = ['Не для продакшна', 'Не этот объект', 'Тёмное', 'Смазано', 'Дубль', 'Не тот ракурс', 'Мусор в кадре', 'Не готовый объект']

export function Production({ me }) {
  const head = me.role_code === 'head'
  const lib = head || me.role_code === 'lead_designer'   // медиатека для монтажа рилс (HEAD 10.11)
  const [view, setView] = useState(lib ? 'lib' : 'add')
  return <>
    <div className="card dark prodhead"><span className="kick">Продакшн</span>
      <h2>Материал с объекта</h2>
      <p className="small muted">{head ? 'Утверждать — в «Проверке» → «В Продакшн» (всё в одном месте). Здесь — медиатека и загрузка: твоё сразу в «Продакшн».'
        : 'Фото и видео готового объекта — сюда. Без них проект не сдать и сделку не закрыть. HEAD смотрит и лучшее утверждает; статус — в «Моё».'}</p>
    </div>
    <div className="segf">
      {lib && <button className={view === 'lib' ? 'on' : ''} onClick={() => setView('lib')}>Медиа</button>}
      <button className={view === 'add' || view === 'reels' ? 'on' : ''} onClick={() => setView('add')}>Загрузить</button>
      <button className={view === 'mine' ? 'on' : ''} onClick={() => setView('mine')}>Моё</button>
    </div>
    {view === 'review' ? <ProdReview /> : view === 'lib' ? <Library onReels={() => setView('reels')} /> : view === 'add' || view === 'reels' ? <Add key={view} initial={view === 'reels' ? 'reels' : 'media'} onDone={() => setView('mine')} /> : <Mine />}
  </>
}

// Плитка-превью: фото — миниатюрой, видео — кадром с Диска (если он уже готов), иначе значок
function Pv({ x }) {
  const [bad, setBad] = useState(false)
  const src = x.thumb || x.poster
  const video = x.media_type !== 'photo'
  return <>{src && !bad ? <img src={src} alt={x.name} loading="lazy" onError={() => setBad(true)} /> : <span className="pvic">{video ? '▶' : '🖼'}</span>}
    {video && <i className="pvtag">{x.media_type === 'reels' ? '🎬 рилс' : '▶ видео'}</i>}</>
}

function Add({ onDone, initial }) {
  const [objs, setObjs] = useState(null)
  const [obj, setObj] = useState(null)
  const [mode, setMode] = useState(initial || 'media')   // media — фото и видео с объекта; reels — готовый рилс
  const [rate, setRate] = useState(null)
  const [norm, setNorm] = useState(null)   // 29.12: сколько нужно по этому объекту — видно прямо при загрузке
  const uq = useUpQueue(q => { if (q.length && q.every(x => x.st === 'ok')) onDone() })
  useEffect(() => {
    api('/objects').then(l => { setObjs(l); setObj(l[0]?.id || null) }, () => setObjs([]))
    api('/media?scope=mine').then(r => setRate(r.reels), () => {})
  }, [])
  useEffect(() => { setNorm(null); if (!obj) return; let on = true; api(`/objects/${obj}/prod-wait`).then(r => on && setNorm(r.norm), () => {}); return () => { on = false } }, [obj, uq.busy])
  const pick = files => uq.add([...files].map(f => {
    const img = isImg(f), vid = isVid(f)
    const type = mode === 'reels' ? 'reels' : img ? 'photo' : 'video'
    const bad = mode === 'reels' ? !vid : !img && !vid
    return { file: f, obj, type, err: bad ? (mode === 'reels' ? 'рилс — это видео' : 'не фото и не видео') : '' }
  }))
  if (!objs) return <div className="card muted">Загрузка…</div>
  if (!objs.length) return <div className="card muted">Активных объектов нет.</div>
  const busy = uq.busy
  return <div className="card prodadd">
    <label className="muted">Объект</label>
    <div className="objpick">{objs.map(o => <button key={o.id} className={o.id === obj ? 'on' : ''} disabled={busy} onClick={() => setObj(o.id)}>
      <b>№{o.id}</b> {o.title}{o.city ? <span> · {o.city}</span> : null}</button>)}</div>
    <label className="muted">Что загружаешь</label>
    <div className="seg"><button className={mode === 'media' ? '' : 'ghost'} disabled={busy} onClick={() => setMode('media')}>Фото и видео</button>
      <button className={mode === 'reels' ? '' : 'ghost'} disabled={busy} onClick={() => setMode('reels')}>Рилс</button></div>
    {mode === 'reels' ? (rate?.rate ? <p className="small">Готовый рилс: <b>+{money(rate.rate)}</b> после утверждения HEAD{rate.max ? `, до ${rate.max} в месяц` : ''}.</p>
      : <p className="small muted">Готовый смонтированный рилс. HEAD утверждает.</p>)
      : <p className="small muted">Можно выбрать сразу много: фото готового объекта, процесс, таймлапс, до и после. Приложение само разложит фото и видео.</p>}
    {mode !== 'reels' && norm && <p className={'small ' + (norm.ok ? 'okc' : 'why')}><b>По этому объекту: {normText(norm)}</b></p>}
    {mode !== 'reels' && <ProdTips />}
    <label className="photo big"><span>{mode === 'reels' ? '🎬 Выбрать рилс' : '📷 Выбрать фото и видео'}</span>
      <input type="file" accept={mode === 'reels' ? 'video/*' : 'image/*,video/*'} multiple hidden onChange={e => { const f = e.target.files; f.length && pick(f); e.target.value = '' }} /></label>
    <UpList uq={uq} done={uq.q.some(x => x.st === 'ok') && <button className="mini" onClick={onDone}>Смотреть «Моё»</button>} />
  </div>
}

function Item({ x, children, onOpen }) {
  return <div className="mitem">
    <button className="mthumb" onClick={() => onOpen(x)}><Pv x={x} /></button>
    <div className="mbody"><a onClick={() => onOpen(x)}><b>{x.name}</b></a>
      <div className="small muted">{TNAME[x.media_type]} · №{x.object_id} {x.object_title} · {x.by}</div>
      {children}</div>
  </div>
}

// Медиатека (HEAD 10.11): Главный дизайнер видит видео и фото со всех объектов, скачивает, монтирует рилс
// и загружает готовый рилс («Загрузить → Рилс») — он уходит HEAD на утверждение.
function Library({ onReels }) {
  const [type, setType] = useState('video')
  const [d, setD] = useState(null)
  const [obj, setObj] = useState('')
  const [open, setOpen] = useState(null)
  useEffect(() => { setD(null); api(`/media?scope=library&type=${type}`).then(setD, e => setD({ items: [], err: e.message })) }, [type])
  const objs = d ? [...new Map(d.items.map(x => [x.object_id, `№${x.object_id} ${x.object_title}`])).entries()] : []
  const items = d ? d.items.filter(x => !obj || x.object_id === +obj) : []
  return <div className="card">
    <p className="small muted">Материал с объектов от команды. Скачай, смонтируй рилс и загрузи его: «Загрузить → Рилс» — он уйдёт HEAD на утверждение.</p>
    <div className="seg">{TYPES.map(([k, t]) => <button key={k} className={type === k ? '' : 'ghost'} onClick={() => { setType(k); setObj('') }}>{t}</button>)}</div>
    {objs.length > 1 && <select value={obj} onChange={e => setObj(e.target.value)}><option value="">Все объекты</option>
      {objs.map(([id, t]) => <option key={id} value={id}>{t}</option>)}</select>}
    {!d ? <p className="muted">Загрузка…</p> : d.err ? <p className="small why">{d.err}</p> : !items.length ? <p className="muted small">Пока пусто.</p> :
      items.map(x => <div key={x.id} className="mitem">
        <button className="mthumb" onClick={() => setOpen(x)}><Pv x={x} /></button>
        <div className="mbody"><a onClick={() => setOpen(x)}><b>{x.name}</b></a>
          <div className="small muted">№{x.object_id} {x.object_title} · {x.by} · {new Date(x.created_at).toLocaleDateString('ru-RU')}{x.review === 'approved' ? ' · в Продакшн' : ''}</div></div>
        <button className="ghost mini" aria-label="Скачать" onClick={() => download(x)}>⬇</button>
      </div>)}
    <button className="ghost" onClick={onReels}>🎬 Загрузить готовый рилс</button>
    <Viewer f={open} onClose={() => setOpen(null)} list={items.length > 1 ? items : null} onNav={setOpen} />
  </div>
}

function Mine() {
  const [d, setD] = useState(null)
  const [f, setF] = useState('')
  const [open, setOpen] = useState(null)
  const load = () => api('/media?scope=mine').then(setD, () => setD({ items: [] }))
  useEffect(() => { load() }, [])
  if (!d) return <div className="card muted">Загрузка…</div>
  const n = s => d.items.filter(x => x.review === s).length
  const items = d.items.filter(x => !f || x.review === f)
  return <div className="card">
    <div className="mstats">{[['pending', 'у HEAD'], ['approved', 'в Продакшн'], ['rejected', 'вернул']].map(([k, t]) =>
      <div key={k} role="button" className={f === k ? 'on' : ''} onClick={() => setF(f === k ? '' : k)}><b>{n(k)}</b><span>{t}</span></div>)}</div>
    {!d.items.length && <p className="muted small">Пока ничего не загружено. «Загрузить» — фото и видео готового объекта.</p>}
    {d.items.length > 0 && !items.length && <p className="muted small">Здесь пусто.</p>}
    {items.map(x => <Item key={x.id} x={x} onOpen={setOpen}><span className={'badge ' + RV[x.review][1]} style={{ marginLeft: 0 }}>{RV[x.review][0]}</span>
      {x.review_note && <div className="small why">HEAD: {x.review_note}</div>}
      {x.review === 'rejected' && <div><a className="small" onClick={() => api(`/files/${x.id}/archive`, { method: 'POST' }).then(load, () => {})}>Убрать из списка</a></div>}</Item>)}
    <Viewer f={open} onClose={() => setOpen(null)} list={items.length > 1 ? items : null} onNav={setOpen} />
  </div>
}

// HEAD 07.12: одно место — «Проверка» → «В Продакшн» (work.jsx); здесь же — в меню «Продакшн» не дублируем
// HEAD 14.12: сюда только готовое («до» и процесс сервер не отдаёт); «Оставить в отчётах» — файл уходит из ленты и остаётся
// в отчётах; открывается проектом: сначала список проектов, внутри файлы (на проекте их может быть очень много).
export function ProdReview({ onCount }) {
  const [list, setList] = useState(null)   // проекты, где что-то ждёт решения
  const [msg, setMsg] = useState('')
  const [obj, setObj] = useState(null)     // открытый проект: {id, title, city}
  const [items, setItems] = useState(null)
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(null)
  const [back, setBack] = useState(null)   // что возвращаем автору: {x, note}
  const [busy, setBusy] = useState('')
  const [sure, setSure] = useState('')     // «все по проекту» — вторым нажатием: 'ok' | 'keep'
  const loadList = () => api('/media/review/objects').then(r => { setList(r.objects); onCount && onCount(r.total) }, e => setMsg(e.message))
  const loadObj = o => api(`/media?scope=review&object_id=${o.id}`).then(r => setItems(r.items), e => setMsg(e.message))
  useEffect(() => { loadList(); loadPlan() }, [])
  const go = o => { setMsg(''); setSure(''); setItems(null); setObj(o); if (o) loadObj(o); else loadList(); window.scrollTo(0, 0) }
  // после решения: файл уходит из проекта; проект пуст — назад к списку
  const gone = ids => {
    const left = (items || []).filter(i => !ids.includes(i.id))
    setItems(left)
    setList(l => (l || []).map(o => o.id === obj.id ? { ...o, n: left.length } : o).filter(o => o.n > 0))
    onCount && onCount(c => Math.max(0, (typeof c === 'number' ? c : 0) - ids.length))
    if (!left.length) go(null)
    return left
  }
  const send = (x, approve, note) => api(`/media/${x.id}/review`, { method: 'POST', body: { approve, note: note || null } })
  const keep = ids => api('/media/review/keep', { method: 'POST', body: { ids } })
  const decide = async (x, how, note) => {   // how: 'ok' | 'keep' | 'back'
    setMsg(''); setBusy(how === 'ok' ? 'Утверждаю…' : how === 'keep' ? 'Оставляю в отчётах…' : 'Возвращаю…')
    const i = items.findIndex(y => y.id === x.id), next = items[i + 1] || items[i - 1] || null
    try {
      await (how === 'keep' ? keep([x.id]) : send(x, how === 'ok', note))
      gone([x.id]); if (open && open.id === x.id) setOpen(next); setBack(null)
    } catch (e) { setMsg(`${x.name}: ${e.message}`) }
    setBusy('')
  }
  const all = async how => {
    setSure(''); setMsg('')
    const l = items
    if (how === 'keep') {
      setBusy(`Оставляю в отчётах ${l.length}…`)
      try { await keep(l.map(x => x.id)); gone(l.map(x => x.id)) } catch (e) { setMsg(e.message) }
      return setBusy('')
    }
    const done = []
    for (const [i, x] of l.entries()) {
      setBusy(`Утверждаю ${i + 1} из ${l.length}…`)
      try { await send(x, true); done.push(x.id) } catch (e) { setMsg(`Остановился на «${x.name}»: ${e.message}`); break }
    }
    gone(done); setBusy('')
  }
  // HEAD 27.12: «одной кнопкой самое крутое — в Продакшн». Идёт на сервере: можно закрыть экран, итог дождётся
  const [job, setJob] = useState(null)
  const [mine, setMine] = useState(false)   // нажал в этот раз — показываем итог
  const jobGo = method => api('/media/best', method ? { method } : {}).then(j => {
    if (j.status === 'running') setMine(true)
    setJob(o => { if (o?.status === 'running' && j.status !== 'running') { loadList(); loadPlan() } return j })
  }, e => method ? setMsg(e.message) : setJob(o => o && { ...o }))
  useEffect(() => { jobGo() }, [])
  const going = job?.status === 'running'
  useEffect(() => {
    if (!going) return
    const t = setTimeout(jobGo, 2500)
    return () => clearTimeout(t)
  }, [job])
  // HEAD 29.12: разбор проектами — всё видно до отправки, одна кнопка на проект
  const [plan, setPlan] = useState(null)
  const loadPlan = () => api('/media/best/plan').then(r => { setPlan(r.objects); return r.objects }, e => { setMsg(e.message); return [] })
  const [run, setRun] = useState(null)      // открытый разбор: снимок plan на момент начала
  const marked = (plan || []).reduce((n, o) => n + o.items.filter(x => x.pick).length, 0)
  const refresh = () => Promise.all([loadList(), loadPlan(), jobGo()])
  const begin = async () => { setMsg(''); setSure(''); setBusy('Открываю…'); const l = await loadPlan(); setBusy(''); if (l.length) setRun(l) }
  const best = async () => {
    if (sure !== 'best') return setSure('best')
    setSure(''); setMsg(''); setMine(true); setBusy('Ставлю в очередь…'); await jobGo('POST'); await Promise.all([loadList(), loadPlan()]); setBusy('')
  }
  // «Вернуть»: не то ушло (14.11 автоотбор «раскидал всё подряд») — из «Продакшн» обратно в отчёты
  const undo = async l => {
    setSure(''); setMsg('')
    try { for (const [i, x] of l.entries()) { setBusy(`Возвращаю ${i + 1} из ${l.length}…`); await api(`/media/best/${x.id}/back`, { method: 'POST' }) } } catch (e) { setMsg(e.message) }
    await jobGo(); setBusy('')
  }
  const more = async () => {   // добрать из отчётов в этот же список — ничего не отправляет
    setMsg(''); setBusy('Подбираю из отчётов…')
    try { const r = await api('/media/autopick', { method: 'POST' }); await Promise.all([loadList(), loadPlan()]); setMsg(r.files ? `Добавил в список: файлов ${r.files}, проектов ${r.objects}.` : 'В отчётах нового сильного нет.') } catch (e) { setMsg(e.message) }
    setBusy('')
  }
  // загрузку автора (не из отчёта и не подбор) можно ещё и вернуть с причиной — в просмотре
  const soft = x => x.from_shift || (x.review_note || '').startsWith('Предлож') || (x.review_note || '').startsWith('Выбрал(а) куратор ')
  const btns = (x, big) => <div className={'rvkeep' + (big ? ' big' : '')}>
    <button disabled={!!busy} onClick={() => decide(x, 'ok')}>✓ В Продакшн</button>
    <button className="ghost" disabled={!!busy} onClick={() => decide(x, 'keep')}>Оставить в отчётах</button>
    {big && !soft(x) && <button className="ghost" disabled={!!busy} onClick={() => setBack({ x, note: '' })}>↩ Вернуть автору</button>}</div>
  const status = (msg || busy) && <div className="card"><p className={'small ' + (msg ? 'why' : 'muted')} style={{ margin: 0 }}>{msg || busy}</p></div>

  if (!obj) {
    if (!list) return <>{status || <div className="card muted">Загрузка…</div>}</>
    const t = q.trim().toLowerCase().replace(/^№/, '')
    const shown = t ? list.filter(o => String(o.id).includes(t) || (o.title || '').toLowerCase().includes(t) || (o.city || '').toLowerCase().includes(t)) : list
    const total = list.reduce((s, o) => s + o.n, 0)
    return <>
      {status}
      {run && <ProdQuick plan={run} onClose={() => { setRun(null); refresh() }} />}
      <div className="card prodbest">
        {plan?.length > 0 && <><button disabled={!!busy} onClick={begin}>Разобрать по проектам · {plan.length}</button>
          <p className="small muted">Лучшие кадры и выбор куратора уже отмечены: {marked}. Сними лишнее, одна кнопка — и следующий проект. Фото «до» и процесс сюда не попадают.</p>
          {marked > 0 && <button className="ghost" disabled={!!busy} onClick={best}>{sure === 'best' ? `Точно отправить ${marked} без просмотра?` : `🔥 Отправить все сразу · ${marked}`}</button>}</>}
        {going ? <p className="small okc">{job.total ? `Копирую на Диск: ${job.n} из ${job.total}.` : 'Копирую на Диск…'} Экран можно закрыть.</p>
          : mine && job?.status === 'done' ? <p className={'small ' + (job.result.failed ? 'why' : 'okc')}>{job.result.files > 0 ? `✓ В «Продакшн» ушло: файлов ${job.result.files}, проектов ${job.result.objects}.` : ''}{job.result.failed ? ` Не скопировалось: ${job.result.failed}, они снова в списке.` : ''}</p>
            : mine && job?.status === 'error' ? <p className="small why">{job.error}</p> : null}
        {job?.items?.length > 0 && <details><summary>Что ушло за неделю: {job.items.length}</summary>
          <div className="pbgrid">{job.items.map(x => <div key={x.id}><button className="mthumb" onClick={() => setOpen(x)}><Pv x={x} /></button><span className="small muted">№{x.object_id} {x.object_title}</span><button className="ghost" disabled={!!busy} onClick={() => undo([x])}>↩ Вернуть</button></div>)}</div></details>}
        <Viewer f={open} onClose={() => setOpen(null)} />
        <button className="ghost" disabled={!!busy} onClick={more}>Подобрать ещё из отчётов в список</button></div>
      {!list.length ? <div className="card"><p className="muted" style={{ margin: 0 }}>Всё разобрано.</p>
        <p className="small muted">Новый материал появится здесь и цифрой в «Пульте».</p></div>
        : <div className="card rvlist">
          <div className="head"><h3>Проекты · {list.length}</h3><span className="small muted">файлов {total}</span></div>
          {list.length > 6 && <input type="search" placeholder="Номер, название или город" value={q} onChange={e => setQ(e.target.value)} />}
          {shown.map(o => <button key={o.id} className="rvobjrow" onClick={() => go(o)}>
            <span className="rvcov">{o.cover ? <img src={o.cover} alt="" loading="lazy" onError={e => { e.target.style.display = 'none' }} /> : null}</span>
            <span className="rvobjtxt"><b>№{o.id} {o.title}</b>
              <span className="small muted">{[o.city, o.photo && `фото ${o.photo}`, o.video && `видео ${o.video}`, o.reels && `рилс ${o.reels}`].filter(Boolean).join(' · ')}{o.ai ? ' · ✨ подбор' : ''}</span></span>
            <span className="rvn">{o.n}</span></button>)}
          {!shown.length && <p className="small muted">Ничего не нашёл.</p>}
        </div>}
    </>
  }

  const l = items || []
  const cnt = TYPES.map(([k, t]) => [t.toLowerCase(), l.filter(x => x.media_type === k).length]).filter(c => c[1]).map(c => c.join(' ')).join(' · ')
  return <>
    <button className="ghost rvback" onClick={() => go(null)}>← Все проекты</button>
    {status}
    <div className="card rvgroup">
      <div className="head"><h3>№{obj.id} {obj.title}</h3></div>
      {!items ? <p className="small muted">Загружаю файлы проекта…</p> : <>
        <p className="small muted">{obj.city ? obj.city + ' · ' : ''}{cnt}{l.length ? ' · от: ' + [...new Set(l.map(x => first(x.by)))].join(', ') : ''}</p>
        <div className="rvgrid">{l.map(x => <div key={x.id} className="rvtile">
          <button className="rvpv" onClick={() => setOpen(x)} aria-label={'Открыть ' + x.name}><Pv x={x} /></button>
          <div className="small rvname">{x.review_note === 'Предложил Claude' ? <>✨ {x.ai_stage ? x.ai_stage + ' · ' : ''}{x.ai_desc || x.name}</>
            : <>{x.from_shift ? '📋 из отчёта · ' : ''}{(x.review_note || '').startsWith('Предложил(а)') ? '★ ' + first(x.review_note.replace('Предложил(а) ', '')) + ' · '
              : (x.review_note || '').startsWith('Выбрал(а) куратор ') ? '★ куратор ' + first(x.review_note.replace('Выбрал(а) куратор ', '')) + ' · уже в норме · ' : ''}{x.name}{['до', 'процесс', 'брак'].includes(x.ai_stage) && <span className="why"> · ИИ думает, что это «{x.ai_stage}»</span>}</>}</div>
          {btns(x)}
        </div>)}</div>
        {l.length > 1 && <div className="rvall">
          <button className={sure === 'ok' ? '' : 'ghost'} disabled={!!busy} onClick={() => sure === 'ok' ? all('ok') : setSure('ok')}>
            {sure === 'ok' ? `Точно все ${l.length} в Продакшн?` : `✓ Все ${l.length} — в Продакшн`}</button>
          <button className={sure === 'keep' ? '' : 'ghost'} disabled={!!busy} onClick={() => sure === 'keep' ? all('keep') : setSure('keep')}>
            {sure === 'keep' ? `Точно все ${l.length} оставить в отчётах?` : `Оставить все ${l.length} в отчётах`}</button></div>}
        {l.some(x => x.media_type === 'reels') && <p className="small muted">Рилс после утверждения — плюсом к оплате автора.</p>}
      </>}
    </div>
    <Viewer f={open} onClose={() => setOpen(null)} list={l.length > 1 ? l : null} onNav={setOpen}
      extra={open && <><p className="small" style={{ margin: '0 0 6px' }}>№{open.object_id} {open.object_title} · {TNAME[open.media_type]} · {open.by}</p>{btns(open, true)}</>} />
    {back && <Sheet title="Вернуть автору" onClose={() => setBack(null)}>
      <p className="small muted">{back.x.name} · {back.x.by}. Причину увидит автор в «Моё».</p>
      <div className="chips">{WHY.map(w => <button key={w} className={back.note === w ? 'on' : ''} onClick={() => setBack({ ...back, note: w })}>{w}</button>)}</div>
      <input placeholder="Что не так" value={back.note} onChange={e => setBack({ ...back, note: e.target.value })} />
      <button disabled={!!busy || back.note.trim().length < 2} onClick={() => decide(back.x, 'back', back.note.trim())}>↩ Вернуть</button>
    </Sheet>}
  </>
}
