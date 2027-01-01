import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { draftDel, draftGet, draftPut, enqueue } from './queue.js'
import { Sheet } from './ui.jsx'
import { shrink } from './work.jsx'
import { CamLabel } from './camera.jsx'

// Замер на объекте (HEAD 18.12, идея Ануара 14.12 «анкета для встречи»): то же, что бумажный лист, но в приложении и кнопками.
// 1 Объект и контакт → 2 Помещения и стены (размеры, фото каждой стены, площадь считается сама) → 3 Поверхность и условия →
// 4 Услуга и пожелания → 5 Заметки менеджера (сроки, бюджет, ЛПР, следующий шаг). Без сети: черновик на телефоне,
// фото и сохранение уходят очередью, когда сеть появится. Варианты совпадают с measure.py (лишнее сервер отбрасывает).
export const PICK = {
  service: ['Роспись', 'Настенная печать', 'Картина', 'Комбинированный'],
  place: ['Внутри', 'Улица / фасад'],
  material: ['Штукатурка', 'Гипсокартон', 'Бетон', 'Кирпич', 'Окрашенная стена', 'Обои', 'Плитка', 'Дерево', 'Металл', 'Стекло'],
  state: ['Ровная, готова', 'Нужна шпаклёвка / грунт', 'Трещины, сколы', 'Старая краска отходит', 'Сырость, плесень', 'Фактурная'],
  height: ['До 3 м', '3–5 м: стремянка / вышка', 'Выше 5 м: леса, автовышка'],
  obst: ['Розетки, выключатели', 'Трубы, батареи', 'Окна, двери', 'Мебель, оборудование', 'Выступы, ниши, колонны', 'Вывески, камеры'],
  light: ['Дневной свет', 'Только лампы', 'Темно — нужен свет'],
  access: ['Можно днём', 'Только ночью / после закрытия', 'Нужен пропуск', 'Есть электричество', 'Есть вода', 'Есть где хранить материалы', 'Парковка рядом'],
  has: ['Логотип в векторе', 'Фирменные цвета / брендбук', 'Референсы от клиента', 'Фото и видео объекта сняты'],
  budget: ['До 300 тыс', '300 тыс – 1 млн', '1–3 млн', '3 млн+', 'Не знаю'],
}
const ONE = new Set(['place', 'height', 'budget'])
const LBL = { service: 'Услуга', place: 'Где', material: 'Материал стен', state: 'Состояние', height: 'Высота работ', obst: 'Что мешает',
  light: 'Свет', access: 'Доступ и условия', has: 'Есть у клиента', budget: 'Бюджет' }
const n = v => { const x = parseFloat(String(v ?? '').replace(',', '.')); return isFinite(x) && x > 0 ? x : 0 }
export const wallArea = w => n(w.w) && n(w.h) ? Math.max(0, Math.round((n(w.w) * n(w.h) * (Math.round(n(w.n)) || 1) - n(w.minus)) * 100) / 100) : 0
const sumArea = ws => Math.round((ws || []).reduce((s, w) => s + wallArea(w), 0) * 100) / 100
const m2 = v => (v || 0).toLocaleString('ru-RU', { maximumFractionDigits: 2 }) + ' м²'
const dm = s => s ? new Date(s).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }) : ''
const EMPTY_WALL = room => ({ room: room || '', w: '', h: '', n: '', minus: '', note: '' })
const key = id => 'measure:' + id

function Chips({ k, v, set }) {
  const cur = v[k], one = ONE.has(k)
  const on = x => one ? cur === x : (cur || []).includes(x)
  const tap = x => set({ ...v, [k]: one ? (cur === x ? undefined : x) : on(x) ? cur.filter(y => y !== x) : [...(cur || []), x] })
  return <><label>{LBL[k]}{one ? '' : <span className="muted"> · можно несколько</span>}</label>
    <div className="chips sub rolepick">{PICK[k].map(x => <button key={x} type="button" className={on(x) ? 'on' : ''} onClick={() => tap(x)}>{x}</button>)}</div></>
}

