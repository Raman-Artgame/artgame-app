// Игра, этап 1 (HEAD 10.12): герой растёт от настоящей работы в приложении. Видят только HEAD и те, кому он открыл.
// Экран по правкам дизайнера 10.12: светлый, только ранг (без лиги и «LV»), полоса опыта приклеена к нижнему блоку,
// все иконки — в нижнем блоке, магазин — только вещи героя, инвентарь — только купленное. Всё по одной сетке 16 px.
// Цифры (опыт, пороги рангов, цены) приходят с сервера из «Значений» — здесь их нет.
import React, { useEffect, useMemo, useRef, useState } from 'react'
import { api } from './api.js'
import { HERO_DEFS, WARD, bgScene, hero } from './gamehero.js'
import World from './gameworld.jsx'
import Crew from './gamecrew.jsx'
import './gameart.css'
import './game.css'

const HROLE = { support: 'art', artist: 'art', artist_pro: 'art', lead_artist: 'art', carpenter: 'art', print_operator: 'prn', print_master: 'prn',
  lead_designer: 'des', designer_asst: 'des', marketer: 'des', mop: 'mop', mop_vip: 'mop', head: 'head' }
const OCN = { '#E60041': 'красный', '#F4F4F4': 'белый', '#1E1E1E': 'чёрный', '#FF8A00': 'оранжевый', '#9AA0A6': 'серый', '#B6F03C': 'неон' }
const VB = { hat: '300 40 460 330', top: '230 330 600 330', bot: '300 600 460 260', shoe: '260 790 540 150' }
const fmt = n => String(Math.round(n || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
const ic = d => <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" dangerouslySetInnerHTML={{ __html: d }} />
const ICO = { hero: '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/>',
  world: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3.2 3 14.8 0 18M12 3c-3 3.2-3 14.8 0 18"/>',
  crew: '<path d="M8 21h8M12 17v4M7 4h10v5a5 5 0 0 1-10 0z"/><path d="M7 6H4v1a3 3 0 0 0 3 3M17 6h3v1a3 3 0 0 1-3 3"/>',
  tasks: '<circle cx="12" cy="13" r="8"/><circle cx="12" cy="13" r="4"/><path d="M12 13l7-8M19 5h-3M19 5v3"/>',
  inv: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
  shop: '<path d="M3 4h2.5l2.2 11h10.6l2-8H6.4"/><circle cx="9.5" cy="19" r="1.4"/><circle cx="17" cy="19" r="1.4"/>' }
const MENU = [['hero', 'Герой'], ['world', 'Мир'], ['crew', 'Команда'], ['tasks', 'Задачи'], ['inv', 'Инвентарь'], ['shop', 'Магазин']]

const nameOf = item => { const [k, v] = [item.slice(0, item.indexOf(':')), item.slice(item.indexOf(':') + 1)]; return k === 'oc' ? `Худи, ${OCN[v] || ''}` : (WARD[k] || {})[v] || v }
// вещь → что передать рисунку героя и что записать в образ
const partOf = item => { const i = item.indexOf(':'), k = item.slice(0, i), v = item.slice(i + 1); return k === 'oc' ? { oc: v, top: 'hoodie' } : { [k]: v } }
const crop = (svg, vb) => svg.replace(/viewBox="[^"]*"/, `viewBox="${vb}"`)
const Svg = ({ html, className }) => <span className={className} dangerouslySetInnerHTML={{ __html: html }} />

function draw(g, fit, o = {}) {
  const { acc, ...f } = fit
  return hero({ role: HROLE[g.role] || 'art', rank: g.rank, noprn: 1, ...f, ...(acc ? { wacc: [acc] } : {}), ...o })
}
const pic = (g, item) => { const k = item.slice(0, item.indexOf(':')), p = partOf(item)
  return k === 'acc' ? draw(g, { ...g.fit, acc: p.acc }, { w: 90 }) : crop(draw(g, { oc: g.fit.oc, ...p }, { w: 90 }), VB[k === 'oc' ? 'top' : k]) }
const worn = (fit, item) => { const p = partOf(item); return Object.keys(p).every(k => fit[k] === p[k]) }

export default function Game({ me }) {
  const [g, setG] = useState(null), [scr, setScr] = useState('hero'), [cat, setCat] = useState('hat'), [msg, setMsg] = useState(''), [err, setErr] = useState('')
  useEffect(() => { api('/game').then(setG).catch(e => setErr(e.message || 'Игра не открылась')) }, [])
  // Экран встаёт ровно между шапкой приложения (плюс полосы над вкладкой) и нижним меню: высоты меряем, а не угадываем
  const box = useRef(null)
  useEffect(() => {
    const fit = () => { const el = box.current; if (!el) return
      // нижнее меню — только полоса внизу экрана; на компьютере меню стоит слева во всю высоту, под ним места не нужно
      const nav = [...document.querySelectorAll('nav')].find(n => { const r = n.getBoundingClientRect(); return getComputedStyle(n).position === 'fixed' && r.width > r.height * 2 && r.top > window.innerHeight / 2 })
      el.style.setProperty('--gmnav', (nav ? nav.offsetHeight : 0) + 'px')
      el.style.setProperty('--gmtopy', Math.max(0, Math.round(el.getBoundingClientRect().top + window.scrollY)) + 'px') }
    fit(); const t = setInterval(fit, 700); window.addEventListener('resize', fit)
    return () => { clearInterval(t); window.removeEventListener('resize', fit) }
  })
  useEffect(() => { if (!msg) return; const t = setTimeout(() => setMsg(''), 2500); return () => clearTimeout(t) }, [msg])
  const post = (path, body, ok) => api('/game/' + path, { method: 'POST', body }).then(x => { setG(x); if (ok) setMsg(ok) }).catch(e => setMsg(e.message || 'Не получилось'))
  const big = useMemo(() => g ? draw(g, g.fit, { w: 300, live: true }) : '', [g])
  if (err) return <div className="card"><p className="muted">{err}</p></div>
  if (!g) return <div className="card"><p className="muted">Загружаю героя…</p></div>
  const pct = g.next ? Math.min(100, Math.round((g.xp - g.rank_from) / (g.next - g.rank_from) * 100)) : g.xp ? 100 : 0
  const shop = g.shop.find(c => c.cat === cat), own = new Set(g.inv)
  const cats = <div className="gmchips">{g.shop.map(c => <button key={c.cat} className={c.cat === cat ? 'on' : ''} onClick={() => setCat(c.cat)}>{c.title}</button>)}</div>
  const cur = <div className="gmcur"><span title="Баллоны"><i className="gic bal" />{fmt(g.bal)}</span><span title="Опыт"><i className="gic xp" />{fmt(g.xp)}</span></div>
  const wear = item => post('fit', { fit: { ...g.fit, ...partOf(item) } }, 'Надето')
  return <div ref={box} className={'gm gm-' + scr}>
    <svg className="gmdefs" width="0" height="0" aria-hidden="true" dangerouslySetInnerHTML={{ __html: `<defs>${HERO_DEFS}</defs>` }} />
    {msg && <div className="gmtoast" role="status">{msg}</div>}
    {scr === 'hero' && <>
      <Svg className="gmbg" html={bgScene('dzcloud').replace('<svg ', '<svg preserveAspectRatio="xMidYMid slice" ')} />
      <div className="gmtop">
        <Svg className="gmav" html={crop(draw(g, g.fit, { w: 80, tool: null }), '330 70 400 400')} />
        <input className="gmnick" defaultValue={g.nick} maxLength={14} spellCheck={false} autoComplete="off" readOnly={g.ro} aria-label="Никнейм, только латиница"
          onBlur={e => e.target.value !== g.nick && post('nick', { nick: e.target.value })} />
        <span className="gmtest">тест</span>
      </div>
      {cur}
      <Svg className="gmhero" html={big} />
    </>}
    {scr === 'world' && <World />}
    {scr === 'crew' && <Crew draw={draw} crop={crop} nameOf={nameOf} />}
    {scr === 'tasks' && <div className="gmpage">
      <h2>Задачи</h2><p className="gmsub">Опыт и баллоны даёт настоящая работа в приложении. {g.since ? `Считаем с ${g.since.slice(8, 10)}.${g.since.slice(5, 7)}.` : ''}</p>
      {cur}
      {g.bal_per100 > 0 && <p className="gmnote gmbalnote"><i className="gic bal" />За каждые 100 опыта — {fmt(g.bal_per100)} баллонов. Заработано баллонов: {fmt(g.bal_got)}, потрачено в магазине: {fmt(g.bal_spent)}.</p>}
      {g.events.map(e => <div key={e.code} className={'gmrow' + (e.n ? ' done' : '')}>
        <div><b>{e.title}</b><small>{e.how}</small></div>
        <div className="gmxp">{e.each ? <><b>+{fmt(e.each)}</b>{e.bal > 0 && <span className="gmbalx"><i className="gic bal" />+{fmt(e.bal)}</span>}<small>{e.n ? `× ${e.n} = ${fmt(e.xp)}` : 'за раз'}</small></> : <small>значение не задано</small>}</div>
      </div>)}
      <p className="gmnote">Смена считается по дню работы. Один день — одна смена, даже если записей несколько. Дорога опыта не даёт.</p>
      <p className="gmnote">На ставки и выплаты игра не влияет.</p>
      {g.missing.length > 0 && <div className="gmwarn"><b>Видно только HEAD.</b> В «Значениях» не заданы или не утверждены ключи: {g.missing.join(', ')}. Пока их нет, эти события дают 0.</div>}
    </div>}
    {scr === 'shop' && <div className="gmpage">
      <h2>Магазин</h2><p className="gmsub">Вещи героя</p>{cur}{cats}
      <div className="gmgrid">{shop.items.map(it => <div key={it} className={'gmit' + (own.has(it) ? ' own' : '')}>
        <Svg className="gmim" html={pic(g, it)} /><b>{nameOf(it)}</b>
        {own.has(it) ? <button className="gmbtn got" onClick={() => setScr('inv')}>В инвентаре</button>
          : <button className="gmbtn" disabled={g.ro || !shop.price || g.bal < shop.price} onClick={() => post('buy', { item: it }, 'Куплено. Вещь в инвентаре')}><i className="gic bal" />{shop.price ? fmt(shop.price) : '—'}</button>}
      </div>)}</div>
      {!shop.price && <p className="gmnote">Цена раздела ещё не задана в «Значениях».</p>}
    </div>}
    {scr === 'inv' && <div className="gmpage">
      <h2>Инвентарь</h2><p className="gmsub">То, что куплено в магазине</p>
      <Svg className="gmstage" html={draw(g, g.fit, { w: 150 })} />{cats}
      <div className="gmgrid">
        <button className={'gmit tap' + (Object.keys(g.fit).length ? '' : ' on')} disabled={g.ro} onClick={() => post('fit', { fit: {} }, 'Базовый образ')}><Svg className="gmim" html={draw(g, {}, { w: 90 })} /><b>Базовый образ</b></button>
        {shop.items.filter(it => own.has(it)).map(it => <button key={it} className={'gmit tap' + (worn(g.fit, it) ? ' on' : '')} disabled={g.ro} onClick={() => wear(it)}><Svg className="gmim" html={pic(g, it)} /><b>{nameOf(it)}</b></button>)}
      </div>
      {!shop.items.some(it => own.has(it)) && <div className="gmemp">В этом разделе пока пусто.<button className="gmbtn" onClick={() => setScr('shop')}>В магазин</button></div>}
    </div>}
    <div className="gmfoot">
      {scr === 'hero' && <div className="gmlv">
        <span className={'rkb r' + g.rank} role="img" aria-label={`Ранг «${g.rank_name}»`} />
        <div className="gmbar"><div><span>{g.rank_name}</span><span>{fmt(g.xp)} / {g.next ? fmt(g.next) : '—'} XP</span></div><i><b style={{ width: pct + '%' }} /></i></div>
      </div>}
      <div className="gmmenu" role="navigation" aria-label="Игра">{MENU.map(([k, t]) => <button key={k} className={scr === k ? 'on' : ''} onClick={() => setScr(k)}>{ic(ICO[k])}{t}</button>)}</div>
    </div>
  </div>
}
