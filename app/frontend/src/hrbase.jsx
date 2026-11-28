import React, { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import './hrbase.css'
import { DossierBtn } from './dossier.jsx'

// «Команда → База / Подрядчики / Цифры» (HEAD 28.11 «полноценный отдел HR с красивым дизайном»).
// База — ~430 человек из «БАЗЫ КАНДИДАТОВ И ПОДРЯДЧИКОВ»: поиск, рейтинг из комментария (видно, на чём основан),
// надёжность, связь с командой. Подрядчики — каталог с ценой и 2ГИС. Цифры — откуда пришли → анкеты → пробная → приняты.
const SRC = { comment: 'из комментария', head: 'оценка HEAD', curator: 'после проектов' }
const DIRC = { Художники: 'art', Продажи: 'mop', Печать: 'print', Видео: 'video', Дизайн: 'design', Подрядчики: 'co' }
const SRCN = { instagram: 'Instagram', threads: 'Threads', olx: 'OLX', hh: 'hh.kz', friend: 'От друзей', mop: 'Ответ МОП', base: 'Из базы', '—': 'Без метки' }
const DIRN = { art: 'Художники', print: 'Печать', mop: 'Продажи', design: 'Дизайн', video: 'Видео' }
const p7 = ph => ph && ph.length === 11 ? '7' + ph.slice(1) : ''
const fmt = ph => ph && ph.length === 11 ? `+7 ${ph.slice(1, 4)} ${ph.slice(4, 7)} ${ph.slice(7, 9)} ${ph.slice(9)}` : ph
const when = iso => { if (!iso) return 'ещё не переносили'; const d = new Date(iso); return `${d.toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })} в ${d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })}` }

function Stars({ n, big }) {
  return <span className={'tbstars' + (big ? ' big' : '')} aria-label={n ? `${n} из 5` : 'без оценки'}>
    {[1, 2, 3, 4, 5].map(i => <i key={i} className={n >= i ? 'on' : ''}>★</i>)}</span>
}

const STATUSES = ['В команде', 'Работаем', 'Работал раньше', 'Пригласить', 'Резерв', 'Новый', 'Не актуален', 'Не приглашать', 'Уволен']
const STC = { 'В команде': 'ok', Работаем: 'ok', Пригласить: 'go', Резерв: 'mid', Новый: 'mid', 'Не актуален': 'off', 'Не приглашать': 'no', 'Работал раньше': 'past', Уволен: 'no' }
const DIRK = { Художники: 'art', Продажи: 'mop', 'Помощник принтера': 'print', Видеографы: 'video', Дизайнеры: 'design' }
export function TalentBase({ kind = 'person', head = true, Invite }) {
  const [b, setB] = useState(null)
  const [q, setQ] = useState('')
  const [f, setF] = useState({ sheet: '', city: '', status: '', view: '', min: 0, worked: false, risk: true })
  const [open, setOpen] = useState(null)
  const [busy, setBusy] = useState('')
  const t = useRef(0)
  const load = (qq = q, ff = f) => {
    const s = new URLSearchParams({ kind, q: qq, sheet: ff.sheet, city: ff.city, status: ff.status, view: ff.view, min: ff.min, worked: ff.worked, risk: ff.risk })
    return api('/hr/base?' + s).then(setB, e => setB({ items: [], total: 0, sheets: [], cities: [], err: e.message }))
  }
  const [meta, setMeta] = useState(null)
  const [add, setAdd] = useState(false)
  useEffect(() => { load(); if (kind === 'contractor') api('/hr/base/co/meta').then(setMeta, () => setMeta(null)) }, [kind])
  const set = x => { const ff = { ...f, ...x }; setF(ff); load(q, ff) }
  const type = v => { setQ(v); clearTimeout(t.current); t.current = setTimeout(() => load(v, f), 250) }
  const sync = () => { setBusy('sync'); api('/hr/base/sync', { method: 'POST' }).then(() => load(), e => alertBox(e.message)).finally(() => setBusy('')) }
  const [err, setErr] = useState('')
  const alertBox = m => { setErr(m); setTimeout(() => setErr(''), 6000) }
  const upd = r => setB(x => ({ ...x, items: x.items.map(y => y.id === r.id ? r : y) }))
  const co = kind === 'contractor'
  if (!b) return <div className="card muted">Загрузка базы…</div>
  const items = b.items
  const sm = b.summary || {}
  const by = b.by_sheet || {}, bs = b.by_status || {}
  const tiles = co ? [['', 'Всего', sm.total], ['worked', 'Работаем', sm.worked], ['strong', '★ 4 и выше', sm.strong], ['no', 'Не звать', sm.no]]
    : [['', 'Всего', sm.total], ['worked', 'Выходили', sm.worked], ['strong', '★ 4 и выше', sm.strong], ['call', 'Можно звать', sm.call], ['need', 'Нужна анкета', sm.need], ['no', 'Не звать', sm.no]]
  return <div className="tb">
    <div className="card tbhead tbhero">
      <div className="tbtop">
        <div><span className="kick">HR · {co ? 'каталог' : 'резерв'}</span><h2>{co ? 'Подрядчики' : 'База людей'}</h2>
          <p className="muted small">из таблицы «База кандидатов» · {b.synced_at ? 'обновлено ' + when(b.synced_at) : 'ещё не переносили'}
            {!co && b.staff_hidden ? ` · штатных не показываем: ${b.staff_hidden}` : ''}</p></div>
        <div className="tbtopbtns">{co && meta?.ok && <button className="mini" onClick={() => setAdd(!add)}>{add ? 'Закрыть' : '+ Добавить подрядчика'}</button>}
          {head && <button className="ghost mini" disabled={busy === 'sync'} onClick={sync}>{busy === 'sync' ? 'Переношу…' : '↻ Обновить из таблицы'}</button>}</div>
      </div>
      {co && add && <AddCo meta={meta} head={head} done={r => { setAdd(false); setB(x => ({ ...x, items: [r, ...x.items], total: x.total + 1 })); setOpen(r.id) }} />}
      {co && head && sm.unverified > 0 && <button className="tbnewco" onClick={() => set({ view: f.view === 'unverified' ? '' : 'unverified' })}>
        <b>{sm.unverified}</b> {sm.unverified === 1 ? 'подрядчик от команды ждёт' : 'подрядчиков от команды ждут'} проверки <span>{f.view === 'unverified' ? 'показать всех' : 'показать →'}</span></button>}
      <div className="tbtiles">{tiles.map(([k, t, n]) => <button key={k || 'all'} className={'tbtile v-' + (k || 'all') + (f.view === k ? ' on' : '')}
        onClick={() => set({ view: k })}><b>{n ?? '—'}</b><span>{t}</span></button>)}</div>
      <input className="tbsearch" type="search" value={q} onChange={e => type(e.target.value)}
        placeholder={co ? 'Поиск: печать, трафарет, имя, телефон…' : 'Поиск: имя, телефон, слово из комментария…'} />
      {err && <p className="hrerr">{err}</p>}
      {b.err && <p className="hrerr">{b.err}</p>}
      <div className="tbchips">{[['', 'Все направления'], ...b.sheets.map(x => [x, x])].map(([k, v]) =>
        <button key={k || 'all'} className={f.sheet === k ? 'on' : ''} onClick={() => set({ sheet: k })}>{v}{k && by[k] ? <small> {by[k]}</small> : null}</button>)}</div>
      {!co && Object.keys(bs).length > 1 && <div className="tbchips">{[['', 'Любой статус'], ...STATUSES.filter(x => bs[x]).map(x => [x, x])].map(([k, v]) =>
        <button key={k || 'alls'} className={(f.status === k ? 'on ' : '') + 'st-' + (STC[k] || 'all')} onClick={() => set({ status: k })}>
          {k && <i className="tbdot" />}{v}{k ? <small> {bs[k]}</small> : null}</button>)}</div>}
      {b.cities.length > 1 && <div className="tbchips">{[['', 'Все города'], ...b.cities.map(c => [c, c])].map(([k, v]) =>
        <button key={k || 'allc'} className={f.city === k ? 'on' : ''} onClick={() => set({ city: k })}>{v}</button>)}</div>}
      <p className="muted small tbfound">{f.view || f.sheet || f.status || f.city || q ? `Нашлось: ${items.length}` : `Показаны все: ${items.length}`}
        {(f.view || f.sheet || f.status || f.city || q) && <a onClick={() => { setQ(''); const ff = { ...f, sheet: '', city: '', status: '', view: '' }; setF(ff); load('', ff) }}> · сбросить</a>}</p>
    </div>
    {!co && f.view === 'need' && items.length > 0 && <div className="card tbneedhint"><b>Попросить заполнить анкету</b>
      <p className="small muted">У этих людей нет фото работ или описания. Нажми WhatsApp или Telegram — откроется чат с готовым текстом и ссылкой на анкету (телефон уже подставлен). Отправил — человек уходит из списка, следующий сверху.</p></div>}
    {!items.length && <div className="card muted">{b.total ? 'Никого не нашлось — убери фильтр или измени слово.' : head ? 'База пустая. Нажми «Обновить из таблицы».' : 'Каталог пока пустой.'}</div>}
    <div className="tbgrid">{items.map((r, i) => [!co && r.grp && r.grp !== items[i - 1]?.grp && <h3 key={'g' + r.grp} className="tbgrp">{GRP[r.grp]}
      <span className="muted small"> · {items.filter(x => x.grp === r.grp).length}</span></h3>, <Row key={r.id} r={r} co={co} head={head} open={open === r.id}
      toggle={() => setOpen(open === r.id ? null : r.id)} upd={upd} Invite={Invite} reload={() => load()} meta={meta}
      drop={id => setB(x => ({ ...x, items: x.items.filter(y => y.id !== id), total: x.total - 1 }))} needView={f.view === 'need'} />])}</div>
    {items.length >= 300 && <p className="muted small tbcap">Показаны первые 300 — уточни поиск.</p>}
  </div>
}

function Row({ r, co, head, open, toggle, upd, Invite, reload, meta, drop, needView }) {
  const [err, setErr] = useState('')
  const [inv, setInv] = useState(false)
  const [rate, setRate] = useState(null)
  const save = body => api(`/hr/base/${r.id}`, { method: 'POST', body }).then(upd, e => setErr(e.message))
  const no = r.status === 'Не приглашать' || r.status === 'Уволен'
  const [fire, setFire] = useState(null)
  const setSt = (status, note = '') => api(`/hr/base/${r.id}/status`, { method: 'POST', body: { status, note } }).then(x => { upd(x); setFire(null) }, e => setErr(e.message))
  const d = DIRC[r.dir] || 'co'
  return <div className={'tbrow' + (open ? ' open' : '') + (no ? ' no' : '')}>
    <button className="tbmain" onClick={toggle}>
      <span className={'tbava d-' + d + (r.photos?.length ? ' ph' : '')}>{r.photos?.length ? <img src={r.photos[0]} alt="" loading="lazy" /> : (r.name || '?').trim()[0]?.toUpperCase()}
        {r.worked && !co && <i className="tbavaok" title="выходил к нам">✓</i>}</span>
      <span className="tbbody">
        <span className="tbname"><b>{r.name}</b>{r.grp === 'app' ? <i className="tbteam">в приложении · надёжный</i> : r.person_id ? <i className="tbteam">в приложении</i> : r.candidate_id ? <i className="tbinv">приглашён</i> :
          r.worked && <i className="tbteam">{co ? 'работаем' : 'выходил'}</i>}{r.unverified && <i className="tbinv">не проверен</i>}
          {r.need && <i className={r.form_asked_at ? 'tbask done' : 'tbask'}>{r.form_asked_at ? `анкету попросили ${new Date(r.form_asked_at).toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })}` : 'нужна анкета'}</i>}</span>
        <span className="tbmeta">{co ? r.category || 'Подрядчик' : r.dir}{r.city ? ` · ${r.city}` : ''}{!co && r.age ? ` · ${/\d$/.test(r.age) ? r.age + ' лет' : r.age}` : ''}{r.last_contact && r.last_contact !== '—' ? ` · ${r.last_contact}` : ''}</span>
        {co && r.service && <span className="tbmeta tbsvc">{r.service}</span>}
        <span className="tbscore">{r.status && <i className={'tbst st-' + (STC[r.status] || 'mid')}><i className="tbdot" />{r.status}</i>}
          <Stars n={r.rating} />{!r.rating && <em>без оценки</em>}
          {r.reliable === 'risk' && <i className="tbrisk" title={r.reliable_why || ''}>ненадёжный</i>}{r.reliable === 'ok' && <i className="tbok" title={r.reliable_why || ''}>надёжный</i>}
          {co && r.rating_2gis && <i className="tb2gis">2ГИС {r.rating_2gis}</i>}</span>
        {r.why ? <span className="tbwhy"><b>Почему:</b> {r.why}</span>
          : r.rating_quote && r.rating_src === 'comment' && !open && <span className="tbquote">«{r.rating_quote}»</span>}
        {!co && r.reliable_why && r.reliable_src === 'facts' && <span className={'tbrely ' + (r.reliable || 'mix')}>{r.reliable === 'risk' ? '⚠' : r.reliable === 'ok' ? '✓' : '±'} {r.reliable_why}</span>}
        {!co && r.worked && r.worked_note && !r.worked_note.startsWith('статус') && r.worked_note !== r.why && <span className="tbwnote">✓ {r.worked_note}</span>}
      </span>
    </button>
    {head && r.need && (needView || open) && <AskForm r={r} upd={x => needView ? drop(x.id) : upd(x)} />}
    {head && r.unverified && <div className="tbverify"><span className="small muted">Добавили из команды — проверь контакт</span>
      <button className="mini" onClick={() => api(`/hr/base/co/${r.id}/verify`, { method: 'POST' }).then(upd, e => setErr(e.message))}>✓ Подтвердить</button>
      <button className="ghost mini" onClick={() => confirm(`Убрать «${r.name}» из каталога?`) && api(`/hr/base/co/${r.id}/verify?ok=false`, { method: 'POST' }).then(() => drop(r.id), e => setErr(e.message))}>Убрать</button></div>}
    {r.photos?.length > 1 && <div className="tbphotos">{r.photos.map(u => <img key={u} src={u} alt="" loading="lazy" />)}</div>}
    {open && <div className="tbmore">
      {co && r.price && <p className="tbline"><span>Цена</span><b>{r.price}</b></p>}
      {r.age && <p className="tbline"><span>Возраст</span><b>{r.age}</b></p>}
      {r.last_contact && <p className="tbline"><span>Последний контакт</span><b>{r.last_contact}</b></p>}
      {r.phone && <p className="tbline"><span>Телефон</span><b>{fmt(r.phone)}</b></p>}
      {r.comment ? <p className="tbcomment">{r.comment}</p> : <p className="muted small">Комментария в базе нет.</p>}
      {r.portfolio && /^https?:/.test(r.portfolio) && <a className="tblink" href={r.portfolio} target="_blank" rel="noreferrer">{co ? 'Сайт / ссылка' : 'Портфолио'} ↗</a>}
      {(r.phone || (head && !co)) && <div className="tbact">
        {head && !co && <DossierBtn q={{ talent: r.id }} />}
        {r.phone && <>        <a className="btn mini" href={`tel:+${p7(r.phone)}`}>Позвонить</a>
        <a className="btn ghost mini" href={`https://wa.me/${p7(r.phone)}`} target="_blank" rel="noreferrer">WhatsApp</a>
        <a className="btn ghost mini" href={`https://t.me/+${p7(r.phone)}`} target="_blank" rel="noreferrer">Telegram</a></>}</div>}
      {/* HEAD 28.11 «многие уже выходили — пригласим через «Пригласить сразу»?»: данные из базы, выбрать только роль */}
      {head && !co && Invite && !r.person_id && r.phone && r.status !== 'Уволен' && (inv ? <Invite start={{ name: r.name, phone: r.phone, city: r.city || '', dir: DIRK[r.sheet] || 'art' }}
        done={() => { setInv(false); reload() }} /> :
        <button className="mini tbinvbtn" onClick={() => setInv(true)}>{r.candidate_id ? 'Пригласить ещё раз' : 'Пригласить сразу'}</button>)}
      {head && !co && <div className="tbedit">
        <span className="kick">Статус{r.head_status ? ' · решение HEAD' : r.sheet_status && r.sheet_status !== r.status ? ` · в таблице «${r.sheet_status}»` : ''}</span>
        <div className="tbchips tbstset">{[['team', 'В команде'], ['past', 'Работал раньше'], ['fired', 'Уволен']].map(([k, v]) =>
          <button key={k} className={r.head_status === k ? 'on' : ''} onClick={() => k === 'fired' ? setFire(fire === null ? (r.head_status === 'fired' ? r.head_status_note || '' : '') : null) : setSt(r.head_status === k ? '' : k)}>{v}</button>)}
          {r.head_status && <button className="tbclear" onClick={() => setSt('')}>как в таблице</button>}</div>
        {fire !== null && <><textarea rows={2} placeholder="Причина: за что уволен — увидишь в Базе, звать не будем" value={fire} onChange={e => setFire(e.target.value)} />
          <button className="mini" disabled={fire.trim().length < 3} onClick={() => setSt('fired', fire)}>Уволен</button></>}
      </div>}
      {head && !co && <div className="tbedit">
        <span className="kick">Оценка{r.rating ? ` · сейчас ${SRC[r.rating_src]}` : ''}</span>
        <div className="tbpick">{[1, 2, 3, 4, 5].map(i => <button key={i} className={r.rating >= i ? 'on' : ''} onClick={() => save({ rating: i })}>★</button>)}
          {r.rating ? <button className="tbclear" onClick={() => save({ rating: 0 })}>снять</button> : null}</div>
        <span className="kick">Надёжность{r.reliable_src === 'head' ? ' · решение HEAD' : r.reliable_src === 'facts' ? ' · по фактам' : r.reliable_src === 'comment' ? ' · по комментарию' : ''}</span>
        <div className="tbchips">{[['ok', 'Надёжный'], ['risk', 'Ненадёжный'], ['', 'По фактам']].map(([k, v]) =>
          <button key={k || 'none'} className={(k ? r.reliable_src === 'head' && r.reliable === k : r.reliable_src !== 'head') ? 'on' : ''} onClick={() => save({ reliable: k })}>{v}</button>)}</div>
        {r.reliable_why && r.reliable_src !== 'head' && <p className="small muted">Почему: {r.reliable_why}</p>}
        <p className="muted small">Ручная оценка HEAD главнее комментария: перенос из таблицы её не меняет.</p>
      </div>}
      {co && <CoRate r={r} meta={meta} upd={upd} />}
      {err && <p className="hrerr">{err}</p>}
    </div>}
  </div>
}

// Оценка подрядчику от команды (HEAD 28.11 «ребятам ставить оценки»): звёзды, проект, отзыв; рейтинг — среднее, видно кто и по какому проекту.
function CoRate({ r, meta, upd }) {
  const [list, setList] = useState(null)
  const [v, setV] = useState({ stars: 0, comment: '', object_id: '' })
  const [err, setErr] = useState(''), [ok, setOk] = useState('')
  const load = () => api(`/hr/base/${r.id}/reviews`).then(x => setList(x.items), () => setList([]))
  useEffect(() => { load() }, [r.id])
  const need = v.stars && v.stars <= 2 && v.comment.trim().length < 10
  const save = () => { setErr(''); api(`/hr/base/${r.id}/rate`, { method: 'POST', body: { stars: v.stars, comment: v.comment, object_id: v.object_id ? +v.object_id : null } })
    .then(x => { upd(x); setV({ stars: 0, comment: '', object_id: '' }); setOk('Спасибо, оценка учтена.'); load() }, e => setErr(e.message)) }
  return <div className="tbedit tbco">
    <span className="kick">Отзывы команды{list?.length ? ` · ${list.length}` : ''}</span>
    {list === null ? <p className="small muted">…</p> : !list.length ? <p className="small muted">Пока никто не оценил — будь первым.</p> :
      <div className="tbrevs">{list.map((x, i) => <div key={i} className="tbrev"><div className="tbrevh"><Stars n={x.stars} /><b>{x.who || '—'}</b>
        <span className="muted small">{new Date(x.at).toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })}</span></div>
        {x.object && <span className="small muted">{x.object}</span>}{x.comment && <p>{x.comment}</p>}</div>)}</div>}
    <span className="kick">Твоя оценка</span>
    <div className="tbpick">{[1, 2, 3, 4, 5].map(i => <button key={i} aria-label={`${i} из 5`} className={v.stars >= i ? 'on' : ''} onClick={() => setV({ ...v, stars: i })}>★</button>)}</div>
    {v.stars > 0 && <>
      {meta?.objects?.length > 0 && <select value={v.object_id} onChange={e => setV({ ...v, object_id: e.target.value })}>
        <option value="">— по какому проекту —</option>{meta.objects.map(([id, t]) => <option key={id} value={id}>{String(t).startsWith(String(id)) ? t : `№ ${id} ${t}`}</option>)}</select>}
      <textarea rows={2} maxLength={500} placeholder={v.stars <= 2 ? 'Что было не так (обязательно)' : 'Как сработали: срок, качество, цена'} value={v.comment}
        onChange={e => setV({ ...v, comment: e.target.value })} />
      <button className="mini" disabled={need} onClick={save}>Сохранить оценку</button></>}
    {ok && <p className="small ok">{ok}</p>}{err && <p className="hrerr">{err}</p>}
  </div>
}

