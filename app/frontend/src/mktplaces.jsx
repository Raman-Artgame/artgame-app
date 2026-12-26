import React, { useEffect, useState } from 'react'
import { Vid } from './vid.jsx'
import { api } from './api.js'
import { Sheet } from './ui.jsx'

// «Площадки» (HEAD 03.12): OLX, доски, 2ГИС, карты, Threads — в одном месте. Срок «активно до» → «горит» в бот за 3 и 1 день,
// «Продлил» сдвигает срок. HEAD видит всё, раздаёт площадки людям и выбирает время «Часа площадок».
const DOW = ['', 'пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс']
const KIND = { board: 'Доски объявлений', map: 'Карты', social: 'Соцсети' }
const dm = s => s ? new Date(s + 'T00:00').toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }) : ''
const left = x => x.left == null ? 'бессрочно' : x.left < 0 ? `истекло ${dm(x.active_until)}` : x.left === 0 ? 'гаснет сегодня' : `до ${dm(x.active_until)} · ${x.left} дн.`

export function Places() {
  const [d, setD] = useState(null)
  const [tick, setTick] = useState(0)
  const [edit, setEdit] = useState(null)
  const [hour, setHour] = useState(null)
  const [acc, setAcc] = useState(null)
  const [msg, setMsg] = useState('')
  useEffect(() => { api('/mkt/places').then(setD, e => setD({ err: e.message })) }, [tick])
  const act = (path, body) => api(path, { method: 'POST', body: body || {} }).then(() => { setMsg(''); setTick(t => t + 1) }, e => setMsg(e.message))
  if (!d) return <div className="card"><p className="muted">Загрузка…</p></div>
  if (d.err) return <div className="card"><p className="small why">{d.err}</p></div>
  const kinds = ['board', 'map', 'social'].filter(k => d.platforms.some(p => p.kind === k))
  return <>
    <div className="card places">
      <div className="head"><h3>Площадки</h3><span className="small">{d.hot ? <span className="badge hot">горит {d.hot}</span> : null} {d.off ? <span className="badge">неактивно {d.off}</span> : null}</span></div>
      <p className="small muted">Объявления и карточки со сроком. За 3 и 1 день до конца — «горит» в бот с кнопкой «Продлил». Сами ничего не продлеваем и не платим.</p>
      <div className="plhour"><span className="small">🗺 Час площадок: <b>{DOW[d.hour.dow]} {d.hour.hour}:00</b>{d.hour.every === 2 ? ', раз в 2 недели' : ', каждую неделю'}</span>
        {d.head && <button className="ghost mini" onClick={() => setHour({ ...d.hour })}>Изменить</button>}
        {d.head && <button className="ghost mini" onClick={() => setAcc(true)}>Доступы</button>}</div>
      {msg && <p className="small why">{msg}</p>}
      {!d.platforms.length && <p className="small muted">Пока нет площадок. Доступ к ним даёт HEAD.</p>}
      {d.platforms.length > 0 && <button onClick={() => setEdit({ platform: d.platforms.find(p => p.kind !== 'social')?.key || d.platforms[0].key })}>+ Объявление или карточка</button>}
    </div>
    {d.platforms.some(p => p.key === 'threads') && <><ThreadsAgent /><ThreadsHunt /></>}
    {d.platforms.some(p => p.key === 'tiktok') && <TikTokAgent />}
    {kinds.map(k => <div key={k} className="card"><h3>{KIND[k]}</h3>
      {d.platforms.filter(p => p.kind === k).map(p => <div key={p.key} className="plplat">
        <div className="plph"><b>{p.title}</b>{p.hot ? <span className="badge hot">горит {p.hot}</span> : null}{p.off ? <span className="badge">неактивно {p.off}</span> : null}
          {p.url && <a className="small" href={p.url} target="_blank" rel="noreferrer">кабинет ↗</a>}</div>
        {p.items.some(i => i.stats_at) && <p className="small muted">Цифры из кабинета за всю жизнь объявления: просмотры, показы телефона, сообщения, избранное. Сверху — кто чаще давал телефон.</p>}
        {!p.items.length ? <p className="small muted">Нет объявлений{k !== 'social' ? ' — нас тут не видят' : ''}.</p> : p.items.map(x => <div key={x.id} className={'plrow st-' + x.state}>
          <div className="plmain" onClick={() => setEdit(x)}><span>{x.title}{x.city ? <span className="muted"> · {x.city}</span> : null}</span>
            <span className="small muted">{left(x)}{x.code ? ` · «${x.code}» → заявок ${x.leads}` : ''}{x.owner ? ` · ${x.owner}` : ''}</span>
            {x.stats_at && <span className="small plstat">👁 {x.views} · ☎ {x.phones} · ✉ {x.msgs} · ♡ {x.favs}{x.views ? ` · ${Math.round(x.phones * 100 / x.views)} тел. на 100 просм.` : ''}{x.promo ? ` · ${x.promo}${x.promo_cost ? ' ' + Math.round(x.promo_cost).toLocaleString('ru-RU') + ' ₸' : ''}` : ''}</span>}
            {x.check_status && <span className={'small ' + (x.check_status === 'active' ? 'muted' : 'why')}>проверка: {x.check_status === 'active' ? 'активно' : x.check_status === 'inactive' ? 'НЕ активно' : 'не смог открыть'}{x.check_note ? ` — ${x.check_note}` : ''}</span>}</div>
          <div className="plbtns">{x.state !== 'ok' && <button className="mini" onClick={() => act(`/mkt/places/listings/${x.id}/renewed`)}>Продлил</button>}
            {x.url && <a className="ghost mini btnlike" href={x.url} target="_blank" rel="noreferrer">↗</a>}</div>
        </div>)}
      </div>)}
    </div>)}
    {edit && <ListingSheet x={edit} plats={d.platforms} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); setTick(t => t + 1) }} />}
    {hour && <Sheet title="Час площадок" onClose={() => setHour(null)}>
      <p className="small muted">В это время тебе и владельцам объявлений придёт одна карточка: что истекает, что неактивно, что без заявок и где нас нет.</p>
      <label className="muted small">День</label>
      <div className="chips">{DOW.slice(1).map((t, i) => <button key={t} className={hour.dow === i + 1 ? 'on' : ''} onClick={() => setHour({ ...hour, dow: i + 1 })}>{t}</button>)}</div>
      <label className="muted small">Время</label>
      <div className="chips">{[9, 10, 11, 12, 14, 16, 18].map(h => <button key={h} className={hour.hour === h ? 'on' : ''} onClick={() => setHour({ ...hour, hour: h })}>{h}:00</button>)}</div>
      <div className="chips">{[[1, 'каждую неделю'], [2, 'раз в 2 недели']].map(([v, t]) => <button key={v} className={hour.every === v ? 'on' : ''} onClick={() => setHour({ ...hour, every: v })}>{t}</button>)}</div>
      <button onClick={() => act('/mkt/places/hour', hour).then(() => setHour(null))}>Сохранить</button>
    </Sheet>}
    {acc && <Sheet title="Доступы к площадкам" onClose={() => setAcc(null)}>
      <p className="small muted">Человек видит в «Площадках» только отмеченное. Ты видишь всё.</p>
      {!d.team.length && <p className="small muted">В маркетинге пока никого.</p>}
      {d.team.map(t => <Access key={t.id} t={t} all={d.platforms} onSave={places => act(`/mkt/places/access/${t.id}`, { places })} />)}
    </Sheet>}
  </>
}