function Wall({ i, w, set, drop, pics, addPics }) {
  const a = wallArea(w)
  const f = (k, ph, mode = 'decimal') => <input inputMode={mode} value={w[k]} placeholder={ph} onChange={e => set({ ...w, [k]: e.target.value })} />
  return <div className="dtbox mswall">
    <div className="mshead"><b>Стена {i + 1}</b>{a > 0 && <span className="tag">{m2(a)}</span>}<button type="button" className="ghost mini" onClick={drop}>Убрать</button></div>
    <label>Помещение / зона<input value={w.room} maxLength={60} placeholder="Например: холл, 2 этаж" onChange={e => set({ ...w, room: e.target.value })} /></label>
    <div className="msnums">
      <label>Ширина, м{f('w', '4,5')}</label>
      <label>Высота, м{f('h', '3')}</label>
      <label>Таких стен{f('n', '1', 'numeric')}</label>
      <label>Минус, м²{f('minus', 'окна')}</label>
    </div>
    <input value={w.note} maxLength={200} placeholder="Заметка: дверь посередине, радиатор, колонна…" onChange={e => set({ ...w, note: e.target.value })} />
    {!!pics.length && <div className="pics">{pics.map((x, j) => <a key={j} href={x.url || x.src} target="_blank" rel="noreferrer"><img src={x.thumb || x.src} alt="" /></a>)}</div>}
    <div className="seg snapbtns"><CamLabel multi className="btnlike ghost" onFiles={addPics}>📷 Фото стены</CamLabel>
      <label className="btnlike ghost">🖼 Галерея<input type="file" accept="image/*" multiple hidden onChange={e => { const fs = [...e.target.files]; e.target.value = ''; fs.length && addPics(fs) }} /></label></div>
  </div>
}