// Добавить подрядчика с телефона (HEAD 28.11 «заносить туда контакты, чтобы другие пользовались»): без цены, «Не проверен» до HEAD.
function AddCo({ meta, head, done }) {
  const [f, setF] = useState({ name: '', category: '', city: '', phone: '', service: '', link: '', comment: '' })
  const [err, setErr] = useState(''), [busy, setBusy] = useState(false)
  const s = k => e => setF({ ...f, [k]: e.target.value })
  const go = () => { setBusy(true); setErr(''); api('/hr/base/co', { method: 'POST', body: f }).then(done, e => setErr(e.message)).finally(() => setBusy(false)) }
  return <div className="tbadd">
    <label>Название или имя</label><input value={f.name} maxLength={120} placeholder="Леса Астана, Нуреке (трафареты)…" onChange={s('name')} />
    <label>Что делает</label><div className="tbchips tbcats">{(meta?.categories || []).map(c => <button key={c} className={f.category === c ? 'on' : ''} onClick={() => setF({ ...f, category: c })}>{c}</button>)}</div>
    <input value={f.service} maxLength={200} placeholder="Подробнее: аренда лесов, печать на баннере…" onChange={s('service')} />
    <div className="tbadd2"><div><label>Город</label><input value={f.city} maxLength={60} onChange={s('city')} /></div>
      <div><label>Телефон</label><input inputMode="tel" placeholder="8 777 123 45 67" value={f.phone} onChange={s('phone')} /></div></div>
    <label>Ссылка <i className="small muted">— 2ГИС, Instagram, сайт</i></label><input value={f.link} maxLength={300} onChange={s('link')} />
    <label>Комментарий</label><textarea rows={2} maxLength={600} placeholder="Как сработали, на что обратить внимание" value={f.comment} onChange={s('comment')} />
    {!head && <p className="small muted">Цену и договор ведёт HEAD. До проверки подрядчик будет с меткой «не проверен».</p>}
    {err && <p className="hrerr">{err}</p>}
    <button disabled={busy || f.name.trim().length < 2 || !f.category || !(f.phone.trim() || f.link.trim())} onClick={go}>{busy ? 'Сохраняю…' : 'Добавить в каталог'}</button>
  </div>
}