function Access({ t, all, onSave }) {
  const [on, setOn] = useState(t.mkt_places || [])
  const flip = k => setOn(o => o.includes(k) ? o.filter(x => x !== k) : [...o, k])
  return <div className="placc"><b>{t.full_name}</b>
    <div className="chips">{all.map(p => <button key={p.key} className={on.includes(p.key) ? 'on' : ''} onClick={() => flip(p.key)}>{p.title}</button>)}</div>
    <button className="mini" onClick={() => onSave(on)}>Сохранить</button></div>
}

function ListingSheet({ x, plats, onClose, onSaved }) {
  const [b, setB] = useState({ platform: x.platform, title: x.title || '', url: x.url || '', city: x.city || '', active_until: x.active_until || '', code: x.code || '', note: x.note || '' })
  const [msg, setMsg] = useState('')
  const set = (k, v) => setB(o => ({ ...o, [k]: v }))
  const save = () => api(x.id ? `/mkt/places/listings/${x.id}` : '/mkt/places/listings', { method: 'POST',
    body: { ...b, url: b.url.trim() || null, city: b.city.trim() || null, active_until: b.active_until || null, code: b.code.trim() || null, note: b.note.trim() || null } }).then(onSaved, e => setMsg(e.message))
  const status = s => api(`/mkt/places/listings/${x.id}/status`, { method: 'POST', body: { status: s } }).then(onSaved, e => setMsg(e.message))
  return <Sheet title={x.id ? 'Объявление' : 'Новое объявление'} onClose={onClose}>
    <label className="muted small">Площадка</label>
    <div className="chips">{plats.map(p => <button key={p.key} className={b.platform === p.key ? 'on' : ''} onClick={() => set('platform', p.key)}>{p.title}</button>)}</div>
    <label className="muted small">Название</label>
    <input placeholder="Например: Роспись стен — Астана" value={b.title} onChange={e => set('title', e.target.value)} />
    <label className="muted small">Ссылка</label>
    <input placeholder="https://…" value={b.url} onChange={e => set('url', e.target.value)} />
    <label className="muted small">Город</label>
    <input value={b.city} onChange={e => set('city', e.target.value)} />
    <label className="muted small">Активно до (пусто — бессрочно)</label>
    <input type="date" value={b.active_until} onChange={e => set('active_until', e.target.value)} />
    <label className="muted small">Кодовое слово для заявок</label>
    <input placeholder="Например: OLX1" value={b.code} onChange={e => set('code', e.target.value.toUpperCase().replace(/\s/g, ''))} />
    <p className="small muted">Слово нужно завести и в публикации контент-плана — тогда заявки по нему посчитаются.</p>
    <label className="muted small">Заметка</label>
    <textarea rows={2} value={b.note} onChange={e => set('note', e.target.value)} />
    {msg && <p className="small why">{msg}</p>}
    <button disabled={b.title.trim().length < 2} onClick={save}>Сохранить</button>
    {x.id && <div className="seg"><button className="ghost" onClick={() => status('paused')}>На паузу</button><button className="ghost" onClick={() => status('removed')}>Убрать</button></div>}
  </Sheet>
}

