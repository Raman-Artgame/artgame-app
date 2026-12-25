// Рубрика «Отдел продаж» на Пульте HEAD (HEAD 28.11): свёрнута одной строкой с цифрами, по нажатию — подрубрики,
// каждая раскрывается своим списком. Только факты; строка открывает сделку или лид.
import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { mln } from './charts.jsx'

const CAUSES = [['mop', 'МОП'], ['design', 'дизайн'], ['price', 'цена'], ['client', 'клиент']]

function Rows({ list, go, empty }) {
  if (!list.length) return <p className="small muted">{empty}</p>
  return list.map((x, i) => <div key={x.entity + x.id + i} className="qrow" onClick={() => go(x.entity + ':' + x.id)}>
    <div className="qmain"><b>{x.tag && <span className={'sdtag' + (x.tag === 'дизайн' ? ' dz' : '')}>{x.tag}</span>}
      {x.entity === 'lead' ? 'Лид ' : '№ '}{x.id}{x.title ? ' · ' + x.title : ''}</b>
      <div className="small why">{x.text}</div>
      {(x.mop || x.side) && <div className="small muted">{[x.mop, x.side].filter(Boolean).join(' · ')}</div>}</div>
    <span className="muted">›</span></div>)
}

export function SalesDesk({ go }) {
  const [d, setD] = useState(null)
  const [open, setOpen] = useState(false)
  const [sub, setSub] = useState(null)
  const [err, setErr] = useState('')
  const load = () => api('/head/sales').then(setD, e => setErr(e.message))
  useEffect(() => { load() }, [])
  if (!d) return err ? <div className="card small muted">Отдел продаж: {err}</div> : null
  const lostMop = d.causes.mop || 0
  const parts = [['fail', 'Где провал', d.fail.length, 'red'], ['wait', 'Ждут ответа', d.wait.length, 'ylw'],
    ['empty', 'Не заполнено', d.empty.length, ''], ['mops', 'По менеджерам', d.mops.length, ''], ['lost', 'Потерянные', d.lost.length, '']]
  const setCause = (id, cause) => api('/head/sales/lost/' + id, { method: 'POST', body: { cause } }).then(load, e => setErr(e.message))
  return <div className={'card salesdesk' + (open ? ' on' : '')}>
    <div className="sdhead" role="button" onClick={() => setOpen(!open)}>
      <div className="qmain"><b>Отдел продаж</b><div className="sdpills">
        <span className={'sdpill' + (d.fail.length ? ' red' : '')}>{d.fail.length} {plural(d.fail.length, 'провал', 'провала', 'провалов')}</span>
        <span className={'sdpill' + (d.wait.length ? ' ylw' : '')}>{d.wait.length} ждут ответа</span>
        <span className="sdpill">{d.empty.length} не заполнено</span>
        {lostMop > 0 && <span className="sdpill red">{lostMop} потеряно по вине МОП</span>}</div></div>
      <span className="muted">{open ? '▴' : '▾'}</span></div>
    {open && <>{parts.map(([k, t, n, c]) => <div key={k} className="sdsub">
      <div className="sdsubh" role="button" onClick={() => setSub(sub === k ? null : k)}><b>{t}{k === 'lost' && lostMop > 0 && <span className="small sdflag"> {lostMop} по вине МОП</span>}</b>
        <span className={'sdn ' + (n ? c : '')}>{n} {sub === k ? '▴' : '›'}</span></div>
      {sub === k && <div className="sdbody">
        {k === 'fail' && <><Rows list={d.fail} go={go} empty="Провалов нет." />
          <p className="small muted">Провал — клиент ждёт дольше {d.fail_hours} ч, МОП обещал вернуться и не вернулся, эскиз просрочен.</p></>}
        {k === 'wait' && <Rows list={d.wait} go={go} empty="Все ответы даны." />}
        {k === 'empty' && <><Rows list={d.empty} go={go} empty="Всё заполнено." />
          <p className="small muted">Что должно быть на этой стадии сделки. Новые сделки первые дни не считаются.</p></>}
        {k === 'mops' && (!d.mops.length ? <p className="small muted">Пусто.</p> : <>
          <div className="sdgrid h"><span /><span>провал</span><span>ждут</span><span>пусто</span><span>потерял</span></div>
          {d.mops.map(m => <div key={m.name} className="sdgrid"><b>{m.name.split(' ')[0]}</b>
            {['fail', 'wait', 'empty', 'lost_mop'].map(f => <span key={f} className={m[f] && f !== 'empty' ? (f === 'wait' ? 'ylw' : 'red') : ''}>{m[f]}</span>)}</div>)}</>)}
        {k === 'lost' && <>{!d.lost.length && <p className="small muted">В этом месяце проигранных нет.</p>}
          {d.lost.map(x => <div key={x.id} className="qrow sdlost">
            <div className="qmain"><div role="button" onClick={() => go('deal:' + x.id)}><b>№ {x.id}{x.title ? ' · ' + x.title : ''}</b> <span className="small muted">{x.amount ? mln(x.amount) : ''}</span></div>
              <div className="small muted">{[x.mop, x.reason && 'в Битриксе: ' + x.reason].filter(Boolean).join(' · ')}</div>
              {x.quote && <div className="sdquote">«{x.quote}»</div>}
              {x.note && <div className="small">{x.note}</div>}
              {x.action && <div className="small sdflag">Предложено: {x.action}</div>}
              <div className="sdcause">{CAUSES.map(([c, t]) => <button key={c} className={'mini ' + (x.cause === c ? (c === 'mop' ? 'red' : '') : 'ghost')}
                onClick={() => setCause(x.id, c)}>{t}</button>)}
                <span className="small muted">{x.by === 'head' ? 'вы подтвердили' : x.by === 'bot' ? 'предложил разбор переписки' : 'причина не выбрана'}</span></div></div></div>)}
          {d.lost.length > 0 && <p className="small muted">За месяц: {CAUSES.map(([c, t]) => `${t} ${d.causes[c] || 0}`).join(' · ')}. Что делать с МОП при потере по его вине — решаете вы.</p>}</>}
      </div>}</div>)}
      {d.warn && <p className="small muted">Не всё загрузилось: {d.warn}</p>}</>}
  </div>
}

function plural(n, a, b, c) { const m = n % 10, h = n % 100; return m === 1 && h !== 11 ? a : m >= 2 && m <= 4 && (h < 12 || h > 14) ? b : c }
