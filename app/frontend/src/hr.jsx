import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { Copy } from './ui.jsx'
import { DossierBtn, Radar } from './dossier.jsx'
import './hr.css'
import { OnboardStatus } from './onboard.jsx'
import { TalentBase, HireStats } from './hrbase.jsx'
import { InviteHub } from './invite.jsx'
import { DesignKpd } from './designday.jsx'
import { WheelChart, WheelForm, WheelLegend, Avatar, PersonCard } from './team.jsx'
import { CandPeek } from './hrtrial.jsx'

// «Команда → Кандидаты» (HEAD 26.11 «отдел HR»): анкеты по ссылке-вакансии, шаги до «Принять», подсказка уровня по ответам.
// Видит только HEAD. Строка в «Базе кандидатов» и «Сотрудниках» пишется сервером сама (hr_sheets.py).
const STAGE = [['new', 'Новые'], ['talk', 'Связались'], ['interview', 'Собеседование'], ['trial', 'Пробная'], ['guest', 'Гости'],
  ['hired', 'Приняты'], ['reserve', 'Резерв'], ['rejected', 'Отказ']]
const STAGE1 = { new: 'Новый', talk: 'Связались', interview: 'Собеседование', trial: 'Пробная смена', guest: 'Гостевая неделя', hired: 'Принят', reserve: 'Резерв', rejected: 'Отказ' }
const SHORT = { art: 'Художники', print: 'Печать', mop: 'Продажи', design: 'Дизайн', video: 'Маркетинг' }
const MKT_JOBS = [['all', 'Руководитель — видит всё'], ['smm', 'Контент и публикации'], ['stories', 'Сторис и баннеры'], ['target', 'Таргет'], ['video', 'Съёмка']]
const days = iso => Math.floor((Date.now() - new Date(iso)) / 864e5)
const ago = iso => { const d = days(iso); return d < 1 ? 'сегодня' : d === 1 ? 'вчера' : `${d} дн.` }
const wa = (c, text) => `https://wa.me/7${c.phone.slice(1)}?text=${encodeURIComponent(text)}`
const day2 = d => d ? `${d.slice(8, 10)}.${d.slice(5, 7)}` : ''
const meLink = c => `${location.origin}/?me=${c.token}`
// Приглашение на пробный день (HEAD 28.11): тот же текст, что на личной странице кандидата, плюс ссылка на неё
const trialText = (c, v) => v.state !== 'ok' && !c.bot ? trialBotText(c) : v.state !== 'ok' ?
  `Здравствуйте, ${c.full_name.split(' ').slice(-1)[0]}! Это ARTGAME. Приглашаем вас на пробный день — день работы на объекте с куратором. Выберите удобный день по ссылке, куратор подтвердит и пришлёт время и адрес: ${meLink(c)}` :
  [`Здравствуйте, ${c.full_name.split(' ').slice(-1)[0]}! Это ARTGAME. Ждём вас на пробный день.`,
  `Когда: ${day2(v.day)}${v.time ? `, в ${v.time}` : ''}`, v.place && `Куда: ${v.place}`,
  v.who && `Встретит: ${v.who}${v.who_phone ? `, ${v.who_phone}` : ''}`, v.bring && `Взять с собой: ${v.bring}`,
  'Пробный день оплачивается, если вас возьмут в команду или позовут на гостевую неделю. Если не получается прийти — сразу сообщите куратору.',
  `Подробнее: ${meLink(c)}`].filter(Boolean).join('\n')
const STATE = { pick: 'Кандидат выбирает день', wait: 'Ждёт подтверждения куратора ГИП', ok: 'День подтверждён' }
const botLink = c => `https://t.me/artgame_team_bot?start=c_${c.token}`
const nm = c => c.full_name.split(' ').slice(-1)[0]
// Пробная, а кандидат ещё не в боте (HEAD 28.11 «почему такое сообщение?»): сразу ссылка на бот и что нажать
const trialBotText = c => `Здравствуйте, ${nm(c)}! Это ARTGAME. Приглашаем вас на пробный день — день работы на объекте с куратором.\n` +
  `Выберите удобный день по ссылке — куратор подтвердит и пришлёт время, адрес и свой телефон:\n${meLink(c)}\n` +
  `Чтобы ответ и напоминание пришли в Telegram, откройте ссылку и нажмите «Старт» в боте ARTGAME:\n${botLink(c)}`
// Кнопки WhatsApp / Telegram в шапке карточки (HEAD 28.11 «правильные сообщения из этого отдела»): текст — по этапу кандидата.
// Кто ещё не в боте — в конце ссылка на бот и «нажмите Старт»: дальше приглашения и напоминания приходят сами.
const botTail = c => c.bot ? '' : `\nЧтобы получать от нас приглашения и напоминания, откройте ссылку и нажмите «Старт» в боте ARTGAME:\n${botLink(c)}`
const waText = c => {
  const hi = `Здравствуйте, ${nm(c)}! Это ARTGAME.`
  switch (c.stage) {
    case 'new': return `${hi} Вы оставили анкету «${c.dir_title}». Удобно созвониться сегодня или завтра?` + botTail(c)
    case 'talk': return `${hi} Продолжаем по вашей анкете «${c.dir_title}». Следующий шаг напишем в ближайшие дни.` + botTail(c)
    case 'interview': return `${hi} Приглашаем на собеседование${c.meet_on ? ` ${day2(c.meet_on)}` : ''}. Во сколько вам удобно?` + botTail(c)
    case 'trial': return trialText(c, c.trial?.invite || { state: c.trial_on ? 'wait' : 'pick' })
    case 'hired': return `${hi} Вы в команде! Откройте бот ARTGAME в Telegram: https://t.me/artgame_team_bot — нажмите «Старт», потом «ARTGAME» внизу, введите имя и этот номер: ${c.phone}. Приложение покажет правила, ТБ и первые шаги.`
    case 'reserve': case 'rejected': return `${hi} Спасибо за анкету и потраченное время. Сейчас позвать в команду не можем, но анкета осталась у нас: когда появится место, напишем.`
    default: return hello(c)
  }
}
const waLink = c => (waText(c).match(/https:\/\/\S+$/) || [''])[0]
const hello = c => `Здравствуйте, ${c.full_name.split(' ').slice(-1)[0]}! Это ARTGAME, вы оставили анкету «${c.dir_title}». Удобно созвониться сегодня или завтра?`