// Поиск заказов в Threads (HEAD 04.12: «отдельный канал продаж, многие ищут художников через Threads»):
// агент сам находит «ищу художника», уверенным отвечает сам (≤ лимита в день), остальное — сюда и в бот на кнопку.
function ThreadsHunt() {
  const [d, setD] = useState(null)
  const [tick, setTick] = useState(0)
  const [txt, setTxt] = useState({})
  const [msg, setMsg] = useState('')
  const [edit, setEdit] = useState(null)
  const [add, setAdd] = useState(null)
  const [busy, setBusy] = useState(false)
  const addGo = () => { setBusy(true); setMsg(''); api('/mkt/threads/hunt/add', { method: 'POST', body: add })
    .then(r => { setAdd(null); setMsg(r.kind === 'other' ? 'Похоже, это не заказ — черновик всё равно ниже, реши сам.' : ''); setTick(t => t + 1) }, e => setMsg(e.message)).finally(() => setBusy(false)) }
  const copy = t => { try { navigator.clipboard.writeText(t) } catch (e) { /* нет буфера */ } }
  useEffect(() => { api('/mkt/threads/hunt').then(r => { setD(r); setEdit(null) }, e => setD({ err: e.message })) }, [tick])
  if (!d || d.err) return null
  const act = (id, action) => api(`/mkt/threads/hunt/${id}`, { method: 'POST', body: { action, text: txt[id] } }).then(() => setTick(t => t + 1), e => setMsg(e.message))
  const save = () => api('/mkt/threads/hunt/cfg', { method: 'POST', body: { ...edit, words: edit.words.split('\n') } }).then(() => setTick(t => t + 1), e => setMsg(e.message))
  const ask = d.items.filter(x => x.status === 'asked'), done = d.items.filter(x => x.status !== 'asked')
  const s = d.stats
  return <div className="card thhunt">
    <div className="head"><h3>🔎 Заказы из Threads</h3><span className="small muted">за 30 дней</span></div>
    <p className="small muted">Агент дважды в день ищет посты «ищу художника», «роспись стен» и отвечает от @artgame.kz. Сам — только когда прямо ищут исполнителя в Казахстане, не больше {d.cfg.per_day} в день и одному человеку раз в месяц; остальное — тебе на кнопку. В директ зовём со словом «{d.code}» — так заявка засчитывается этому каналу.</p>
    <div className="thstats"><span><b>{s.found}</b> нашёл</span><span><b>{s.sent}</b> ответили</span><span><b>{s.answered}</b> ответили нам</span><span><b>{s.leads}</b> заявок «{d.code}»</span></div>
    {!s.found && <p className="small why">Пока пусто: поиск по чужим постам Threads откроет после проверки приложения Meta. До неё агент находит только наши посты.</p>}
    {msg && <p className="small why">{msg}</p>}
    {add ? <div className="thrconn">
      <label className="small muted">Нашёл пост сам — вставь его текст (и ссылку), агент напишет комментарий. Публикуешь в Threads руками, потом «Отправил».</label>
      <textarea rows={3} placeholder="Текст поста" value={add.text} onChange={e => setAdd({ ...add, text: e.target.value })} />
      <input placeholder="Ссылка на пост (необязательно)" value={add.url} onChange={e => setAdd({ ...add, url: e.target.value })} />
      <input placeholder="@ник автора (необязательно)" value={add.username} onChange={e => setAdd({ ...add, username: e.target.value })} />
      <div className="seg"><button disabled={busy || add.text.trim().length < 10} onClick={addGo}>{busy ? 'Пишу…' : 'Написать комментарий'}</button><button className="ghost" onClick={() => setAdd(null)}>Отмена</button></div>
    </div> : <button className="mini" onClick={() => setAdd({ text: '', url: '', username: '' })}>+ Нашёл пост сам</button>}
    {ask.length > 0 && <><h4>Ждут решения</h4>{ask.map(x => <div key={x.id} className="thrrep">
      <div className="small muted">@{x.username} · уверенность {x.score}/10 {x.permalink && <a href={x.permalink} target="_blank" rel="noreferrer">пост ↗</a>}</div>
      <p>{x.text}</p>
      <textarea rows={2} value={txt[x.id] ?? x.draft ?? ''} onChange={e => setTxt(t => ({ ...t, [x.id]: e.target.value }))} />
      {x.id.startsWith('m') ? <div className="seg"><button className="mini" onClick={() => copy(txt[x.id] ?? x.draft ?? '')}>Скопировать</button>
          <button className="mini" onClick={() => act(x.id, 'send')}>Отправил</button><button className="ghost mini" onClick={() => act(x.id, 'skip')}>Не надо</button></div>
        : <div className="seg"><button className="mini" onClick={() => act(x.id, 'send')}>Ответить</button><button className="ghost mini" onClick={() => act(x.id, 'skip')}>Не надо</button></div>}
    </div>)}</>}
    {done.length > 0 && <><h4>Последние отклики</h4>{done.slice(0, 10).map(x => <div key={x.id} className="thrpost">
      <div className="small muted">@{x.username} · {x.auto ? 'ответил сам' : 'по кнопке'}{x.status === 'fail' ? ' · не ушло' : ''} {x.permalink && <a href={x.permalink} target="_blank" rel="noreferrer">пост ↗</a>}</div>
      <p className="small">«{x.text.slice(0, 160)}»</p><p className="thrtext">→ {x.draft}</p>
      {x.answer && <p className="small why">🔥 Ответили: «{x.answer}»</p>}
    </div>)}</>}
    {d.head && (edit ? <div className="thrconn">
      <label className="small muted">Слова поиска, по одному в строке</label>
      <textarea rows={5} value={edit.words} onChange={e => setEdit({ ...edit, words: e.target.value })} />
      <label className="small"><input type="checkbox" checked={edit.auto} onChange={e => setEdit({ ...edit, auto: e.target.checked })} /> Отвечать самому уверенным</label>
      <label className="small muted">Сам — не больше в день: <input type="number" min="0" max="10" value={edit.per_day} onChange={e => setEdit({ ...edit, per_day: +e.target.value })} style={{ width: 64 }} /></label>
      <div className="seg"><button onClick={save}>Сохранить</button><button className="ghost" onClick={() => setEdit(null)}>Отмена</button></div>
    </div> : <button className="ghost mini" onClick={() => setEdit({ ...d.cfg, words: d.cfg.words.join('\n') })}>Настроить поиск</button>)}
  </div>
}

