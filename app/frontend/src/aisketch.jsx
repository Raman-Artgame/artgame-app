import React, { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Sheet } from './ui.jsx'
import { Viewer } from './objects.jsx'
import { shrink } from './work.jsx'

// ИИ-эскизы в задании дизайнера (HEAD 03.12 «да давай» и «полноценно подключим, чтобы работали как в ГПТ»):
// 3 идеи по брифу и фото стены, свой запрос с картинкой, правки словами, «Ещё похожих», «Чистовик» в хорошем качестве.
// Это черновики дизайнеру, не эскиз клиенту: клиенту показывает только МОП и только по решению HEAD.
const BUSY = ['queued', 'drawing']

// Библиотека промптов для ChatGPT (HEAD 03.12): грузим один раз на всё приложение
let LIB = null
const gptLib = () => LIB || (LIB = api('/design/gpt-prompts').catch(e => { LIB = null; throw e }))
const fill = (lib, txt) => txt.replace('{BASE}', lib.base)
function Copy({ text, label = '📋 Скопировать', cls = 'ghost mini' }) {
  const [ok, setOk] = useState('')
  const go = () => (navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject())
    .then(() => setOk('Скопировано'), () => setOk('Не скопировалось — выделите текст вручную'))
  return <><button type="button" className={cls} onClick={go}>{ok === 'Скопировано' ? '✓ Скопировано' : label}</button>{ok && ok !== 'Скопировано' && <span className="small why">{ok}</span>}</>
}

// «📋 Промпт для ChatGPT» в задании: Claude собирает промпт по брифу, стилю и задаче — дизайнер копирует в ChatGPT Plus
function GptPrompt({ t, d, setD }) {
  const [open, setOpen] = useState(false)
  const [lib, setLib] = useState(null)
  const [v, setV] = useState({ style: null, task: 'wall', ask: '' })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { if (open && !lib) gptLib().then(setLib, e => setErr(e.message)) }, [open])
  const go = () => { setBusy(true); setErr('')
    api(`/design/tasks/${t.id}/gpt-prompt`, { method: 'POST', body: { style: v.style, task: v.task, ask: v.ask.trim() || null } })
      .then(r => { setD(r); setBusy(false); setOpen(false) }, e => { setErr(e.message); setBusy(false) }) }
  const fit = d.fit || []
  const styles = lib ? [...lib.styles].sort((a, b) => (fit.includes(a.id) ? fit.indexOf(a.id) : 99) - (fit.includes(b.id) ? fit.indexOf(b.id) : 99)) : []
  if (!open) return <div className="aigpt">
    {d.gpt && <div className="aiprompt"><p className="small"><b>📋 Промпт для ChatGPT</b> · {d.gpt.title}</p><p className="small muted aiptext">{d.gpt.prompt}</p>
      <div className="dtbtns"><Copy text={d.gpt.prompt} label="📋 Скопировать промпт" cls="mini" /><button className="ghost mini" onClick={() => setOpen(true)}>Другой промпт</button></div></div>}
    {!d.gpt && <button className="ghost mini" onClick={() => setOpen(true)}>📋 Промпт для ChatGPT</button>}
  </div>
  return <div className="aifix aigpt">
    <p className="small"><b>📋 Промпт для ChatGPT</b> — Claude напишет готовый запрос по брифу. Скопируйте его в ChatGPT и приложите фото стены. Квоту картинок не тратит.</p>
    {!lib && !err && <p className="small muted">Загружаю стили…</p>}
    {lib && <>
      <p className="small muted">Стиль{fit.length ? ' · ★ — подходят к лайкам клиента' : ''}</p>
      <div className="chips"><button className={!v.style ? 'on' : ''} onClick={() => setV({ ...v, style: null })}>По брифу</button>
        {styles.map(st => <button key={st.id} className={v.style === st.id ? 'on' : ''} title={st.look} onClick={() => setV({ ...v, style: st.id })}>{fit.includes(st.id) ? '★ ' : ''}{st.name}</button>)}</div>
      {v.style && <p className="small muted">{lib.styles.find(st => st.id === v.style).look}</p>}
      <p className="small muted">Что нужно сделать</p>
      <div className="chips">{lib.tasks.map(x => <button key={x.id} className={v.task === x.id ? 'on' : ''} title={x.when} onClick={() => setV({ ...v, task: x.id })}>{x.name}</button>)}</div>
      <textarea rows={2} maxLength={1000} placeholder="Добавить своё (необязательно): например, «место под логотип справа, акцент на барсе»" value={v.ask} onChange={e => setV({ ...v, ask: e.target.value })} />
    </>}
    {err && <p className="small why">{err}</p>}
    <div className="dttwo"><button className="ghost" onClick={() => setOpen(false)}>Отмена</button>
      <button disabled={!lib || busy} onClick={go}>{busy ? 'Claude пишет… 10–20 сек' : 'Собрать промпт'}</button></div>
  </div>
}