// HEAD 28.11 «в телеграм сразу по номеру написать»: t.me/+7… открывает чат с кандидатом, текст Telegram по номеру
// не подставляет — копируем текст этапа в буфер, остаётся вставить. Номер скрыт в Telegram — «Выбрать чат» (share).
// ник из анкеты (поле «Telegram»): «@lev_k», «t.me/lev_k», «lev_k» → lev_k; не похоже на ник — null
const tgNick = v => { const m = String(v || '').trim().replace(/^(https?:\/\/)?(t\.me|telegram\.me)\//i, '').replace(/^@/, '').match(/^[A-Za-z][A-Za-z0-9_]{4,31}$/); return m ? m[0] : null }
function TgBtn({ c, text: given, label }) {
  const [msg, setMsg] = useState('')
  const nick = tgNick(c.answers?.tg)   // HEAD 28.11: сначала ник из анкеты, потом номер, потом «выбрать чат»
  const text = given || waText(c), link = (text.match(/https:\/\/\S+$/) || [''])[0]
  const copy = () => { try { navigator.clipboard?.writeText(text).then(() => setMsg('Текст скопирован — вставь в чат'), () => setMsg('')) } catch { /* */ }
    setTimeout(() => setMsg(''), 8000) }
  return <>
    <a className="btn ghost mini" href={nick ? `https://t.me/${nick}` : `https://t.me/+7${c.phone.slice(1)}`} target="_blank" rel="noreferrer" onClick={copy}>{label || (nick ? `Telegram @${nick}` : 'Telegram')}{label && nick ? ` @${nick}` : ''}</a>
    {msg && <span className="small ok hrtgmsg">{msg}. Не открылся чат — <a href={`https://t.me/share/url?url=${encodeURIComponent(link || 'https://t.me/artgame_team_bot')}&text=${encodeURIComponent(text.replace(link, '').trim())}`}
      target="_blank" rel="noreferrer">выбрать чат</a></span>}</>
}

// из «Базы» «На пробную» (HEAD 08.12): открыть созданную карточку во вкладке «Кандидаты»
const openCand = id => { try { sessionStorage.setItem('artgame.cand.open', String(id)) } catch { /* */ } window.dispatchEvent(new CustomEvent('artgame:team-tab', { detail: 'hr' })) }
// «Команда» у руководителей среднего звена (HEAD 09.12, «да»): люди и карточки без настроек, база с «Позвать на проект»,
// подрядчики, «Мои кандидаты». Ставки, роли, приём, статусы и воронка — только у HEAD.
const LEAD_DEPTS = [['Роспись', ['lead_artist', 'artist_pro', 'artist']], ['Саппорты', ['support']], ['Печать', ['print_master', 'print_operator']],
  ['Дизайн', ['lead_designer', 'designer_asst']], ['Продажи', ['mop_vip', 'mop']], ['Маркетинг', ['marketer']], ['Плотники', ['carpenter']]]
export function LeadTeam({ me, ROLE }) {
  const [v, setV] = useState(() => { try { return sessionStorage.getItem('artgame.lead.v') || 'team' } catch { return 'team' } })
  const pick = x => { setV(x); try { sessionStorage.setItem('artgame.lead.v', x) } catch { /* */ } }
  // HEAD 22.12: Главному дизайнеру — только «Команда» с контактами и «Мои кандидаты»
  const slim = !!me.team_people_only
  const TABS = [['team', 'Команда'], ['base', 'База'], ['co', 'Подрядчики'], ['mine', 'Мои кандидаты']].filter(([k]) => !slim || k === 'team' || k === 'mine')
  const cur = TABS.some(([k]) => k === v) ? v : 'team'
  return <>
    <div className="segf hrtabs mktnav">{TABS.map(([k, t]) => <button key={k} className={cur === k ? 'on' : ''} onClick={() => pick(k)}>{t}</button>)}</div>
    {cur === 'base' ? <TalentBase key="lp" kind="person" head={false} lead /> : cur === 'co' ? <TalentBase key="lc" kind="contractor" head={false} /> :
      cur === 'mine' ? <MyCands /> : <LeadPeople me={me} ROLE={ROLE} />}
  </>
}

function LeadPeople({ me, ROLE }) {
  const [l, setL] = useState(null), [err, setErr] = useState(''), [card, setCard] = useState(null), [q, setQ] = useState('')
  useEffect(() => { api('/team/people').then(x => setL(x.items), e => setErr(e.message)) }, [])
  if (!l) return <div className="card muted">{err || 'Загрузка…'}</div>
  const cur = card && l.find(x => x.id === card)
  if (cur) return <PersonCard p={cur} ROLE={ROLE} lead contacts={!!me.team_people_only} close={() => setCard(null)} />
  const qq = q.trim().toLowerCase()
  const f = qq ? l.filter(p => (p.full_name + ' ' + (p.nickname || '')).toLowerCase().includes(qq)) : l
  return <>
    <div className="card"><h2>Команда · {l.length}</h2><p className="small muted">Открой человека — связь, проекты, отзывы, колесо баланса. Оценить можно прямо в карточке.</p>
      <input className="hrsearch" type="search" placeholder="Поиск по имени" value={q} onChange={e => setQ(e.target.value)} /></div>
    {LEAD_DEPTS.map(([t, roles]) => { const g = f.filter(p => roles.includes(p.role_code)); return g.length > 0 && <div key={t} className="card dept">
      <h3>{t} <span className="tag">{g.length}</span></h3>
      <div className="tmgrid">{g.map(p => <div key={p.id} className="person"><button className="prow tmface" onClick={() => setCard(p.id)}>
        <Avatar p={p} size={64} /><b>{p.full_name}</b>{p.nickname && <span className="nick r">{p.nickname}</span>}<span className="r">{ROLE[p.role_code] || ''}</span>
        {p.guest_until && <i className="m">гость</i>}{!p.guest_until && p.newbie && <i className="m">новичок</i>}</button></div>)}</div></div> })}
  </>
}

function MyCands() {
  const [l, setL] = useState(null), [err, setErr] = useState('')
  useEffect(() => { api('/hr/trials/all').then(x => setL(x.items), e => setErr(e.message)) }, [])
  if (!l) return <div className="card muted">{err || 'Загрузка…'}</div>
  if (!l.length) return <div className="card"><h3>Мои кандидаты</h3><p className="small muted">Сейчас ты никого не ведёшь. Когда HEAD назначит тебя куратором пробного дня или гостевой недели, человек появится здесь.</p></div>
  const dd = d => d ? `${d.slice(8, 10)}.${d.slice(5, 7)}` : ''
  return l.map(c => <div key={c.id} className="card mycand"><span className="tag">{c.stage}{c.trial_on ? ` · ${dd(c.trial_on)}` : ''}{c.done ? ' · оценено' : ''}</span>
    <h3>{c.full_name}</h3><p className="small muted">{c.dir_title}{c.object ? ` · ${c.object}` : ''}</p>
    {c.phone && <div className="row0"><a className="btn ghost mini" href={`tel:+7${c.phone.slice(1)}`}>Позвонить</a>
      <a className="btn ghost mini" href={`https://wa.me/7${c.phone.slice(1)}`} target="_blank" rel="noreferrer">WhatsApp</a></div>}
    <CandPeek id={c.id} /></div>)
}

export function TeamTabs({ children }) {
  const [v, setV] = useState(() => { try { return sessionStorage.getItem('artgame.team.v') || 'team' } catch { return 'team' } })
  const [n, setN] = useState(0)
  useEffect(() => { api('/hr/candidates').then(b => setN(b.new), () => {}) }, [])
  const pick = x => { setV(x); try { sessionStorage.setItem('artgame.team.v', x) } catch { /* */ } }
  useEffect(() => { const h = e => pick(e.detail); window.addEventListener('artgame:team-tab', h); return () => window.removeEventListener('artgame:team-tab', h) }, [])
  // HEAD 28.11 «полноценный отдел HR»: команда, кандидаты, база людей, подрядчики, цифры найма
  const TABS = [['team', 'Команда'], ['hr', 'Кандидаты'], ['base', 'База'], ['co', 'Подрядчики'], ['stats', 'Цифры'], ['kpd', 'КПД']]
  return <>
    <div className="segf hrtabs mktnav">{TABS.map(([k, t]) => <button key={k} className={v === k ? 'on' : ''} onClick={() => pick(k)}>
      {t}{k === 'hr' && n ? <b className="hrn">{n}</b> : null}</button>)}</div>
    {v === 'hr' ? <Candidates onCount={setN} /> : v === 'base' ? <TalentBase key="p" kind="person" Invite={Invite} /> : v === 'co' ? <TalentBase key="c" kind="contractor" /> :
      v === 'stats' ? <HireStats /> : v === 'kpd' ? <DesignKpd /> : children}
  </>
}

export function Candidates({ onCount }) {
  const [b, setB] = useState(null)
  const [dir, setDir] = useState('')
  const [stage, setStage] = useState('new')
  const [open, setOpen] = useState(() => { try { const x = sessionStorage.getItem('artgame.cand.open'); sessionStorage.removeItem('artgame.cand.open'); return x ? +x : null } catch { return null } })
  const [links, setLinks] = useState(false)
  const [inv, setInv] = useState(null)
  // HEAD 03.12 «чтобы я всё видел, кто где и как»: «Воронка» — все живые кандидаты на одном экране; «По этапам» — как раньше
  const [view, setView] = useState(() => { try { return sessionStorage.getItem('artgame.cand.view') || 'pipe' } catch { return 'pipe' } })
  const [q, setQ] = useState('')
  const [hotOnly, setHotOnly] = useState(false)
  const pickView = x => { setView(x); try { sessionStorage.setItem('artgame.cand.view', x) } catch { /* */ } }
  const load = () => api('/hr/candidates').then(x => { setB(x); onCount?.(x.new) }, () => setB({ items: [], dirs: {}, links: {}, invited: [] }))
  useEffect(() => { load() }, [])
  if (!b) return <div className="card muted">Загрузка…</div>
  if (open) return <CandCard id={open} back={() => { setOpen(null); load() }} />
  const list = b.items.filter(c => !dir || c.dir === dir)
  const by = k => list.filter(c => c.stage === k)
  const shown = by(stage)
  const qq = q.trim().toLowerCase(), qd = qq.replace(/\D/g, '')
  const found = qq ? b.items.filter(c => c.full_name.toLowerCase().includes(qq) || (qd.length >= 3 && c.phone.includes(qd.replace(/^7/, '8')))) : null
  return <>
    <div className="card hrhead">
      <div className="hrrow"><h2>Кандидаты</h2><div className="hrrow">
        <button className="mini" onClick={() => setInv(inv ? null : {})}>{inv ? 'Закрыть' : 'Пригласить сразу'}</button>
        <button className="ghost mini" onClick={() => setLinks(!links)}>{links ? 'Скрыть ссылки' : 'Ссылки для приглашения'}</button></div></div>
      {inv && <Invite b={b} done={id => { setInv(null); load(); setOpen(id) }} />}
      <p className="muted small">Анкета по ссылке без входа. Новые — ответить за 2 дня{b.waiting ? <>, <b className="hrhot">ждут дольше: {b.waiting}</b></> : null}.</p>
      {links && <InviteHub Invite={Invite} onInvited={id => { setLinks(false); load(); setOpen(id) }} />}
    </div>
    <div className="hrpipebar">
      <div className="segf hrview">{[['pipe', 'Воронка'], ['stages', 'По этапам']].map(([k, t]) => <button key={k} className={view === k ? 'on' : ''} onClick={() => pickView(k)}>{t}</button>)}</div>
      <input className="hrsearch" type="search" placeholder="Поиск: имя или телефон" value={q} onChange={e => setQ(e.target.value)} /></div>
    {found ? <div className="hrlist">{found.length ? found.map(c => <PipeRow key={c.id} c={c} open={setOpen} stage />) : <div className="card muted">Никого не нашёл.</div>}</div> : <>
    <div className="hrstages hrdirs">{[['', 'Все'], ...Object.entries(b.dirs).map(([k, t]) => [k, SHORT[k] || t])].map(([k, t]) => <button key={k} className={dir === k ? 'on' : ''} onClick={() => setDir(k)}>{t}</button>)}</div>
    {view === 'pipe' ? <Pipeline list={list} b={b} open={setOpen} hotOnly={hotOnly} setHotOnly={setHotOnly} /> : <>
    <div className="hrstages">{STAGE.map(([k, t]) => { const n = by(k).length
      return <button key={k} className={stage === k ? 'on' : n ? '' : 'none'} onClick={() => setStage(k)}>{t}<b>{n}</b></button> })}</div>
    {!shown.length && <div className="card muted">{stage === 'new' ? 'Новых анкет нет. Скопируй ссылку-вакансию и поставь её в Instagram, OLX или hh.kz.' : 'Здесь пока никого.'}</div>}
    <div className="hrlist">{shown.map(c => <button key={c.id} className="hritem" onClick={() => setOpen(c.id)}>
      {c.thumb ? <img src={c.thumb} alt="" loading="lazy" /> : <span className="hrnoimg">{c.full_name[0]}</span>}
      <span className="hrmain"><b>{c.full_name}</b><span className="muted small">{c.dir_title} · {c.city || '—'} · {ago(c.created_at)}</span>
        <span className="hrtags">{c.level_title && <i className="tag okt">≈ {c.level_title}</i>}
          {c.stars ? <i className="tag">{'★'.repeat(c.stars)}</i> : null}
          {c.prior?.status && <i className="tag hrwarn">уже был: {c.prior.status}</i>}
          {c.waiting && <i className="tag hott">ждёт {days(c.stage_at)} дн.</i>}
          {!c.submitted && <i className="tag">не дописал</i>}
          {c.trial_on && c.stage === 'trial' && <i className="tag">пробная {c.trial_on.slice(8, 10)}.{c.trial_on.slice(5, 7)}</i>}
          {c.stage === 'trial' && c.trial_done && <i className={'tag ' + (c.trial_verdict === 'take' ? 'okt' : c.trial_verdict === 'no' ? 'hott' : 'hrwarn')}>оценили — реши</i>}</span></span>
    </button>)}</div></>}</>}
  </>
}

// «Воронка» (HEAD 03.12): этапы сверху вниз (на компьютере — колонками), в строке — что сейчас, кто ведёт, сколько дней.
// Красным — кто застрял: ждёт тебя или куратора дольше срока. Ниже — кого бот позвал, а анкеты нет.
const PIPE = [['new', 'Новые анкеты', c => c.stage === 'new' || c.stage === 'talk'], ['interview', 'Собеседование', c => c.stage === 'interview'],
  ['trial', 'Пробная', c => c.stage === 'trial'], ['guest', 'Гостевая неделя', c => c.stage === 'guest'],
  ['noapp', 'Приняты — ждём входа', c => c.stage === 'hired' && !c.person_id]]
const dd = n => n < 1 ? 'сегодня' : `${n} дн.`
const WAIT = { head: 'ждёт тебя', curator: 'ждёт куратора', cand: 'ждёт кандидата' }
function PipeRow({ c, open, stage }) {
  const p = c.pipe || {}
  return <button className={'hrpiperow' + (p.hot || c.agree_late > 0 ? ' hot' : '')} onClick={() => open(c.id)}>
    <span className="hrpname"><b>{c.full_name}</b><i className="muted">{SHORT[c.dir] || c.dir_title}{c.city ? ` · ${c.city}` : ''}</i></span>
    <span className="hrpnow">{stage && <i className="tag">{STAGE1[c.stage]}</i>}{p.now}</span>
    {c.agree_late > 0 && <span className="hrpnow"><i className="tag hott">договорённость просрочена</i></span>}
    <span className="hrpmeta">{p.who ? <>ведёт <b>{p.who}</b> · </> : null}{WAIT[p.wait] ? <><span className={'hrpwait w-' + p.wait}>{WAIT[p.wait]}</span> · </> : null}{dd(p.days || 0)} на этапе</span>
  </button>
}
function Pipeline({ list, b, open, hotOnly, setHotOnly }) {
  const live = PIPE.map(([k, t, f]) => [k, t, list.filter(f)])
  const all = live.reduce((n, [, , xs]) => n + xs.length, 0)
  const isHot = c => c.pipe?.hot || c.agree_late > 0
  const hot = live.reduce((n, [, , xs]) => n + xs.filter(isHot).length, 0)
  const inv = b.invited || []
  return <>
    <div className="hrpipesum"><span>В работе: <b>{all}</b></span>
      {hot ? <button className={'mini ' + (hotOnly ? '' : 'ghost')} onClick={() => setHotOnly(!hotOnly)}>Застряли: {hot}{hotOnly ? ' · показать всех' : ''}</button>
        : <span className="ok small">Никто не застрял</span>}</div>
    <div className="hrpipe">{live.map(([k, t, xs]) => { const ys = hotOnly ? xs.filter(isHot) : xs
      return <section key={k} className="hrpcol"><h3>{t} <b>{ys.length}</b></h3>
        {ys.length ? ys.map(c => <PipeRow key={c.id} c={c} open={open} />) : <p className="muted small">Никого</p>}</section> })}</div>
    {inv.length > 0 && !hotOnly && <div className="card hrinvited"><h3>Позвали — анкету не заполнили <b>{inv.length}</b></h3>
      <p className="small muted">Бот отправил ссылку-анкету тем, кто написал про работу в WhatsApp или Instagram. Напомнить — в лиде Битрикса.</p>
      {inv.map(x => <div key={x.entity + x.id} className="hrinvrow"><span><b>{x.name}</b><i className="muted small"> · {SHORT[x.dir] || ''}{x.city ? ` · ${x.city}` : ''} · {x.channel === 'instagram' ? 'Instagram' : 'WhatsApp'} · {ago(x.at)}</i></span>
        {x.url ? <a className="btn ghost mini" href={x.url} target="_blank" rel="noreferrer">Написать</a> : null}</div>)}</div>}
  </>
}

// «Пригласить сразу» (HEAD 28.11 «человеку, которого мы знаем и специально пригласили»): без анкеты и пробной.
// Тот же бот: ссылка → «Старт» → «Открыть ARTGAME» → имя и этот телефон — роль встаёт сама.
const inviteText = c => `Здравствуйте, ${nm(c)}! Это ARTGAME. Приглашаем вас в команду${c.stage === 'guest' ? ' — сначала гостевая неделя' : ''}.\n` +
  `1. Откройте ссылку и нажмите «Старт»: ${botLink(c)}\n2. Нажмите «Открыть ARTGAME».\n3. Введите имя и этот номер: ${c.phone}.\n` +
  'Приложение покажет правила, ТБ и первые шаги.'
export function Invite({ b: given, done, start, trial }) {
  const [b, setB] = useState(given)
  useEffect(() => { if (!given) api('/hr/candidates').then(setB, () => setB({ dirs: {}, levels: {} })) }, [])
  const [f, setF] = useState({ dir: 'art', guest: false, ...(start || {}) })
  const [err, setErr] = useState(''), [busy, setBusy] = useState(false), [c, setC] = useState(null)
  if (!b) return <p className="small muted">…</p>
  const roles = (b.levels || {})[f.dir] || []
  const role = f.role && roles.some(([k]) => k === f.role) ? f.role : roles[0]?.[0]
  const go = () => { setBusy(true); setErr('')
    api('/hr/invite', { method: 'POST', body: { full_name: f.name || '', phone: f.phone || '', city: f.city || '', dir: f.dir, role, guest: trial ? false : f.guest, trial: !!trial,
      ...(role === 'marketer' ? { mkt_job: f.mkt_job === 'all' ? null : f.mkt_job || 'smm' } : {}),
      ...(f.guest ? { trial_by: +f.trial_by || null, trial_object: +f.trial_object || null } : {}) } })
      .then(x => { if (trial) { openCand(x.id); done?.(x.id) } else setC(x) }, e => setErr(e.message)).finally(() => setBusy(false)) }
  if (c) return <div className="hrform hrinv"><p className="small ok">✓ {c.full_name} — {c.stage === 'guest' ? 'гостевая неделя' : 'в команде'}. Отправь ему вход:</p>
    <p className="small hrpre">{inviteText(c)}</p>
    <div className="hrsend"><TgBtn c={c} text={inviteText(c)} label="Отправить в Telegram" />
      <a className="btn ghost mini" href={wa(c, inviteText(c))} target="_blank" rel="noreferrer">Отправить в WhatsApp</a>
      <Copy text={inviteText(c)} label="Скопировать текст" /></div>
    <button className="ghost mini" onClick={() => done(c.id)}>Открыть карточку</button></div>
  return <div className="hrform hrinv">
    <p className="small muted">{trial ? 'Карточка кандидата «Связались» без анкеты: откроется в «Кандидатах», там назначишь пробную — день выберет сам человек, куратор подтвердит.'
      : 'Без анкеты и пробной: человек сразу получает роль. Войдёт через бот ARTGAME с этим телефоном.'}</p>
    <label>Фамилия и имя</label><input value={f.name || ''} maxLength={120} onChange={e => setF({ ...f, name: e.target.value })} />
    <label>Телефон</label><input inputMode="tel" placeholder="8 777 123 45 67" value={f.phone || ''} onChange={e => setF({ ...f, phone: e.target.value })} />
    <label>Город</label><input value={f.city || ''} maxLength={60} onChange={e => setF({ ...f, city: e.target.value })} />
    <label>Направление</label><div className="segf hrdirs2">{Object.entries(b.dirs).map(([k, t]) => <button key={k} className={f.dir === k ? 'on' : ''} onClick={() => setF({ ...f, dir: k })}>{SHORT[k] || t}</button>)}</div>
    <label>Роль</label><select value={role || ''} onChange={e => setF({ ...f, role: e.target.value })}>{roles.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
    {role === 'marketer' && <><label>Задача в отделе маркетинга</label><select value={f.mkt_job || 'smm'} onChange={e => setF({ ...f, mkt_job: e.target.value })}>
      {MKT_JOBS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></>}
    {!trial && <div className="segf">{[[false, 'Сразу в команду'], [true, 'Гостевая неделя']].map(([k, t]) => <button key={t} className={f.guest === k ? 'on' : ''} onClick={() => setF({ ...f, guest: k })}>{t}</button>)}</div>}
    {/* HEAD 03.12: гость без куратора — некому назначить первый выход и дать рекомендацию */}
    {!trial && f.guest && <><label>Куратор гостевой недели</label><select value={f.trial_by || ''} onChange={e => setF({ ...f, trial_by: e.target.value })}>
      <option value="">Выбрать, кто ведёт…</option>{(b.evaluators || []).map(([pid, n]) => <option key={pid} value={pid}>{n}</option>)}</select>
      <label>Проект, куда выходит</label><select value={f.trial_object || ''} onChange={e => setF({ ...f, trial_object: e.target.value })}>
      <option value="">Куратор решит сам</option>{(b.objects || []).map(o => <option key={o.id} value={o.id}>№{o.id} {o.title}{o.city ? ` · ${o.city}` : ''}</option>)}</select></>}
    {err && <p className="hrerr">{err}</p>}
    <button disabled={busy || !(f.name || '').trim() || !(f.phone || '').trim() || !role || (!trial && f.guest && !f.trial_by)} onClick={go}>{busy ? 'Создаю…' : trial ? 'Создать карточку и назначить пробную' : 'Пригласить'}</button></div>
}

function Answers({ c }) {
  const a = c.answers || {}
  const val = it => { const v = a[it.key], o = a[it.key + '_other']
    const s = Array.isArray(v) ? v.join(', ') : v || ''
    return [s, o].filter(Boolean).join(' · ') }
  return (c.steps || []).slice(1).map((s, n) => { const rows = s.items.filter(it => it.t !== 'resume' && val(it))
    return rows.length ? <div key={n} className="card hrans"><h3>{s.title[0]}</h3>
      {rows.map(it => <div key={it.key} className="hrqa"><span>{it.q[0]}</span><b>{val(it)}</b></div>)}</div> : null })
}

// «Сейчас: …» наверху карточки (HEAD 28.11): где кандидат и одна главная кнопка под этот шаг; остальное — ниже.
const hhmm = iso => new Date(iso).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
function now(c) {
  const t = c.trial, v = t?.invite || {}, g = c.guest
  switch (c.stage) {
    case 'new': return [`Новая анкета, ${ago(c.created_at)}. Свяжись с кандидатом.`, c.bot ? 'talk' : 'tg']
    case 'talk': return ['Связались. Дальше — собеседование или сразу пробная.', 'interview']
    case 'interview': return [`Собеседование ${c.meet_on ? day2(c.meet_on) : 'без даты'}.${c.bot ? '' : ' Кандидат не в боте.'}`, 'trial']
    case 'trial':
      // HEAD 01.12 «дальнейшие действия не продуманы»: после оценки — три шага; пробная оплачивается только при приёме
      if (t?.at) return [t.noshow ? 'Не пришёл на пробный день. Отказ — или перенеси пробную, если была уважительная причина.'
        : `${t.reviewer || 'Куратор'} оценил пробный день: ${t.verdict}. Реши: гостевая неделя (неделя смен, потом решаешь окончательно), сразу в команду или отказ. Пробная оплатится при гостевой неделе или приёме.`,
        t.noshow ? ['rejected', 'move'] : ['hired', 'rejected']]
      if (t?.late) return [`Пробный день ${day2(c.trial_on)} прошёл — ждём оценку куратора ${t.by_name || ''}.`, null]
      if (v.state === 'ok') return [`Пробный день ${day2(c.trial_on)}${v.time ? ` в ${v.time}` : ''}${v.place ? `, ${v.place}` : ''}.${v.coming ? ' Кандидат ответил «Приду».' : ''}`, c.bot ? null : 'tg']
      if (v.state === 'wait') return [`Кандидат выбрал ${day2(c.trial_on)} — ждём подтверждения куратора ${t?.by_name || ''}${v.wait_at ? ` с ${hhmm(v.wait_at)}` : ''}.`, null]
      if (v.other) return [`Ни один день не подошёл: «${v.other}». Поставь новое окно.`, 'move']
      return [c.bot ? `Кандидат выбирает день${v.from ? ` ${day2(v.from)}–${day2(v.to)}` : ''} в боте.` : 'Кандидат ещё не в боте — отправь ему ссылку, там он выберет день.', c.bot ? null : 'tg']
    case 'guest': return [g?.asked ? `Гостевая неделя закончилась: ${g.shifts} смен. Реши — принять, продлить или отказ.` : `Гостевая неделя до ${g?.until ? day2(g.until) : '…'}: ${g?.shifts || 0} смен.`, g?.asked ? 'guestblock' : null]
    case 'hired': return [c.person_id ? 'В команде, вошёл в приложение.' : 'Принят — ждём, когда войдёт в приложение.', c.person_id ? null : 'tg']
    default: return [c.stage === 'reserve' ? `В резерве${c.reason ? `: ${c.reason}` : ''}.` : `Отказ${c.reason ? `: ${c.reason}` : ''}.`, null]
  }
}
const MAIN = { talk: 'Отметить «Связались»', interview: 'Назначить собеседование', trial: 'Назначить пробную', hired: 'Принять в команду', rejected: 'Отказ', move: 'Перенести пробную', guestblock: 'Решить по гостю' }
function NowBar({ c, save, open }) {
  const [text, act] = now(c)
  const acts = Array.isArray(act) ? act : act ? [act] : []
  return <div className="card hrnow"><span className="kick">Сейчас</span><p>{text}</p>
    {act === 'tg' ? <TgBtn c={c} label={c.stage === 'new' ? 'Написать в Telegram' : 'Отправить в Telegram'} /> :
      acts.length > 0 && <div className="hrrow hrnowacts">{acts.map((a, i) => <button key={a} className={i ? 'ghost mini' : 'mini'}
        onClick={() => a === 'talk' ? save({ stage: 'talk' }) : open(a)}>{a === 'hired' && c.trial?.at ? 'Гостевая неделя или в команду' : MAIN[a]}</button>)}</div>}</div>
}

function CandCard({ id, back }) {
  const [c, setC] = useState(null)
  const [err, setErr] = useState('')
  const [hk, setHk] = useState(0)     // «История» перечитывается после «Договорились» и колеса
  const [act, setAct] = useState('')   // какое действие раскрыто: interview / trial / hired / reserve / rejected
  const [f, setF] = useState({})
  const [show, setShow] = useState(false)
  const [undo, setUndo] = useState('')
  const load = () => api(`/hr/candidates/${id}`).then(x => { setC(x); if (x.first_view) setShow(true); setF({ note: x.note || '', hired_role: x.hired_role || x.roles?.[0]?.[0] || '' }) }, e => setErr(e.message))
  useEffect(() => { load() }, [id])
  if (!c) return <div className="card muted">{err || 'Загрузка…'}</div>
  const save = body => api(`/hr/candidates/${id}`, { method: 'POST', body }).then(() => { setAct(''); setErr(''); load() }, e => setErr(e.message))
  const photos = c.files.filter(x => x.kind === 'photo'), resume = c.files.filter(x => x.kind === 'resume')
  const h = c.hint
  const roleTitle = Object.fromEntries(c.roles || [])
  // HEAD 28.11: анкета раскрыта при первом просмотре, дальше — рейтинг и заметка сверху, анкета по кнопке
  const full = show
  const open = a => { if (a === 'guestblock') { document.querySelector('.hrguest')?.scrollIntoView({ behavior: 'smooth', block: 'center' }); return }
    if (a === 'move') { document.querySelector('.hrmovebtn')?.click(); setTimeout(() => document.querySelector('.hrmove')?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 50); return }
    setAct(a); setTimeout(() => document.querySelector('.hracts .hrform')?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 50) }
  const rate = <div className="card hrrate">
      <h3>Оценка и заметка</h3>
      <div className="hrstars">{[1, 2, 3, 4, 5].map(n => <button key={n} className={n <= (c.stars || 0) ? 'on' : ''} aria-label={`${n} из 5`} onClick={() => save({ stars: n === c.stars ? 0 : n })}>★</button>)}</div>
      <textarea rows={3} value={f.note} placeholder="Что увидел на разговоре: сильные стороны, сомнения" onChange={e => setF({ ...f, note: e.target.value })} />
      {f.note !== (c.note || '') && <button className="ghost" onClick={() => save({ note: f.note })}>Сохранить заметку</button>}
    </div>
  return <>
    <button className="ghost mini hrback" onClick={back}>← Кандидаты</button>
    <div className="card">
      <div className="hrrow"><div><h2>{c.full_name}</h2><p className="muted small">{c.dir_title} · {c.city} · {c.source ? `пришёл: ${c.source} · ` : ''}{ago(c.created_at)}</p></div>
        <i className={'tag ' + (c.stage === 'hired' ? 'okt' : c.stage === 'rejected' ? 'hott' : '')}>{STAGE1[c.stage]}</i></div>
      {c.waiting && <p className="hrhot small">Ждёт ответа {days(c.stage_at)} дн. — мы обещали за 2 дня.</p>}
      {c.prior?.status && <p className="small hrprior">Уже был в базе: лист «{c.prior.sheet}», статус «{c.prior.status}»{c.prior.contact ? `, ${c.prior.contact}` : ''}{c.prior.comment ? ` — ${c.prior.comment}` : ''}</p>}
      <div className="hrrow hrcontact"><b>{c.phone.replace(/(\d)(\d{3})(\d{3})(\d{2})(\d{2})/, '$1 $2 $3 $4 $5')}</b>
        <a className="btn ghost mini" href={wa(c, waText(c))} target="_blank" rel="noreferrer">WhatsApp</a>
        {/* HEAD 28.11 «добавь кнопку телеграм»: тот же текст — Telegram откроет выбор чата, кандидата находишь по имени/номеру */}
        <TgBtn c={c} /><Copy text={c.phone} label="Номер" /><DossierBtn q={{ cand: c.id }} />
        {/* HEAD 28.11 «только Telegram»: кто оставил анкету до кнопки бота — одна ссылка, дальше бот пишет сам */}
        {c.bot ? <span className="small ok">✓ в Telegram</span> : <Copy text={`https://t.me/artgame_team_bot?start=c_${c.token}`} label="Ссылка на бот" />}</div>
    </div>
    <NowBar c={c} save={save} open={open} />
    <Agree id={id} changed={() => setHk(k => k + 1)} />
    {/* HEAD 01.12 «нажал гостевая неделя и потом принять — откати»: шаг назад без последствий, пока смен нет */}
    {['hired', 'guest'].includes(c.stage) && <div className="hrundo"><button className="ghost mini" onClick={() => confirm(c.stage === 'hired' ? 'Отменить «Принять в команду»? Человек вернётся на прежний шаг.' : 'Отменить гостевую неделю? Кандидат вернётся к решению после пробной.')
      && api(`/hr/candidates/${id}/undo`, { method: 'POST' }).then(x => { setUndo([...(x.undone || []), x.note].filter(Boolean).join(' · ')); load() }, e => setErr(e.message))}>↶ Отменить решение</button>
      {undo && <span className="small ok">{undo}</span>}</div>}
    {!full && rate}
    {photos.length > 0 && <div className="hrpics">{photos.map(p => <a key={p.id} href={p.url} target="_blank" rel="noreferrer">{p.thumb ? <img src={p.thumb} alt="" loading="lazy" /> : <span>фото</span>}</a>)}</div>}
    {!full && <button className="ghost hrmore" onClick={() => setShow(true)}>Показать анкету{h ? ` · ≈ ${h.title}` : ''}</button>}
    {full && <>{h && <div className="card hrhint"><div className="hrrow"><h3>Уровень по ответам</h3><b className="ok">≈ {h.title} · {h.score} из {h.max}</b></div>
      <p className="small muted">{h.why.length ? h.why.join(' · ') : 'опыта в ответах нет'}</p>
      <p className="small muted">Старт у всех — с первой ступени. Подсказка — с кем можно идти на экзамен быстрее.</p></div>}
    {(resume.length > 0 || c.answers?.resume_text || c.answers?.portfolio) && <div className="card"><h3>Резюме и портфолио</h3>
      {resume.map(r => <p key={r.id}><a href={r.url} target="_blank" rel="noreferrer">📄 {r.name}</a></p>)}
      {c.answers?.portfolio && <p className="small">{c.answers.portfolio}</p>}
      {c.answers?.resume_text && <p className="small hrpre">{c.answers.resume_text}</p>}
      {c.folder && <p className="small"><a href={c.folder} target="_blank" rel="noreferrer">Папка кандидата на Диске</a></p>}</div>}
    <Answers c={c} />
    <button className="ghost hrmore" onClick={() => setShow(false)}>Свернуть анкету</button>
    {rate}</>}
    <CandWheel id={id} stage={c.stage} changed={() => setHk(k => k + 1)} />
    <TrialBlock c={c} save={save} reload={load} />
    <GuestBlock c={c} save={save} setAct={setAct} />
    {/* гостевая неделя: решения — в блоке гостя, «Следующий шаг» не дублируем (HEAD 01.12) */}
    {(c.stage !== 'guest' || act || err) && <div className="card hracts">
      {c.stage !== 'guest' && <><h3>Следующий шаг</h3>
      <div className="hrbtns">
        {c.stage === 'new' && <button className="ghost" onClick={() => save({ stage: 'talk' })}>Связались</button>}
        {['new', 'talk'].includes(c.stage) && <button className="ghost" onClick={() => setAct(act === 'interview' ? '' : 'interview')}>Собеседование</button>}
        {['new', 'talk', 'interview'].includes(c.stage) && <button className="ghost" onClick={() => setAct(act === 'trial' ? '' : 'trial')}>Пробная смена</button>}
        {!['hired', 'guest'].includes(c.stage) && <button onClick={() => setAct(act === 'hired' ? '' : 'hired')}>Принять в команду</button>}
        {!['reserve', 'hired'].includes(c.stage) && <button className="ghost" onClick={() => setAct(act === 'reserve' ? '' : 'reserve')}>В резерв</button>}
        {!['rejected', 'hired'].includes(c.stage) && <button className="ghost" onClick={() => setAct(act === 'rejected' ? '' : 'rejected')}>Отказ</button>}
        {['reserve', 'rejected'].includes(c.stage) && <button className="ghost" onClick={() => save({ stage: 'talk' })}>Вернуть в работу</button>}
      </div></>}
      {act === 'interview' && <div className="hrform"><label>Когда собеседование</label><input type="date" value={f.meet_on || ''} onChange={e => setF({ ...f, meet_on: e.target.value })} />
        <button disabled={!f.meet_on} onClick={() => save({ stage: 'interview', meet_on: f.meet_on })}>Назначить</button></div>}
      {act === 'trial' && <div className="hrform"><p className="small muted">Пробная оплачивается, если человека примем или позовём на гостевую неделю: начисление в ФОТ появится само, когда он войдёт в приложение. Отказ — не оплачивается.</p><Window f={f} setF={setF} />
        <label>Проект — его куратор ГИП оценит пробный день</label><select value={f.trial_object || ''} onChange={e => setF({ ...f, trial_object: e.target.value })}>
          <option value="">Выбрать проект в работе…</option>{(c.objects || []).map(o => <option key={o.id} value={o.id}>№{o.id} {o.title}{o.city ? ` · ${o.city}` : ''} · {o.gip ? `ГИП ${o.gip}` : 'без ГИП'}</option>)}</select>
        <label>Кто оценивает и встречает</label><select value={f.trial_by || ''} onChange={e => setF({ ...f, trial_by: e.target.value })}>
          <option value="">Куратор ГИП сделки</option>{(c.evaluators || []).map(([pid, n]) => <option key={pid} value={pid}>{n}</option>)}</select>
        <p className="small muted">Время, адрес и «что взять» указывает куратор ГИП, когда подтверждает день. Кандидат в Telegram получит всё от бота сам, без Telegram — кнопка WhatsApp в карточке.</p>
        <button disabled={!!f.trial_from !== !!f.trial_to} onClick={() => save({ stage: 'trial', ...(f.trial_from && f.trial_to ? { trial_from: f.trial_from, trial_to: f.trial_to } : {}),
          ...(f.trial_object ? { trial_object: +f.trial_object } : {}), ...(f.trial_by ? { trial_by: +f.trial_by } : {}) })}>Назначить пробную</button></div>}
      {act === 'hired' && <div className="hrform"><label>С какой роли начинает</label>
        <div className="segf">{(c.roles || []).map(([k, t]) => <button key={k} className={f.hired_role === k ? 'on' : ''} onClick={() => setF({ ...f, hired_role: k })}>{t}</button>)}</div>
        <p className="small muted">Все начинают с первой ступени. Человек входит в бот ARTGAME → «ARTGAME», вводит имя и этот же телефон — роль «{roleTitle[f.hired_role]}» встанет сама. Строка уйдёт в «Сотрудники и суппорты». До первой смены он прочитает правила роли, ТБ и примет соглашение о неразглашении.</p>
        {c.stage !== 'guest' && f.hired_role && <GuestStart c={c} go={(day, note) => save({ stage: 'guest', hired_role: f.hired_role, guest_first_on: day || null, guest_first_note: note || '' })} />}
        <button className="ghost" disabled={!f.hired_role} onClick={() => confirm(`${c.full_name} — сразу в команду, без гостевой недели?`) && save({ stage: 'hired', hired_role: f.hired_role })}>Сразу в команду</button></div>}
      {(act === 'reserve' || act === 'rejected') && <div className="hrform"><label>Почему</label>
        <input value={f.reason || ''} maxLength={200} placeholder={act === 'reserve' ? 'нет набора в городе, позвать весной…' : 'слабые работы, не пришёл, не профиль…'} onChange={e => setF({ ...f, reason: e.target.value })} />
        {act === 'rejected' && <label className="hrcheck"><input type="checkbox" checked={!!f.self_refused} onChange={e => setF({ ...f, self_refused: e.target.checked })} /> Отказался сам (в базе — «Не актуален»)</label>}
        <button disabled={!(f.reason || '').trim()} onClick={() => save({ stage: act, reason: f.reason, ...(act === 'rejected' ? { self_refused: !!f.self_refused } : {}) })}>{act === 'reserve' ? 'В резерв' : 'Отказать'}</button></div>}
      {c.stage === 'hired' && c.trial_on && <p className="small muted">{c.trial_paid ? `✓ Пробная смена ${c.trial_on.slice(8, 10)}.${c.trial_on.slice(5, 7)} начислена в ФОТ.` : `Пробная смена ${c.trial_on.slice(8, 10)}.${c.trial_on.slice(5, 7)} начислится в ФОТ, когда войдёт в приложение.`}</p>}
      {c.stage === 'hired' && <p className="small muted">{c.person_id ? '✓ Вошёл в приложение, роль стоит.' : `Ждём, когда войдёт в приложение с телефоном ${c.phone}. Кнопки WhatsApp / Telegram вверху карточки отправят ему, как войти.`}</p>}
      {c.stage === 'hired' && c.person_id && <OnboardStatus ob={c.onboard} />}
      {err && <p className="hrerr">{err}</p>}
      {/* HEAD 28.11 «просто удали»: тестовая или ошибочная анкета — насовсем, с подтверждением */}
      {!c.person_id && (act === 'delete' ? <div className="hrform hrdel"><p className="small">Удалить анкету {c.full_name} насовсем? Пропадёт из «Кандидатов», строка — из «Базы кандидатов», папка с фото — в корзину Диска.</p>
        <div className="hrrow"><button className="ghost" onClick={() => setAct('')}>Отмена</button>
          <button className="hot" onClick={() => api(`/hr/candidates/${id}`, { method: 'DELETE' }).then(back, e => setErr(e.message))}>Удалить</button></div></div> :
        <button className="ghost mini hrdelbtn" onClick={() => setAct('delete')}>Удалить анкету</button>)}
    </div>}
    <History id={id} key={c.stage + c.stage_at + hk} />
    <p className="small muted hrsheet">{c.in_sheet ? '✓ Строка в «Базе кандидатов» обновлена.' : 'Строка в «Базе кандидатов» появится после отправки анкеты.'}</p>
  </>
}


// «Договорились» (HEAD 08.12 «отслеживать, какие действия происходят, договорились и так далее»): что, к какому дню, кто делает.
// Срок прошёл — красным здесь, метка в «Воронке», строка на Пульте и один раз HEAD в Telegram. Что ждём от кандидата — видно ему на его странице.
const WHO = [['we', 'Мы'], ['cand', 'Кандидат'], ['curator', 'Куратор']]
function Agree({ id, changed }) {
  const [l, setL] = useState(null), [f, setF] = useState(null), [err, setErr] = useState('')
  useEffect(() => { api(`/hr/candidates/${id}/agree`).then(x => setL(x.items), () => setL([])) }, [id])
  if (!l) return null
  const add = () => api(`/hr/candidates/${id}/agree`, { method: 'POST', body: { text: f.text, due_on: f.due_on || null, who: f.who } })
    .then(x => { setL(x.items); setF(null); setErr(''); changed?.() }, e => setErr(e.message))
  const done = (a, undo) => api(`/hr/agree/${a.id}/done${undo ? '?undo=true' : ''}`, { method: 'POST' }).then(x => { setL(x.items); changed?.() }, e => setErr(e.message))
  const open = l.filter(a => !a.done_at)
  return <div className="card agree"><div className="hrrow"><h3>Договорились{open.length ? ` · ${open.length}` : ''}</h3>
    {!f && <button className="ghost mini" onClick={() => setF({ text: '', due_on: '', who: 'we' })}>+ Записать</button>}</div>
    {!l.length && !f && <p className="small muted">Что пообещали друг другу: «пришлёт портфолио до пятницы», «перезвоним в понедельник». Срок прошёл — напомню.</p>}
    {l.length > 0 && <ol>{l.map(a => <li key={a.id} className={a.done_at ? 'done' : a.late ? 'late' : ''}>
      <input type="checkbox" checked={!!a.done_at} onChange={() => done(a, !!a.done_at)} aria-label="Выполнено" />
      <div><b>{a.text}</b><p className="small muted">{a.who_t}{a.due_on ? ` · до ${a.due_on.slice(8, 10)}.${a.due_on.slice(5, 7)}` : ''}{a.late ? ' · просрочено' : ''}
        {a.done_at ? ` · ✓ ${a.done_by || ''} ${new Date(a.done_at).toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })}` : ''}</p></div></li>)}</ol>}
    {f && <div className="hrform"><input value={f.text} maxLength={300} placeholder="О чём договорились" onChange={e => setF({ ...f, text: e.target.value })} />
      <label>Кто делает</label><div className="who">{WHO.map(([k, t]) => <button key={k} className={f.who === k ? '' : 'ghost'} onClick={() => setF({ ...f, who: k })}>{t}</button>)}</div>
      <label>К какому дню</label><input type="date" value={f.due_on} onChange={e => setF({ ...f, due_on: e.target.value })} />
      {f.who === 'cand' && <p className="small muted">Кандидат увидит это на своей странице.</p>}
      <div className="hrrow"><button className="ghost" onClick={() => setF(null)}>Отмена</button><button disabled={f.text.trim().length < 3} onClick={add}>Записать</button></div></div>}
    {err && <p className="hrerr">{err}</p>}
  </div>
}

// Оценка после собеседования (HEAD 08.12 «полный фидбэк с ползунками компетентности»): 12 пунктов колеса 1–10 + подробный отзыв.
function CandWheel({ id, stage, changed }) {
  const [d, setD] = useState(null), [on, setOn] = useState(false)
  const load = () => api(`/hr/candidates/${id}/wheel`).then(setD, () => setD(null))
  useEffect(() => { load() }, [id])
  if (!d || (!d.wheel && !['talk', 'interview', 'trial', 'guest'].includes(stage))) return null
  return <div className="card hrwheel"><div className="hrrow"><h3>Колесо компетенций</h3>{d.wheel && <span className="small muted">оценок {d.wheel.n}</span>}</div>
    {d.wheel ? <><WheelChart w={d.wheel} /><WheelLegend w={d.wheel} /></> : <p className="small muted">После разговора отметь 12 пунктов ползунками и напиши отзыв — дальше к ним добавятся пробная и гостевая неделя.</p>}
    {d.notes.filter(n => n.note).map((n, i) => <p key={i} className="small hrwnote"><b>{n.source === 'interview' ? 'Собеседование' : n.source === 'trial' ? 'Пробная' : 'Оценка'}</b>
      {n.by ? ` · ${n.by}` : ''} · {new Date(n.at).toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })}<br />{n.note}</p>)}
    {on ? <WheelForm url={`/hr/candidates/${id}/wheel`} items={d.items} done={() => { setOn(false); load(); changed?.() }} cancel={() => setOn(false)} />
      : <button className="ghost" onClick={() => setOn(true)}>Оценить после собеседования</button>}
  </div>
}

// Гостевая неделя (HEAD 28.11): сколько смен, рекомендация куратора, решение HEAD — принять / продлить / отказ.
// Гостевая неделя: первый выход и что получит человек — видно до нажатия (HEAD 01.12 «непонятно, что ей делать»)
// «История» (HEAD 03.12): что с кандидатом было — по журналу, кто нажал; «бот» — шаги самого кандидата
function History({ id }) {
  const [h, setH] = useState(null)
  const [all, setAll] = useState(false)
  useEffect(() => { api(`/hr/candidates/${id}/history`).then(x => setH(x.items), () => setH([])) }, [id])
  if (!h || !h.length) return null
  const shown = all ? h : h.slice(-5)
  return <div className="card hrhist"><h3>История</h3>
    {h.length > 5 && !all && <button className="ghost mini" onClick={() => setAll(true)}>Показать всё ({h.length})</button>}
    <ol>{shown.map((x, i) => <li key={i}><time>{new Date(x.at).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}</time>
      <span>{x.text}{x.who ? <i className="muted"> · {x.who}</i> : <i className="muted"> · сам</i>}</span></li>)}</ol></div>
}

function GuestStart({ c, go }) {
  // HEAD 01.12: день и место — договорённость куратора (из оценки пробной); нет — куратор договорится и впишет сам
  const nx = c.trial_next || {}
  const day = nx.kind === 'date' ? nx.day : ''
  const note = nx.kind === 'date' ? nx.note || '' : ''
  const [text, setText] = useState('')
  useEffect(() => { api(`/hr/candidates/${c.id}/guest-text?` + new URLSearchParams({ ...(day ? { first_on: day } : {}), note })).then(x => setText(x.text), () => {}) }, [])
  return <div className="hrgstart"><span className="kick">Гостевая неделя</span>
    <p className="small">{day ? <>Первый выход: <b>{day.slice(8, 10)}.{day.slice(5, 7)}{note ? `, ${note}` : ''}</b> — договорился куратор.</>
      : 'Первый выход куратор ещё не назначил — бот попросит его договориться и вписать день, указания уйдут человеку сами.'}</p>
    {text && <><span className="kick">Что получит человек{c.bot ? ' в Telegram' : ' — Telegram нет, отправишь в WhatsApp'}</span><p className="hrpre hrgtext">{text}</p></>}
    <button onClick={() => go(day, note)}>Гостевая неделя — отправить указания</button>
    <p className="small muted">Через 7 дней или 3 смены — рекомендация куратора, решаешь ты.</p></div>
}

function ObAsk({ pid }) {
  const [msg, setMsg] = useState('')
  const ask = () => { setMsg('Отправляю…'); api(`/onboard/send/${pid}`, { method: 'POST', body: {} }).then(r => setMsg(r.sent ? 'Отправлено в бот ✓' : 'Запрошено ✓ · бот не написал: нет Telegram'), e => setMsg(e.message)) }
  return <div className="hrrow"><button className="mini" onClick={ask}>📜 Попросить пройти знакомство</button>{msg && <span className="small muted"> {msg}</span>}</div>
}

function GuestBlock({ c, save, setAct }) {
  const g = c.guest
  const [msg, setMsg] = useState('')
  const [txt, setTxt] = useState('')
  // HEAD 01.12 «мне нужны итоговые решения»: день и место первого выхода вписывает куратор, HEAD только видит
  useEffect(() => { if (g && !c.bot) api(`/hr/candidates/${c.id}/guest-text`).then(x => setTxt(x.text), () => {}) }, [c.id, c.bot, c.guest_first_on])
  if (!g) return null
  const until = g.until ? `${g.until.slice(8, 10)}.${g.until.slice(5, 7)}` : ''
  const extend = () => api(`/hr/candidates/${c.id}/guest-extend`, { method: 'POST' }).then(() => { setMsg('Продлено на 7 дней'); save({ note: c.note || '' }) }, e => setMsg(e.message))
  const sentAt = c.guest_info_at && new Date(c.guest_info_at).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
  return <div className={'card hrguest' + (g.asked ? ' late' : '')}><h3>Гостевая неделя{until ? ` до ${until}` : ''}</h3>
    {!g.in_app ? <p className="small hrerr">Ещё не вошёл в приложение. Бот уже пригласил его; если нет Telegram — кнопки вверху карточки.</p> :
      <><p className="small">Смен за неделю: <b>{g.shifts}</b>{g.extended ? ` · продлевали ${g.extended} раз` : ''}.</p>
      {/* HEAD 08.12 (Гюзаль): без знакомства смену открыть нельзя — видно прямо здесь, и кнопка попросить */}
      {c.onboard && !c.onboard.done && <><OnboardStatus ob={c.onboard} /><ObAsk pid={c.person_id} /></>}</>}
    {/* HEAD 03.12: у гостя всегда есть куратор — выбрать или сменить */}
    <div className={'hrgcur' + (g.curator ? '' : ' none')}><span className="small">Куратор: <b>{g.curator || 'не назначен'}</b></span>
      <select aria-label="Куратор гостя" value="" onChange={e => e.target.value && save({ trial_by: +e.target.value })}>
        <option value="">{g.curator ? 'Сменить…' : 'Выбрать куратора…'}</option>{(c.evaluators || []).map(([pid, n]) => <option key={pid} value={pid}>{n}</option>)}</select>
      {!c.trial_object_id && <select aria-label="Проект гостя" value="" onChange={e => e.target.value && save({ trial_object: +e.target.value, ...(c.trial_by_id ? { trial_by: c.trial_by_id } : {}) })}>
        <option value="">Проект не выбран…</option>{(c.objects || []).map(o => <option key={o.id} value={o.id}>№{o.id} {o.title}</option>)}</select>}</div>
    <p className="small">Первый выход: {c.guest_first_on ? <b>{`${c.guest_first_on.slice(8, 10)}.${c.guest_first_on.slice(5, 7)}`}{c.guest_first_note ? `, ${c.guest_first_note}` : ''}</b>
      : <span className="why">{g.curator || 'куратор'} договаривается с человеком — впишет день и место сам</span>}
      {sentAt ? <span className="ok"> · ✓ указания ушли {sentAt}</span> : c.bot ? null : <span className="why"> · Telegram нет — отправь указания в WhatsApp</span>}</p>
    {!c.bot && txt && <div className="hrrow"><a className="btn ghost mini" href={wa(c, txt)} target="_blank" rel="noreferrer">WhatsApp с указаниями</a></div>}
    {g.at ? <div className="hrgrec"><div className="hrtv"><span className="hrtstars">{'★'.repeat(g.stars)}<i>{'★'.repeat(5 - g.stars)}</i></span><b>{g.verdict}</b></div>
      <p className="small muted">Рекомендация: {g.reviewer}</p><p className="hrpre">{g.comment}</p></div> :
      g.asked ? <p className="small muted">Неделя закончилась — ждём рекомендацию куратора. Решить можно и без неё.</p> : null}
    <div className="hrbtns">
      <button className={g.asked || g.at ? '' : 'ghost'} onClick={() => (g.asked || g.at || confirm(`Неделя ещё идёт. Принять ${c.full_name} в команду уже сейчас?`)) && save({ stage: 'hired', hired_role: c.hired_role })}>Принять в команду</button>
      <button className="ghost" onClick={extend}>Продлить на неделю</button>
      <button className="ghost" onClick={() => setAct('rejected')}>Отказ</button></div>
    {msg && <p className="small ok">{msg}</p>}
    <p className="small muted">Не решишь 2 дня после конца недели — продлится само. Пробная и смены гостевой недели оплачиваются; при «Принять» откроется герой.</p></div>
}

// Пробный день (HEAD 28.11): кто оценивает и оценка куратора целиком — звёзды, пункты, итог, комментарий.
// Окно дат пробной (HEAD 28.11 «диапазон ставить, а он ставит точную дату»): кандидат выбирает день из окна, куратор подтверждает.
const iso = d => d.toISOString().slice(0, 10)
const plus = n => iso(new Date(Date.now() + n * 864e5))
function Window({ f, setF }) {
  return <><label>Окно дат — кандидат выберет день из него, куратор подтвердит</label>
    <div className="hrwin"><span>с</span><input type="date" min={plus(1)} value={f.trial_from || ''} onChange={e => setF({ ...f, trial_from: e.target.value, trial_to: f.trial_to && f.trial_to >= e.target.value ? f.trial_to : e.target.value })} />
      <span>по</span><input type="date" min={f.trial_from || plus(1)} value={f.trial_to || ''} onChange={e => setF({ ...f, trial_to: e.target.value })} /></div>
    <div className="hrwinq">{[['Ближайшая неделя', 1, 7], ['Следующая неделя', 8, 14], ['Две недели', 1, 14]].map(([t, a, b]) =>
      <button key={t} className="ghost mini" onClick={() => setF({ ...f, trial_from: plus(a), trial_to: plus(b) })}>{t}</button>)}</div>
    {!f.trial_from && <p className="small muted">Не выбрано — кандидат увидит любые дни на две недели вперёд.</p>}</>
}

function MoveForm({ c, done }) {
  const [f, setF] = useState({ trial_object: c.trial_object || '' })
  const [err, setErr] = useState(''), [busy, setBusy] = useState(false)
  const go = () => { setBusy(true); setErr('')
    api(`/hr/trials/${c.id}/move`, { method: 'POST', body: { date_from: f.trial_from, date_to: f.trial_to, ...(f.trial_object ? { trial_object: +f.trial_object } : {}) } })
      .then(done, e => setErr(e.message)).finally(() => setBusy(false)) }
  return <div className="hrform hrmove"><Window f={f} setF={setF} />
    <label>Проект</label><select value={f.trial_object || ''} onChange={e => setF({ ...f, trial_object: e.target.value })}>
      {(c.objects || []).map(o => <option key={o.id} value={o.id}>№{o.id} {o.title}{o.city ? ` · ${o.city}` : ''}</option>)}</select>
    <p className="small muted">Прежний день отменится. {c.bot ? 'Бот сам пришлёт кандидату дни кнопками, куратору — что день отменён.' : 'Кандидат не в Telegram — после переноса отправь ему сообщение в WhatsApp.'}</p>
    {err && <p className="hrerr">{err}</p>}
    <button disabled={busy || !f.trial_from || !f.trial_to} onClick={go}>{busy ? 'Переношу…' : 'Перенести пробную'}</button></div>
}

function TrialBlock({ c, save, reload }) {
  const t = c.trial
  const [sent, setSent] = useState(null)
  const [mv, setMv] = useState(false)
  if (!t) return null
  const day = day2(c.trial_on)
  const v = t.invite || {}, sentAt = sent || v.sent_at
  const mark = () => api(`/hr/candidates/${c.id}/invite-sent`, { method: 'POST' }).then(r => setSent(r.sent_at), () => {})
  if (!t.at) return <div className={'card hrtrial' + (t.late ? ' late' : '')}><h3>Пробный день {day || '— день выбирает кандидат'}{c.trial_time ? `, ${c.trial_time}` : ''}</h3>
    {t.by ? <p className="small">Оценивает и встречает: <b>{t.by_name}</b>{t.by === t.gip ? ' · куратор ГИП сделки' : ''}. {t.late ? 'День прошёл, оценки ещё нет.' : 'Оценка появится здесь после смены.'}</p> :
      <p className="small hrerr">Оценщик не назначен: у сделки нет куратора ГИП. Выбери, кто оценит.</p>}
    {t.by && !t.by_bot && <p className="small hrerr">{t.by_name} не вошёл в бот: уведомление ему не придёт. Позвони и скажи, что карточка — вверху приложения.</p>}
    {c.stage === 'trial' && <div className="hrinvite">
      <p className="small"><b>{STATE[v.state]}</b>{v.state === 'ok' && v.place ? ` · ${v.place}` : ''}
        {v.from && v.state === 'pick' ? ` · окно ${day2(v.from)}–${day2(v.to)}` : ''}{v.coming ? <span className="ok"> · ✓ кандидат ответил «Приду»</span> : null}
        {v.moves ? <span className="muted"> · переносов: {v.moves}</span> : null}</p>
      {v.other && <p className="small hrprior">Ни один день не подошёл. Кандидат пишет: «{v.other}». Поставь новое окно.</p>}
      <p className={'small ' + (t.cand_bot ? 'ok' : 'muted')}>{t.cand_bot ? '✓ Кандидат в Telegram: бот сам пишет ему на каждом шаге и напоминает накануне.' :
        'Кандидат ещё не подключил бот — отправь ему это сообщение в Telegram или WhatsApp. В нём ссылка, где он выбирает день, и ссылка на бот: после «Старт» дальше всё придёт само.'}</p>
      {(!t.cand_bot || (v.state === 'ok' && !sentAt)) && <><p className="small hrpre">{trialText(c, v)}</p>
        <div className="hrsend">
          <span onClick={mark}><TgBtn c={c} text={trialText(c, v)} label={sentAt ? 'Ещё раз в Telegram' : 'Отправить в Telegram'} /></span>
          <a className={'btn mini' + (sentAt ? ' ghost' : ' ghost')} href={wa(c, trialText(c, v))} target="_blank" rel="noreferrer" onClick={mark}>{sentAt ? 'Ещё раз в WhatsApp' : 'Отправить в WhatsApp'}</a>
          <span onClick={mark}><Copy text={trialText(c, v)} label="Скопировать текст" /></span></div>
        {v.state === 'ok' && <p className={'small ' + (sentAt ? 'ok' : 'hrerr')}>{sentAt ? `✓ Приглашение отправлено ${new Date(sentAt).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}` : 'Кандидат ещё не знает время и адрес'}</p>}</>}
      {t.cand_bot && v.state === 'ok' && <p className={'small ' + (sentAt ? 'ok' : 'hrerr')}>{sentAt ? '✓ Приглашение ушло в Telegram' : 'Приглашение в Telegram не ушло — отправь в WhatsApp'}</p>}</div>}
    {c.stage === 'trial' && (mv ? <MoveForm c={c} done={() => { setMv(false); reload() }} /> :
      <button className="ghost mini hrmovebtn" onClick={() => setMv(true)}>Перенести пробную</button>)}
    {c.stage === 'trial' && <select value={t.by || ''} onChange={e => e.target.value && save({ trial_by: +e.target.value })}>
      <option value="">{t.by ? 'Сменить оценщика…' : 'Выбрать оценщика…'}</option>{(c.evaluators || []).map(([pid, n]) => <option key={pid} value={pid}>{n}</option>)}</select>}
  </div>
  if (t.noshow) return <div className="card hrtrial no"><h3>Пробный день {day}</h3><p><b>Не пришёл.</b></p>
    <p className="small muted">Отметил {t.reviewer} · {new Date(t.at).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}</p></div>
  return <div className={'card hrtrial ' + t.verdict_code}><h3>Пробный день {day} · оценка</h3>
    <div className="hrtv"><span className="hrtstars">{'★'.repeat(t.stars)}<i>{'★'.repeat(5 - t.stars)}</i></span><b>{t.verdict}</b></div>
    <p className="small muted">{t.reviewer} · {new Date(t.at).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}</p>
    {t.wheel?.length > 0 && <Radar axes={t.wheel} />}
    <div className="hrtitems">{t.items.map(([k, v]) => <div key={k}><span>{k}</span><em className={v === 'Да' ? 'ok' : v === 'Нет' ? 'no' : ''}>{v}</em></div>)}</div>
    {t.next && <p className={'hrnext k-' + t.next_kind}><span>Следующий выход</span><b>{t.next}</b></p>}
    <p className="hrpre">{t.comment}</p></div>
}