// Окно замера: МОП (своей сделки), дизайнер, HEAD. deal — для «Площадь в сделку» (только у МОП и HEAD, у кого есть карточка сделки).
export function MeasureSheet({ dealId, deal, onClose, onSaved }) {
  const [v, setV] = useState(null)
  const [srv, setSrv] = useState(null)
  const [local, setLocal] = useState([])   // фото, снятые сейчас: {wall, src}
  const [busy, setBusy] = useState('')
  const [msg, setMsg] = useState('')
  useEffect(() => {
    Promise.all([api(`/objects/${dealId}/measure`).catch(() => null), draftGet(key(dealId))]).then(([s, d]) => {
      setSrv(s || { photos: [] })
      const base = s?.data && Object.keys(s.data).length ? s.data : { address: deal?.address || '', service: [] }
      // черновик новее сохранённого (свернули приложение, не было сети) — продолжаем с него
      const fromDraft = d && (!s?.at || d._at > Date.parse(s.at))
      const x = fromDraft ? d.v : base
      setV({ ...x, walls: x.walls?.length ? x.walls : [EMPTY_WALL()] })
      if (fromDraft) setMsg('Продолжаем с черновика на телефоне — не забудьте «Сохранить».')
    })
  }, [dealId])
  const set = x => { setV(x); draftPut(key(dealId), { _at: Date.now(), v: x }) }
  if (!v) return <Sheet title="Замер на объекте" onClose={onClose}><p className="muted">Загружаю…</p></Sheet>
  const walls = v.walls || []
  const total = sumArea(walls)
  const setWall = (i, w) => set({ ...v, walls: walls.map((x, j) => j === i ? w : x) })
  const t = (k, ph, rows) => rows ? <textarea rows={rows} value={v[k] || ''} placeholder={ph} onChange={e => set({ ...v, [k]: e.target.value })} />
    : <input value={v[k] || ''} placeholder={ph} onChange={e => set({ ...v, [k]: e.target.value })} />
  const picsOf = i => [...(srv?.photos || []).filter(p => p.wall === i + 1), ...local.filter(p => p.wall === i + 1)]
  const addPics = i => async files => {
    setBusy('Сжимаю фото…')
    for (const f of files.slice(0, 6)) {
      try {
        const src = await shrink(f)
        setLocal(a => [...a, { wall: i + 1, src }])
        await enqueue(`/bx/deals/${dealId}/measure/photo`, { data: src, wall: i + 1, room: (walls[i]?.room || '').slice(0, 60) }, { wait: false })
      } catch (e) { setMsg('Фото не взялось: ' + (e.message || e)) }
    }
    setBusy(''); setMsg('Фото уходят в папку сделки «ДИЗАЙН / Фото объекта». Нет сети — уйдут, когда появится.')
  }
  const save = () => {
    setBusy('Сохраняю…'); setMsg('')
    const body = { data: v }
    api(`/bx/deals/${dealId}/measure`, { method: 'POST', body, timeout: 20000 })
      .then(r => { draftDel(key(dealId)); setSrv(r); setBusy(''); onSaved?.(r, `Замер сохранён: ${m2(r.area)}. Его видят дизайнер и бригада.`) },
        e => {
          if (!e.status || e.status >= 500) {   // нет сети — в очередь, уйдёт сам
            enqueue(`/bx/deals/${dealId}/measure`, body, { wait: false }).then(() => { setBusy(''); onSaved?.(null, 'Нет сети: замер сохранён на телефоне и уйдёт сам, когда сеть появится.') })
          } else { setBusy(''); setMsg('Не сохранилось: ' + e.message) }
        })
  }
  const toDeal = () => {
    setBusy('Пишу площадь…')
    api(`/bx/deals/${dealId}/fields`, { method: 'POST', body: { area: Math.round(total * 10) / 10 } })
      .then(r => setMsg(r.bx === 'off' ? 'Сохранено в журнал, в Битрикс не записано.' : `Площадь ${m2(total)} записана в сделку.`), e => setMsg('Не записалось: ' + e.message))
      .finally(() => setBusy(''))
  }
  return <Sheet title="Замер на объекте" onClose={onClose}>
    <p className="small muted">Заполняйте прямо на объекте: размеры по стенам, фото каждой стены. Площадь считается сама. Черновик держится на телефоне, даже без сети.
      {srv?.by ? ` Последнее сохранение — ${srv.by}, ${dm(srv.at)}.` : ''}</p>

    <h3 className="msh">1. Объект и контакт</h3>
    <label>Чем занимается клиент<input value={v.org || ''} maxLength={200} placeholder="Детский сад, кофейня, офис IT-компании…" onChange={e => set({ ...v, org: e.target.value })} /></label>
    <label>Адрес объекта{t('address', 'Город, улица, дом, этаж')}</label>
    <div className="msnums two"><label>Контакт на объекте{t('site_name', 'Имя, должность')}</label><label>Телефон{t('site_phone', '+7…')}</label></div>
    <label>Кто принимает решение{t('lpr', 'Директор, владелец, совет…')}</label>

    <h3 className="msh">2. Помещения и стены</h3>
    {walls.map((w, i) => <Wall key={i} i={i} w={w} set={x => setWall(i, x)} pics={picsOf(i)} addPics={addPics(i)}
      drop={() => set({ ...v, walls: walls.length > 1 ? walls.filter((_, j) => j !== i) : [EMPTY_WALL()] })} />)}
    <button type="button" className="ghost" onClick={() => set({ ...v, walls: [...walls, EMPTY_WALL(walls[walls.length - 1]?.room)] })}>+ Стена</button>
    <div className="mstotal"><span>Итого по стенам</span><b>{m2(total)}</b></div>

    <h3 className="msh">3. Поверхность и условия</h3>
    {['place', 'material', 'state', 'height', 'obst', 'light', 'access'].map(k => <Chips key={k} k={k} v={v} set={set} />)}
    <label>Особенности стен{t('surf_note', 'Фактура, выступы, что надо подготовить, кто готовит стену', 2)}</label>

    <h3 className="msh">4. Услуга и пожелания по рисунку</h3>
    <Chips k="service" v={v} set={set} />
    <label>Пожелания по рисунку{t('idea', 'Сюжет, стиль, цвета, надписи и логотип, чего не надо', 4)}</label>
    <Chips k="has" v={v} set={set} />

    <h3 className="msh">5. Заметки менеджера</h3>
    <div className="msnums two"><label>Старт работ<input type="date" value={v.start || ''} onChange={e => set({ ...v, start: e.target.value })} /></label>
      <label>Сдать к<input type="date" value={v.deadline || ''} onChange={e => set({ ...v, deadline: e.target.value })} /></label></div>
    <Chips k="budget" v={v} set={set} />
    <label>Что ещё важно{t('notes', 'Интересные моменты, настроение клиента, риски', 3)}</label>
    <label>Следующий шаг{t('next', 'Например: эскиз до пятницы, КП завтра')}</label>

    {msg && <p className="small why">{msg}</p>}
    <div className="dttwo mssave">
      {deal && total > 0 && Math.abs(total - (deal.area || 0)) >= 0.5 && <button type="button" className="ghost" disabled={!!busy} onClick={toDeal}>Площадь в сделку · {m2(total)}</button>}
      <button type="button" disabled={!!busy} onClick={save}>{busy || 'Сохранить замер'}</button>
    </div>
  </Sheet>
}

