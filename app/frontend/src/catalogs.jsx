import React, { Suspense, lazy, useEffect, useState } from 'react'
import { api } from './api.js'
import { Sheet } from './ui.jsx'
import { Skeleton, bxLink } from './crm.jsx'
import { useOnline, usePack } from './offline.js'
import { OfflineBox } from './offlinebox.jsx'
import { usePlaces } from './places.jsx'
const PdfView = lazy(() => import('./pdfview.jsx'))

// Каталоги референсов у МОП и дизайнеров (HEAD 30.11 «добавить каталоги, чтобы они были у МОП в доступе, те, которые мы сделали»).
// PDF лежат на общем Диске с доступом «по ссылке — читатель»: клиент и МОП открывают и скачивают, изменить и удалить не могут.
// Клиенту уходит ссылка (на телефоне — через «Поделиться» прямо в WhatsApp/Битрикс), файл — кнопкой «Скачать».

let cache = null
export function useCatalogs() {
  const [c, setC] = useState(cache)
  const load = () => api('/catalogs').then(r => { cache = r; setC(r) }, () => setC({ rows: [], err: true }))
  useEffect(() => { if (!cache) load() }, [])
  return [c, load]
}

const works = n => `${n} ${n % 10 === 1 && n % 100 !== 11 ? 'работа' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'работы' : 'работ'}`
const pricesOn = d => d ? d.split('-').reverse().join('.') : ''
export const catText = c => `Каталог ARTGAME «${c.title}»: ${c.view}\nВыберите номера работ, которые нравятся, и пришлите фото стены с размерами — подготовим эскиз и расчёт.`

async function copy(t) { try { await navigator.clipboard.writeText(t); return true } catch { return false } }

// «Отправить»: на телефоне — системное «Поделиться» (WhatsApp, Telegram, Битрикс), на компьютере — текст со ссылкой в буфер.
async function share(c, setMsg) {
  if (navigator.share && matchMedia('(pointer: coarse)').matches) {
    try { await navigator.share({ title: `ARTGAME · ${c.title}`, text: catText(c) }); return } catch (e) { if (e?.name === 'AbortError') return }
  }
  setMsg(await copy(catText(c)) ? `Ссылка на «${c.title}» скопирована — вставьте клиенту в чат Битрикса.` : 'Не скопировалось — откройте каталог и скопируйте адрес вручную.')
}

// onOpen (HEAD 04.12): каталоги сохранены на устройстве или нет сети — открываем в приложении, без Диска
function Row({ c, head, onHide, setMsg, onOpen }) {
  const open = onOpen ? e => { e.preventDefault(); onOpen(c) } : undefined
  return <div className={'skat' + (c.hidden ? ' off' : '')}>
    <a className="skatmain" href={c.view} target="_blank" rel="noreferrer" onClick={open}>
      <span className="skaticon" aria-hidden="true">PDF</span>
      <span><b>{c.title}</b><span className="small muted">{[c.theme, c.works ? works(c.works) : '', c.hidden ? 'спрятан от МОП' : ''].filter(Boolean).join(' · ')}</span></span>
    </a>
    <div className="skatbtns">
      <button className="mini" onClick={() => share(c, setMsg)}>Отправить</button>
      <a className="btn ghost mini" href={c.view} target="_blank" rel="noreferrer" onClick={open}>Открыть</a>
      {!onOpen && <a className="btn ghost mini" href={c.download} target="_blank" rel="noreferrer" aria-label="Скачать файл">↓</a>}
      {head && <button className="ghost mini" onClick={() => onHide(c)}>{c.hidden ? 'Вернуть' : 'Спрятать'}</button>}
    </div>
  </div>
}

