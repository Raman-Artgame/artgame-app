import React, { useEffect, useState } from 'react'
import { api } from './api.js'

// «Как тебе платят» (HEAD 05.12): схема оплаты роли и пример расчёта — цифры с сервера из «Значений», в коде их нет.
// personId — HEAD смотрит человека из «Команды» (видна его личная ставка в час, если есть).
export function PayRules({ code, personId }) {
  const [r, setR] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    setR(null); setErr('')
    api('/payrules?role=' + code + (personId ? '&person_id=' + personId : '')).then(setR, e => setErr(e.message))
  }, [code, personId])
  if (err) return <div className="card duty payrules"><h3>Как тебе платят</h3><p className="small muted">Схема оплаты пока не расписана: {err}</p></div>
  if (!r) return <div className="card duty payrules muted">Загрузка оплаты…</div>
  if (!r.scheme.length && !r.example) return null
  return <div className="card duty payrules"><h3>Как тебе платят</h3>
    {r.personal && <p><b>{r.personal}</b></p>}
    <ul>{r.scheme.map((x, i) => <li key={i}>{x}</li>)}</ul>
    {r.example && <div className="payex"><b className="small">Пример расчёта</b>
      {r.example.lines.map((x, i) => <div key={i} className="small">{x}</div>)}
      <div className="payex-total"><span>Итого за месяц</span><b>{r.example.total}</b></div></div>}
    {r.also.length > 0 && <ul className="small">{r.also.map((x, i) => <li key={i}>{x}</li>)}</ul>}
    <p className="small muted">По константам от {r.asof || '—'} (лист «Значения»). Пример — для понимания; начисляет приложение по принятым сменам и сделкам. Ставки меняет только HEAD.</p>
    {r.missing?.length > 0 && <p className="small why">Нет в «Значениях»: {r.missing.join(', ')} — эти строки не показаны.</p>}
  </div>
}