const GRP = { app: 'Сейчас в приложении', worked: 'Работали с нами', never: 'Не работали' }

// «Попросить заполнить анкету» (HEAD 28.11 «всем, кто без картинок портфолио и описания, заново пройти анкету»):
// чат WhatsApp / Telegram с готовым текстом, ссылка на анкету направления с подставленными именем и телефоном; отправил — отметка.
export const formUrl = (dir, src, r) => `${location.origin}/?job=${dir}&src=${src}` + (r ? `&n=${encodeURIComponent(r.name)}&ph=${r.phone}` : '')
function AskForm({ r, upd }) {
  const first = (r.name || '').replace(/\(.*?\)/g, '').trim().split(/\s+/)[0]
  const text = `Здравствуйте${first && !/без имени|не указано/i.test(r.name) ? ', ' + first : ''}! Это ARTGAME. Обновляем базу и зовём на объекты тех, у кого есть анкета с фото работ. ` +
    `Заполните, пожалуйста, — 5–7 минут: ${formUrl(DIRK[r.sheet] || 'art', 'base', r)}`
  const mark = () => api(`/hr/base/${r.id}/asked`, { method: 'POST' }).then(upd, () => {})
  return <div className="tbaskbox" onClick={e => e.stopPropagation()}>
    <a className="btn mini" href={`https://wa.me/${p7(r.phone)}?text=${encodeURIComponent(text)}`} target="_blank" rel="noreferrer" onClick={mark}>WhatsApp: попросить анкету</a>
    <a className="btn ghost mini" href={`https://t.me/+${p7(r.phone)}`} target="_blank" rel="noreferrer" onClick={() => { navigator.clipboard?.writeText(text).catch(() => {}); mark() }}>Telegram (текст скопирован)</a>
  </div>
}

