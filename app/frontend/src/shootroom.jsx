// Съёмка в одном месте (HEAD 22.12): дата — Куратор ГИП, ТЗ и сценарии — HEAD, и переписка по съёмке. Без WhatsApp.
import React, { useEffect, useState } from 'react'
import { api } from './api.js'

const SST = { pending: ['у HEAD', 'warn'], approved: ['утверждено', 'ok'], work: ['утверждено', 'ok'], done: ['снято', 'ok'], rejected: ['вернул', 'hot'], new: ['черновик', ''], dropped: ['отложено', ''] }
const dm = d => String(d).slice(0, 10).split('-').reverse().slice(0, 2).join('.')
const hm = t => new Date(t).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const okUrl = u => /^https:\/\/\S+$/.test(u.trim())

// Поля «ТЗ и сценарии» — при «Предложить съёмку» и при добавлении к уже предложенной
export function ScenFields({ v, set }) {
  const sc = v.scenarios
  const put = (i, k, x) => set({ ...v, scenarios: sc.map((s, j) => j === i ? { ...s, [k]: x } : s) })
  return <div className="scenf">
    <label className="muted small">ТЗ и сценарии — на утверждение HEAD</label>
    <input placeholder="Ссылка на ТЗ (Google Doc)" inputMode="url" value={v.doc_url} onChange={e => set({ ...v, doc_url: e.target.value })} />
    {sc.map((s, i) => <div key={i} className="scenone">
      <div className="pair"><input placeholder={`Сценарий ${i + 1}: название`} value={s.title} onChange={e => put(i, 'title', e.target.value)} />
        <button className="ghost mini" aria-label="Убрать сценарий" onClick={() => set({ ...v, scenarios: sc.filter((_, j) => j !== i) })}>✕</button></div>
      <textarea rows={3} placeholder="Кадры, текст, кто в кадре (можно пусто, если всё в ТЗ)" value={s.text} onChange={e => put(i, 'text', e.target.value)} />
    </div>)}
    {sc.length < 5 && <button className="ghost mini" onClick={() => set({ ...v, scenarios: [...sc, { title: '', text: '' }] })}>+ Сценарий</button>}
  </div>
}
export const scenBody = v => {
  if (v.doc_url.trim() && !okUrl(v.doc_url)) throw new Error('Ссылка на ТЗ должна начинаться с https://')
  if (v.scenarios.some(s => !s.title.trim())) throw new Error('Назови каждый сценарий или убери пустой.')
  return { doc_url: v.doc_url.trim() || null, scenarios: v.scenarios.map(s => ({ title: s.title.trim(), text: s.text.trim() || null })) }
}

// Ссылка из мини-приложения Telegram: openLink, обычная там может не открыться (Зарина 22.12)
const openLink = u => { const t = window.Telegram?.WebApp; if (t?.openLink && t.initData) t.openLink(u); else window.open(u, '_blank', 'noopener') }