// Вход в Threads/TikTok из Telegram — во внешнем браузере (в окне Telegram после входа Threads открывает ленту, а не «Разрешить», HEAD 04.12)
const goAuth = u => { const t = window.Telegram?.WebApp; if (t?.openLink && t.initData) t.openLink(u); else window.location.href = u }

// Подключение Threads (HEAD 04.12): ключи «Threads API» вставляет HEAD здесь (секрет назад не показываем), затем вход кнопкой.
function ThreadsConnect({ d, onDone }) {
  const [id, setId] = useState('')
  const [sec, setSec] = useState('')
  const [edit, setEdit] = useState(!d.keys)
  const [msg, setMsg] = useState('')
  const save = () => api('/mkt/threads/keys', { method: 'POST', body: { app_id: id.trim(), app_secret: sec.trim() } })
    .then(() => { setEdit(false); setSec(''); onDone() }, () => setMsg('Не похоже на ключи: App ID — только цифры, секрет — 32 знака из цифр и букв a–f.'))
  const connect = () => api('/mkt/threads/connect', { method: 'POST', body: {} }).then(r => goAuth(r.url), e => setMsg(e.message))
  return <div className="thrconn">
    <p className="small why">Публикация ждёт подключения Threads. План и черновики уже работают.</p>
    {edit ? <>
      <p className="small muted">Meta-приложение ARTGAME App → Threads API → Настройки: скопируй «Threads App ID» и «Threads App Secret». Адрес для «Redirect Callback URLs»: <code className="sel">{d.redirect}</code></p>
      <input inputMode="numeric" placeholder="Threads App ID" value={id} onChange={e => setId(e.target.value)} />
      <input type="password" autoComplete="off" placeholder="Threads App Secret" value={sec} onChange={e => setSec(e.target.value)} />
      <button disabled={!id || !sec} onClick={save}>Сохранить ключи</button></>
      : <div className="seg"><button onClick={connect}>Подключить Threads</button><button className="ghost" onClick={() => setEdit(true)}>Другие ключи</button></div>}
    {msg && <p className="small why">{msg}</p>}
  </div>
}