const pct = (a, b) => b ? Math.round(a * 100 / b) : 0

export function HireStats() {
  const [s, setS] = useState(null)
  const [days, setDays] = useState(90)
  useEffect(() => { setS(null); api('/hr/base/stats?days=' + days).then(setS, e => setS({ err: e.message })) }, [days])
  if (!s) return <div className="card muted">Считаю…</div>
  if (s.err) return <div className="card hrerr">{s.err}</div>
  const t = s.total
  const steps = [['Анкеты', t.forms], ['Связались', t.talked], ['Пробная', t.trial], ['Приняты', t.hired]]
  const maxw = Math.max(1, ...s.weeks.map(w => w.n))
  const Table = ({ rows, names, title }) => <div className="card tbtable">
    <h3>{title}</h3>
    {!rows.length && <p className="muted small">Пока пусто.</p>}
    {rows.map(x => <div key={x.k} className="tbtr">
      <span className="tbtk">{names[x.k] || x.k}</span>
      <span className="tbbar"><i style={{ width: `${pct(x.forms, t.forms)}%` }} /><i className="h" style={{ width: `${pct(x.hired, t.forms)}%` }} /></span>
      <span className="tbtn"><b>{x.forms}</b> → {x.trial} → <b className="okc">{x.hired}</b></span>
    </div>)}
    <p className="muted small">анкеты → пробная → приняты (с гостями)</p>
  </div>
  return <div className="tb">
    <div className="card tbhead">
      <div className="tbtop"><h2>Цифры найма</h2>
        <div className="tbchips">{[[30, '30 дн.'], [90, '90 дн.'], [365, 'Год']].map(([k, v]) =>
          <button key={k} className={days === k ? 'on' : ''} onClick={() => setDays(k)}>{v}</button>)}</div></div>
      <div className="tbfunnel">{steps.map(([k, v], i) => <div key={k} className="tbstep">
        <span className="muted small">{k}</span><b>{v}</b>
        {i > 0 && <em>{pct(v, steps[i - 1][1])}% от «{steps[i - 1][0]}»</em>}</div>)}</div>
    </div>
    <div className="tbcols">
      <Table rows={s.sources} names={SRCN} title="Откуда пришли" />
      <Table rows={s.dirs} names={DIRN} title="По направлениям" />
      <div className="card tbtable">
        <h3>Анкет по неделям</h3>
        <div className="tbweeks">{s.weeks.map(w => <div key={w.w} className="tbwk" title={`${w.n}`}>
          <i style={{ height: `${Math.max(6, w.n * 100 / maxw)}%` }} /><b>{w.n}</b><span>{w.w.slice(8, 10)}.{w.w.slice(5, 7)}</span></div>)}
          {!s.weeks.length && <p className="muted small">За 8 недель анкет не было.</p>}</div>
      </div>
      <div className="card tbtable">
        <h3>База</h3>
        <div className="tbfunnel small4">
          <div className="tbstep"><span className="muted small">Людей</span><b>{s.base.people}</b></div>
          <div className="tbstep"><span className="muted small">★ 4 и выше</span><b className="okc">{s.base.strong}</b></div>
          <div className="tbstep"><span className="muted small">Ненадёжных</span><b className="hotc">{s.base.risk}</b></div>
          <div className="tbstep"><span className="muted small">Подрядчиков</span><b>{s.base.contractors}</b></div>
        </div>
      </div>
    </div>
  </div>
}
