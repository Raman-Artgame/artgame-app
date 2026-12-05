import React, { useEffect, useRef, useState } from 'react'
import { shrink } from './work.jsx'
import { BRAND_PAL, BUDGET, CATS, MOOD, OBST, PALS, PAL_FIT, SAME, SKIP, SUBJ_ALL, SUBJ_BY, SURF, TLANG, WCOUNT, WHEN, WHERE, WHO, WSIZE, ZONES, deckOf } from './briefdata.js'
import './brief.css'

// Бриф клиента по ссылке — игра из 5 уровней (прототип утверждён HEAD 01.12: «вообще отлично, внедряем»).
// Открывается без входа: /?brief=ТОКЕН. 1 отрасль → 2 стены → 3 стили свайпом → 4 цвет и сюжет → 5 фото, «не надо», бюджет, срок, контакт.
// Значения хранятся по-русски (их читает дизайнер), казахский — только подписи. Цен и условий оплаты здесь нет.
// Ответы — структурой (cat, walls, likes…), чтобы потом по ним и по фото стены делать черновики ИИ.
const T = {
  title: ['Бриф на дизайн', 'Дизайнға бриф'], lvl: ['Уровень', 'Деңгей'], of: ['из', '/'],
  q: [['Где будем рисовать?', 'Қай жерге саламыз?'], ['Какие стены?', 'Қандай қабырғалар?'], ['Нравится или нет?', 'Ұнай ма, жоқ па?'], ['Цвет и сюжет', 'Түс пен сюжет'], ['Последний шаг', 'Соңғы қадам']],
  tip: [['Выберите, где будет роспись. Так мы покажем подходящие стили.', 'Сурет қай жерде болатынын таңдаңыз — сәйкес стильдерді көрсетеміз.'],
    ['Много стен? Опишите каждую в два нажатия. Размер примерный, на замер всё равно приедем.', 'Қабырға көп пе? Әрқайсысын екі басумен сипаттаңыз. Өлшем шамамен — өлшеуге бәрібір келеміз.'],
    ['Свайпайте не думая. Первое чувство самое честное.', 'Ойланбай сырғытыңыз. Алғашқы сезім — ең шынайы.'],
    ['Сверху то, что подходит к вашим любимым стилям. Остальное под кнопкой «Ещё».', 'Жоғарыда — ұнаған стильдерге сай нұсқалар. Қалғаны «Тағы» батырмасында.'],
    ['Снимите каждую стену целиком, отойдите на 3–4 шага. Можно прямо сейчас с телефона.', 'Әр қабырғаны толық түсіріңіз, 3–4 қадам шегініңіз. Қазір телефоннан болады.']],
  sub: ['Уточним', 'Нақтылайық'], count: ['Сколько стен расписываем', 'Неше қабырға саламыз'], wall: ['Стена', 'Қабырға'],
  big: ['Большой объект: опишите главные стены, остальное менеджер уточнит на замере.', 'Үлкен нысан: басты қабырғаларды сипаттаңыз, қалғанын менеджер өлшеуде нақтылайды.'],
  addw: ['+ Ещё стена', '+ Тағы қабырға'], rmw: ['Убрать стену', 'Қабырғаны алып тастау'], same: ['Как с разными стенами', 'Әртүрлі қабырғалар қалай'],
  surf: ['Из чего стены', 'Қабырға неден'], obst: ['Что есть на стенах', 'Қабырғада не бар'],
  like: ['Нравится', 'Ұнайды'], nope: ['Не нравится', 'Ұнамайды'], ref: ['пример', 'мысал'],
  got: ['Стиль понятен!', 'Стиль түсінікті!'], liked: ['Нравится', 'Ұнады'], redo: ['Пересмотреть', 'Қайта қарау'], skipdeck: ['Пропустить — пусть решит дизайнер', 'Өткізу — дизайнер шешсін'],
  pals: ['Цвета', 'Түстер'], fit: ['★ подходят к вашим стилям', '★ стильдеріңізге сай'], brand: ['логотип можно добавить на последнем шаге', 'логотипті соңғы қадамда қосуға болады'],
  subj: ['Что нарисуем', 'Не саламыз'], subjfit: ['под ваши стили', 'стильдеріңізге сай'], ttext: ['Текст надписи', 'Жазу мәтіні'], tlang: ['Язык надписи', 'Жазу тілі'],
  mood: ['Какое настроение', 'Қандай көңіл күй'], who: ['Кто будет смотреть', 'Кім көреді'],
  photo: ['Сфотографировать стену', 'Қабырғаны суретке түсіру'], photos: ['Сфотографировать стены', 'Қабырғаларды суретке түсіру'], gallery: ['или выбрать из галереи, можно и логотип', 'немесе галереядан таңдаңыз, логотип те болады'],
  skip: ['Чего точно не надо', 'Не болмауы керек'], budget: ['Ориентир бюджета', 'Бюджет бағдары'], when: ['Когда нужен эскиз', 'Эскиз қашан керек'],
  idea: ['Что ещё важно? (можно пропустить)', 'Тағы не маңызды? (өткізуге болады)'], ideaph: ['тема, герои, слоган, пожелания', 'тақырып, кейіпкерлер, ұран, тілектер'],
  name: ['Как вас зовут', 'Атыңыз кім'], phone: ['Телефон для связи', 'Байланыс телефоны'],
  need: [['Выберите, где будет роспись', 'Сурет қай жерде болатынын таңдаңыз'], ['Отметьте примерный размер стены 1 — можно «Не знаю»', '1-қабырғаның шамамен өлшемін белгілеңіз — «Білмеймін» де болады'],
    ['Оцените примеры ♥ или ✕ — или нажмите «Пропустить»', 'Мысалдарды ♥ не ✕ арқылы бағалаңыз — немесе «Өткізу» басыңыз']],
  more: ['Ещё', 'Тағы'], next: ['Дальше', 'Әрі қарай'], back: ['Назад', 'Артқа'], send: ['Отправить', 'Жіберу'], sending: ['Отправляю…', 'Жіберілуде…'],
  passed: ['пройден ★', 'өтті ★'], plus: ['+1 в стиль ♥', '+1 стильге ♥'], minus: ['Понятно, без этого', 'Түсінікті, мұнсыз'],
  fail: ['Не отправилось. Проверьте интернет и нажмите ещё раз.', 'Жіберілмеді. Интернетті тексеріп, қайта басыңыз.'],
  done: ['Бриф готов!', 'Бриф дайын!'], doneText: ['Дизайнер уже видит ваши ответы и фото. Подготовим эскиз и покажем его вам.', 'Дизайнер жауаптарыңыз бен суреттерді көріп отыр. Эскизді дайындап, сізге көрсетеміз.'],
  again: ['Изменить ответы', 'Жауаптарды өзгерту'], bad: ['Ссылка не найдена. Попросите у менеджера новую.', 'Сілтеме табылмады. Менеджерден жаңасын сұраңыз.'],
  walls: ['стен', 'қабырға'],
}
const ONE = ['cat', 'sub', 'same', 'where', 'surf', 'pal', 'tlang', 'budget', 'when']
const EMPTY = { walls: [{ zone: '', size: '' }], where: 'Внутри', likes: [], nos: [], subj: [] }
const img = k => `/brief/${k}.jpg`
// Ответы с сервера (списки) → состояние страницы (одиночные — строкой)
function restore(ans) {
  const a = { ...EMPTY, ...ans }
  for (const k of ONE) if (Array.isArray(a[k])) a[k] = a[k][0] || ''
  if (!Array.isArray(a.walls) || !a.walls.length) a.walls = EMPTY.walls
  return a
}