// Вкладка «Каталоги»: темы чипами, каждый каталог — открыть, отправить ссылку, скачать файл.
export function Catalogs() {
  const [c, reload] = useCatalogs()
  const [theme, setTheme] = useState('')
  const [msg, setMsg] = useState('')
  const [add, setAdd] = useState(false)
  const [view, setView] = useState(null)
  const online = useOnline(), pack = usePack(), places = usePlaces()
  const local = pack || !online ? setView : null
  if (!c) return <Skeleton n={4} />
  const ready = c.rows.filter(r => r.status !== 'rework')
  const todo = c.rows.filter(r => r.status === 'rework')
  const themes = [...new Set(ready.map(r => r.theme).filter(Boolean))]
  const rows = ready.filter(r => !theme || r.theme === theme)
  const dates = [...new Set(ready.map(r => r.prices_on).filter(Boolean))]
  const hide = r => api(`/catalogs/${r.id}/hide`, { method: 'POST', body: { hidden: !r.hidden } }).then(reload, e => setMsg(e.message))
  const done = r => api(`/catalogs/${r.id}/ready`, { method: 'POST' }).then(() => { setMsg(`«${r.title}» открыт МОП и дизайнерам.`); reload() }, e => setMsg(e.message))
  return <div className="skatpage">
    <OfflineBox places={places} />
    <div className="card">
      <div className="head"><h2>Каталоги референсов</h2>{c.is_head && <button className="mini" onClick={() => setAdd(true)}>+ Каталог</button>}</div>
      <p className="small muted">Клиент выбирает стиль и номера работ. «Отправить» — ссылка с короткой подсказкой клиенту; по ссылке файл только смотрят и скачивают, изменить или удалить его нельзя.
        {dates.length === 1 ? ` Цены внутри — по константам от ${pricesOn(dates[0])}; итог клиенту — только из калькулятора.` : ' Итог клиенту — только из калькулятора.'}</p>
      {themes.length > 1 && <div className="chips scroll skatchips">
        <button className={!theme ? 'on' : ''} onClick={() => setTheme('')}>Все<span>{ready.length}</span></button>
        {themes.map(t => <button key={t} className={theme === t ? 'on' : ''} onClick={() => setTheme(t)}>{t}<span>{ready.filter(r => r.theme === t).length}</span></button>)}
      </div>}
      {msg && <p className="small skatmsg">{msg}</p>}
      {c.err && <p className="small why">Список не загрузился. Обновите страницу.</p>}
      {!c.err && !rows.length && <p className="small muted">Каталогов пока нет.</p>}
    </div>
    <div className="skatgrid">{rows.map(r => <Row key={r.id} c={r} head={c.is_head} onHide={hide} setMsg={setMsg} onOpen={local} />)}</div>
    {(c.is_head || c.is_design) && <div className="card skattodo">
      <h3>Не хватает{todo.length ? ` · ${todo.length}` : ''}</h3>
      <p className="small muted">{todo.length ? 'Эти каталоги HEAD вернул на переделку — у МОП их пока нет. Исправленный файл — через «Дизайн → Каталоги».' : 'Все каталоги готовы. Новый каталог дизайнер заводит в «Дизайн → Каталоги».'}</p>
      {todo.map(r => <div key={r.id} className="mat"><a className="skatlink" href={r.view} target="_blank" rel="noreferrer"><b>{r.title}</b>
        <span className="small muted">{r.theme} · на переделке</span>{r.note && <span className="small skatnote">{r.note}</span>}</a>
        {c.is_head && <div className="dealbtns"><button className="ghost mini" onClick={() => done(r)}>Готов — открыть МОП</button></div>}</div>)}
    </div>}
    {view && <Suspense fallback={null}><PdfView url={`/api/catalogs/${view.id}/pdf`} title={view.title} onClose={() => setView(null)} /></Suspense>}
    {add && <AddSheet onClose={() => setAdd(false)} onDone={() => { setAdd(false); reload() }} themes={themes} />}
  </div>
}

function AddSheet({ onClose, onDone, themes }) {
  const [f, setF] = useState({ title: '', theme: '', link: '', works: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const ok = f.title.trim().length > 1 && f.link.trim().length > 19
  const save = () => { setBusy(true); setErr(''); api('/catalogs', { method: 'POST', body: { ...f, works: f.works ? +f.works : null } }).then(onDone, e => { setErr(e.message); setBusy(false) }) }
  return <Sheet title="Новый каталог" onClose={onClose}>
    <p className="small muted">Файл PDF уже на Диске, доступ «Все, у кого есть ссылка — читатель». Вставьте ссылку на файл.</p>
    <label>Название<input value={f.title} onChange={e => setF({ ...f, title: e.target.value })} placeholder="Например: Отели" /></label>
    <label>Тема<input list="skatthemes" value={f.theme} onChange={e => setF({ ...f, theme: e.target.value })} placeholder="Еда и гостеприимство" />
      <datalist id="skatthemes">{themes.map(t => <option key={t} value={t} />)}</datalist></label>
    <label>Ссылка на PDF в Диске<input value={f.link} onChange={e => setF({ ...f, link: e.target.value })} placeholder="https://drive.google.com/file/d/…/view" /></label>
    <label>Работ внутри (необязательно)<input type="number" min="0" inputMode="numeric" value={f.works} onChange={e => setF({ ...f, works: e.target.value })} /></label>
    {err && <p className="small why">{err}</p>}
    <button disabled={!ok || busy} onClick={save}>Добавить</button>
  </Sheet>
}

// В карточке сделки (шаг «Клиент»): выбрать каталог → ссылка в буфер (или «Поделиться») → карточка клиента в Битриксе, вставить в чат.
export function CatalogSend({ d, portal }) {
  const [c] = useCatalogs()
  const [open, setOpen] = useState(false)
  const [msg, setMsg] = useState('')
  if (!c?.rows?.length) return null
  const rows = c.rows.filter(r => !r.hidden && r.status !== 'rework')
  const bx = bxLink(portal, 'deal', d.id)
  const send = async r => {
    await share(r, setMsg)
    if (bx && !(navigator.share && matchMedia('(pointer: coarse)').matches)) setTimeout(() => window.open(bx, '_blank', 'noopener'), 300)
  }
  return <div className="card">
    <div className="panelhead"><h3>Каталог клиенту</h3><button className="ghost mini" onClick={() => setOpen(!open)}>{open ? 'Свернуть' : `Выбрать · ${rows.length}`}</button></div>
    {!open && <p className="small muted">Пусть клиент выберет стиль и номера работ — так эскиз и расчёт быстрее.</p>}
    {open && <>
      <p className="small muted">«Отправить» копирует ссылку с подсказкой и открывает клиента в Битриксе — вставьте в чат. С личных номеров не пишем.</p>
      {rows.map(r => <div key={r.id} className="mat"><a className="skatlink" href={r.view} target="_blank" rel="noreferrer"><b>{r.title}</b><span className="small muted">{r.theme} · открыть ↗</span></a>
        <div className="dealbtns"><button className="mini" onClick={() => send(r)}>Отправить</button></div></div>)}
    </>}
    {msg && <p className="small skatmsg">{msg}</p>}
  </div>
}