// Threads-агент (HEAD 03.12): план недели → «у HEAD» → выходит сам по «Утверждаю»; комментарии — ответ по кнопке.
const TST = { pending: ['у HEAD', 'warn'], approved: ['утверждено', 'ok'], published: ['вышло', 'ok'], rejected: ['вернул', 'hot'], draft: ['черновик', ''] }
// «Отбор фото» (HEAD 07.12: «не понимает, что красиво»): кадры, которые арт-директор сейчас пустил бы в Threads. «Не то» — кадр уходит навсегда.
// HEAD 07.12 «нажал, вышел — и всё заново», «502»: отбор идёт на сервере в фоне и сохраняется, экран спрашивает готовность.
function ThreadsPhotos() {
  const [open, setOpen] = useState(false)
  const [list, setList] = useState(null)
  const [err, setErr] = useState('')
  const [tick, setTick] = useState(0)
  const load = more => { setErr(''); if (more) setList(null)
    api(`/mkt/threads/photos?n=12&more=${more ? 1 : 0}`).then(r => r.status === 'done' ? setList(r.items) : r.status === 'error' ? setErr(r.error) : (setList(null), setTick(t => t + 1)),
      e => { setErr(e.status >= 500 ? '' : e.message); setTick(t => t + 1) }) }
  useEffect(() => { if (!open || list || err || !tick) return; const t = setTimeout(() => load(false), 3000); return () => clearTimeout(t) }, [tick, open])
  return <div className="thphotos">
    <button className="ghost mini" aria-expanded={open} onClick={() => { setOpen(!open); if (!open && !list) load(false) }}>🖼 Отбор фото для Threads {open ? '▴' : '▾'}</button>
    {open && <>{err ? <><p className="small why">{err}</p><button className="ghost mini" onClick={() => load(true)}>Попробовать ещё</button></>
      : !list ? <p className="small muted">Арт-директор смотрит кадры, до минуты. Можно уйти: отбор сохранится и будет здесь.</p>
      : !list.length ? <p className="small muted">Красивых кадров пока нет — арт-директор досматривает архив каждый час.</p>
      : <><p className="small muted">Так сейчас выглядит отбор: только готовые работы с красотой 8+ из 10. Нажми «Не то» — кадр больше не попадёт в Threads.</p>
        <div className="thpgrid">{list.map(f => <div key={f.id} className="thp">
          <img src={f.thumb} alt="" loading="lazy" /><span className="small">{f.beauty}/10 · {f.why || ''}</span>
          <button className="ghost mini" onClick={() => api(`/mkt/threads/photos/${f.id}/bad`, { method: 'POST', body: {} }).then(() => setList(l => l.filter(x => x.id !== f.id)), e => setErr(e.message))}>Не то</button></div>)}</div>
        <button className="ghost mini" onClick={() => load(true)}>↻ Другие кадры</button></>}</>}
  </div>
}

