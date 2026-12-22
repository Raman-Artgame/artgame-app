import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { Skeleton } from './crm.jsx'
import { Plan } from './plan.jsx'

// «Мои объекты» куратора ГИП (HEAD 01.12 «каждый день вопросы, куда нажать»): по каждому своему объекту — что сделать сейчас.
// Поставить людей, проверить смены, подтвердить и загрузить продакшн, отметить сдачу — одной кнопкой в нужное место.
const GO = { crew: 'Поставить людей', review: 'В «Проверку»', prod_ok: 'Подтвердить', prod: 'Загрузить', done: 'Открыть проект' }

export function GipToday({ openProject, go }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => { api('/gip/today').then(setD, e => setErr(e.message)) }, [])
  if (err) return <div className="card"><h2>Мои объекты</h2><p className="muted">{err}</p></div>
  if (!d) return <Skeleton n={3} />
  return <>
    <div className="card"><h2>Мои объекты</h2>
      <p className="small muted">{d.objects.length ? `Ты куратор ГИП: ${d.objects.length}. ${d.todo ? `Сделать: ${d.todo}.` : 'Сейчас всё в порядке.'}`
        : 'Ты пока не куратор ГИП ни одного объекта в работе. Кураторов ставит МОП кнопкой «В производство» или HEAD.'}</p></div>
    {d.plan && <Plan title="План" curator />}
    {d.objects.map(o => <div key={o.id} className="card gipobj">
      <div className="panelhead"><h3>№ {o.id} · {o.title}</h3><button className="ghost mini" onClick={() => openProject(o.id)}>Проект</button></div>
      <p className="small muted">{[o.city, `в команде ${o.crew}`, `смен ${o.shifts}`, o.done_on ? `сдан ${o.done_on.slice(8, 10)}.${o.done_on.slice(5, 7)}` : '', o.prod ? 'продакшн есть' : ''].filter(Boolean).join(' · ')}</p>
      {o.todo.length ? o.todo.map(t => <div key={t.key} className="row gtodo">
        <span className={t.hot ? '' : 'muted'}>{t.hot ? '● ' : ''}{t.text}</span>
        <button className={t.hot ? 'mini' : 'ghost mini'} onClick={() => t.key === 'review' ? go('review') : openProject(o.id)}>{GO[t.key]}</button>
      </div>) : <p className="small okmark">✓ По объекту всё сделано</p>}
    </div>)}
  </>
}
