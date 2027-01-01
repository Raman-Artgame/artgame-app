// «Мир» — Карта славы в игре (HEAD 13.12): карта Казахстана, города с объектами ARTGAME, по нажатию — объекты города и кто на них
// работал. Вид — по референсу дизайнера 10.12: карта на весь экран, двигать, приближать и отдалять, светлая, серая, акцент красный;
// сверху выбор города, внизу лента городов. Данные — /api/game/map (настоящие объекты и принятые смены).
import React, { useEffect, useMemo, useRef, useState } from 'react'
import { api } from './api.js'
import { KX, KY, KZ, WATER, cityOf } from './gamemap.js'

// вся страна в кадре: на телефоне масштаб 1,75 (как в макете), на широком экране меньше — карта считается от ширины
const homeOf = (W, H) => ({ s: Math.max(.8, Math.min(1.75, 720 * H / (440 * W))), cx: 331, cy: 190 })
const ic = d => <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" dangerouslySetInnerHTML={{ __html: d }} />
const I = { pin: '<path d="M12 21s-6.5-5.6-6.5-10.5a6.5 6.5 0 0 1 13 0C18.5 15.4 12 21 12 21z"/><circle cx="12" cy="10.5" r="2.3"/>',
  aim: '<circle cx="12" cy="12" r="6.5"/><circle cx="12" cy="12" r="1.6"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3"/>',
  plus: '<path d="M12 5v14M5 12h14"/>', minus: '<path d="M5 12h14"/>', x: '<path d="M6 6l12 12M18 6L6 18"/>' }
const dmy = d => d ? `${d.slice(8, 10)}.${d.slice(5, 7)}.${d.slice(0, 4)}` : ''
const clamp = v => ({ s: Math.max(.8, Math.min(60, v.s)), cx: Math.max(-14, Math.min(676, v.cx)), cy: Math.max(-14, Math.min(378, v.cy)) })