function ThreadsAgent() {
  const [d, setD] = useState(null)
  const [tick, setTick] = useState(0)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [txt, setTxt] = useState({})
  useEffect(() => { api('/mkt/threads').then(setD, e => setD(d => d && !d.err ? d : { err: e.message })) }, [tick])
  const writing = d?.job?.status === 'running'   // неделя пишется в фоне (HEAD 07.12): уйти можно, план сохранится
  useEffect(() => { if (!writing) return; const t = setTimeout(() => setTick(x => x + 1), 4000); return () => clearTimeout(t) }, [writing, tick])
  const go = (path, body) => { setBusy(true); setMsg(''); return api(path, { method: 'POST', body: body || {} })
    .then(r => { if (r?.error) setMsg(r.error); else if (r?.skip) setMsg(r.skip); setTick(t => t + 1) }, e => { setMsg(e.message); setTick(t => t + 1) }).finally(() => setBusy(false)) }
  if (!d) return null
  if (d.err) return <div className="card"><p className="small why">{d.err}</p></div>
  const jr = d.job?.status === 'done' ? d.job.result : null
  const jobMsg = d.job?.status === 'error' ? d.job.error : jr?.error || jr?.skip || ''
  const fresh = d.job?.at && Date.now() - new Date(d.job.at) < 15 * 60e3
  const pend = d.posts.filter(x => x.status === 'pending').length
  return <div className="card thrag">
    <div className="head"><h3>🧵 Threads-агент</h3><span className="small muted">ИИ: {d.budget.spent} из {d.budget.budget} $</span></div>
    <p className="small muted">По понедельникам пишет план недели под столпы Книги бренда. Выходит только то, что ты утвердил, — само, в день и время из плана. Комментарии разбирает и предлагает ответ.</p>
    {d.token ? d.user?.username && <p className="small muted">Подключён: @{d.user.username}</p>
      : d.head ? <ThreadsConnect d={d} onDone={() => setTick(t => t + 1)} />
      : <p className="small why">Публикация ждёт подключения Threads — подключает HEAD. План и черновики уже работают.</p>}
    {d.run && !d.run.ok && <p className="small why">Прошлый запуск: {d.run.error}</p>}
    {msg && <p className="small why">{msg}</p>}
    {writing ? <p className="small muted">Агент пишет неделю, это 1–3 минуты. Можно уйти: план сохранится и появится здесь.</p>
      : fresh && jobMsg && !msg && <p className="small why">{jobMsg}</p>}
    {d.head && <div className="seg"><button disabled={busy || writing} onClick={() => go('/mkt/threads/run')}>{busy || writing ? 'Пишу…' : 'Собрать неделю сейчас'}</button>
      {pend > 0 && <button className="ghost" disabled={busy || writing} onClick={() => go('/mkt/threads/approve')}>✅ Утвердить все {pend}</button>}
      {pend > 0 && <button className="ghost" disabled={busy || writing} onClick={() => go('/mkt/threads/run', { redo: true })}>↻ Собрать заново</button>}</div>}
    {d.head && <ThreadsPhotos />}
    {d.head && <label className="small thauto"><input type="checkbox" checked={!!d.auto} disabled={busy} onChange={e => go('/mkt/threads/auto', { on: e.target.checked })} />
      {' '}Полная автоматика — агент пишет и выкладывает сам, без «Утверждаю». Пост можно снять до выхода.</label>}
    {!d.posts.length ? <p className="small muted">Постов пока нет.</p> : d.posts.map(x => <div key={x.id} className="thrpost">
      <div className="small muted">{dm(x.plan_date)} {x.at_time || ''} · {x.pillar || '—'} <span className={'badge ' + (TST[x.status] || ['', ''])[1]}>{(TST[x.status] || [x.status])[0]}</span>
        {x.views != null && <span> · 👁 {x.views} · ♥ {x.likes ?? 0} · 💬 {x.replies ?? 0}</span>}</div>
      <p className="thrtext">{x.caption}</p>
      {x.files?.length > 0 && <div className="thrmedia">{x.files.map(f => <span key={f.id} className="thrm">
        {f.thumb || f.poster ? <img src={f.thumb || f.poster} alt="" loading="lazy" /> : null}{(f.mime || '').startsWith('video/') && <i>▶</i>}</span>)}
        {x.files.length > 1 && <span className="small muted">карусель · {x.files.length}</span>}</div>}
      {x.pub_error && <p className="small why">Threads не принял: {x.pub_error}</p>}
      {x.review_note && x.status === 'rejected' && <p className="small why">Вернул: {x.review_note}</p>}
      {x.url && <a className="small" href={x.url} target="_blank" rel="noreferrer">открыть ↗</a>}
      {!x.url && ['approved', 'pending'].includes(x.status) && <button className="ghost mini" disabled={busy} onClick={() => go(`/mkt/threads/posts/${x.id}/hold`)}>Снять</button>}
      {d.head && !x.url && x.status !== 'published' && <button className="ghost mini" disabled={busy} onClick={() => go(`/mkt/posts/${x.id}/cancel`)}>🗑 Удалить</button>}
    </div>)}
    {d.replies.length > 0 && <><h4>Комментарии ждут ответа</h4>{d.replies.map(r => <div key={r.id} className={'thrrep' + (r.kind === 'order' ? ' order' : '')}>
      <div className="small muted">@{r.username} под «{r.title}»{r.kind === 'order' ? ' · про заказ — МОП в курсе' : ''}</div>
      <p>{r.text}</p>
      <textarea rows={2} value={txt[r.id] ?? r.draft ?? ''} onChange={e => setTxt(t => ({ ...t, [r.id]: e.target.value }))} />
      <div className="seg"><button className="mini" disabled={busy} onClick={() => go(`/mkt/threads/replies/${r.id}`, { action: 'send', text: txt[r.id] ?? r.draft })}>Ответить</button>
        <button className="ghost mini" disabled={busy} onClick={() => go(`/mkt/threads/replies/${r.id}`, { action: 'skip' })}>Не отвечать</button></div>
    </div>)}</>}
  </div>
}