// team (HEAD 04.12: «кнопки заполнения брифа самостоятельно, если заказчик не заполнял, чтобы генерации были точнее»):
// та же страница поверх приложения — МОП, дизайнер или HEAD отвечают за клиента; ответы помечаются «заполнила команда».
export function ClientBriefPage({ token, team, onClose }) {
  const [kk, setKk] = useState(false)
  const [task, setTask] = useState(undefined)
  const [a, setA] = useState(EMPTY)
  const [i, setI] = useState(0)
  const [card, setCard] = useState(0)
  const [more, setMore] = useState({})
  const [pics, setPics] = useState([])   // [{id, url, state}]
  const [state, setState] = useState('')
  const [toast, setToast] = useState('')
  const [drag, setDrag] = useState(0)
  const start = useRef(null)
  const L = x => x[kk ? 1 : 0]
  useEffect(() => {
    document.body.classList.add('cbpage'); document.title = 'ARTGAME — бриф на дизайн'
    fetch(`/api/brief/${encodeURIComponent(token)}`).then(r => r.ok ? r.json() : Promise.reject()).then(t => {
      setTask(t); const r = restore(t.answers || {}); setA(r)
      if (r.likes.length || r.nos.length) setCard(99)
      if (t.done) setState('done'); if (t.answers?.lang === 'kk') setKk(true)
    }, () => setTask(null))
    return () => { if (team) document.body.classList.remove('cbpage') }
  }, [])
  useEffect(() => { if (!toast) return; const h = setTimeout(() => setToast(''), 1300); return () => clearTimeout(h) }, [toast])

  if (task === undefined) return <div className="cb"><p className="cbmuted">…</p></div>
  const Lang = <div className="cblang"><button className={!kk ? 'on' : ''} onClick={() => setKk(false)}>RU</button><button className={kk ? 'on' : ''} onClick={() => setKk(true)}>ҚАЗ</button></div>
  const Top = <><div className="cbtop"><b className="cblogo">ARTGAME</b>{Lang}{team && <button className="cbghost cbclose" onClick={onClose}>✕ Закрыть</button>}</div>
    {team && <p className="cbmuted cbteam">Заполняешь за клиента — что не знаешь, пропускай. Ответы сразу уйдут в задание, по ним точнее рисует ИИ.</p>}</>
  if (task === null) return <div className="cb">{Top}<div className="cbcard"><h1 className="cbq">{L(T.bad)}</h1></div></div>

  const cat = CATS.find(c => c.ru === a.cat)
  const deck = deckOf(cat, a.sub)
  const set = (k, v) => setA(x => ({ ...x, [k]: v }))
  const tog = (k, v) => setA(x => { const cur = x[k] || []; return { ...x, [k]: cur.includes(v) ? cur.filter(y => y !== v) : [...cur, v] } })
  const one = (k, v) => setA(x => ({ ...x, [k]: x[k] === v ? '' : v }))
  // Группа кнопок; длинный список прячется за «Ещё ▾», выбранное всегда видно
  const Chips = ({ k, opts, single, lim, sm }) => {
    const sel = single ? [a[k]] : a[k] || []
    const open = more[k] || !lim || opts.length <= lim
    const vis = open ? opts : [...opts.slice(0, lim), ...opts.slice(lim).filter(o => sel.includes(o[0]))]
    return <div className={'cbchips' + (sm ? ' sm' : '')}>{vis.map(o => <button key={o[0]} className={sel.includes(o[0]) ? 'on' : ''} onClick={() => single ? one(k, o[0]) : tog(k, o[0])}>{L(o)}</button>)}
      {!open && <button className="more" onClick={() => setMore({ ...more, [k]: true })}>{L(T.more)} {opts.length - vis.length} ▾</button>}</div>
  }
  const Lab = ({ t, extra }) => <p className="cblab">{L(t)}{extra ? <> · <span>{extra}</span></> : ''}</p>

  if (state === 'done') {
    const likedCards = deck.filter(d => (a.likes || []).includes(d.ru)).slice(0, 2)
    return <div className="cb">{Top}<div className="cbcard cbdone">
      <div className="cbbadge"><span>5★</span></div><h1 className="cbq">{L(T.done)}</h1><p className="cbmuted">{L(T.doneText)}</p>
      {!!likedCards.length && <div className="cbliked">{likedCards.map(d => <figure key={d.ru}><img src={img(d.img)} alt="" /><figcaption>{L([d.ru, d.kk])}</figcaption></figure>)}</div>}
      <div className="cbmini">{[cat && L([cat.ru, cat.kk]), a.walls.length > 1 ? `${a.walls.length} ${L(T.walls)}` : '', a.pal].filter(Boolean).map(x => <span key={x}>{x}</span>)}</div>
      <button className="cbghost" onClick={() => { setState(''); setI(0) }}>{L(T.again)}</button></div></div>
  }

  const vote = yes => { const d = deck[card]; if (!d) return
    setA(x => ({ ...x, likes: yes ? [...x.likes.filter(y => y !== d.ru), d.ru] : x.likes, nos: yes ? x.nos : [...x.nos.filter(y => y !== d.ru), d.ru] }))
    setCard(card + 1); setDrag(0); setToast(L(yes ? T.plus : T.minus)) }
  const canNext = [!!a.cat, !!a.walls[0]?.size, card >= deck.length, true, true][i]
  const go = d => { if (d > 0 && !canNext) return; const n = i + d; setI(n); window.scrollTo(0, 0); if (d > 0) setToast(`${L(T.lvl)} ${i + 1} ${L(T.passed)}`) }

  const addPics = async files => { for (const f of [...files].slice(0, 10)) {
    const id = Math.random().toString(36).slice(2); const url = URL.createObjectURL(f)
    setPics(p => [...p, { id, url, state: 'up' }])
    try { const data = await shrink(f)
      const r = await fetch(`/api/brief/${encodeURIComponent(token)}/photo`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ data }) })
      setPics(p => p.map(x => x.id === id ? { ...x, state: r.ok ? 'ok' : 'bad' } : x))
    } catch { setPics(p => p.map(x => x.id === id ? { ...x, state: 'bad' } : x)) } } }
  const send = () => { setState('sending')
    const walls = a.walls.filter(w => w.zone || w.size)
    fetch(`/api/brief/${encodeURIComponent(token)}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ answers: { ...a, walls }, lang: kk ? 'kk' : 'ru', ...(team ? { by: 'team' } : {}) }) })
      .then(r => setState(r.ok ? 'done' : 'fail'), () => setState('fail')) }

  let body = null
  if (i === 0) body = <>
    <div className="cbtiles">{CATS.map(c => <button key={c.ru} className={a.cat === c.ru ? 'on' : ''} onClick={() => { setA(x => ({ ...x, cat: c.ru, sub: '', likes: [], nos: [] })); setCard(0) }}>
      <img src={img(c.img)} alt="" loading="lazy" /><span>{L([c.ru, c.kk])}</span></button>)}</div>
    {cat && <><Lab t={T.sub} /><div className="cbchips">{cat.subs.map(sb => <button key={sb[0]} className={a.sub === sb[0] ? 'on' : ''}
      onClick={() => { const was = deckOf(cat, a.sub); one('sub', sb[0]); if (deckOf(cat, sb[0]) !== was) { setA(x => ({ ...x, likes: [], nos: [] })); setCard(0) } }}>{L(sb)}</button>)}</div></>}
  </>
  if (i === 1) { const nw = a.walls.length
    const setN = n => setA(x => { const w = x.walls.slice(0, n); while (w.length < n) w.push({ zone: '', size: '' }); return { ...x, walls: w } })
    const wset = (k, f, v) => setA(x => ({ ...x, walls: x.walls.map((w, j) => j === k ? { ...w, [f]: w[f] === v ? '' : v } : w) }))
    body = <>
      <Lab t={T.count} /><div className="cbchips">{WCOUNT.map(([ru, kz, n]) => <button key={n} className={(n === 1 ? nw === 1 : n === 2 ? nw >= 2 && nw <= 3 : n === 4 ? nw >= 4 && nw <= 5 : nw >= 6) ? 'on' : ''} onClick={() => setN(n)}>{kk ? kz : ru}</button>)}</div>
      {nw >= 6 && <div className="cbtip"><span>📐</span><span>{L(T.big)}</span></div>}
      {a.walls.map((w, k) => <div key={k} className="cbwall"><div className="cbwh"><b>{L(T.wall)} {k + 1}</b>{k > 0 && <button className="cbx" aria-label={L(T.rmw)} onClick={() => setA(x => ({ ...x, walls: x.walls.filter((_, j) => j !== k) }))}>✕</button>}</div>
        <div className="cbchips sm">{ZONES.map(z => <button key={z[0]} className={w.zone === z[0] ? 'on' : ''} onClick={() => wset(k, 'zone', z[0])}>{L(z)}</button>)}</div>
        <div className="cbchips sm">{WSIZE.map(z => <button key={z[0]} className={w.size === z[0] ? 'on' : ''} onClick={() => wset(k, 'size', z[0])}>{L(z)}</button>)}</div></div>)}
      {nw < 12 && <button className="cbaddw" onClick={() => setN(nw + 1)}>{L(T.addw)}</button>}
      {nw > 1 && <><Lab t={T.same} /><Chips k="same" opts={SAME} single /></>}
      <Chips k="where" opts={WHERE} single />
      <Lab t={T.surf} /><Chips k="surf" opts={SURF} single lim={5} />
      <Lab t={T.obst} /><Chips k="obst" opts={OBST} lim={5} />
    </>
  }
  if (i === 2) { const end = card >= deck.length
    const down = e => { start.current = e.clientX; e.currentTarget.setPointerCapture?.(e.pointerId) }
    const move = e => { if (start.current !== null) setDrag(e.clientX - start.current) }
    const up = () => { const dx = drag; start.current = null; if (Math.abs(dx) > 70) vote(dx > 0); else setDrag(0) }
    body = <>
      <div className="cbdeck">{deck.map((d, k) => { if (k < card - 1 || k > card + 2) return null
        const gone = k < card, top = k === card
        const cls = gone ? ((a.likes || []).includes(d.ru) ? ' outR' : ' outL') : k === card + 1 ? ' back1' : k > card + 1 ? ' back2' : ''
        return <div key={d.ru + k} className={'cbcardx' + cls + (top && drag ? ' drag' : '')} style={{ zIndex: 10 - k + card, ...(top && drag ? { transform: `translateX(${drag}px) rotate(${drag / 18}deg)` } : {}) }}
          {...(top ? { onPointerDown: down, onPointerMove: move, onPointerUp: up, onPointerCancel: up } : {})}>
          <img src={img(d.img)} alt="" draggable="false" />
          {top && drag > 30 && <i className="cbstamp yes">♥</i>}{top && drag < -30 && <i className="cbstamp no">✕</i>}
          <div className="cbcap"><b>{L([d.ru, d.kk])}</b><span>{!kk && d.d + ' · '}<i>{L(T.ref)}</i></span></div></div> }).reverse()}
        {end && <div className="cbcardx cbend"><div className="cbbadge"><span>★</span></div><b>{L(T.got)}</b>
          <span className="cbmuted">{L(T.liked)}: {(a.likes || []).length} {L(T.of)} {deck.length}</span>
          <button className="cbghost sm" onClick={() => { setA(x => ({ ...x, likes: [], nos: [] })); setCard(0) }}>{L(T.redo)}</button></div>}
      </div>
      <div className="cbswipe"><button className="no" aria-label={L(T.nope)} disabled={end} onClick={() => vote(false)}>✕</button>
        <span className="cbmuted">{Math.min(card + 1, deck.length)} / {deck.length}</span>
        <button className="yes" aria-label={L(T.like)} disabled={end} onClick={() => vote(true)}>♥</button></div>
      {!end && <button className="cblink" onClick={() => setCard(deck.length)}>{L(T.skipdeck)}</button>}
    </>
  }
  if (i === 3) {
    const types = [...new Set(deck.filter(d => (a.likes || []).includes(d.ru)).map(d => d.t))].slice(0, 2)
    const fit = new Set(types.flatMap(t => (PAL_FIT[t] || []).slice(0, 1)).concat(types.length === 1 ? (PAL_FIT[types[0]] || []).slice(1, 2) : []))
    const order = [...PALS.keys()].sort((x, y) => fit.has(y) - fit.has(x))
    const subjAll = [...new Map(types.flatMap(t => SUBJ_BY[t] || []).map(x => [x[0], x])).values()]
    const subj = more.subj ? subjAll : subjAll.slice(0, 5)
    body = <>
      <Lab t={T.pals} extra={fit.size ? L(T.fit) : ''} />
      <div className="cbpals">{order.map(k => { const p = PALS[k]; return <button key={p[0]} className={a.pal === p[0] ? 'on' : ''} onClick={() => one('pal', p[0])}>
        <span className="sw">{p[2].map(c => <i key={c} style={{ background: c }} />)}</span>{fit.has(k) ? '★ ' : ''}{kk ? p[1] : p[0]}</button> })}
        <button className={'wide' + (a.pal === BRAND_PAL[0] ? ' on' : '')} onClick={() => one('pal', BRAND_PAL[0])}><span className="sw"><i style={{ background: '#555' }} /><i style={{ background: '#888' }} /><i style={{ background: '#bbb' }} /></span>
          <span>{L(BRAND_PAL)}<em>{L(T.brand)}</em></span></button></div>
      <Lab t={T.subj} extra={subj.length ? L(T.subjfit) : ''} />
      <div className="cbchips">{[...subj, ...SUBJ_ALL].map(x => <button key={x[0]} className={(a.subj || []).includes(x[0]) ? 'on' : ''} onClick={() => tog('subj', x[0])}>{L(x)}</button>)}
        {!more.subj && subjAll.length > 5 && <button className="more" onClick={() => setMore({ ...more, subj: true })}>{L(T.more)} {subjAll.length - 5} ▾</button>}</div>
      {(a.subj || []).includes('Надпись') && <><label className="cbfield"><span>{L(T.ttext)}</span><input value={a.ttext || ''} maxLength={200} onChange={e => set('ttext', e.target.value)} /></label>
        <Lab t={T.tlang} /><Chips k="tlang" opts={TLANG} single /></>}
      <Lab t={T.mood} /><Chips k="mood" opts={MOOD} lim={6} />
      <Lab t={T.who} /><Chips k="who" opts={WHO} lim={4} />
    </>
  }
  if (i === 4) body = <>
    <label className="cbupload"><span className="cbcam">📷</span><b>{pics.length ? `✓ ${pics.filter(p => p.state === 'ok').length} / ${pics.length}` : L(a.walls.length > 1 ? T.photos : T.photo) + (a.walls.length > 1 ? ` (${a.walls.length})` : '')}</b>
      <span className="cbmuted">{L(T.gallery)}</span>
      <input type="file" accept="image/*" multiple hidden onChange={e => { const f = e.target.files; f.length && addPics(f); e.target.value = '' }} /></label>
    {!!pics.length && <div className="cbpics">{pics.map(p => <span key={p.id} className={'cbpic ' + p.state}><img src={p.url} alt="" /></span>)}</div>}
    <Lab t={T.skip} /><Chips k="skip" opts={SKIP} lim={6} />
    <Lab t={T.budget} /><Chips k="budget" opts={BUDGET} single />
    <Lab t={T.when} /><Chips k="when" opts={WHEN} single />
    <label className="cbfield"><span>{L(T.idea)}</span><input value={a.idea || ''} maxLength={600} placeholder={L(T.ideaph)} onChange={e => set('idea', e.target.value)} /></label>
    <label className="cbfield"><span>{L(T.name)}</span><input value={a.name || ''} maxLength={80} autoComplete="name" onChange={e => set('name', e.target.value)} /></label>
    <label className="cbfield"><span>{L(T.phone)}</span><input value={a.phone || ''} maxLength={30} inputMode="tel" autoComplete="tel" placeholder="+7" onChange={e => set('phone', e.target.value)} /></label>
  </>

  return <div className="cb">{Top}
    <p className="cbmuted cbtask">{L(T.title)} · {task.title}</p>
    <div className="cblevels">{[0, 1, 2, 3, 4].map(k => <i key={k} className={k < i ? 'done' : k === i ? 'now' : ''} />)}</div>
    <div className="cblvl"><span>{L(T.lvl)} {i + 1} {L(T.of)} 5</span><b>{'★'.repeat(i)}{'☆'.repeat(5 - i)}</b></div>
    <h1 className="cbq">{L(T.q[i])}</h1>
    <div className="cbtip"><span>💡</span><span>{L(T.tip[i])}</span></div>
    {body}
    {state === 'fail' && <p className="cbfail">{L(T.fail)}</p>}
    <div className="cbnav">{i > 0 && <button className="cbghost" onClick={() => go(-1)}>{L(T.back)}</button>}
      {i === 4 ? <button className="cbgo" disabled={state === 'sending' || pics.some(p => p.state === 'up')} onClick={send}>{state === 'sending' ? L(T.sending) : L(T.send)}</button>
        : <button className="cbgo" disabled={!canNext} onClick={() => go(1)}>{L(T.next)}</button>}
      {!canNext && i < 3 && <p className="cbneed">{L(T.need[i])}</p>}</div>
    {toast && <div className="cbtoast">{toast}</div>}
  </div>
}
