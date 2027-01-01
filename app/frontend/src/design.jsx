import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { TaskBoard, useTaskCount } from './designtasks.jsx'

// «Дизайн» (HEAD 06–07.11): задачи дизайнеров, единицы за месяц, каталог референсов.
// Воронки «Дизайн РК» больше нет (HEAD 01.12: «воронку удалил, её можно убирать из приложения»): работа — в «Задачах».
const money = n => Number(n || 0).toLocaleString('ru-RU') + ' ₸'
const CST = { draft: 'черновик', sent: 'у HEAD', returned: 'вернул', approved: 'утверждено' }
// Ссылку из мини-приложения Telegram открываем через openLink — обычная ссылка там может не открыться (HEAD 11.11)
const openUrl = u => { const t = window.Telegram?.WebApp; if (t?.openLink && t.initData) t.openLink(u); else window.open(u, '_blank', 'noopener') }
const host = u => { try { const h = new URL(u).hostname.replace(/^www\./, ''); return /drive\.google|docs\.google/.test(h) ? 'Google Диск' : /pinterest|pin\.it/.test(h) ? 'Pinterest' : /figma/.test(h) ? 'Figma' : /behance/.test(h) ? 'Behance' : h } catch { return '' } }
const works = n => `${n} ${n % 10 === 1 && n % 100 !== 11 ? 'работа' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'работы' : 'работ'}`
const dmy = s => s ? new Date(s).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }) : ''

export function Design({ me, initial }) {
  const [pick, setView] = useState(initial || '')
  const n = useTaskCount(), team = useTeam()
  // HEAD 25.11: доска задач — в этой же вкладке, новых вкладок нет. Есть открытые задачи — открываем сразу её.
  // HEAD 28.11: вкладки «Единицы» нет — единицы видны в задачах, подробный список по кнопке «Подробнее» и в «Кабинете» дизайнера
  // HEAD 28.11: воронка «Дизайн РК» закрыта, сделки переехали в «Продажи РК» — вкладки «Сделки» больше нет, работа идёт в «Задачах»
  const view = pick === 'deals' ? 'tasks' : pick || 'tasks'
  if (!pick && n === null) return <div className="card"><p className="muted">Загружаю…</p></div>
  return <>
    <div className="card"><div className="segf">
      <button className={view === 'tasks' ? 'on' : ''} onClick={() => setView('tasks')}>Задачи{n ? <span>{n}</span> : null}</button>
      <button className={view === 'cat' ? 'on' : ''} onClick={() => setView('cat')}>Каталоги</button>
    </div></div>
    {view === 'tasks' ? <TaskBoard team={team} me={me} onUnits={() => setView('units')} /> : view === 'units' ? <><button className="ghost mini dtbackb" onClick={() => setView('tasks')}>← К задачам</button><Units /></> : <Catalogs me={me} />}
  </>
}

function useTeam() {
  const [t, setT] = useState([])
  useEffect(() => { api('/design/team').then(setT, () => setT([])) }, [])
  return t
}