// TikTok-агент (HEAD 04.12): утверждённый ролик в день выхода сам уходит в черновики TikTok; SMM добавляет звук и публикует в телефоне.
// Ключи TikTok for Developers вставляет HEAD прямо здесь (как у Threads), секрет назад не показываем.
function TikTokKeys({ d, onDone }) {
  const [k, setK] = useState('')
  const [sec, setSec] = useState('')
  const [msg, setMsg] = useState('')
  const save = () => api('/mkt/tiktok/keys', { method: 'POST', body: { client_key: k.trim(), client_secret: sec.trim() } })
    .then(() => { setSec(''); onDone() }, () => setMsg('Не похоже на ключи: Client key и Client secret — буквы и цифры без пробелов.'))
  return <div className="thrconn">
    <p className="small muted">TikTok for Developers → твоё приложение → «App details»: скопируй «Client key» и «Client secret». Адрес для «Redirect URI» (Login Kit): <code className="sel">{d.redirect}</code></p>
    <input placeholder="Client key" value={k} onChange={e => setK(e.target.value)} />
    <input type="password" autoComplete="off" placeholder="Client secret" value={sec} onChange={e => setSec(e.target.value)} />
    <button disabled={!k || !sec} onClick={save}>Сохранить ключи</button>
    {msg && <p className="small why">{msg}</p>}
  </div>
}

