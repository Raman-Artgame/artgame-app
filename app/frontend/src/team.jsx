import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import './team.css'
import { DossierBtn } from './dossier.jsx'

// «Команда» (HEAD 08.12, «да» на план): селфи у каждого, карточка сотрудника на весь экран, колесо баланса —
// кураторы и HEAD (среднее) против «сам о себе» (раз в месяц). 12 пунктов — те же, что на пробной (hrtrial.WHEEL), 1–10.
const d2 = iso => iso ? new Date(iso).toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit', year: '2-digit' }) : ''
const p7 = ph => { const d = String(ph || '').replace(/\D/g, ''); return d.length === 11 ? '7' + d.slice(1) : d.length === 10 ? '7' + d : '' }
const first = n => (n || '?').trim().split(/\s+/)[0]

export function Avatar({ p, size = 56, ring }) {
  const n = (p.full_name || p.name || '?').trim()
  return <span className={'tmava' + (ring ? ' r-' + ring : '')} style={{ width: size, height: size, fontSize: Math.round(size * .38) }}>
    {p.photo_url ? <img src={p.photo_url} alt="" loading="lazy" /> : n[0]?.toUpperCase()}</span>
}

// ---------- селфи ----------
// Ужимаем на телефоне до 640 px JPEG: серверу — до ~100 КБ, а не 5 МБ с камеры
const shrink = file => new Promise((ok, no) => {
  const img = new Image(), url = URL.createObjectURL(file)
  img.onload = () => {
    const k = Math.min(1, 640 / Math.max(img.width, img.height)), c = document.createElement('canvas')
    c.width = Math.round(img.width * k); c.height = Math.round(img.height * k)
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height)
    URL.revokeObjectURL(url); ok(c.toDataURL('image/jpeg', .86))
  }
  img.onerror = () => { URL.revokeObjectURL(url); no(new Error('Не получилось открыть фото — попробуй другое')) }
  img.src = url
})

