// «Пригласить» в «Команде» (HEAD 08.12: «ссылки для разных категорий, и чтобы было удобно»):
// выбрал, кого ищем, и откуда человек → готовый текст со ссылкой: WhatsApp / Telegram / скопировать.
// Знакомого — сразу в команду по имени и телефону (личная ссылка на бот создаётся в «Пригласить сразу»).
import React, { useState } from 'react'
import './invite.css'

// dir — анкета (/?job=…); text — первое сообщение человеку. Цифр нет: условия — в анкете из «Значений».
export const WHO = [
  ['support', 'Саппорт', 'art', 'Ищем саппортов — помогать художникам на объектах: подготовка стен, заливки, грунт. Опыт не обязателен, всему научим.'],
  ['art', 'Художник', 'art', 'Ищем художников по росписи стен на проекты по Казахстану.'],
  ['print', 'Печать', 'print', 'Ищем оператора и помощника настенной печати (принтер по стене).'],
  ['mop', 'Продажи', 'mop', 'Ищем менеджера по продажам: заявки, расчёт, КП, сделка.'],
  ['design', 'Дизайнер', 'design', 'Ищем дизайнера росписи: эскизы стен под клиента.'],
  ['video', 'Видеограф', 'video', 'Ищем видеографа: снимать наши объекты и процесс.'],
  ['co', 'Подрядчик', 'co', 'Собираем каталог надёжных подрядчиков: печать, резка трафаретов, леса и вышки, маляры, материалы, доставка.'],
]
export const FROM = [['friend', 'Лично'], ['instagram', 'Instagram'], ['threads', 'Threads'], ['olx', 'OLX'], ['hh', 'hh.kz'], ['base', 'Из базы']]

export const inviteUrl = (dir, src) => `${location.origin}/?job=${dir}&src=${src}`
export function inviteText(k, src) {
  const w = WHO.find(x => x[0] === k) || WHO[1]
  const co = w[2] === 'co'
  return `Здравствуйте! Это ARTGAME — роспись и оформление стен. ${w[3]} ` +
    (co ? `Оставьте контакты, что делаете и цены — 2 минуты: ${inviteUrl('co', src)}` : `Заполните короткую анкету — 5–7 минут, можно с телефона: ${inviteUrl(w[2], src)}`)
}

export function InviteHub({ start = 'support', only, Invite, onInvited, fold }) {
  const [open, setOpen] = useState(!fold)
  const list = only ? WHO.filter(x => only.includes(x[0])) : WHO
  const [k, setK] = useState(list.some(x => x[0] === start) ? start : list[0][0])
  const [src, setSrc] = useState('friend')
  const [ok, setOk] = useState('')
  const [inv, setInv] = useState(false)
  const w = list.find(x => x[0] === k) || list[0]
  const text = inviteText(w[0], src), url = inviteUrl(w[2], src)
  const copy = (t, m) => { (navigator.clipboard?.writeText(t) || Promise.reject()).then(() => flash(m), () => flash('Не скопировалось — выдели текст и скопируй')) }
  const flash = m => { setOk(m); setTimeout(() => setOk(''), 2500) }
  const who = <div className="ivwho">{list.map(([key, t]) => <button key={key} className={open && k === key ? 'on' : ''} onClick={() => { setK(key); setInv(false); setOpen(true) }}>{t}</button>)}</div>
  if (!open) return <div className="card ivhub fold"><div className="ivtop"><div><span className="kick">Пригласить</span>
    <h3>{list.length > 1 ? 'Ссылка-приглашение: выбери, кого зовём' : 'Ссылка-анкета для подрядчика'}</h3></div></div>{who}</div>
  return <div className="card ivhub">
    <div className="ivtop"><div><span className="kick">Пригласить</span><h2>Кого зовём?</h2></div>
      {fold && <button className="ghost mini" onClick={() => setOpen(false)}>Свернуть</button>}</div>
    {who}
    <p className="small muted ivlab">Где отправляешь — чтобы видеть, откуда люди</p>
    <div className="ivfrom">{FROM.map(([s, t]) => <button key={s} className={src === s ? 'on' : ''} onClick={() => setSrc(s)}>{t}</button>)}</div>
    <p className="ivtext">{text}</p>
    <div className="ivbtns">
      <a className="btn" href={`https://wa.me/?text=${encodeURIComponent(text)}`} target="_blank" rel="noreferrer">WhatsApp</a>
      <a className="btn ghost" href={`https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent(text.replace(url, '').trim())}`} target="_blank" rel="noreferrer">Telegram</a>
      <button className="ghost" onClick={() => copy(text, 'Текст со ссылкой скопирован')}>Скопировать</button>
      <button className="ghost" onClick={() => copy(url, 'Ссылка скопирована')}>Только ссылка</button>
    </div>
    {ok && <p className="small ok">{ok}</p>}
    {w[2] === 'co'
      ? <p className="small muted ivnote">Подрядчик заполнит анкету — появится в «Подрядчиках» с меткой «проверь», тебе придёт сообщение.</p>
      : <p className="small muted ivnote">Человек заполнит анкету — появится в «Кандидатах» как новый. {w[0] === 'support' ? 'Саппорты заполняют анкету художника и начинают с первой ступени.' : ''}</p>}
    {Invite && w[2] !== 'co' && <div className="ivknown">
      <button className="ghost mini" onClick={() => setInv(!inv)}>{inv ? 'Закрыть' : 'Знакомого — сразу в команду, без анкеты'}</button>
      {inv && <Invite key={w[0]} start={{ dir: w[2], ...(w[0] === 'support' ? { role: 'support' } : {}) }} done={id => { setInv(false); onInvited?.(id) }} />}
    </div>}
  </div>
}
