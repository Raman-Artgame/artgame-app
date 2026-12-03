import React, { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Sheet } from './ui.jsx'
import { Viewer } from './objects.jsx'
import { shrink } from './work.jsx'

// ИИ-эскизы в задании дизайнера (HEAD 03.12 «да давай» и «полноценно подключим, чтобы работали как в ГПТ»):
// 3 идеи по брифу и фото стены, свой запрос с картинкой, правки словами, «Ещё похожих», «Чистовик» в хорошем качестве.
// Это черновики дизайнеру, не эскиз клиенту: клиенту показывает только МОП и только по решению HEAD.
const BUSY = ['queued', 'drawing']

export function AiDrafts({ t, mine }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  const [fix, setFix] = useState(null)      // { id, text } — «Поправить словами»
  const [own, setOwn] = useState(null)      // { text, image } — «Свой запрос»
  const [open, setOpen] = useState(null)
  const timer = useRef(null)
  const load = () => api(`/design/tasks/${t.id}/ai-sketches`).then(setD, e => setErr(e.message))
  useEffect(() => { load(); return () => clearTimeout(timer.current) }, [t.id])
  const busy = !!d?.items.some(x => BUSY.includes(x.status))
  useEffect(() => { clearTimeout(timer.current); if (busy) timer.current = setTimeout(load, 4000) }, [d])
  if (!d || !d.on) return null
  const go = body => { setErr(''); setFix(null); setOwn(null); return api(`/design/tasks/${t.id}/ai-sketches`, { method: 'POST', body }).then(setD, e => setErr(e.message)) }
  const mark = (x, m) => api(`/design/ai-sketches/${x.id}/mark`, { method: 'POST', body: { mark: x.mark === m ? null : m } }).then(setD, e => setErr(e.message))
  const pics = d.items.filter(x => x.thumb)
  const rows = [...d.items].reverse()
  const can = mine && !busy && !d.full
  return <div className="dtbox aid">
    <p className="dtcap">✨ ИИ-эскизы{d.items.length ? ` · ${d.items.length}` : ''}{d.spent != null ? ` · за месяц $${d.spent} из $${d.cap}` : ''}</p>
    {!d.items.length && <p className="small muted">ИИ прочитает бриф{d.wall ? ', посмотрит фото стены' : ''} и предложит 3 разные идеи{d.images ? ' с картинкой на стене' : ' словами'}. Или напишите свой запрос и приложите картинку — как в ChatGPT, только всё остаётся в сделке. Это черновики для вас, не эскиз клиенту.</p>}
    {!d.wall && d.images && !d.items.length && <p className="small muted">Фото стены нет — добавьте его в «Материалы», чтобы ИИ рисовал прямо на ней.</p>}
    {!d.images && <p className="small muted">Картинки включатся, когда на сервере будет ключ модели картинок. Пока — идеи словами.</p>}
    {d.full && <p className="small why">Лимит ИИ-картинок на этот месяц исчерпан — скажите HEAD.</p>}
    {busy && <p className="small aibusy">ИИ рисует… обычно 1–2 минуты. Можно закрыть карточку — всё сохранится.</p>}
    {mine && !own && <div className="dtbtns">
      <button className="ghost mini" disabled={!can} onClick={() => go({})}>✨ {d.items.length ? 'Ещё 3 идеи по брифу' : '3 идеи по брифу'}</button>
      {d.images && <button className="ghost mini" disabled={!can} onClick={() => setOwn({ text: '', image: null })}>✏️ Свой запрос</button>}
    </div>}
    {own && <div className="aifix">
      <textarea rows={3} autoFocus maxLength={1000} placeholder="Что нарисовать: например, «барс в горах акварелью на этой стене, тёплые цвета»" value={own.text} onChange={e => setOwn({ ...own, text: e.target.value })} />
      <div className="dtbtns"><label className="btnlike ghost mini">📎 {own.image ? 'Картинка приложена' : 'Приложить картинку'}
        <input type="file" accept="image/*" hidden onChange={e => { const f = e.target.files[0]; e.target.value = ''; f && shrink(f).then(image => setOwn(o => ({ ...o, image })), () => setErr('Не получилось открыть картинку')) }} /></label>
        {own.image && <img className="dtthumb" src={own.image} alt="" />}</div>
      <p className="small muted">Без картинки ИИ рисует на фото стены из «Материалов». С картинкой — правит её: ваш набросок, фото, референс.</p>
      <div className="dttwo"><button className="ghost" onClick={() => setOwn(null)}>Отмена</button>
        <button disabled={own.text.trim().length < 3} onClick={() => go({ mode: 'own', ask: own.text.trim(), image: own.image })}>Нарисовать</button></div></div>}
    {!!rows.length && <div className="aigrid">{rows.map(x => <div key={x.id} className={'aicard' + (x.mark === 'pick' ? ' pick' : x.mark === 'no' ? ' no' : '')}>
      {x.thumb ? <button type="button" className="aiimg" onClick={() => setOpen(pics.find(p => p.id === x.id))}><img src={x.thumb} alt="" loading="lazy" /></button>
        : BUSY.includes(x.status) ? <div className="aiimg wait">{x.status === 'queued' ? 'думает…' : 'рисует…'}</div> : null}
      <div className="aitxt">
        {x.title && <b>{x.title}</b>}{x.mode === 'final' && <span className="tag okt">чистовик</span>}{x.provider && <span className="tag">{x.provider}{x.cost ? ` · $${x.cost}` : ''}</span>}
        {x.ask && x.mode !== 'final' && <p className="small muted">{x.mode === 'own' ? 'запрос' : 'правка'}: «{x.ask}»</p>}
        {x.idea && x.mode !== 'final' && <p className="small">{x.idea}</p>}
        {x.status === 'error' && <p className="small why">{x.error}</p>}
        {mine && !BUSY.includes(x.status) && x.status !== 'error' && <div className="aibtns">
          <button className={'ghost mini' + (x.mark === 'pick' ? ' on' : '')} onClick={() => mark(x, 'pick')}>👍 Беру</button>
          <button className={'ghost mini' + (x.mark === 'no' ? ' on' : '')} onClick={() => mark(x, 'no')}>👎</button>
          {can && x.mode !== 'final' && <button className="ghost mini" onClick={() => go({ from_id: x.id })}>Ещё 3 похожих</button>}
          {can && d.images && x.thumb && <button className="ghost mini" onClick={() => setFix({ id: x.id, text: '' })}>Поправить словами</button>}
          {can && d.images && x.thumb && x.mode !== 'final' && <button className="ghost mini" onClick={() => go({ mode: 'final', from_id: x.id })}>Чистовик</button>}
        </div>}
        {fix?.id === x.id && <div className="aifix"><textarea rows={2} autoFocus maxLength={1000} placeholder="Например: больше синего, убрать людей, горы крупнее" value={fix.text} onChange={e => setFix({ ...fix, text: e.target.value })} />
          <div className="dttwo"><button className="ghost" onClick={() => setFix(null)}>Отмена</button><button disabled={fix.text.trim().length < 3} onClick={() => go({ from_id: x.id, ask: fix.text.trim() })}>Перерисовать</button></div></div>}
      </div></div>)}</div>}
    {err && <p className="small why">{err}</p>}
    {d.images && !!d.items.length && <p className="small muted">Черновики рисуются быстро и дёшево. «Чистовик» — в хорошем качестве, для показа. Букв и логотипов ИИ не рисует — их ставите вы.</p>}
    <Viewer f={open} onClose={() => setOpen(null)} list={pics.length > 1 ? pics : null} onNav={setOpen} />
  </div>
}