export default function World() {
  const [data, setData] = useState(null), [err, setErr] = useState(''), [v, setV] = useState(homeOf(366, 600)), [sel, setSel] = useState(null), [open, setOpen] = useState(null)
  const [size, setSize] = useState([366, 600]), svg = useRef(null), drag = useRef({ P: new Map(), moved: 0, d0: 0, tg: null })
  useEffect(() => { api('/game/map').then(setData).catch(e => setErr(e.message || 'Карта не открылась')) }, [])
  useEffect(() => { const el = svg.current; if (!el) return
    const fit = () => setSize([el.clientWidth || 366, el.clientHeight || 600]); fit()
    const ro = new ResizeObserver(fit); ro.observe(el); return () => ro.disconnect() }, [data])
  // города: настоящее название и точка на карте; города без координат остаются в ленте и в списке, но без значка
  const cities = useMemo(() => (data ? data.cities : []).map(c => { const [name, at] = cityOf(c.name); return { ...c, key: c.name, name, at, n: c.done + c.work } }), [data])
  const cur = sel && cities.find(c => c.key === sel)
  const [W, H] = size, HOME = homeOf(W, H), touched = useRef(false)
  useEffect(() => { if (!touched.current) setV(homeOf(W, H)) }, [W, H])
  const w = 720 / v.s, h = w * H / W, u = w / W
  const fly = (c, s) => { touched.current = true; setSel(c.key); setOpen(null); if (c.at) { const z = Math.max(v.s, s || HOME.s * 2.3); setV(clamp({ s: z, cx: KX(c.at[1]), cy: KY(c.at[0]) + (W >= 900 ? 0 : H * .2 * (720 / z / W)) })) } }   // город — в верхней трети: снизу его карточка
  const zoom = (f, px = W / 2, py = H / 2) => setV(o => { touched.current = true; const u0 = 720 / o.s / W, wx = o.cx + (px - W / 2) * u0, wy = o.cy + (py - H / 2) * u0
    const s = Math.max(.8, Math.min(60, o.s * f)), u1 = 720 / s / W; return clamp({ s, cx: wx - (px - W / 2) * u1, cy: wy - (py - H / 2) * u1 }) })
  const pos = e => { const r = svg.current.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top] }
  const down = e => { const d = drag.current; d.P.set(e.pointerId, pos(e)); d.moved = 0; d.d0 = 0; d.tg = e.target.closest && e.target.closest('[data-city]')
    try { svg.current.setPointerCapture(e.pointerId) } catch (_) { /* не страшно */ } }
  const move = e => { const d = drag.current; if (!d.P.has(e.pointerId)) return; const a = d.P.get(e.pointerId), b = pos(e); d.P.set(e.pointerId, b)
    if (d.P.size === 1) { touched.current = true; d.moved += Math.abs(b[0] - a[0]) + Math.abs(b[1] - a[1]); setV(o => clamp({ ...o, cx: o.cx - (b[0] - a[0]) * (720 / o.s / W), cy: o.cy - (b[1] - a[1]) * (720 / o.s / W) })) }
    else { const q = [...d.P.values()], dist = Math.hypot(q[0][0] - q[1][0], q[0][1] - q[1][1]); d.moved += 9
      if (d.d0 && dist > 0) zoom(dist / d.d0, (q[0][0] + q[1][0]) / 2, (q[0][1] + q[1][1]) / 2); d.d0 = dist } }
  const up = e => { const d = drag.current; if (!d.P.has(e.pointerId)) return; d.P.delete(e.pointerId); d.d0 = 0
    if (d.moved < 6 && d.tg) { const c = cities.find(x => x.key === d.tg.dataset.city); if (c) fly(c) } }
  useEffect(() => { const el = svg.current; if (!el) return   // колесо мыши: приблизить к курсору (passive:false — иначе страница прокручивается)
    const wh = e => { e.preventDefault(); const p = pos(e); zoom(e.deltaY < 0 ? 1.25 : .8, p[0], p[1]) }
    el.addEventListener('wheel', wh, { passive: false }); return () => el.removeEventListener('wheel', wh) })
  const grid = useMemo(() => { let g = ''; for (let i = -900; i <= 1600; i += 48) g += `M${i} -900V1300M-900 ${i - 200}H1600`; return g }, [])
  if (err) return <div className="gmpage"><h2>Мир</h2><p className="gmsub">{err}</p></div>
  if (!data) return <div className="gmpage"><h2>Мир</h2><p className="gmsub">Загружаю карту…</p></div>
  const mk = (x, y, key, kids, attr) => <g key={key} transform={`translate(${x.toFixed(2)} ${y.toFixed(2)}) scale(${u.toFixed(5)})`} {...attr}>{kids}</g>
  const label = (y, t, sz, col) => <text y={y} textAnchor="middle" fontSize={sz} fontWeight="700" fill={col} stroke="#F8F8F9" strokeWidth="3.5" paintOrder="stroke fill">{t}</text>
  const total = cities.reduce((a, c) => a + c.done, 0)
  return <div className="gmw">
    <svg ref={svg} className="gmws" role="application" aria-label="Карта Казахстана: города и объекты ARTGAME" viewBox={`${(v.cx - w / 2).toFixed(2)} ${(v.cy - h / 2).toFixed(2)} ${w.toFixed(2)} ${h.toFixed(2)}`}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={e => { drag.current.P.delete(e.pointerId); drag.current.d0 = 0 }}>
      <rect x="-900" y="-900" width="2500" height="2200" fill="#E4E6EA" />
      <path d={grid} stroke="#DBDDE2" strokeWidth="1" vectorEffect="non-scaling-stroke" fill="none" />
      <path d={KZ} fill="#F8F8F9" stroke="#C4C7CE" strokeWidth="1.2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      {v.s >= 1.3 && WATER.map(([n, lo, la]) => mk(KX(lo), KY(la), n, <text textAnchor="middle" fontSize="10.5" fontStyle="italic" fontWeight="600" fill="#9AA0A6">{n}</text>))}
      {[...cities].filter(c => c.at).sort((a, b) => a.n - b.n).map(c => { const big = c.n > 10, r = big ? 12 + Math.sqrt(c.n) : 11, on = sel === c.key
        return mk(KX(c.at[1]), KY(c.at[0]), c.key, <>
          <circle r="22" fill="transparent" />
          {on && <circle r={r + 9} fill="#E60041" opacity=".18" />}
          <circle r={r} fill={c.done ? '#E60041' : '#fff'} stroke={c.done ? '#fff' : '#E60041'} strokeWidth="2.5" />
          <text y={big ? 5 : 4.5} textAnchor="middle" fontSize={big ? 14 : 12} fontWeight="800" fill={c.done ? '#fff' : '#E60041'}>{c.n}</text>
          {(big || on || v.s >= 2.4) && label(r + 16, c.name, big ? 13.5 : 12, '#18151A')}
          {c.mine > 0 && <circle cx={r - 1} cy={-r + 1} r="5.5" fill="#18151A" stroke="#fff" strokeWidth="2" />}
        </>, { className: 'gmwc', 'data-city': c.key, role: 'button', tabIndex: 0, 'aria-label': `${c.name}: объектов ${c.n}`,
          onKeyDown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fly(c) } } }) })}
    </svg>
    <div className="gmwtop">
      <label className="gmwchip">{ic(I.pin)}<select aria-label="Город" value={sel || ''} onChange={e => { const c = cities.find(x => x.key === e.target.value); if (c) fly(c); else { touched.current = false; setSel(null); setOpen(null); setV(HOME) } }}>
        <option value="">Казахстан · сдано {total}</option>{cities.map(c => <option key={c.key} value={c.key}>{c.name} · {c.n}</option>)}</select></label>
      <button type="button" aria-label="Вся карта" onClick={() => { touched.current = false; setSel(null); setOpen(null); setV(HOME) }}>{ic(I.aim)}</button>
    </div>
    <div className="gmwzoom"><button type="button" aria-label="Приблизить" onClick={() => zoom(1.6)}>{ic(I.plus)}</button><button type="button" aria-label="Отдалить" onClick={() => zoom(.625)}>{ic(I.minus)}</button></div>
    {!cities.length && <div className="gmwcard"><b>На карте пока пусто</b><small>Объект появится здесь, когда по нему примут первую смену или сдадут работы.</small></div>}
    {cur && <div className="gmwcard" role="dialog" aria-label={cur.name}>
      <div className="gmwhd"><div><b>{cur.name}</b><small>Сдано объектов: {cur.done}{cur.work ? ` · в работе: ${cur.work}` : ''}{cur.mine ? ` · твоих: ${cur.mine}` : ''}</small></div>
        <button type="button" aria-label="Закрыть" onClick={() => { setSel(null); setOpen(null) }}>{ic(I.x)}</button></div>
      <div className="gmwlist">{cur.objects.map(o => <div key={o.id} className={'gmwo' + (open === o.id ? ' on' : '')}>
        <button type="button" aria-expanded={open === o.id} onClick={() => setOpen(open === o.id ? null : o.id)}>
          <i className={o.done ? 'd' : 'w'} /><span><b>{o.title}</b><small>{o.done ? `Сдан${o.done_on ? ' ' + dmy(o.done_on) : ''}` : 'В работе'}{o.people.length ? ` · команда: ${o.people.length}` : ''}</small></span>
          {o.mine && <em>ты здесь</em>}</button>
        {open === o.id && <div className="gmwppl">
          {o.gip && <p><small>Куратор</small>{o.gip}</p>}
          {o.people.length ? o.people.map(x => <p key={x.name + x.role} className={x.me ? 'me' : ''}><small>{x.role || 'Команда'} · смен: {x.n}</small>{x.name}</p>)
            : <p><small>Команда</small>Смен в приложении по этому объекту нет — он сдан раньше, чем мы начали их вести.</p>}
        </div>}
      </div>)}</div>
    </div>}
    {!cur && cities.length > 0 && <div className="gmwrow">{cities.map(c => <button type="button" key={c.key} className="gmwit" onClick={() => fly(c)}>
      <span className="gmwth" aria-hidden="true">{ic(I.pin)}</span><span><b>{c.name}</b><small>объектов: {c.n}{c.mine ? ` · твоих: ${c.mine}` : ''}</small></span></button>)}</div>}
  </div>
}