// Просмотр замера (дизайнер в задании, ГИП и бригада в проекте). Пусто — ничего не показывает.
export function MeasureView({ dealId, edit, refresh, card }) {
  const [m, setM] = useState(null)
  useEffect(() => { api(`/objects/${dealId}/measure`).then(setM, () => setM(false)) }, [dealId, refresh])
  if (!m || !m.at) return null
  const d = m.data || {}
  const chips = Object.keys(LBL).filter(k => d[k] && (ONE.has(k) || d[k].length))
  return <div className={(card ? 'card' : 'dtbox') + ' msview'}>
    <div className="mshead"><p className="dtcap">Замер · {m.by} · {dm(m.at)}</p>{edit && <button type="button" className="ghost mini" onClick={edit}>Изменить</button>}</div>
    {(d.org || d.address) && <p className="small">{[d.org, d.address].filter(Boolean).join(' · ')}</p>}
    {(d.site_name || d.site_phone) && <p className="small">На объекте: {[d.site_name, d.site_phone].filter(Boolean).join(', ')}</p>}
    {!!d.walls?.length && <table className="mstable"><tbody>
      {d.walls.map((w, i) => <tr key={i}><td>{i + 1}</td><td>{w.room || '—'}{w.note ? <div className="small muted">{w.note}</div> : null}</td>
        <td>{w.w && w.h ? `${String(w.w).replace('.', ',')} × ${String(w.h).replace('.', ',')}${w.n > 1 ? ` × ${w.n}` : ''}${w.minus ? ` − ${String(w.minus).replace('.', ',')}` : ''}` : ''}</td>
        <td><b>{w.area ? m2(w.area) : ''}</b>{m.photos.some(p => p.wall === i + 1) ? ' 📷' : ''}</td></tr>)}
      <tr><td /><td><b>Итого</b></td><td /><td><b>{m2(m.area)}</b></td></tr></tbody></table>}
    {chips.map(k => <p key={k} className="small"><span className="muted">{LBL[k]}:</span> {ONE.has(k) ? d[k] : d[k].join(', ')}</p>)}
    {d.surf_note && <p className="small"><span className="muted">Стены:</span> {d.surf_note}</p>}
    {d.idea && <p className="dtnote">{d.idea}</p>}
    {(d.start || d.deadline) && <p className="small"><span className="muted">Сроки:</span> {[d.start && 'старт ' + dm(d.start), d.deadline && 'сдать к ' + dm(d.deadline)].filter(Boolean).join(', ')}</p>}
    {d.lpr && <p className="small"><span className="muted">Решает:</span> {d.lpr}</p>}
    {d.notes && <p className="small"><span className="muted">Заметки:</span> {d.notes}</p>}
    {d.next && <p className="small"><span className="muted">Следующий шаг:</span> {d.next}</p>}
    {!!m.photos.length && <div className="pics">{m.photos.map(p => <a key={p.id} href={p.url} target="_blank" rel="noreferrer" title={p.note}><img src={p.thumb} alt="" /></a>)}</div>}
  </div>
}

// В карточке сделки: короткая строка + кнопка. Есть замер — сводка и «Изменить».
export function MeasureBox({ d, onSaved }) {
  const [open, setOpen] = useState(false)
  const [k, setK] = useState(0)
  return <>
    <MeasureView dealId={d.id} edit={() => setOpen(true)} refresh={k} />
    <button type="button" className="ghost clientbtn msbtn" onClick={() => setOpen(true)}>📐 Замер на объекте</button>
    {open && <MeasureSheet dealId={d.id} deal={d} onClose={() => setOpen(false)} onSaved={(r, text) => { setOpen(false); setK(x => x + 1); onSaved?.(text) }} />}
  </>
}