export function SelfieAsk({ me, onDone, inline }) {
  const [pic, setPic] = useState(me.photo_url || '')
  const [busy, setBusy] = useState(false), [err, setErr] = useState('')
  const pick = async e => {
    const f = e.target.files?.[0]; e.target.value = ''
    if (!f) return
    setErr(''); setBusy(true)
    try { const data = await shrink(f); setPic(data); const r = await api('/me/photo', { method: 'POST', body: { data } }); setPic(r.photo_url); onDone?.(r) }
    catch (x) { setErr(x.message) } finally { setBusy(false) }
  }
  const later = () => api('/me/photo/later', { method: 'POST' }).finally(() => onDone?.(null))
  const body = <>
    {!inline && <span className="tmkick">ARTGAME · КОМАНДА</span>}
    <h1>{inline ? 'Моё фото' : 'Добавь своё фото'}</h1>
    <p className="muted">Оно появится в «Команде»: ребята будут знать тебя в лицо, а куратор — кого ждать на объекте.</p>
    <span className="tmselfie">{pic ? <img src={pic} alt="" /> : <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 8h3l2-3h6l2 3h3v11H4z" /><circle cx="12" cy="13" r="3.5" /></svg>}</span>
    {!pic && <p className="small tmtips">Лицо крупно, без очков и маски · днём у окна · можно в форме ARTGAME</p>}
    {err && <p className="small why">{err}</p>}
    <label className={'btn tmbtn' + (busy ? ' off' : '')}>{busy ? 'Сохраняю…' : pic ? 'Переснять' : 'Сделать селфи'}
      <input type="file" accept="image/*" capture="user" hidden disabled={busy} onChange={pick} /></label>
    <label className={'btn ghost tmbtn' + (busy ? ' off' : '')}>Выбрать из галереи<input type="file" accept="image/*" hidden disabled={busy} onChange={pick} /></label>
    {inline ? <button className="ghost" onClick={() => onDone?.(null)}>Закрыть</button> : (pic ? <button className="ghost" onClick={() => onDone?.(null)}>Готово</button> : me.photo_must ? <p className="small muted">С 13 декабря фото обязательно: без него приложение дальше не откроется.</p> : <button className="ghost tmlater" onClick={later}>Позже — напомню завтра</button>)}
  </>
  return inline ? <div className="card tmself in">{body}</div> : <div className="wrap"><div className="card tmself">{body}</div></div>
}

// В «Кабинете»: своё фото и «Сменить»
export function SelfieCard({ me, onMe }) {
  const [edit, setEdit] = useState(false)
  if (me._view_as) return null
  if (edit) return <SelfieAsk me={me} inline onDone={r => { setEdit(false); r && api('/me').then(m => onMe?.(m), () => {}) }} />
  return <div className="card tmselfrow"><Avatar p={me} size={48} /><div><h3>Моё фото</h3>
    <p className="small muted">{me.photo_url ? 'Так тебя видят в «Команде»' : 'Фото ещё нет — добавь селфи'}</p></div>
    <button className="ghost mini" onClick={() => setEdit(true)}>{me.photo_url ? 'Сменить' : 'Добавить'}</button></div>
}

// ---------- колесо ----------
export function WheelChart({ w, size = 320 }) {
  if (!w) return null
  const ax = w.axes, n = ax.length, c = size / 2, R = size / 2 - 64, max = w.max || 10
  const pt = (i, v) => { const a = -Math.PI / 2 + (2 * Math.PI * i) / n, r = R * (v / max); return [c + r * Math.cos(a), c + r * Math.sin(a)] }
  const poly = k => ax.map((a, i) => pt(i, a[k] || 0).join(',')).join(' ')
  const hasSelf = ax.some(a => a.self != null), hasCur = ax.some(a => a.cur != null)
  return <svg className="tmwheel" viewBox={`-54 -8 ${size + 108} ${size + 16}`} role="img" aria-label="Колесо баланса">
    {[.2, .4, .6, .8, 1].map(l => <polygon key={l} points={ax.map((_, i) => pt(i, l * max).join(',')).join(' ')} className={'g' + (l === 1 ? ' o' : '')} />)}
    {ax.map((_, i) => { const [x, y] = pt(i, max); return <line key={i} x1={c} y1={c} x2={x} y2={y} className="s" /> })}
    {hasSelf && <polygon points={poly('self')} className="me" />}
    {hasCur && <polygon points={poly('cur')} className="cu" />}
    {ax.map((a, i) => { const ang = -Math.PI / 2 + (2 * Math.PI * i) / n, x = c + (R + 12) * Math.cos(ang), y = c + (R + 12) * Math.sin(ang)
      const anchor = Math.abs(Math.cos(ang)) < .2 ? 'middle' : Math.cos(ang) > 0 ? 'start' : 'end', v = a.cur ?? a.self
      return <text key={a.k} x={x} y={y + (Math.sin(ang) > .5 ? 12 : Math.sin(ang) < -.5 ? -4 : 4)} textAnchor={anchor} className="t">
        <tspan>{a.t}</tspan><tspan dx="4" className={'v' + (v != null && v <= max * .5 ? ' lo' : '')}>{v ?? '—'}</tspan></text> })}
  </svg>
}

export function WheelLegend({ w }) {
  if (!w) return null
  return <><div className="tmleg"><span><i className="cu" />кураторы и HEAD · {w.n}</span><span><i className="me" />сам о себе{w.self_at ? ` · ${d2(w.self_at)}` : ''}</span></div>
    <p className="small tmsum">{w.best.length > 0 && <>Сильное: <b className="ok">{w.best.join(', ')}</b>. </>}
      {w.weak.length > 0 && <>Подтянуть: <b className="why">{w.weak.join(', ')}</b>. </>}
      {w.gap.length > 0 && <span className="muted">Расходится с самооценкой на 2 и больше — повод поговорить: {w.gap.join(', ')}.</span>}</p></>
}

// Ползунки 1–10 (HEAD 08.12 «полный фидбэк с ползунками, которые показывают компетентность»)
export function WheelSliders({ items, value, set, max = 10 }) {
  return <div className="tmsliders">{items.map(([k, t, hint]) => { const v = value[k]
    return <label key={k} className={'tmsl' + (v ? ' on' : '')}><span className="tmslh"><b>{t}</b><em className={v && v <= max / 2 ? 'lo' : ''}>{v || '—'}</em></span>
      <span className="small muted">{hint}</span>
      <input type="range" min="1" max={max} step="1" value={v || Math.ceil(max / 2)} onChange={e => set({ ...value, [k]: +e.target.value })}
        onClick={e => !v && set({ ...value, [k]: +e.target.value })} aria-label={t} /></label> })}</div>
}

export function WheelForm({ personId, self, url, items, done, cancel, minNote = 30 }) {
  const [it, setIt] = useState(items || null)
  const [v, setV] = useState({}), [note, setNote] = useState(''), [err, setErr] = useState(''), [busy, setBusy] = useState(false)
  useEffect(() => { if (!it) api('/team/wheel/my').then(x => setIt(x.items), e => setErr(e.message)) }, [])
  if (!it) return <p className="small muted">{err || '…'}</p>
  const left = it.filter(([k]) => !v[k]).length, need = self ? 0 : minNote
  const save = () => { setBusy(true); setErr('')
    api(url || '/team/wheel', { method: 'POST', body: url ? { marks: v, note } : { person_id: personId, marks: v, note } })
      .then(r => done?.(r), e => setErr(e.message)).finally(() => setBusy(false)) }
  return <div className="tmform">
    <WheelSliders items={it} value={v} set={setV} />
    <textarea rows={4} value={note} onChange={e => setNote(e.target.value)}
      placeholder={self ? 'Что получается, что хочешь подтянуть (по желанию)' : 'Подробно: что хорошо, что подтянуть, пример с объекта'} />
    {need > 0 && note.trim().length < need && <p className="small muted">Отзыв: ещё {need - note.trim().length} знаков</p>}
    {err && <p className="small why">{err}</p>}
    <div className="row0"><button disabled={busy || left > 0 || note.trim().length < need} onClick={save}>{busy ? 'Сохраняю…' : left ? `Осталось пунктов: ${left}` : 'Сохранить оценку'}</button>
      {cancel && <button className="ghost" onClick={cancel}>Отмена</button>}</div>
  </div>
}

// «Моё колесо» в «Кабинете»: раз в месяц оценить себя и увидеть, как видят кураторы
export function MyWheel({ me }) {
  const [d, setD] = useState(null), [open, setOpen] = useState(false)
  const load = () => api('/team/wheel/my').then(setD, () => setD(null))
  useEffect(() => { load() }, [])
  if (!d || me._view_as || me.role_code === 'head') return null
  return <div className="card tmmy">
    <div className="tmhead" onClick={() => setOpen(!open)}><div><h3>Моё колесо</h3>
      <p className="small muted">{d.due ? 'Оцени себя за этот месяц — 12 пунктов, пара минут' : d.wheel?.n ? `Как видят кураторы: оценок ${d.wheel.n}` : 'Самооценка за месяц есть ✓'}</p></div>
      {d.due ? <span className="tag st-rejected">ждёт</span> : <span className="muted">{open ? '▴' : '▾'}</span>}</div>
    {(open || d.due) && <>{d.wheel && <><WheelChart w={d.wheel} /><WheelLegend w={d.wheel} /></>}
      {d.due ? <WheelForm personId={me.id} self items={d.items} done={() => { setOpen(true); load() }} /> : null}</>}
  </div>
}

// ---------- карточка сотрудника на весь экран ----------
const RING = { head: 'gold', lead_artist: 'gold', artist_pro: 'gold', print_master: 'gold', lead_designer: 'gold' }
export function PersonCard({ p, ROLE, close, settings, path, openSettings, lead, contacts }) {
  const [d, setD] = useState(null), [err, setErr] = useState('')
  const [rate, setRate] = useState(false), [set, setSet] = useState(!!openSettings), [all, setAll] = useState(false)
  const [notes, setNotes] = useState([])
  const load = () => { api('/hr/dossier?person=' + p.id).then(setD, e => setErr(e.message)); api('/team/wheel/' + p.id).then(x => setNotes(x.notes || []), () => {}) }
  useEffect(() => { load() }, [p.id])
  useEffect(() => { const k = e => e.key === 'Escape' && close(); window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k) }, [])
  const w = d?.work, wh = d?.layers
  const role = [p.acting_role ? `${ROLE[p.role_code] || '—'} · и.о. ${ROLE[p.acting_role]}` : ROLE[p.role_code] || 'роль не назначена',
    p.role_next && `с ${d2(p.role_next.on)} — ${ROLE[p.role_next.role]}`,
    (p.extra_roles || [])[0] && `+ ${ROLE[p.extra_roles[0]]}`, p.city].filter(Boolean).join(' · ')
  const ph = p7(p.phone)
  const ev = d?.events || []
  return <div className="tmfull person tmcard">
    <div className="tmhero">
      <button className="tmback" onClick={close}>← Команда</button>
      <span className={'tmbig' + (RING[p.role_code] ? ' gold' : '')}>{p.photo_url ? <img src={p.photo_url} alt="" /> : (p.full_name || '?')[0]}</span>
      <h1>{p.full_name}</h1>{p.nickname && <p className="tmnick nick">{p.nickname}</p>}
      <p className="tmrole">{role}</p>
      <div className="tmtags">
        {p.can_gip && <i className="tag okt">куратор ГИП</i>}
        {p.guest_until && <i className="tag hrwarn">гость до {p.guest_until.slice(8, 10)}.{p.guest_until.slice(5, 7)}</i>}
        {!p.guest_until && p.newbie && <i className="tag okt">новичок</i>}
        {d?.reliable?.value === 'ok' && <i className="tag okt">надёжный</i>}{d?.reliable?.value === 'risk' && <i className="tag st-rejected">ненадёжный</i>}
        {p.since && <i className="tag">с нами с {d2(p.since)}</i>}
        {!p.photo_url && <i className="tag st-rejected">нет фото</i>}
        {p.onboard_left > 0 && <i className="tag st-rejected">не прошёл ознакомление</i>}
        {!p.profile_at && <i className="tag st-rejected">анкета не заполнена</i>}
        {p.name_issue && <i className="tag hrwarn">имя: {p.name_issue}</i>}
      </div>
    </div>
    <div className="tmbody">
      {contacts && <p className="tmphone">{ph ? <b>+{ph.replace(/^(\d)(\d{3})(\d{3})(\d{2})(\d{2})$/, '$1 $2 $3 $4 $5')}</b> : <span className="muted">Телефон не указан</span>}{p.tg_username && <span className="muted"> · @{p.tg_username}</span>}</p>}
      {ph && <div className="tmcall"><a className="btn" href={`tel:+${ph}`}>Позвонить</a>
        <a className="btn ghost" href={`https://wa.me/${ph}`} target="_blank" rel="noreferrer">WhatsApp</a>
        <a className="btn ghost" href={p.tg_username ? `https://t.me/${p.tg_username}` : `https://t.me/+${ph}`} target="_blank" rel="noreferrer">Telegram</a></div>}
      {!d ? <p className="muted">{err || 'Собираю карточку…'}</p> : <>
        <div className="tmtiles">
          <div><b>{w.shifts}</b><span>смен</span></div><div><b>{d.projects.length}</b><span>проектов</span></div>
          <div><b>{d.stars ?? '—'}</b><span>оценка</span></div><div><b>{w.hours || 0}</b><span>часов</span></div></div>
        {!lead && <div className="tmds"><DossierBtn q={{ person: p.id }} label="Досье: анкета, база, все оценки" /></div>}
        {w.last && <p className="small muted tmlast">Последняя смена {d2(w.last)}{w.wait ? ` · на проверке ${w.wait}` : ''}{w.rejected ? ` · отклонено ${w.rejected}` : ''}</p>}

        <section className="card tmsec">
          <div className="tmhead"><h3>Колесо баланса</h3><span className="small muted">{wh ? `оценок ${wh.n}` : 'пока нет оценок'}</span></div>
          {wh ? <><WheelChart w={wh} /><WheelLegend w={wh} /></> : <p className="small muted">После пробной, проектов и самооценки здесь появится карта: 12 пунктов от пунктуальности до навыков.</p>}
          {rate ? <WheelForm personId={p.id} done={() => { setRate(false); load() }} cancel={() => setRate(false)} />
            : <button className="ghost" onClick={() => setRate(true)}>Оценить сейчас</button>}
          {notes.length > 0 && <div className="tmnotes">{notes.map((n, i) => <p key={i}><b>{n.by || '—'}</b> <span className="muted small">{d2(n.at)}</span><br />{n.note}</p>)}</div>}
        </section>

        {path}

        {d.projects.length > 0 && <section className="card tmsec"><h3>Проекты</h3>
          {d.projects.slice(0, all ? 12 : 4).map(x => <p key={x.id} className="tmrow"><span>{d2(x.last)}</span><b>{x.title}</b><i>{x.shifts} см.{x.stars ? ` · ★ ${x.stars}` : ''}</i></p>)}</section>}

        {d.reviews.length > 0 && <section className="card tmsec"><h3>Что говорят кураторы</h3>
          {d.reviews.slice(0, all ? 8 : 3).map((r, i) => <div key={i} className="tmrev"><p><b>{'★'.repeat(r.stars || 0)}</b> <span className="small muted">{[r.by, r.title, d2(r.at)].filter(Boolean).join(' · ')}</span></p>
            {r.note && <p className="small">{r.note}</p>}</div>)}</section>}

        {ev.length > 0 && <section className="card tmsec"><h3>История</h3>
          <ol className="tmtime">{ev.slice(0, all ? 40 : 6).map((e, i) => <li key={i}><span>{d2(e.at)}</span><div><b>{e.text}</b>{e.by && <em> · {e.by}</em>}{e.note && <p className="small muted">{e.note}</p>}</div></li>)}</ol>
          {!all && ev.length > 6 && <button className="ghost mini" onClick={() => setAll(true)}>Показать всё</button>}</section>}
      </>}
      {settings && <section className="card tmsec tmset"><div className="tmhead" onClick={() => setSet(!set)}><div><h3>Настройки HEAD</h3>
        <p className="small muted">роль, вторая роль, ГИП, ставка, выдано, вход</p></div><span className="muted">{set ? '▴' : '▾'}</span></div>
        {set && settings}</section>}
    </div>
  </div>
}