export function ShootRoom({ id, onChanged }) {
  const [d, setD] = useState(null)
  const [txt, setTxt] = useState('')
  const [msg, setMsg] = useState('')
  const [add, setAdd] = useState(null)
  const [ed, setEd] = useState({})       // правка возвращённого сценария
  const [note, setNote] = useState({})   // HEAD: что поправить
  const load = () => api(`/shoots/${id}/room`).then(setD, e => setMsg(e.message))
  useEffect(() => { load() }, [id])
  if (!d) return msg ? <p className="small why">{msg}</p> : <p className="small muted">Загрузка…</p>
  const s = d.shoot, fail = e => setMsg(e.message)
  const done = r => { setD(r || d); setMsg(''); onChanged && onChanged() }
  const say = () => txt.trim() && api(`/shoots/${id}/msgs`, { method: 'POST', body: { text: txt } }).then(r => { setTxt(''); done(r) }, fail)
  const review = (x, approve) => api(`/mkt/ideas/${x.id}/review`, { method: 'POST', body: { approve, note: note[x.id] || null } })
    .then(() => { setNote({}); load(); window.dispatchEvent(new Event('artgame:pulse')); onChanged && onChanged() }, fail)
  const resend = x => api(`/mkt/ideas/${x.id}`, { method: 'POST', body: { title: x.title, text: ed[x.id], kind: 'reels', object_id: s.object_id, doc_url: x.doc_url || null } })
    .then(() => api(`/mkt/ideas/${x.id}/submit`, { method: 'POST' })).then(() => { setEd({}); load() }, fail)
  const assign = pid => api(`/shoots/${id}/assign`, { method: 'POST', body: pid ? { person_id: pid } : {} }).then(done, fail)
  const addGo = () => { let b; try { b = scenBody(add) } catch (e) { return setMsg(e.message) }
    api(`/shoots/${id}/scenarios`, { method: 'POST', body: b }).then(r => { setAdd(null); done(r) }, fail) }
  const gipSt = s.status === 'proposed' ? (s.alt_date ? `ГИП предлагает ${dm(s.alt_date)}${s.alt_note ? ': ' + s.alt_note : ''}` : 'ждёт ГИП') : s.status === 'done' ? 'снято' : s.status === 'cancelled' ? 'отменена' : 'дата подтверждена'
  return <div className="shroom">
    <div className="small"><b>Дата:</b> {dm(s.shoot_date)}{s.at_time ? ' · ' + s.at_time : ''} · <span className={s.status === 'proposed' ? 'why' : 'okc'}>{gipSt}</span>{d.gip ? ` · ГИП ${d.gip}` : s.object_id ? ' · ГИП нет — подтверждает HEAD' : ''}</div>
    {s.wish && <div className="small"><b>Агентство хочет снять:</b> {s.wish}</div>}
    {(s.shooter_id || d.can_assign) && <div className="small"><b>Снимается:</b> {s.shooter_id
      ? <span className={s.shooter_answer === 'yes' ? 'okc' : 'why'}>{d.shooter}{s.shooter_answer === 'yes' ? ' ✅' : s.shooter_answer === 'no' ? ' — не сможет' + (s.shooter_note ? ': ' + s.shooter_note : '') : ' — ждём ответ в боте'}</span>
      : <span className="why">куратор ГИП ещё не решил</span>}</div>}
    {d.can_assign && <div className="pair"><select aria-label="Назначить на съёмку" value="" onChange={e => e.target.value && assign(+e.target.value)}>
      <option value="">{s.shooter_id ? 'Другого…' : 'Кого?'}</option>
      {d.crew.filter(c => c.id !== s.shooter_id).map(c => <option key={c.id} value={c.id}>{c.full_name}{c.id === d.me ? ' (я)' : ''}</option>)}</select>
      {s.shooter_id !== d.me && <button className="mini" onClick={() => assign(null)}>Снимаюсь сам</button>}</div>}
    {d.acks?.who.length > 0 && <div className="small"><b>Исполнители:</b> {d.acks.ready
      ? <span className="okc">✅ Принято — можно выезжать</span>
      : <span className="why">⏳ Ожидаем подтверждения: {d.acks.who.filter(w => !w.ok).map(w => w.name + (w.stale ? ' (ТЗ или дата изменились после его «Принято»)' : '')).join(', ')}</span>}</div>}
    {d.can_ack && !d.acks.who.find(w => w.id === d.me)?.ok && <button onClick={() => api(`/shoots/${id}/ack`, { method: 'POST' }).then(done, fail)}>👌 Принято: ТЗ прочитал, всё согласовано</button>}
    {s.doc_url && <a className="small" href={s.doc_url} onClick={e => { e.preventDefault(); openLink(s.doc_url) }}>📄 Открыть ТЗ ↗</a>}
    <div className="shscen">{d.scenarios.map(x => <div key={x.id} className="shsc">
      <div className="mktadh"><b>{x.title}</b><span className={'badge ' + (SST[x.status]?.[1] || '')}>{SST[x.status]?.[0] || x.status}</span></div>
      {x.text && <p className="small mktclip">{x.text}</p>}
      {x.doc_url && x.doc_url !== s.doc_url && <a className="small" href={x.doc_url} onClick={e => { e.preventDefault(); openLink(x.doc_url) }}>📄 Открыть ТЗ ↗</a>}
      {x.status === 'rejected' && x.review_note && <p className="small why">{x.reviewer || 'HEAD'}: {x.review_note}</p>}
      {d.head && x.status === 'pending' && (note[x.id] === undefined
        ? <div className="seg"><button onClick={() => review(x, true)}>Утверждаю</button><button className="ghost" onClick={() => setNote({ ...note, [x.id]: '' })}>Вернуть с правкой</button></div>
        : <><textarea rows={2} placeholder="Что поправить" value={note[x.id]} onChange={e => setNote({ ...note, [x.id]: e.target.value })} />
          <div className="seg"><button disabled={!note[x.id].trim()} onClick={() => review(x, false)}>Вернуть</button><button className="ghost" onClick={() => setNote({})}>Отмена</button></div></>)}
      {d.can_edit && !d.head && x.status === 'rejected' && (ed[x.id] === undefined
        ? <button className="ghost mini" onClick={() => setEd({ [x.id]: x.text || '' })}>Поправить и отправить снова</button>
        : <><textarea rows={4} value={ed[x.id]} onChange={e => setEd({ [x.id]: e.target.value })} /><button className="mini" onClick={() => resend(x)}>Отправить HEAD</button></>)}
    </div>)}</div>
    {d.can_edit && (add ? <><ScenFields v={add} set={setAdd} /><div className="seg"><button onClick={addGo}>Отправить HEAD</button><button className="ghost" onClick={() => setAdd(null)}>Отмена</button></div></>
      : <button className="ghost mini" onClick={() => setAdd({ doc_url: s.doc_url ? '' : '', scenarios: [{ title: '', text: '' }] })}>+ Сценарий или ТЗ</button>)}
    <div className="shchat"><b className="small">Переписка по съёмке</b>
      {!d.msgs.length && <p className="small muted">Пока пусто. Здесь договариваются агентство, ГИП и HEAD — каждому приходит сообщение в бот.</p>}
      {d.msgs.map(m => <div key={m.id} className={'shmsg' + (m.person_id === d.me ? ' me' : '')}><span className="small muted">{m.who} · {hm(m.created_at)}</span><div>{m.text}</div></div>)}
      <div className="pair"><input placeholder="Написать по съёмке" value={txt} onChange={e => setTxt(e.target.value)} onKeyDown={e => e.key === 'Enter' && say()} />
        <button className="mini" disabled={!txt.trim()} onClick={say}>Отправить</button></div></div>
    {msg && <p className="small why">{msg}</p>}
  </div>
}
