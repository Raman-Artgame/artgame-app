import React, { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { Skeleton, bxLink, usePortal } from './crm.jsx'
import { StepLines } from './steplines.jsx'

// «Ответ клиенту» (HEAD 30.11 «при написании или открытии он открывал эту сделку и было уже сразу сообщение»).
// Кнопки «Сегодня» открывают карточку с этим блоком сверху: что написал клиент и готовый ответ по скрипту от имени МОП.
// МОП правит и жмёт «Отправить клиенту» (уходит через открытую линию Битрикса, «да» HEAD 30.11) или копирует в чат Битрикса.
// Само ничего не отправляется.
let intent = ''
export const wantReply = (entity, id) => { intent = entity + ':' + id }
export const takeReply = (entity, id) => { const ok = intent === entity + ':' + id; if (ok) intent = ''; return ok }
const CH = { whatsapp: 'WhatsApp', instagram: 'Instagram' }
const hm = s => s ? new Date(s).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''

// scripts = {codes, algoStep, ctx}: реплики шага под ответом (RU/KZ), «В ответ» — в поле; focus — прокрутить к блоку (из «Сегодня» / «Что ответить»).
export function ReplyBox({ entity, id, onClose, onLose, scripts, focus, title = 'Что ответить' }) {
  const portal = usePortal()
  const [r, setR] = useState(null)
  const [err, setErr] = useState('')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState('')
  const box = useRef(null)
  // Ануар 01.12 «занимает много места… сделать в виде кнопки»: в карточке свёрнуто кнопкой, раскрывается по нажатию;
  // «Что ответить» из шапки/шагов (focus) и окно с «Скрыть» открываются сразу
  const [open, setOpen] = useState(!!focus || !!onClose)
  const load = fresh => api(`/bx/reply/${entity}/${id}${fresh ? '?fresh=1' : ''}`).then(x => { setR(x); setText(x.text || '') }, e => setErr(e.message))
  useEffect(() => { load(false) }, [entity, id])
  useEffect(() => { if (focus) { setOpen(true); box.current?.scrollIntoView({ block: 'start' }) } }, [focus])
  const link = bxLink(portal, entity, id)
  const copyOpen = () => {
    const go = () => { if (link) window.open(link, '_blank', 'noreferrer') }
    if (navigator.clipboard && text) navigator.clipboard.writeText(text).then(() => { setDone('Текст скопирован — вставьте в чат Битрикса.'); go() }, go)
    else go()
  }
  const send = () => { setBusy(true); setErr('')
    api(`/bx/reply/${entity}/${id}/send`, { method: 'POST', body: { text } })
      .then(() => setDone(`Отправлено клиенту${r?.channel ? ' в ' + CH[r.channel] : ''}. Переписка — в Битриксе.`), e => setErr(e.message))
      .finally(() => setBusy(false)) }
  const wait = r?.waiting_min > 0 ? (r.waiting_min < 60 ? r.waiting_min + ' мин' : Math.floor(r.waiting_min / 60) + ' ч') : ''
  if (!open) return <div className="replyfold" ref={box}>
    <button className="ghost replytoggle" onClick={() => setOpen(true)}>💬 {title}{wait ? <span className="small why"> · клиент ждёт {wait}</span> : null}<span className="muted">▾</span></button></div>
  return <div className="card replybox" ref={box}>
    <div className="head"><h3>{title}{r?.channel ? <span className="muted small"> · {CH[r.channel] || r.channel}</span> : null}</h3>
      <button className="ghost mini" onClick={onClose || (() => setOpen(false))}>{onClose ? 'Скрыть' : 'Свернуть'}</button></div>
    {!r && !err && <Skeleton n={2} />}
    {r && <>
      {r.waiting_min > 0 && <p className="small why">Клиент ждёт ответа {r.waiting_min < 60 ? r.waiting_min + ' мин' : Math.floor(r.waiting_min / 60) + ' ч'}</p>}
      {r.last.length > 0 ? <div className="rlast">{r.last.map((m, i) => <div key={i} className={'rmsg ' + m.who}>
        <span className="small muted">{m.who === 'client' ? 'Клиент' : m.who === 'bot' ? 'Бот' : 'Вы'} · {hm(m.at)}</span>{m.text && <div>{m.text}</div>}
        {(m.audio || []).map(u => <audio key={u} className="raudio" controls preload="none" src={u} />)}
        {m.audio?.length > 0 && !m.text && <div className="small muted">🎙 голосовое · текст появится через пару минут</div>}</div>)}</div>
        : <p className="small muted">{r.chat ? 'В переписке пока пусто.' : entity === 'deal' ? 'Переписки в WhatsApp или Instagram нет — позвоните клиенту или возьмите готовую реплику своего шага.'
          : 'Переписки в WhatsApp или Instagram нет — текст для первого сообщения или звонка.'}</p>}
      {!(r.chat || entity === 'lead') && link && <div className="dealbtns"><a className="btn ghost mini" href={link} target="_blank" rel="noreferrer">Открыть переписку в Битриксе</a></div>}
      {r.label && <p className="small"><span className="tag">{r.label}</span></p>}
      {!r.text && (r.next || r.handover) ? <p className="small hint">{r.next || 'Тут решаете вы: скидка, договор, оплата или большой объект — готового текста нет.'}</p>
        : r.next && <p className="small muted">💡 {r.next}</p>}
      {r.lose && onLose && !done && <div className="losehint"><button className="ghost mini" onClick={() => onLose(r.reason, r.said)}>Закрыть неуспешно</button>
        {!r.reason && <span className="small muted">причину выберете в окне</span>}</div>}
      {done ? <p className="small ok">{done}</p> : (r.chat || entity === 'lead') && <>
        <textarea rows={5} value={text} onChange={e => setText(e.target.value)} placeholder="Сообщение клиенту" />
        <p className="small muted">{r.source === 'context' || r.source === 'ai' ? 'Черновик по смыслу переписки' : 'Готовый текст по скрипту'} — поправьте под клиента. Уйдёт только после нажатия.</p>
        <div className="dealbtns">
          {r.can_send && <button disabled={busy || !text.trim()} onClick={send}>{busy ? 'Отправляю…' : 'Отправить клиенту'}</button>}
          <button className={r.can_send ? 'ghost' : ''} disabled={!text.trim() && !link} onClick={copyOpen}>Скопировать и открыть чат</button>
          <button className="ghost mini" onClick={() => { setR(null); load(true) }}>Другой вариант</button>
        </div></>}
    </>}
    {err && <p className="small" style={{ color: 'var(--hot)' }}>{err}</p>}
    {scripts && <StepLines {...scripts} onPick={r && (r.chat || entity === 'lead') && !done ? t => setText(t) : null} />}
  </div>
}