// Строка для HEAD и Главного дизайнера на доске: расход ИИ за месяц и пилот двух моделей.
export function AiBar({ head }) {
  const [u, setU] = useState(null)
  const [showU, setShowU] = useState(false)
  useEffect(() => { if (head) api('/design/ai-usage').then(setU, () => setU(null)) }, [head])
  return <>
    {u && <button className="ghost mini" onClick={() => setShowU(true)}>✨ ИИ за месяц: ${u.spent} из ${u.cap}</button>}
    <AiPilotButton />
    {showU && <Sheet title="ИИ-эскизы: расход" onClose={() => setShowU(false)}>
      <p className="small muted">Потолок в месяц — ${u.cap} (ключ «ai.sketch.month_usd» в «Значениях»). Суммы — оценка по прайсу поставщиков: черновик ≈ $0,01, чистовик ≈ $0,2.</p>
      {!u.rows.length && <p className="small muted">Пока никто не пользовался.</p>}
      {!!u.rows.length && <table className="aitab"><thead><tr><th>Месяц</th><th>Кто</th><th>Картинок</th><th>Чистовиков</th><th>Взяли</th><th>$</th></tr></thead>
        <tbody>{u.rows.map(r => <tr key={r.ym + r.who}><td>{r.ym}</td><td>{r.who}</td><td>{r.pics}</td><td>{r.finals}</td><td>{r.picked}</td><td>{r.usd}</td></tr>)}</tbody></table>}
    </Sheet>}
  </>
}