// HEAD 04.12: рилс, утверждённый для Instagram, сам идёт в TikTok; агент сам предлагает нарезки из архива — «Утверждаю» здесь же.
const TTSRC = { tiktok: 'из рилс Instagram', tiktok_cut: 'нарезка из архива' }
function TikTokAgent() {
  const [d, setD] = useState(null)
  const [msg, setMsg] = useState('')
  const [tick, setTick] = useState(0)
  const [busy, setBusy] = useState(false)
  useEffect(() => { api('/mkt/tiktok').then(setD, e => setD(d => d && !d.err ? d : { err: e.message })) }, [tick])
  const job = d?.clips?.job, cutting = job?.status === 'running'   // нарезка идёт на сервере в фоне (HEAD 07.12: «502»)
  useEffect(() => { if (!cutting) return; const t = setTimeout(() => setTick(x => x + 1), 5000); return () => clearTimeout(t) }, [cutting, tick])
  if (!d) return null
  if (d.err) return <div className="card"><p className="small why">{d.err}</p></div>
  const again = () => setTick(t => t + 1)
  const connect = () => api('/mkt/tiktok/connect', { method: 'POST', body: {} }).then(r => goAuth(r.url), e => setMsg(e.message))
  const c = d.clips || {}
  const setC = ch => api('/mkt/tiktok/clips', { method: 'POST', body: { mirror: c.mirror, cuts: c.cuts, per_week: c.per_week, ...ch } }).then(again, e => setMsg(e.message))
  const cutNow = () => { setBusy(true); setMsg(''); api('/mkt/tiktok/clips/run', { method: 'POST', body: {} }).then(() => { setBusy(false); again() }, e => { setBusy(false); setMsg(e.message) }) }
  const jr = job?.status === 'done' ? job.result : null
  const jobMsg = cutting ? 'Агент режет ролики, это пара минут. Можно уйти: готовое появится здесь.'
    : job?.status === 'error' ? job.error : jr && Date.now() - new Date(job.done_at || job.at) < 30 * 60e3 ? (typeof jr.cuts === 'number' ? `Готово: нарезок ${jr.cuts}, рилс из Instagram ${jr.mirror}.` : jr.cuts) : ''
  const review = (id, approve) => {
    const note = approve ? null : window.prompt('Что не так? (агент учтёт)')
    if (!approve && !note) return
    api(`/mkt/posts/${id}/review`, { method: 'POST', body: { approve, note } }).then(again, e => setMsg(e.message))
  }
  return <div className="card thrag ttag">
    <div className="head"><h3>🎵 TikTok-агент</h3>{d.user?.username && <span className="small muted">@{d.user.username}</span>}</div>
    <p className="small muted">Рилс, который ты утвердил для Instagram, сам ставится и в TikTok. Ещё агент сам монтирует ролики из нашего архива видео под бит трендовых звуков (склейки по 120 BPM) — с подписью, хэштегами и подсказкой звука — и ждёт твоего «Утверждаю». В день выхода ролик сам ложится в черновики TikTok, SMM в боте получает подпись: добавить трендовый звук и нажать «Опубликовать». Вышло — отметится само.</p>
    {!d.keys && (d.head ? <TikTokKeys d={d} onDone={again} /> : <p className="small why">Ждёт ключей приложения TikTok — вставляет HEAD.</p>)}
    {d.keys && !d.connected && (d.head ? <button onClick={connect}>Подключить TikTok</button> : <p className="small why">TikTok ещё не подключён — подключает HEAD.</p>)}
    {d.head && d.keys && <div className="ttclips">
      <label className="thauto"><input type="checkbox" checked={!!c.mirror} onChange={e => setC({ mirror: e.target.checked })} /> Рилс из Instagram — сам в TikTok</label>
      <label className="thauto"><input type="checkbox" checked={!!c.cuts} onChange={e => setC({ cuts: e.target.checked })} /> Нарезки из архива: <select value={c.per_week} disabled={!c.cuts} onChange={e => setC({ per_week: +e.target.value })}>{[2, 3, 4, 5, 7].map(n => <option key={n} value={n}>{n} в неделю</option>)}</select></label>
      <button className="ghost" disabled={busy || cutting || !c.cuts} onClick={cutNow}>{cutting ? '✂ Режу…' : '✂ Нарезать сейчас'}</button>
      {c.last?.at && <span className="small muted"> последний раз {c.last.at}</span>}
    </div>}
    {c.sounds?.items?.length > 0 && <details className="ttsounds"><summary className="small">🎶 Трендовые звуки недели ({c.sounds.items.length})</summary>
      {c.sounds.items.map((x, i) => <p key={i} className="small"><b>{x.title}</b> — {x.artist}<br /><span className="muted">{x.mood}. {x.why}</span></p>)}
    </details>}
    {msg && <p className="small why">{msg}</p>}
    {!msg && jobMsg && <p className="small muted">{jobMsg}</p>}
    {!d.posts.length ? <p className="small muted">Роликов TikTok в плане пока нет.</p> : d.posts.map(x => <div key={x.id} className="thrpost ttpost">
      <div className="small muted">{dm(x.plan_date)} · <span className={'badge ' + (TST[x.status] || ['', ''])[1]}>{x.in_drafts && x.status === 'approved' ? 'в черновиках TikTok' : (TST[x.status] || [x.status])[0]}</span>{TTSRC[x.agent] && <> · {TTSRC[x.agent]}</>}</div>
      <p className="thrtext">{x.title}</p>
      {x.files?.[0]?.url && <Vid className="ttvid" src={x.files[0].url} poster={x.files[0].poster || undefined} controls muted playsInline preload="none" />}
      {x.caption && <p className="small ttcap">{x.caption}</p>}
      {x.sound && <p className="small muted">🎶 Звук: {x.sound}</p>}
      {x.pub_error && <p className="small why">TikTok не принял: {x.pub_error}</p>}
      {x.url && <a className="small" href={x.url} target="_blank" rel="noreferrer">открыть ↗</a>}
      {d.head && x.status === 'pending' && <div className="seg"><button onClick={() => review(x.id, true)}>Утверждаю</button><button className="ghost" onClick={() => review(x.id, false)}>Вернуть</button></div>}
    </div>)}
  </div>
}