const unitsOf = (u, size) => (u.sizes || {})[size] ?? ''
export function Units() {
  const [m, setM] = useState(new Date().toISOString().slice(0, 7))
  const [u, setU] = useState(null)
  // ошибка — не «0 единиц», а честное «не загрузилось» с повтором (HEAD 30.11: в Кабинете было 0, на доске 5)
  const load = () => api('/design/units?ym=' + m).then(setU, e => setU({ rows: [], mine: 0, err: e.message || 'нет связи' }))
  useEffect(() => { setU(null); load() }, [m])
  const cancel = r => { const why = prompt('Почему снимаем единицу? (проект в работу не пошёл…)'); if (why && why.trim().length >= 3) api(`/design/units/${r.deal_id}/cancel`, { method: 'POST', body: { reason: why.trim() } }).then(load, ex => alert(ex.message)) }
  const decide = (x, approve) => { const reason = approve ? null : prompt('Что не так? Главный дизайнер увидит это в карточке проекта.')
    if (!approve && !(reason || '').trim()) return
    api(`/design/extra/${x.id}/decide`, { method: 'POST', body: { approve, reason } }).then(load, ex => alert(ex.message)) }
  return <>{u?.wait?.length > 0 && <div className="card"><h3>Дизайн с объектов на утверждение · {u.wait.length}</h3>
    <p className="small muted">Из карточки проекта: дизайн проекта или правка/докидка на объекте. После «Утверждаю» — единицы дизайнеру в этом месяце.</p>
    {u.wait.map(x => <div key={x.id} className="row">
      <div><b>№{x.object_id} · {x.object_title}</b>
        <div className="small muted">{[x.kind === 'fix' ? 'правка / докидка' : 'дизайн проекта', x.person_name, `${x.size.toUpperCase()} · ${String(unitsOf(u, x.size)).replace('.', ',')} ед.`].join(' · ')}</div>
        <div className="small">{x.note}</div>
        {x.url && <button className="ghost mini catopen" onClick={() => openUrl(x.url)}>Посмотреть ↗</button>}</div>
      {u.can_cancel && <div className="qbtns"><button className="mini" onClick={() => decide(x, true)}>Утверждаю</button><button className="ghost mini" onClick={() => decide(x, false)}>Вернуть</button></div>}
    </div>)}</div>}
  <div className="card">
    <div className="head"><h2>Единицы</h2><input type="month" value={m} onChange={e => setM(e.target.value)} style={{ width: 'auto' }} /></div>
    {u?.err && <div className="warnbox"><p className="small why">Единицы не загрузились: {u.err}</p><button className="ghost mini" onClick={() => { setU(null); load() }}>Повторить</button></div>}
    {u && !u.err && u.no_bx && <p className="small why">Ваш профиль не связан с Битриксом — единицы по сделкам к вам не приходят. HEAD: «Команда» → вы → Битрикс ID.</p>}
    {u && !u.err && <><div className="kv"><div><span className="muted small">Мои за месяц</span><b>{String(u.mine).replace('.', ',')}</b></div>
      <div><span className="muted small">Норма</span><b>{u.norm != null && u.norm !== '' ? u.norm : 'ждёт решения HEAD'}</b></div></div>
      <p className="small muted">Единица засчитывается, когда проект с твоим дизайном ушёл в работу или завершён: сделка на «Выполнении проекта», «Оплата+закрывающие» или «Оплата получена», и в ней ты — ответственный дизайнер. Месяц — по дню, когда проект ушёл в работу.</p>
      {u.nosize > 0 && <p className="small why">Без размера (XS–XL): {u.nosize} — единицы по ним 0, пока Главный дизайнер или HEAD не поставит сложность в карточке проекта.</p>}
      {u.unit_over && <p className="small muted">Сверх нормы — {money(u.unit_over)} за единицу (Главный дизайнер). Правки — счётчик кругов, без доплаты.</p>}
      {u.rows.map(r => <div key={r.deal_id + '-' + r.person_id} className="row">
        <div><b>{r.title || 'Сделка ' + r.deal_id}</b>
          <div className="small muted">{[r.full_name || 'дизайнер не связан', r.size ? r.size.toUpperCase() : 'размер не указан', dmy(r.approved_at), r.rounds ? `кругов правок: ${r.rounds}` : 'без правок',
            r.share != null && +r.share < 1 && `${r.lead ? 'дизайнер проекта' : 'второй дизайнер'}, доля из ${String(+r.units_total).replace('.', ',')} ед.`,
            r.status === 'cancelled' && 'снято: ' + r.reason].filter(Boolean).join(' · ')}</div></div>
        <div className="qbtns"><b className={r.status === 'cancelled' ? 'muted' : ''}>{String(+r.units).replace('.', ',')}</b>
          {u.can_cancel && r.status === 'active' && <button className="ghost mini" onClick={() => cancel(r)}>Снять</button>}</div>
      </div>)}
      {(u.extras || []).map(x => <div key={'x' + x.id} className="row">
        <div><b>№{x.object_id} · {x.object_title}</b>
          <div className="small muted">{[x.kind === 'fix' ? 'правка / докидка' : 'дизайн проекта', x.person_name, x.size.toUpperCase(), dmy(x.decided_at), x.note].filter(Boolean).join(' · ')}</div></div>
        <div className="qbtns"><b>{String(+x.units).replace('.', ',')}</b></div>
      </div>)}
      {!u.rows.length && !(u.extras || []).length && <p className="small muted">За этот месяц проектов, ушедших в работу, нет. Посмотри прошлые месяцы.</p>}</>}
  </div></>
}