export function AiDrafts({ t, mine }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  const [fix, setFix] = useState(null)      // { id, text } — «Поправить словами»
  const [own, setOwn] = useState(null)      // { text, image } — «Свой запрос»
  const [open, setOpen] = useState(null)
  const [more, setMore] = useState(null)    // текст просьбы «Попросить ещё»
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
  const q = d.quota || {}
  const left = d.images ? q.pics_max - q.pics : 3, finLeft = q.finals_max - q.finals, fixLeft = (q.fixes_max || 0) - (q.fixes || 0)
  const ask = body => { setErr(''); setMore(null); return api(`/design/tasks/${t.id}/ai-more`, { method: 'POST', body }).then(setD, e => setErr(e.message)) }
  return <div className="dtbox aid">
    <p className="dtcap">✨ ИИ-эскизы <span className="tag">бета</span>{d.items.length ? ` · ${d.items.length}` : ''}{d.spent != null ? ` · за месяц $${d.spent} из $${d.cap}` : ''}</p>
    {!d.items.length && <p className="small muted">ИИ прочитает бриф{d.wall ? ', посмотрит фото стены' : ''} и предложит 3 разные идеи{d.images ? ' с картинкой на стене' : ' словами'}. В пример он берёт наши эскизы, которые клиенты утвердили в похожих сделках, и идеи, которые вы отметили «Беру». Это коридор для вас, не эскиз клиенту.</p>}
    {!d.wall && d.images && !d.items.length && <p className="small muted">Фото стены нет — добавьте его в «Материалы», чтобы ИИ рисовал прямо на ней.</p>}
    {!d.images && <p className="small muted">Картинки включатся, когда на сервере будет ключ модели картинок. Пока — идеи словами.</p>}
    {d.full && <p className="small why">Лимит ИИ-картинок на этот месяц исчерпан — скажите HEAD.</p>}
    {d.images && <p className="small muted aiquota">На это задание: картинок {q.pics} из {q.pics_max}, правок словами {q.fixes || 0} из {q.fixes_max || 0}, чистовик {q.finals} из {q.finals_max}.{left <= 0 && !q.asked ? ' Квота кончилась — можно попросить ещё у HEAD.' : ''}</p>}
    {q.asked && <p className="small aibusy">Попросили ещё картинок{q.ask_note ? `: «${q.ask_note}»` : ''} — ждём HEAD.</p>}
    {d.grant && q.asked && <div className="dtbtns"><button className="mini" onClick={() => ask({ grant: true })}>Разрешить ещё</button>
      <button className="ghost mini" onClick={() => ask({ grant: false })}>Не сейчас</button></div>}
    {mine && d.images && (left <= 0 || finLeft <= 0) && !q.asked && more == null && <div className="dtbtns"><button className="ghost mini" onClick={() => setMore('')}>🙋 Попросить ещё</button></div>}
    {more != null && <div className="aifix"><textarea rows={2} autoFocus maxLength={500} placeholder="Зачем: например, клиент просит другой вариант" value={more} onChange={e => setMore(e.target.value)} />
      <div className="dttwo"><button className="ghost" onClick={() => setMore(null)}>Отмена</button><button onClick={() => ask({ note: more.trim() })}>Попросить</button></div></div>}
    {busy && <p className="small aibusy">ИИ рисует… обычно 1–2 минуты. Можно закрыть карточку — всё сохранится.</p>}
    {mine && !own && (left > 0 || !d.images) && <div className="dtbtns">
      <button className="ghost mini" disabled={!can || left <= 0} onClick={() => go({})}>✨ {d.items.length ? 'Ещё 3 идеи по брифу' : '3 идеи по брифу'}</button>
      {d.images && <button className="ghost mini" disabled={!can || left <= 0} onClick={() => setOwn({ text: '', image: null })}>✏️ Свой запрос</button>}
    </div>}
    {mine && <GptPrompt t={t} d={d} setD={setD} />}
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
        {!!x.learned && <p className="small muted">учёл опыт студии: {x.learned}</p>}
        {x.ask && x.mode !== 'final' && <p className="small muted">{x.mode === 'own' ? 'запрос' : 'правка'}: «{x.ask}»</p>}
        {x.idea && x.mode !== 'final' && <p className="small">{x.idea}</p>}
        {x.status === 'error' && <p className="small why">{x.error}</p>}
        {mine && !BUSY.includes(x.status) && x.status !== 'error' && <div className="aibtns">
          <button className={'ghost mini' + (x.mark === 'pick' ? ' on' : '')} onClick={() => mark(x, 'pick')}>👍 Беру</button>
          <button className={'ghost mini' + (x.mark === 'no' ? ' on' : '')} onClick={() => mark(x, 'no')}>👎</button>
          {x.prompt && x.mode !== 'final' && <Copy text={x.prompt} label="📋 Промпт" />}
          {can && left > 0 && x.mode !== 'final' && <button className="ghost mini" onClick={() => go({ from_id: x.id })}>Ещё {Math.min(3, left)} похож{Math.min(3, left) === 1 ? 'ий' : 'их'}</button>}
          {can && (left > 0 || fixLeft > 0) && d.images && x.thumb && <button className="ghost mini" onClick={() => setFix({ id: x.id, text: '' })}>Поправить словами</button>}
          {can && finLeft > 0 && d.images && x.thumb && x.mode !== 'final' && <button className="ghost mini" onClick={() => go({ mode: 'final', from_id: x.id })}>Чистовик</button>}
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
  const [asks, setAsks] = useState([])
  const [showA, setShowA] = useState(false)
  const [lib, setLib] = useState(false)
  const loadAsks = () => api('/design/ai-asks').then(r => setAsks(r.items), () => setAsks([]))
  useEffect(() => { if (head) { api('/design/ai-usage').then(setU, () => setU(null)); loadAsks() } }, [head])
  const grant = (x, g) => api(`/design/tasks/${x.task_id}/ai-more`, { method: 'POST', body: { grant: g } }).then(loadAsks, () => {})
  return <>
    <button className="ghost mini" onClick={() => setLib(true)}>📚 Библиотека и промпты</button>
    {!!asks.length && <button className="mini" onClick={() => setShowA(true)}>🙋 Просят ещё ИИ: {asks.length}</button>}
    {u && <button className="ghost mini" onClick={() => setShowU(true)}>✨ ИИ за месяц: ${u.spent} из ${u.cap}</button>}
    {lib && <AiLibrary onClose={() => setLib(false)} />}
    {showA && <Sheet title="Просят ещё ИИ-картинок" onClose={() => setShowA(false)}>
      <p className="small muted">Квота на задание кончилась. «Разрешить» добавит ещё 3 картинки и 1 чистовик.</p>
      {!asks.length && <p className="small muted">Просьб нет.</p>}
      {asks.map(x => <div key={x.task_id} className="dtbox"><p className="dtcap">№ {x.deal_id} · {x.title}</p>
        <p className="small">{x.who}{x.note ? `: «${x.note}»` : ''}</p>
        <p className="small muted">Уже: картинок {x.pics} из {x.pics_max}, чистовик {x.finals} из {x.finals_max}</p>
        <div className="dtbtns"><button className="mini" onClick={() => grant(x, true)}>Разрешить ещё</button>
          <button className="ghost mini" onClick={() => grant(x, false)}>Не сейчас</button></div></div>)}
    </Sheet>}
    <AiPilotButton />
    {showU && <Sheet title="ИИ-эскизы: расход" onClose={() => setShowU(false)}>
      <p className="small muted">Потолок в месяц — ${u.cap} (ключ «ai.sketch.month_usd» в «Значениях»). Суммы — оценка по прайсу поставщиков: черновик OpenAI ≈ $0,006, Google ≈ $0,07, чистовик (OpenAI, высокое качество) ≈ $0,21.</p>
      {!u.rows.length && <p className="small muted">Пока никто не пользовался.</p>}
      {!!u.rows.length && <table className="aitab"><thead><tr><th>Месяц</th><th>Кто</th><th>Картинок</th><th>Чистовиков</th><th>Взяли</th><th>$</th></tr></thead>
        <tbody>{u.rows.map(r => <tr key={r.ym + r.who}><td>{r.ym}</td><td>{r.who}</td><td>{r.pics}</td><td>{r.finals}</td><td>{r.picked}</td><td>{r.usd}</td></tr>)}</tbody></table>}
      {!!u.models?.length && <><p className="dtcap" style={{ marginTop: 14 }}>Какая модель лучше (видите только вы)</p>
        <p className="small muted">Каждую идею рисуют обе модели, дизайнеры не знают, где чья. Чьи черновики чаще берут — та и лучше.</p>
        <table className="aitab"><thead><tr><th>Модель</th><th>Черновиков</th><th>👍 Беру</th><th>👎</th><th>$</th></tr></thead>
          <tbody>{u.models.map(m => <tr key={m.provider}><td>{m.provider === 'openai' ? 'OpenAI' : m.provider === 'google' ? 'Google' : m.provider}</td><td>{m.pics}</td><td>{m.picked}</td><td>{m.rejected}</td><td>{m.usd}</td></tr>)}</tbody></table></>}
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

// Библиотека по отраслям (HEAD 03.12): утверждённые клиентами эскизы и ИИ-вариации прошлых заданий — смотреть и брать снова.
function AiLibrary({ onClose }) {
  const [view, setView] = useState('pics')
  return <Sheet title="Библиотека" onClose={onClose} wide>
    <div className="chips"><button className={view === 'pics' ? 'on' : ''} onClick={() => setView('pics')}>🖼 Эскизы</button>
      <button className={view === 'styles' ? 'on' : ''} onClick={() => setView('styles')}>🎨 Промпты по стилям</button>
      <button className={view === 'tasks' ? 'on' : ''} onClick={() => setView('tasks')}>🧰 Заготовки задач</button></div>
    {view === 'pics' ? <AiPics /> : <GptLibrary view={view} />}
  </Sheet>
}

// Библиотека промптов для ChatGPT: стили (реально разные семейства) и заготовки под задачи — копировать одной кнопкой
function GptLibrary({ view }) {
  const [lib, setLib] = useState(null)
  const [err, setErr] = useState('')
  const [open, setOpen] = useState(null)
  useEffect(() => { gptLib().then(setLib, e => setErr(e.message)) }, [])
  if (err) return <p className="small why">{err}</p>
  if (!lib) return <p className="small muted">Загружаю…</p>
  return <>
    <div className="dtbox"><p className="dtcap">Как работать в ChatGPT</p>{lib.tips.map(x => <p key={x} className="small">• {x}</p>)}
      <p className="small muted">В задании есть «📋 Промпт для ChatGPT» — там Claude сам заполнит заготовку по брифу клиента. Здесь — заготовки, [в скобках] подставьте своё.</p></div>
    {view === 'styles' && <div className="aigrid">{lib.styles.map(st => { const txt = lib.base + '\n\n' + st.prompt
      return <div key={st.id} className="aicard"><div className="aitxt">
        <b>{st.name}</b><p className="small">{st.look}</p>
        <p className="small muted">Для: {st.for} · {st.tech}</p><p className="small muted">Цвета: {st.pal}</p>
        <p className="small muted">Карточки брифа: {st.cards.join(', ')}</p>
        {open === st.id && <p className="small aiptext">{txt}</p>}
        <div className="aibtns"><Copy text={txt} label="📋 Скопировать промпт" cls="mini" />
          <button className="ghost mini" onClick={() => setOpen(open === st.id ? null : st.id)}>{open === st.id ? 'Скрыть' : 'Показать текст'}</button></div>
      </div></div> })}</div>}
    {view === 'tasks' && <div className="aigrid">{lib.tasks.map(x => { const txt = fill(lib, x.prompt)
      return <div key={x.id} className="aicard"><div className="aitxt">
        <b>{x.name}</b><p className="small muted">Когда: {x.when}</p><p className="small aiptext">{txt}</p>
        <div className="aibtns"><Copy text={txt} label="📋 Скопировать" cls="mini" /></div>
      </div></div> })}</div>}
  </>
}

function AiPics() {
  const [d, setD] = useState(null)
  const [cat, setCat] = useState(null)
  const [open, setOpen] = useState(null)
  useEffect(() => { api('/design/ai-library').then(r => { setD(r); if (r.cats.length) setCat(r.cats[0].cat) }, () => setD({ cats: [], items: [] })) }, [])
  useEffect(() => { if (cat) api(`/design/ai-library?cat=${encodeURIComponent(cat)}`).then(r => setD(o => ({ ...o, items: r.items })), () => {}) }, [cat])
  const pics = (d?.items || []).filter(x => x.thumb)
  return <>
    <p className="small muted">Эскизы, которые утвердили клиенты, и ИИ-вариации прошлых заданий — по отраслям. Смотреть и брать снова — бесплатно. Эти же примеры ИИ берёт за образец в новых заданиях.</p>
    {d && !d.cats.length && <p className="small muted">Пока пусто — появится после первых утверждённых эскизов и ИИ-вариаций.</p>}
    {!!d?.cats.length && <div className="chips">{d.cats.map(c => <button key={c.cat} className={c.cat === cat ? 'on' : ''} onClick={() => setCat(c.cat)}>
      {c.cat}<span>{c.approved + c.ai}</span></button>)}</div>}
    {!!pics.length && <div className="aigrid">{pics.map(x => <div key={x.src + x.id} className={'aicard' + (x.src === 'approved' ? ' final' : x.mark === 'pick' ? ' pick' : '')}>
      <button type="button" className="aiimg" onClick={() => setOpen(x)}><img src={x.thumb} alt="" loading="lazy" /></button>
      <div className="aitxt"><b>{x.title || `№ ${x.deal_id}`}</b>
        <span className={'tag' + (x.src === 'approved' ? ' okt' : '')}>{x.src === 'approved' ? 'утвердил клиент' : x.mark === 'pick' ? 'ИИ · взяли' : 'ИИ'} · № {x.deal_id}</span>
        {x.idea && <p className="small">{x.idea}</p>}</div></div>)}</div>}
    <Viewer f={open} onClose={() => setOpen(null)} list={pics.length > 1 ? pics : null} onNav={setOpen} />
  </>
}