// Пилот (HEAD 03.12): одни и те же идеи нарисовали две модели; дизайнеры голосуют вслепую, HEAD видит счёт.
function AiPilotButton() {
  const [d, setD] = useState(null)
  const [show, setShow] = useState(false)
  const load = () => api('/design/ai-pilot').then(setD, () => setD(null))
  useEffect(() => { load() }, [])
  if (!d?.deals?.length) return null
  const voted = d.deals.reduce((n, x) => n + x.items.filter(i => i.vote).length, 0), all = d.deals.reduce((n, x) => n + x.items.length, 0)
  return <>
    <button className="ghost mini" onClick={() => setShow(true)}>✨ Пилот ИИ · оценено {voted} из {all}</button>
    {show && <AiPilot d={d} reload={load} onClose={() => setShow(false)} />}
  </>
}

function AiPilot({ d, reload, onClose }) {
  const [open, setOpen] = useState(null)
  const [votes, setVotes] = useState({})
  const vote = (x, v) => { const nv = (votes[x.id] ?? x.vote) === v ? 0 : v; setVotes({ ...votes, [x.id]: nv })
    api(`/design/ai-pilot/${x.id}/vote`, { method: 'POST', body: { vote: nv } }).then(reload, () => {}) }
  return <Sheet title="Пилот ИИ-эскизов" onClose={onClose} wide>
    <p className="small muted">По каждой прошлой сделке ИИ нарисовал черновики двумя разными моделями, вперемешку. Отметьте 👍 те, что взяли бы в работу, и 👎 — что не годится. Какая модель где — не показываем, чтобы было честно.</p>
    {d.score && <div className="dtbox"><p className="dtcap">Счёт (видит только HEAD)</p>
      {d.score.map(s => <p key={s.provider} className="small"><b>{s.provider}</b>: 👍 {s.up} · 👎 {s.down} · голосовали {s.people}</p>)}
      {!d.score.length && <p className="small muted">Голосов пока нет.</p>}</div>}
    {d.deals.map(x => <div key={x.deal_id} className="dtbox">
      <p className="dtcap">№ {x.deal_id} · {x.title}</p>
      <div className="aigrid">
        {x.final && <div className="aicard final"><div className="aiimg"><img src={x.final} alt="" loading="lazy" /></div><div className="aitxt"><b>Как сделали мы</b></div></div>}
        {x.items.map((i, k) => { const v = votes[i.id] ?? i.vote
          return <div key={i.id} className={'aicard' + (v === 1 ? ' pick' : v === -1 ? ' no' : '')}>
            <button type="button" className="aiimg" onClick={() => setOpen(i)}><img src={i.thumb} alt="" loading="lazy" /></button>
            <div className="aitxt"><b>{k + 1}. {i.title}</b>{i.provider && <span className="tag">{i.provider}</span>}
              <div className="aibtns"><button className={'ghost mini' + (v === 1 ? ' on' : '')} onClick={() => vote(i, 1)}>👍</button>
                <button className={'ghost mini' + (v === -1 ? ' on' : '')} onClick={() => vote(i, -1)}>👎</button></div></div></div> })}
      </div></div>)}
    <Viewer f={open} onClose={() => setOpen(null)} />
  </Sheet>
}
