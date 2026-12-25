// «Команда» в игре (HEAD 22.12): герои всех, кто играет, и рейтинг по опыту — первые трое на пьедестале, своё место сразу сверху,
// нажатие открывает героя крупно. Данные — /api/game/team; баллонов и подробностей опыта других людей сервер не отдаёт.
import React, { useEffect, useMemo, useRef, useState } from 'react'
import { api } from './api.js'

const fmt = n => String(Math.round(n || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
const FACE = '330 70 400 400'
const Svg = ({ html, className }) => <span className={className} aria-hidden="true" dangerouslySetInnerHTML={{ __html: html }} />

const TABS = [['art', 'Мастерская'], ['sales', 'Дилеры']]   // у продаж опыт за сделки, со сменами не сравниваем (HEAD 22.12)
const topOf = (d, g) => d.people.filter(p => p.group === g).slice(0, 3).filter(p => p.place)

export default function Crew({ draw, crop, nameOf }) {
  const [d, setD] = useState(null), [err, setErr] = useState(''), [who, setWho] = useState(null), [tab, setTab] = useState(null), y = useRef(0)
  useEffect(() => { api('/game/team').then(x => { setD(x); setTab((x.people.find(p => p.me) || {}).group || 'art') }).catch(e => setErr(e.message || 'Рейтинг не открылся')) }, [])
  // рисунки героев считаем один раз на загрузку: их десятки
  const art = useMemo(() => Object.fromEntries((d ? d.people : []).map(p => [p.id, topOf(d, p.group).includes(p) ? draw(p, p.fit, { w: 120, tool: null }) : crop(draw(p, p.fit, { w: 80, tool: null }), FACE)])), [d])
  const open = p => { y.current = window.scrollY; setWho(p); window.scrollTo(0, 0) }
  const back = () => { setWho(null); requestAnimationFrame(() => window.scrollTo(0, y.current)) }
  if (err) return <div className="gmpage"><h2>Команда</h2><p className="gmsub">{err}</p></div>
  if (!d) return <div className="gmpage"><h2>Команда</h2><p className="gmsub">Загружаю героев…</p></div>

  if (who) { const wear = Object.entries(who.fit).filter(([k, v]) => v && !(k === 'top' && v === 'hoodie')).map(([k, v]) => nameOf(`${k}:${v}`))
    return <div className="gmpage gmone">
      <button type="button" className="gmback" onClick={back}>‹ К рейтингу</button>
      <Svg className="gmbig" html={draw(who, who.fit, { w: 300, live: true })} />
      <div className="gmcard">
        <span className={'rkb r' + who.rank} role="img" aria-label={`Ранг «${who.rank_name}»`} />
        <div><b>{who.name}</b><small>{[who.nick, who.role_title].filter(Boolean).join(' · ')}</small>
          <small>{who.rank_name} · {fmt(who.xp)} XP{who.place ? ` · ${who.place} место` : ''}</small></div>
      </div>
      <p className="gmnote">{wear.length ? `Надето: ${wear.join(', ')}` : 'Базовый образ'}</p>
    </div> }

  const list = d.people.filter(p => p.group === tab), top = topOf(d, tab), rest = list.slice(top.length), me = list.find(p => p.me)
  const above = me && me.place > 1 ? [...list].reverse().find(p => p.xp > me.xp) : null
  return <div className="gmpage">
    <h2>Команда</h2><p className="gmsub">Рейтинг по опыту{d.since ? ` с ${d.since.slice(8, 10)}.${d.since.slice(5, 7)}` : ''}. Нажми на героя, чтобы рассмотреть.</p>
    <div className="gmchips" role="group" aria-label="Рейтинг">{TABS.map(([k, t]) => <button type="button" key={k} className={k === tab ? 'on' : ''} aria-pressed={k === tab} onClick={() => setTab(k)}>{t}</button>)}</div>
    {me && <button type="button" className="gmme" onClick={() => open(me)}><b>{me.place ? `Ты на ${me.place} месте` : 'Ты пока без места'}</b>
      <span>{!me.place ? 'Первый опыт — за принятую работу' : above ? `До ${above.place} места: ${fmt(above.xp - me.xp)} XP` : 'Выше никого нет'}</span></button>}
    {top.length > 0 && <div className={'gmpod n' + top.length}>{top.map((p, i) => <button type="button" key={p.id} className={`gmp p${i + 1}` + (p.me ? ' me' : '')} onClick={() => open(p)} aria-label={`${p.place} место: ${p.name}, ${fmt(p.xp)} XP`}>
      <Svg className="gmpim" html={art[p.id]} /><i className="gmpn">{p.place}</i><b>{p.name}</b><small>{fmt(p.xp)} XP</small></button>)}</div>}
    <div className="gmlist">{rest.map(p => <button type="button" key={p.id} className={'gmpr' + (p.me ? ' me' : '')} onClick={() => open(p)}>
      <i>{p.place || '—'}</i><Svg className="gmpav" html={art[p.id]} />
      <span><b>{p.name}{p.me ? ' · ты' : ''}</b><small>{[p.nick, p.role_title].filter(Boolean).join(' · ')}</small></span>
      <span className="gmprx"><b>{fmt(p.xp)} XP</b><small>{p.rank_name}</small></span></button>)}</div>
    {!list.length && <div className="gmemp">Здесь появятся герои, когда команда начнёт играть.</div>}
  </div>
}