function Catalogs({ me }) {
  const [c, setC] = useState(null)
  const [form, setForm] = useState(null)
  const [msg, setMsg] = useState('')
  const [tab, setTab] = useState('')
  const team = useTeam()
  const load = () => api('/design/catalogs').then(setC, ex => setMsg(ex.message))
  useEffect(() => { load() }, [])
  if (!c) return <div className="card muted">{msg || 'Загрузка…'}</div>
  const act = (path, body) => api(path, { method: 'POST', body }).then(() => { setMsg(''); load() }, ex => setMsg(ex.message))
  const mine = r => r.authors.includes(me.id) || r.created_by === me.id
  // Списки по статусу: HEAD просил не мешать утверждённые и возвращённые в одну ленту.
  const by = st => c.rows.filter(r => st.includes(r.status))
  const tabs = (c.is_head
    ? [['sent', 'На решении', ['sent']], ['returned', 'Вернул', ['returned']], ['approved', 'Утверждено', ['approved']], ['draft', 'Черновики', ['draft']]]
    : [['returned', 'На переделку', ['returned']], ['draft', 'Черновики', ['draft']], ['sent', 'У HEAD', ['sent']], ['approved', 'Утверждено', ['approved']]])
    .map(([k, t, st]) => [k, t, by(st)]).filter(([k, , l]) => l.length || k === 'sent' || k === 'approved')
  const cur = tabs.find(t => t[0] === tab) || tabs.find(t => t[2].length) || tabs[0]
  const shown = cur ? cur[2] : []
  const empty = { sent: c.is_head ? 'Новых каталогов на решение нет.' : 'Сейчас у HEAD ничего нет.', approved: 'Утверждённых пока нет.', returned: 'Возвратов нет.', draft: 'Черновиков нет.' }
  return <div className="card">
    <div className="head"><h2>Каталог референсов</h2>{!c.is_head && !form && <button className="mini" onClick={() => setForm({ title: '', style: '', url: '', works: '', authors: [me.id] })}>+ Новый</button>}</div>
    <p className="small muted">Собрал каталог (60+ работ) — отправь HEAD. После «утверждаю» {money(c.amount)} в «Кабинет»; двое исполнителей — пополам.</p>
    {form && <div className="warnbox">
      <input placeholder="Название" value={form.title} onChange={e => setForm({ ...form, title: e.target.value })} />
      <input placeholder="Стиль" value={form.style || ''} onChange={e => setForm({ ...form, style: e.target.value })} />
      <input placeholder="Ссылка на папку или рефборд" value={form.url || ''} onChange={e => setForm({ ...form, url: e.target.value })} />
      <input inputMode="numeric" placeholder="Сколько работ внутри (60+)" value={form.works ?? ''} onChange={e => setForm({ ...form, works: e.target.value.replace(/\D/g, '') })} />
      <label className="muted small">Исполнители (1–2)</label>
      <div className="chips">{team.filter(t => t.id).map(t => { const on = form.authors.includes(t.id)
        return <button key={t.id} className={on ? 'on' : ''} onClick={() => setForm({ ...form, authors: on ? form.authors.filter(a => a !== t.id) : [...form.authors, t.id].slice(-2) })}>{t.full_name}</button> })}</div>
      <div className="seg"><button className="ghost" onClick={() => setForm(null)}>Отмена</button>
        <button disabled={form.title.trim().length < 2 || !form.authors.length} onClick={() => api(form.id ? `/design/catalogs/${form.id}` : '/design/catalogs', { method: 'POST', body: { ...form, works: form.works === '' || form.works == null ? null : +form.works } })
          .then(() => { setForm(null); load() }, ex => setMsg(ex.message))}>Сохранить</button></div>
    </div>}
    {msg && <p className="small why">{msg}</p>}
    {c.rows.length > 0 && <div className="segf dztabs">{tabs.map(([k, t, l]) => <button key={k} className={cur[0] === k ? 'on' : ''} onClick={() => setTab(k)}>{t}<b>{l.length}</b></button>)}</div>}
    {cur && cur[0] === 'returned' && shown.length > 0 && <p className="small muted">{c.is_head ? 'Вы вернули — исполнители переделывают названные страницы и отправляют снова.' : 'HEAD вернул — поправь, что написано, и отправь снова.'}</p>}
    {c.rows.length > 0 && !shown.length && <p className="small muted">{empty[cur[0]]}</p>}
    {shown.map(r => <div key={r.id} className="row">
      <div><b>{r.title}</b>
        <div className="small muted">{[r.style, r.works ? works(r.works) : '', (r.author_names || []).join(' + '), r.authors.length > 1 ? 'пополам' : ''].filter(Boolean).join(' · ')}</div>
        <div className={'small ' + (r.status === 'approved' ? 'ok' : r.status === 'returned' ? 'why' : 'muted')}>{c.is_head && r.status === 'sent' ? 'ждёт вашего решения' : CST[r.status]}</div>
        {!r.url && <div className="small why">Ссылки нет — верните с просьбой добавить</div>}
        {c.is_head && r.status === 'sent' && r.works > 0 && r.works < 60 && <div className="small why">Меньше 60 работ</div>}
        {r.comment && <div className="small">HEAD: {r.comment}
          {/* Глеб 01.12: старое замечание после переделки/утверждения — убрать в архив (не удаляется) */}
          {(c.is_head || (mine(r) && r.status !== 'returned')) && <button className="ghost mini catarch" onClick={() => act(`/design/catalogs/${r.id}/comment-archive`)}>Убрать замечание</button>}</div>}
        {(r.comment_archive || []).length > 0 && <details className="small muted"><summary>Архив замечаний · {r.comment_archive.length}</summary>
          {r.comment_archive.map((a, i) => <div key={i}>{a.text} <span className="muted">· убрал(а) {a.archived_by}</span></div>)}</details>}</div>
      <div className="qbtns">{r.url && <button className="ghost mini catopen" onClick={() => openUrl(r.url)}>Посмотреть ↗{host(r.url) ? <small>{host(r.url)}</small> : null}</button>}
        {mine(r) && ['draft', 'returned'].includes(r.status) && <>
          <button className="ghost mini" onClick={() => setForm({ id: r.id, title: r.title, style: r.style, url: r.url, works: r.works ?? '', authors: r.authors })}>Править</button>
          <button className="mini" onClick={() => act(`/design/catalogs/${r.id}/send`)}>Отправить HEAD</button></>}
        {c.is_head && r.status === 'sent' && <>
          <button className="mini" onClick={() => act(`/design/catalogs/${r.id}/decide`, { approve: true })}>Утверждаю</button>
          <button className="ghost mini" onClick={() => { const t = prompt('Что поправить?'); if (t && t.trim()) act(`/design/catalogs/${r.id}/decide`, { approve: false, comment: t.trim() }) }}>Вернуть</button></>}
      </div>
    </div>)}
    {!c.rows.length && !form && <p className="small muted">Каталогов пока нет.</p>}
  </div>
}
