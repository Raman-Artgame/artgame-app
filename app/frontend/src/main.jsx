import React, { Suspense, lazy, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, inTelegram, setActRole, setViewAs, setWebToken, viewAs, webToken } from './api.js'
import { Login } from './login.jsx'
import { ExpenseForm, Mine, Review, ShiftForm } from './work.jsx'
import { MyIssued, People } from './people.jsx'
import { Places, usePlaces } from './places.jsx'
import { DEAL_ROLES, Deals, ToolsDeal } from './deals.jsx'
import { Journal } from './journal.jsx'
import { Month } from './dealcard.jsx'
import { PayDesk } from './pays.jsx'
import { Projects } from './projects.jsx'
import { LeadCard, Leads, Today, useToday } from './crm.jsx'
import { AdvPay, Finance, MyPay, StockSpend } from './finance.jsx'
import { Kit } from './kit.jsx'
import { Production } from './production.jsx'
import { Marketing } from './marketing.jsx'
import { Design, Units } from './design.jsx'
import { DUTIES, GROW, POLICY } from './duties.js'
import { PayRules } from './payrules.jsx'
import { MyXTasks, openXTask, setXtName, xtName } from './xtasks.jsx'
import { TeamPath, countOf, markLabel, markOf, useMarks } from './grow.jsx'
import { Feedback } from './feedback.jsx'
import { Chat, useUnread } from './dm.jsx'
import { Pulse, ViewAsBar, ViewAsCard, usePulse } from './head.jsx'
import { openCard, useWide } from './ui.jsx'
import { Digest } from './digest.jsx'
import { Study } from './study.jsx'
import { ScriptBook } from './steplines.jsx'
import './tokens.css'
const Game = lazy(() => import('./game.jsx'))   // игра грузится только тем, кому открыта (HEAD 10.12)
import { MyData, ProfileForm } from './profile.jsx'
import { MyWheel, SelfieAsk, SelfieCard } from './team.jsx'
import { FileLinks } from './objects.jsx'
import { Closing } from './closing.jsx'
import { ClientBriefPage } from './brief.jsx'
import { Catalogs } from './catalogs.jsx'
import { JobPage, CandStatus, CoJobPage } from './hrform.jsx'
import { TeamTabs, LeadTeam } from './hr.jsx'
import { Onboard } from './onboard.jsx'
import { TrialInbox, GuestTerms } from './hrtrial.jsx'
import { GipToday } from './gip.jsx'
import { NewVersionBar } from './update.jsx'
import { registerSW } from './offline.js'
import { NetBar, OfflineBox } from './offlinebox.jsx'
import { DaysOff, MyMonth, Tabel } from './tabel.jsx'
import { MyPlan } from './plan.jsx'
import { PartyBanner } from './party.jsx'

// Маркетинг (HEAD 01.12): на плашке — должность в отделе, а не общее «Маркетолог»
const MKT_TITLE = { lead: 'Руководитель агентства', smm: 'SMM', stories: 'Сторис', target: 'Таргет', video: 'Видеограф' }
const ROLE = { support: 'Саппорт', artist: 'Художник', artist_pro: 'Художник Про', lead_artist: 'Главный художник',
  print_operator: 'Оператор настенного принтера', print_master: 'Мастер настенной печати', mop: 'МОП', mop_vip: 'VIP МОП',
  lead_designer: 'Главный дизайнер', designer_asst: 'Дизайнер', carpenter: 'Мастер-плотник', marketer: 'Маркетинг', head: 'HEAD' }
const ZONE = { mural: 'Роспись', print: 'Печать', design: 'Дизайн', sales: 'Продажи', marketing: 'Маркетинг' }

function App() {
  const [me, setMe] = useState(undefined)
  const [err, setErr] = useState('')
  const web = !inTelegram()
  const [login, setLogin] = useState(web && !webToken())
  const load = () => { setErr(''); setMe(undefined); api('/me').then(setMe, e => e.status === 401 && web ? setLogin(true) : e.status === 403 && e.message === 'not registered' ? setMe(null) : setErr(e.message)) }
  useEffect(() => {
    window.Telegram?.WebApp?.ready()
    // Маликов 23.12 «плашка скачет, иногда пропадает»: нераскрытое окно Telegram и свайп вниз уводят низ страницы за край экрана
    try { const t = window.Telegram?.WebApp; t?.expand?.(); if (t?.isVersionAtLeast?.('7.7')) t.disableVerticalSwipes?.() } catch { /* старый клиент */ }
    try { window.Telegram?.WebApp?.setHeaderColor?.('#F1F0EC'); window.Telegram?.WebApp?.setBackgroundColor?.('#F1F0EC') } catch { /* старый клиент */ }
    if (web) document.body.classList.add('web')
    const out = () => setLogin(true)
    window.addEventListener('artgame:logout', out)
    if (!login) load()
    return () => window.removeEventListener('artgame:logout', out)
  }, [])
  if (login) return <div className="wrap"><Login onDone={() => { setLogin(false); load() }} /></div>
  if (err) return <div className="wrap"><div className="card"><h1>ARTGAME</h1><p className="muted">Открой приложение из бота @artgame_team_bot. ({err})</p></div></div>
  if (me === undefined) return <div className="wrap muted">Загрузка…</div>
  if (me === null) return <div className="wrap"><ProfileForm me={null} first onDone={setMe} /></div>
  // анкета «Мои данные» (HEAD 09.11): пока не заполнена — сначала она (кроме «смотреть как» и тестовых сотрудников)
  if (!me.profile_at && !me._view_as && me.status !== 'blocked') return <div className="wrap"><ProfileForm me={me} first onDone={setMe} /></div>
  if (me.status !== 'active') return <><ViewAsBar me={me} ROLE={ROLE} /><div className="wrap"><div className="card"><h1>{me.full_name}</h1>
    <p className="muted">{me.status === 'pending' ? 'Заявка у HEAD. Как только назначат роль, откроются разделы.' : 'Вход закрыт.'}</p></div></div></>
  // знакомство после «Принять» (HEAD 26.11): правила роли, ТБ, соглашение — до первой смены
  if (me.onboard?.length && !me._view_as) { const r = me.role_main || me.role_code
    return <Onboard me={me} onDone={load}
      docText={doc => JSON.stringify(doc === 'duties' ? [DUTIES[r], POLICY] : ['safety', PRINT.has(r)])}
      renderDoc={doc => doc === 'duties' ? <Duty d={DUTIES[r]} code={r} me={me} /> : <Safety print={PRINT.has(r)} />} /> }
  // селфи (HEAD 08.12 «всем при следующем входе прикрепить фото»): один экран, можно «Позже» — спросим завтра
  if (me.photo_ask && !me._view_as) return <SelfieAsk me={me} onDone={load} />
  // праздник команды (HEAD 04.12): красный баннер с таймером — на самом верху, над всем, закрыть нельзя
  return <><PartyBanner key={me.id} /><NewVersionBar /><NetBar /><ViewAsBar me={me} ROLE={ROLE} /><FileLinks />
    <TrialInbox me={me}>{/* пробный день кандидата у оценщика (HEAD 28.11) */}
    <Main me={me} onMe={setMe} web={web} logout={() => { api('/logout', { method: 'POST', noView: true }).catch(() => {}); setWebToken(''); setViewAs(''); setLogin(true) }} /></TrialInbox></>
}

const CHECKERS = new Set(['head', 'lead_artist', 'artist_pro', 'print_master', 'lead_designer'])
// Кабинеты команды (HEAD 07.11, правки 08.11). Художники: Смена · Расход · Проекты · Учёба · Мои; Главному и Про ещё Проверка,
// Продакшн, Сбор. «Объекты» влиты в «Проекты» (карточка проекта: эскизы, фото, продакшн). Дизайнеры: Дизайн · Проекты · Учёба · Мои · Расход.
// В «Учёбе» скрыто то, что ещё в разработке: «Оплата», «Рост и экзамены»; у дизайна — «Проекты» и «Передача» места.
const ART = new Set(['support', 'artist', 'lead_artist', 'artist_pro'])
const SENIOR = new Set(['lead_artist', 'artist_pro'])
const DZ = new Set(['lead_designer', 'designer_asst'])
const KIT = new Set(['lead_artist', 'artist_pro', 'print_master', 'head'])
// HEAD 08.11: «Продакшн» — у Главного, Про и Мастера настенной печати (HEAD утверждает); склад — только у них же (и плотника).
const GIP_ROLES = new Set(['lead_artist', 'artist_pro', 'print_master'])   // бывают кураторами ГИП (gip.py GIP_ROLES)
const PROD = new Set(['lead_artist', 'artist_pro', 'print_master', 'lead_designer', 'head'])   // Главный дизайнер — монтаж рилс (HEAD 10.11)
const STOCK = new Set(['lead_artist', 'artist_pro', 'print_master', 'carpenter'])
const PRINT = new Set(['print_operator', 'print_master'])
const STUDY = {
  // HEAD 08.11: в «Учёбе» — База знаний (учебник), Тест, Клиентам; «Выезд» переехал в «Смену» подсказками,
  // «Куратор/ГИП», «Главный художник», «Рост», «Оплата» скрыты. Рядом свой чип «ТБ»; «Правила игры» — только в «Кабинете» (HEAD 09.11).
  // «Тест» убран у всех (HEAD 08.11, 15:27): будет свой для каждой роли
  art: () => ({ home: 'ucheb', hide: ['trip', 'gip', 'chief', 'grow', 'pay', 'test'], sections: [['ucheb', 'Учебник'], ['mat', 'Клиентам']] }),
  // печать — так же: Учебник, Тест, Фотозадание, Клиентам; «Запуск» и «Сборы» — в «Смене» и «Сборе», «Экзамен» со ставками — скрыт
  // «Фотозадание» убрано (HEAD 09.11)
  // «Подготовка к печати» (HEAD 09.11) — инструкция производителя по шагам с фото, рядом с учебником
  print: () => ({ home: 'ucheb', hide: ['start', 'kit', 'exam', 'test', 'foto'], sections: [['ucheb', 'Учебник'], ['prep', 'Подготовка к печати'], ['mat', 'Клиентам']] }),
  // дизайн (HEAD 30.11): «Обучение» и старый «Тест» места заменил учебник дизайнера с тестами (study.jsx, чип «Учебник и тесты»)
  dz: () => ({ home: 'stages', hide: ['board', 'handoff', 'test', 'learn'], sections: [['stages', 'Этапы'], ['check', 'Проверка'], ['files', 'Файлы'], ['catalog', 'Каталог XS'], ['brand', 'Бренд']] }),
  mop: () => ({ home: 'ucheb', hide: ['test', 'job'] }),
  chief: () => ({ home: 'top' }),   // Книга главного художника (HEAD 11.11): своя страница, без вкладок места   // «Правила игры» — только в «Кабинете» (HEAD 09.11)
}
const PLAIN = new Set(['tabel', 'today', 'leads', 'deals', 'projects', 'month', 'pays', 'cats', 'gip', 'game', 'xt'])

// Единое рабочее поле МОП (HEAD 06.11): вся работа по клиенту — в карточке сделки; «Место» МОП стало «Учёбой»
// (учебник, тест, правила игры); общая вкладка «Проекты» — кто где и сколько дней осталось.
function Main({ me, onMe, web, logout }) {
  const places = usePlaces()
  const mopPlace = places.find(p => p.code === 'mop')
  const dzPlace = places.find(p => p.code === 'dz')
  const other = places.filter(p => p.code !== 'mop')
  const role = me.role_code
  const art = ART.has(role), dz = DZ.has(role), prn = PRINT.has(role), cab = art || dz || prn
  const own = art ? 'art' : prn ? 'print' : 'dz'   // своё место: Главному доступно и «Печать», но в «Учёбе» — только своё
  // HEAD 11.11: Главным и Про — ещё учебник печати (путь к Про: «печать на уровне оператора»)
  // и «Книга главного» (HEAD 11.11) — у Главных, Про и и.о. Главного
  const studyList = cab ? places.filter(p => p.code === own || (SENIOR.has(role) && (p.code === 'print' || p.code === 'chief'))) : []
  const both = studyList.length > 1   // у Главного и Про один ряд чипов: свои разделы + «Учебник печати» (раздел места печати)
  const studyOpts = c => { const o = STUDY[c](role)
    return both ? { ...o, sections: [...STUDY.art(role).sections.map(([h, t]) => [h, t, 'art']),
      ...(studyList.some(p => p.code === 'chief') ? [['top', 'Книга главного', 'chief']] : []), ['ucheb', 'Учебник печати', 'print']] } : o }
  const isHead = role === 'head'
  const mkt = role === 'marketer'   // рабочее место маркетинга (HEAD 14.11)
  // «Мои объекты» (HEAD 01.12): у тех, кто бывает куратором ГИП, — первая вкладка, приложение открывается с неё
  const gipRole = (GIP_ROLES.has(role) || !!me.can_gip) && !me.guest_until   // + галочка «Может быть куратором ГИП» (HEAD 05.12)
  // HEAD 04.12: «после обновления оставаться на том же блоке и странице, а не перекидывать на пульт» —
  // раздел и открытая карточка (сделка, лид, проект) живут в sessionStorage этой вкладки браузера; новая вкладка/вход — как раньше
  const whereKey = 'artgame.where.' + me.id + '.' + role + '.' + (viewAs() || '')
  const [was] = useState(() => { try { return JSON.parse(sessionStorage.getItem(whereKey) || 'null') || {} } catch { return {} } })
  const [tab, setTab] = useState(was.tab ? was.tab : isHead ? 'home' : me.guest_until ? (dz && !me.day_open ? 'mine' : 'shift') : DEAL_ROLES.has(role) ? 'today' : role === 'carpenter' ? 'stock' : dz ? 'design' : mkt ? 'mkt' : gipRole ? 'gip' : 'shift')
  const [dealId, setDealId] = useState(() => was.tab === 'deals' && openCard('deal') || null)
  const [leadId, setLeadId] = useState(was.tab === 'leads' && was.lead || null)
  const [reviewView, setReviewView] = useState(null)   // HEAD 28.11: строка Пульта открывает свой раздел «Проверки»
  const [dealTools, setDealTools] = useState(null)   // «Расчёт» из меню со сделкой (HEAD 28.11): карточка откроется сразу с окном расчёта
  const openDeal = id => { setDealId(id); setDealTools(null); setTab('deals') }
  const [projId, setProjId] = useState(() => was.tab === 'projects' && openCard('proj') || null)   // «Открыть проект» из блока «Проект» карточки сделки (HEAD 30.11)
  const openProject = id => { setProjId(id); setTab('projects') }
  const openLead = id => { setLeadId(id); setTab('leads') }
  const openMonth = () => setTab(['mop', 'mop_vip'].includes(me.role_code) ? 'mine' : 'month')   // МОП: деньги месяца — в «Кабинете» (HEAD 28.11)
  const [finView, setFinView] = useState(null)   // «Оплатить сегодня» с Пульта — сразу в «Финансы → Деньги» (HEAD 12.11)
  const [designView, setDesignView] = useState(null)   // «Каталоги на утверждение» с Пульта — сразу во вкладку «Каталоги» (HEAD 11.11)
  useEffect(() => { if (tab !== 'design') setDesignView(null) }, [tab])
  const go = t => { if (t === 'deals') setDealId(null); if (t === 'leads') setLeadId(null)
    if (t.startsWith('deal:')) { openDeal(+t.slice(5)); return }
    if (t.startsWith('fb:')) { try { sessionStorage.setItem('artgame.fb.open', t.slice(3)) } catch { /* */ } setTab('home'); setTimeout(() => window.dispatchEvent(new Event('artgame:fb')), 0); return }   // бот «Открыть» обращение (HEAD 20.12)
    if (t.startsWith('xt:')) { setTab(isHead ? 'home' : 'xt'); openXTask(t.slice(3)); return }   // бот «Открыть»: сразу эта задача
    if (t === 'xt' && isHead) { setTab('home'); let n = 0; const f = () => { const el = document.querySelector('.card.xtasks'); el ? el.scrollIntoView({ block: 'start' }) : ++n < 20 && setTimeout(f, 300) }; setTimeout(f, 300); return }   // бот «Открыть» и строка Пульта: доп. задания (HEAD 22.12)
    if (t.startsWith('project:')) { openProject(+t.slice(8)); return }
    if (t.startsWith('lead:')) { openLead(+t.slice(5)); return }   // рубрика «Отдел продаж» (HEAD 28.11)
    if (t.startsWith('review')) { setReviewView(t.slice(7) || null); setTab('review'); return }
    if (t.startsWith('design:')) { setDesignView(t.slice(7)); setTab('design'); return }
    if (t === 'mkt:adrep') { try { sessionStorage.setItem('artgame.mkt.v', 'adrep') } catch { /* */ } setTab('mkt'); return }
    if (t.startsWith('cand:')) { try { sessionStorage.setItem('artgame.team.v', 'hr'); sessionStorage.setItem('artgame.cand.open', t.slice(5)) } catch { /* */ } setTab('people'); return }   // Пульт → карточка кандидата (HEAD 01.12)
    if (t === 'people:hr' || t === 'people:co' || t === 'people:kpd') { try { sessionStorage.setItem('artgame.team.v', t.slice(7)) } catch { /* */ } setTab('people'); return }
    if (t === 'advpay') {   // бот «Отметить оплату» аванса (HEAD 24.12): HEAD — в ФОТ, плательщик — в «Кабинет»
      if (isHead) { setFinView('pay'); setTab('fin') } else setTab('mine')
      let n = 0; const f = () => { const el = document.getElementById('advpay'); el ? el.scrollIntoView({ block: 'start' }) : ++n < 20 && setTimeout(f, 300) }; setTimeout(f, 400); return }
    if (t === 'fin:cash' || t === 'fin:pay') { setFinView(t.slice(4)); setTab('fin'); return } if (t === 'fin') setFinView(null); if (t === 'design') setDesignView(null); setTab(t) }
  useEffect(() => { try { sessionStorage.setItem(whereKey, JSON.stringify({ tab, lead: leadId })) } catch { /* */ } }, [tab, leadId])
  // Кнопка бота «№ 1745» (HEAD 28.11): /?go=deal:1745 открывает карточку сделки сразу
  useEffect(() => { const g = new URLSearchParams(location.search).get('go')
    if (g && /^(deal:\d+|fb:\d+|cand:\d+|project:\d+|xt(:\d+)?|review|shift|chat|fin:pay|advpay|mine|people:kpd|digest)$/.test(g)) { /* HEAD 01.12: и кнопки бота «Открыть проект», «Оценить», «Открыть смену», кандидат; 04.12 — «Открыть чат» */ go(g); try { history.replaceState(null, '', location.pathname) } catch { /* */ } }
    if (g === 'off') { setTab('mine'); setTimeout(() => document.getElementById('daysoff')?.scrollIntoView({ block: 'start' }), 600); try { history.replaceState(null, '', location.pathname) } catch { /* */ } } }, [])   // бот «Отметить выходные» (HEAD 01.12)
  const [toast, setToast] = useState('')
  const done = t => { setToast(t); setTab('mine'); setTimeout(() => setToast(''), 4000) }
  useEffect(() => {   // офлайн-очередь: сервер не принял запись — сказать сразу, а не терять молча
    const on = e => { setToast('Не отправлено: ' + e.detail); setTimeout(() => setToast(''), 8000) }
    window.addEventListener('artgame:dropped', on)
    return () => window.removeEventListener('artgame:dropped', on)
  }, [])
  const sales = DEAL_ROLES.has(me.role_code)
  const t = useToday(sales)
  const pulse = usePulse(isHead)
  const unread = useUnread(tab)   // «Диалог с HEAD» (09.11): цифра на вкладке «HEAD» / «Сообщения»
  // HEAD 08.12 «47 на Ещё»: у HEAD цифры только того, что ждёт его самого. Лиды и «Сегодня» — очередь МОП, у HEAD без цифры.
  const counts = { chat: unread, ...(t && !isHead ? { today: t.queue.hot.length + t.queue.today.length, leads: [...t.queue.hot, ...t.queue.today].filter(x => x.entity === 'lead').length } : {}),
    ...(pulse ? { mkt: +(pulse.posts || 0), review: +pulse.review.shifts + +pulse.review.expenses + +(pulse.review.appeals || 0) + +(pulse.review.payments || 0), people: pulse.pending.length, closing: +(pulse.closing || 0), digest: (pulse.crew_more || []).length } : {}) }
  const mop = ['mop', 'mop_vip'].includes(me.role_code)
  const carp = me.role_code === 'carpenter'
  // HEAD 08.11 (вечер): у художников и печати всё внизу одной лентой, в таком порядке — Сбор · Смена · Расход · Продакшн ·
  // Проверка · Проекты · Учёба · Кабинет (у кого что есть). Склад — внутри «Расхода». «Мои» → «Кабинет».
  const worker = art || PRINT.has(role)
  const advp = me.pays_advances && role !== 'head' ? <AdvPay /> : null   // «Оплачивает авансы» (HEAD 24.12): одобренные авансы — первыми в «Кабинете»
  const pays = me.pays && role !== 'head' ? [['pays', 'Оплаты']] : []   // «Вносит оплаты клиентов» (HEAD 10.11): любая сделка
  const tabs0 = worker ? [...(gipRole ? [['gip', 'Мои объекты']] : []), ...(KIT.has(role) ? [['kit', 'Сбор']] : []), ['shift', 'Смена'], ['expense', 'Расход'], ...pays,
    ...(PROD.has(role) || me.reels ? [['prod', 'Продакшн']] : []), ...(CHECKERS.has(role) || gipRole ? [['review', 'Проверка']] : []), ['projects', 'Проекты'],
    ['study', 'Учёба'], ['mine', 'Кабинет'], ['chat', 'Чат']] :
    mkt ? [['mkt', 'Маркетинг'], ['projects', 'Проекты'], ['mine', 'Кабинет'], ['chat', 'Чат']] :
    dz ? [['design', 'Дизайн'], ...(me.day_open ? [['shift', 'Смена']] : []), ['cats', 'Каталоги'],   // HEAD 22.12: смены у дизайнеров нет; вкладка — только закончить день, начатый раньше
      ['projects', 'Проекты'], ...(PROD.has(role) || me.reels ? [['prod', 'Продакшн']] : []), ['study', 'Учёба'], ['mine', 'Кабинет'], ['expense', 'Расход'], ...pays, ['chat', 'Чат']] :   // «Проверки» у дизайнеров нет (HEAD 09.11)
   [...(sales ? [['today', 'Сегодня'], ['leads', 'Лиды'], ['deals', 'Сделки'], ...(mop ? [['tabel', 'Табель']] : []), ['projects', 'Проекты'], ...(mop ? [] : [['month', 'Месяц']])] : []),   // у МОП «Месяц» — внутри «Кабинета» (HEAD 28.11)
    ...(mopPlace && sales ? [['tools', role === 'head' ? 'Расчёт и КП' : 'Расчёт и документы']] : []),   // HEAD 04.12: и у HEAD — своё КП, планшет без сети   // блок «Расчёт · КП · Документы · Скрипты» (HEAD 26.11; 30.11 «полноценным блоком»)
    ...(sales ? [['cats', 'Каталоги']] : []),   // каталоги референсов клиенту (HEAD 30.11)
    ...(gipRole && !isHead ? [['gip', 'Мои объекты']] : []),   // МОП-куратор ГИП (Анна, HEAD 05.12): свои объекты и оценка смен по ним
    ...(gipRole && !isHead && !CHECKERS.has(me.role_code) ? [['review', 'Проверка']] : []),
    ...(mopPlace ? [['study', 'Учёба']] : []),
    ...(other.length ? [['place', 'Место']] : []),
    ...(mop || carp ? [] : [['shift', 'Смена'], ['expense', 'Расход']]), ...pays,
    ...(STOCK.has(role) ? [['stock', 'Склад']] : []), ['mine', 'Кабинет'],
    ...(!sales ? [['projects', 'Проекты']] : []),
    ...(PROD.has(role) || me.reels ? [['prod', 'Продакшн']] : []),
    ...(CHECKERS.has(me.role_code) ? [['review', 'Проверка']] : []),
    ...(KIT.has(role) ? [['kit', 'Сбор']] : []),
    ...(role === 'head' ? [['digest', 'Сводка'], ['mkt', 'Маркетинг'], ['design', 'Дизайн'], ['fin', 'Финансы'], ['tabel', 'Табель'], ['journal', 'Журнал'], ['scripts', 'Скрипты'], ['people', 'Команда'], ['closing', 'Закрытие'], ['chat', 'Чат']] : [['chat', 'Чат']])]
  // HEAD 09.12: «Команда» у руководителей среднего звена (Главные, Про, мастер печати, ведущий дизайнер, кураторы ГИП) — перед «Чатом»
  // «Задачи от HEAD» (HEAD 22.12): отдельный раздел у любого, кому HEAD включил галочку в «Команде»; стоит перед «Кабинетом»
  setXtName(me.xt_name)
  if (me.xt_on && !isHead && !me.guest_until) tabs0.splice(Math.max(0, tabs0.findIndex(x => x[0] === 'mine')), 0, ['xt', xtName()])
  const tabs1 = me.team_lead && !isHead && !me.guest_until ? (i => i < 0 ? [...tabs0, ['people', 'Команда']] : [...tabs0.slice(0, i), ['people', 'Команда'], ...tabs0.slice(i)])(tabs0.findIndex(x => x[0] === 'chat')) : tabs0
  // Игра (HEAD 10.12): вкладка только у HEAD и у тех, кому он открыл; остальные её не видят
  const tabs = me.game_on && !me.guest_until ? [...tabs1, ['game', 'Игра']] : tabs1
  // Кабинет HEAD (08.11): Пульт · Проверка · Сделки · Финансы · Команда, остальное — в «Ещё», там же «Смотреть как».
  // HEAD 09.11 («кабинет — хаос, много дублей»): внизу 5 главных + «Ещё». Без Смены, Расхода, Кабинета, Места, Сбора и «Сегодня» —
  // у HEAD это дубли Пульта и Сделок. В «Ещё» — по важности.
  const HEAD_FIRST = ['review', 'deals', 'projects', 'fin']   // HEAD 09.11: проекты — на главную, команда — в «Ещё»
  // HEAD 08.12: «Ещё» — две группы. Работа — где HEAD что-то решает; Справочники — посмотреть и найти.
  const HEAD_WORK = ['digest', 'chat', 'people', 'closing', 'mkt', 'design', 'prod', 'tabel', 'game']
  const HEAD_REF = ['tools', 'leads', 'cats', 'study', 'scripts', 'journal']
  const HEAD_MORE = [...HEAD_WORK, ...HEAD_REF]
  const groups = isHead ? [['Работа', HEAD_WORK], ['Справочники', HEAD_REF]] : null   // склад — в «Финансы → Закупки»; «Месяц» — в Пульте; «Место» и «Смотреть как» убраны (HEAD 09.11)
  // МОП (HEAD 14.11 «чтобы чат и кабинет не терялись»): Чат — в первых пяти, Кабинет — перед Учёбой; лента листается, край подсвечен.
  const SALES_ORDER = ['today', 'leads', 'deals', 'tabel', 'chat', 'gip', 'review', 'tools', 'cats', 'projects', 'pays', 'month', 'xt', 'mine', 'study', 'place']
  const ordered = sales && !isHead ? [...tabs].sort((a, b) => (SALES_ORDER.indexOf(a[0]) + 1 || 99) - (SALES_ORDER.indexOf(b[0]) + 1 || 99)) : tabs
  // Гость (HEAD 28.11 «недельный тестовый доступ»): только смена и кабинет (правила, ТБ, мои данные, мои выплаты); героя, рангов,
  // учёбы, расходов и чата нет — всё откроется, когда HEAD примет в команду
  const guest = !!me.guest_until && !isHead
  const menu = guest ? [...(dz && !me.day_open ? [] : [['shift', 'Смена']]), ['mine', 'Кабинет']] : isHead ? [['home', 'Пульт'], ...HEAD_FIRST.map(k => tabs.find(x => x[0] === k)).filter(Boolean),
    ...HEAD_MORE.map(k => tabs.find(x => x[0] === k)).filter(Boolean)] : ordered
  // в «Кабинете» — обе роли; у «и.о.» — исполняемая и основная; у каждой — «Как подняться» (HEAD 09.11)
  const dcodes = [...new Set([...(me.acting ? [role] : []), ...(me.roles?.length ? me.roles : [role])])].filter(r => DUTIES[r])
  // «Мой путь» (HEAD 11.11): следующая ступень — первой карточкой «Кабинета», а не в конце «Правил игры».
  // У «и.о.» путь — к исполняемой роли (от основной); путь от старшей роли — в её «Правилах игры».
  const pathCode = me.acting ? me.role_main : role
  const path = !guest && GROW[pathCode] && pathCode !== "head" ? <MyPath g={GROW[pathCode]} me={me} code={pathCode} /> : null
  // наставник видит путь своих (HEAD 11.11): Главный и Про — саппортов, художников (Про — и Главных), Мастер — операторов, Главный дизайнер — дизайнеров
  const team = !guest && MENTOR.has(role) && !me._view_as ? <TeamPath /> : null
  const folds = dcodes.map(r => <DutyFold key={r} code={r} d={DUTIES[r]} g={path && r === pathCode ? null : GROW[r]} me={me} />)
  if (tab === 'tools' && mopPlace) return <>
    <div className="toolspage"><OfflineBox places={places} /><ToolsDeal place={mopPlace} openDeal={openDeal} />
      <Places key="tools" list={[mopPlace]} mode="tools" /></div>
    <Nav tabs={menu} tab={tab} setTab={go} counts={counts} scroll={!isHead} groups={groups} />
  </>
  if (tab === 'place' || tab === 'study') return <>
    {me.roles?.length > 1 && <div className="wrap"><RoleSwitch me={me} /></div>}
    {cab ? <Places key={tab} list={studyList} mode="study" opts={Object.fromEntries(studyList.map(p => [p.code, studyOpts(p.code)]))}
      first={dz && !art && !prn ? 'dzbook' : ''}
      extra={[dz && !art && !prn && { code: 'dzbook', title: 'Учебник и тесты', lead: true, render: () => <Study code="dz" place={dzPlace} /> },
        (art || prn) && { code: 'tb', title: 'ТБ', render: () => <Safety print={prn} /> }].filter(Boolean)} /> :
    tab === 'study' && !isHead ? <Study place={mopPlace} /> :   // HEAD 28.11: учебник и тесты МОП — раздел приложения (study.jsx)
    <Places key={tab} list={tab === 'study' ? [mopPlace, ...other].filter(Boolean) : other}   // HEAD 09.11: «Место» убрано — места ролей у HEAD в «Учёбе»
      mode="" opts={tab === 'study' ? { mop: STUDY.mop() } : {}}
      extra={tab === 'study' ? [mopPlace && { code: 'mopbook', title: 'Учебник МОП', render: () => <Study place={mopPlace} isHead /> },
        dzPlace && { code: 'dzbook', title: 'Учебник дизайнера', render: () => <Study code="dz" place={dzPlace} isHead /> }].filter(Boolean) : []} />}
    <Nav tabs={menu} tab={tab} setTab={go} counts={counts} scroll={!isHead} groups={groups} />
  </>
  return <>
    <div className="wrap" data-tab={tab}>
      {web && <div className="webbar"><b>ARTGAME</b><span className="muted small">{me.full_name}</span><button className="ghost mini" onClick={logout}>Выйти</button></div>}
      <RoleSwitch me={me} />
      {!PLAIN.has(tab) && tab !== 'home' && tab !== 'chat' && !isHead && <div className="card"><h1>{me.full_name}{me.nickname && <span className="nick"> · {me.nickname}</span>}</h1><span className="tag">{me.acting ? `${ROLE[me.role_main]} · и.о. ${gen(me.role_code)}` : me.role_code === 'marketer' && MKT_TITLE[me.mkt_job] ? MKT_TITLE[me.mkt_job] : ROLE[me.role_code]}</span>{me.zones.filter(z => !(me.role_code === 'marketer' && !MKT_TITLE[me.mkt_job] && ZONE[z] === ROLE.marketer)).map(z => <span key={z} className="tag">{ZONE[z]}</span>)}
        {guest && <span className="tag guesttag">Гость до {me.guest_until.slice(8, 10)}.{me.guest_until.slice(5, 7)}</span>}
        {guest && <GuestTerms />}</div>}
      {toast && <div className="toast">{toast}</div>}
      {unread > 0 && tab !== 'chat' && <button className="dmbar" onClick={() => go('chat')}>✉️ Новое сообщение в чате<span>Открыть ›</span></button>}
      {tab === 'home' ? <Pulse me={me} pulse={pulse} go={go} /> : tab === 'digest' && isHead ? <Digest me={me} pulse={pulse} go={go} /> : tab === 'chat' ? <Chat head={isHead} /> : tab === 'viewas' ? <ViewAsCard /> : tab === 'game' && me.game_on ? <Suspense fallback={<div className="card"><p className="muted">Загружаю игру…</p></div>}><Game me={me} /></Suspense> :
        tab === 'people' && !isHead ? <LeadTeam me={me} ROLE={ROLE} /> : tab === 'people' ? <TeamTabs><People ROLE={ROLE} ZONE={ZONE} owner={!!me.owner} openViewAs={isHead ? () => setTab('viewas') : null} rulesOf={(r, pid) => DUTIES[r] ? <Duty d={DUTIES[r]} code={r} me={me} personId={pid} /> : null} /><TeamPath head fold /></TeamTabs> : tab === 'deals' ? <Deals key={(dealId || 0) + (dealTools || '')} initial={dealId} tools={dealTools} place={mopPlace} openProject={openProject} /> :
        tab === 'leads' ? (leadId ? <LeadCard key={leadId} id={leadId} back={() => setLeadId(null)} openDeal={openDeal} /> : <Leads openLead={openLead} openDeal={openDeal} openMonth={openMonth} />) :
        tab === 'today' ? <Today openDeal={openDeal} openLead={openLead} openMonth={openMonth} /> : tab === 'month' ? <Month openDeal={openDeal} /> :
        tab === 'projects' ? <Projects focus={projId} onFocus={() => setProjId(null)} openDeal={sales ? openDeal : null} me={me} /> : tab === 'journal' ? <Journal me={me} /> : tab === 'scripts' && isHead ? <ScriptBook head /> : tab === 'prod' ? <Production me={me} /> : tab === 'gip' ? <GipToday openProject={openProject} go={go} /> : tab === 'mkt' ? <Marketing me={me} pending={pulse?.posts || 0} /> :
        tab === 'fin' ? <Finance key={finView || 'f'} initial={finView} /> : tab === 'tabel' && (isHead || mop) ? <Tabel start={isHead ? 'fact' : 'plan'} /> : tab === 'closing' && isHead ? <Closing /> : tab === 'pays' ? <PayDesk /> : tab === 'cats' ? <Catalogs /> : tab === 'stock' ? <StockSpend /> : tab === 'kit' ? <Kit /> : tab === 'design' ? <Design key={designView || 'd'} me={me} initial={designView} /> :
        tab === 'expense' && STOCK.has(role) && me.zones.length ? <ExpenseTab done={done} /> :
        tab === 'xt' ? <MyXTasks /> :
        tab === 'mine' && mop ? <div className="mopcab">{advp}<Acting me={me} /><Month openDeal={openDeal} cabinet /><MyPay />{path}<MyData me={me} onMe={onMe} /><SelfieCard me={me} onMe={onMe} /><MyWheel me={me} /><Feedback /><MyIssued />{folds}</div> :   // один «Кабинет» МОП (HEAD 28.11): деньги и ступень → рекомендации → закрытые → траты → выплаты → путь
        tab === 'mine' && (carp || mkt || !me.zones.length) ? <>{advp}<Acting me={me} />{carp && !guest && <><MyPlan /><DaysOff /><MyMonth /></>}{path}{team}<MyData me={me} onMe={onMe} /><SelfieCard me={me} onMe={onMe} /><MyWheel me={me} /><MyPay /><MyIssued /><Feedback />{folds}</> : !me.zones.length && tab !== 'review' ? <div className="card muted">HEAD ещё не назначил зону.</div> :
        tab === 'shift' ? <ShiftForm done={done} /> : tab === 'expense' ? <ExpenseForm done={done} /> : tab === 'mine' ? <>{advp}<Acting me={me} />{dz ? <Units /> : null}{(art || prn) && <MyPlan />}{(art || prn) && !guest && <DaysOff />}<MyMonth />{path}{team}<MyData me={me} onMe={onMe} /><SelfieCard me={me} onMe={onMe} /><MyWheel me={me} /><MyPay /><MyIssued /><Feedback />{folds}<Mine /></> : <Review key={reviewView || 'all'} focus={reviewView} />}
    </div>
    <Nav tabs={menu} tab={tab} setTab={go} counts={counts} scroll={!isHead} groups={groups} />
  </>
}

// Две роли (HEAD 08.11, «Оба способа»): «Я сейчас: …» — меню, учёба и права по выбранной роли. Смена сама берёт роль по объекту.
function RoleSwitch({ me }) {
  const roles = me.roles || []
  if (roles.length < 2 || viewAs()) return null
  const pick = r => { setActRole(r === roles[0] ? '' : r); location.reload() }
  return <div className="roleswitch"><span className="small muted">Я сейчас:</span>
    {roles.map(r => <button key={r} className={me.role_code === r ? 'on' : ''} onClick={() => me.role_code !== r && pick(r)}>{ROLE[r] || r}</button>)}</div>
}

// Расход художника и дизайнера: на объект с чеком или закупка на склад (HEAD 06.11 — склад внутри «Расхода»).
function ExpenseTab({ done }) {
  const [v, setV] = useState('obj')
  return <>
    <div className="segf"><button className={v === 'obj' ? 'on' : ''} onClick={() => setV('obj')}>На объект</button>
      <button className={v === 'stock' ? 'on' : ''} onClick={() => setV('stock')}>Закупка на склад</button></div>
    {v === 'obj' ? <ExpenseForm done={done} /> : <StockSpend />}
  </>
}

// «Как подняться» (HEAD 09.11): у каждого игрока — что нужно для следующей ступени, самопроверка «есть / нет»
// (отметки — только у себя на телефоне; подтверждает руководитель), экзамен, кто решает.
// «Мой путь» (HEAD 11.11): ещё «что меняется», «что знать», «в приложении», шаги и предложения (черновик до «да» HEAD).
// {ключ} в тексте — число из «Значений» (/work/dict → grow), в код не вшиваем.
let growVals = null
function useGrowVals() {
  const [v, setV] = useState(growVals)
  useEffect(() => { if (!growVals) api('/work/dict').then(d => { growVals = d.grow || {}; setV(growVals) }, () => setV({})) }, [])
  return v || {}
}
const fill = (t, v) => String(t).replace(/\{([a-z0-9_.]+)\}/g, (_, k) => v[k] != null && v[k] !== '' ? String(v[k]).replace('.', ',') : 'по «Значениям»')
function Grow({ g, me, flat, part, code, marks: mk, flip: fl }) {
  const on = k => !part || part === k   // «Мой путь»: разделы вкладками, иначе — всё подряд
  const v = useGrowVals()
  const f = t => fill(t, v)
  const [own, ownFlip] = useMarks(mk ? null : code, me)   // отметки на сервере (HEAD 11.11), наставник подтверждает
  const marks = mk || own, flip0 = fl || ownFlip
  const ro = !!me?._view_as   // HEAD смотрит как сотрудник: видит отметки, но не ставит
  const flip = i => { if (!ro) flip0(i) }
  const cnt = countOf(marks)
  return <div className={'card duty grow' + (flat ? ' flat' : '')}>
    {!flat && <><span className="tag">{g.step}</span>{g.draft && <span className="tag draft">черновик</span>}<h2>{g.title}</h2></>}{on('check') && <p>{g.about}</p>}
    {on('know') && g.change && <><h3>Что меняется</h3>{g.change.map(([was, now]) => <div key={was} className="growchange"><span className="small muted">Было: {was}</span><span>{now}</span></div>)}</>}
    {on('know') && g.know && <><h3>Что знать</h3>{g.know.map(([t, where]) => <div key={t} className="growknow"><span>{f(t)}</span><em className="small">{where}</em></div>)}
      <p className="small muted">Кн. 1 — Книга художника, Кн. 2 — Книга главного художника.</p></>}
    {on('check') && <><h3>Что нужно для ступени · есть {cnt.marked} из {g.check.length}</h3>
    <p className="small muted">{ro ? 'Отметки сотрудника — только просмотр.' : 'Нажми пункт, когда он у тебя есть, — наставник подтвердит или вернёт с комментарием.'}</p>
    {g.check.map((x, i) => { const [t, how, dev] = Array.isArray(x) ? x : [x], m = markOf(marks, i), [lab, cls] = markLabel(m)
      return <div key={i} className={'growrow' + (m.marked_at ? ' ok' : '') + (cls ? ' ' + cls : '')} onClick={() => flip(i)}>
        <span>{m.marked_at ? '✓' : i + 1}</span><div>{f(t)}{dev && <p className="small">Как развивать: {f(dev)}</p>}{how && <p className="small muted">Как подтверждаем: {how}</p>}
          {m.returned_at && !m.marked_at && <p className="small back">Наставник вернул{m.note ? `: ${m.note}` : ''}</p>}</div>
        <em className="small">{lab}</em></div> })}</>}
    {on('app') && g.app && <><h3>В приложении — освоить</h3>{g.app.map(([t, x]) => <div key={t} className="growknow"><b>{t}</b><span className="small">{f(x)}</span></div>)}</>}
    {on('steps') && g.steps && <><h3>Шаги</h3>{g.steps.map(([t, x], i) => <div key={t} className="growstep"><span>{i + 1}</span><div>{t}<p className="small muted">{f(x)}</p></div></div>)}</>}
    {on('steps') && g.exam && <><h3>Экзамен</h3>{g.exam.map(([t, how, ok]) => <div key={t} className="growexam"><b>{t}</b><span className="small">{how}</span><span className="small muted">Зачёт: {ok}</span></div>)}</>}
    {on('check') && g.offer && <><h3>Задачи на ближайший месяц <span className="tag draft">предложение</span></h3>
      <ul>{g.offer.map(x => <li key={x} className="small">{x}</li>)}</ul><p className="small muted">Предложение — ждёт утверждения HEAD.</p></>}
    {on('steps') && <p className="small muted">{g.who}</p>}<p className="small muted">Источник: {g.src}</p>
  </div>
}

const MENTOR = new Set(['lead_artist', 'artist_pro', 'print_master', 'lead_designer'])
// Лестница (HEAD 11.11: «Саппорт → Художник → Главный → Про → Партнёр»): вся ветка наверху «Моего пути», где ты — подсвечено.
const LADDER = [
  [['support', 'Саппорт'], ['artist', 'Художник'], ['lead_artist', 'Главный'], ['artist_pro', 'Про'], ['partner', 'Партнёр']],
  [['print_operator', 'Оператор'], ['print_master', 'Мастер печати'], ['partner', 'Партнёр']],
  [['designer_asst', 'Дизайнер'], ['lead_designer', 'Главный дизайнер'], ['partner', 'Своё направление']],
  [['mop', 'МОП'], ['mop_vip', 'VIP МОП'], ['partner', 'Руководитель продаж']],
]
function Ladder({ code }) {
  const l = LADDER.find(x => x.some(([c]) => c === code))
  if (!l) return null
  const i = l.findIndex(([c]) => c === code)
  return <div className="ladder" style={{ gridTemplateColumns: `repeat(${l.length}, 1fr)` }}>{l.map(([c, t], k) =>
    <span key={c} className={k === i ? 'now' : k === i + 1 ? 'next' : k < i ? 'done' : ''}><em />{t}</span>)}</div>
}

// «Мой путь» (HEAD 11.11): первая карточка «Кабинета» — куда расту, сколько готово, у «и.о.» — сколько дней до повышения.
function MyPath({ g, me, code }) {
  const [open, setOpen] = useState(false)
  const [part, setPart] = useState('check')
  const segs = [['check', 'Чек-лист'], ['know', 'Что знать'], ['steps', 'Шаги'], ['app', 'В приложении']].filter(([k]) => k === 'check' || g[k])
  const [marks, flip] = useMarks(code, me)
  const c = countOf(marks)
  const promo = me.acting && me.acting_promo ? new Date(me.acting_promo) : null
  const days = promo ? Math.ceil((promo - new Date()) / 864e5) : null
  return <div className="card mypath">
    <div className="head" onClick={() => setOpen(!open)} style={{ cursor: 'pointer' }}>
      <div><span className="tag">Мой путь</span>{g.draft && <span className="tag draft">черновик</span>}<h2>{g.title}</h2>
        <p className="small muted">Есть {c.marked} из {g.check.length} · подтверждено {c.conf}</p>
        {promo && days > 0 && <p className="small"><b>До повышения {days} дн.</b> — {promo.toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' })}</p>}</div>
      <button className="ghost mini">{open ? 'Свернуть' : 'Открыть'}</button></div>
    <Ladder code={code} />
    {open && <>{segs.length > 1 && <div className="segf pathseg">{segs.map(([k, t]) => <button key={k} className={part === k ? 'on' : ''} onClick={() => setPart(k)}>{t}</button>)}</div>}
      <Grow key={part} g={g} me={me} flat part={part} code={code} marks={marks} flip={flip} /></>}
  </div>
}

// И.о. (HEAD 09.11): человек уже исполняет обязанности старшей роли, ставка — прежняя до дня повышения.
const GEN = { lead_artist: 'Главного художника', artist_pro: 'Художника-Про', artist: 'Художника', print_master: 'Мастера печати',
  lead_designer: 'Главного дизайнера', mop_vip: 'VIP МОП', mop: 'МОП', print_operator: 'Оператора печати' }
const gen = r => GEN[r] || ROLE[r]
function Acting({ me }) {
  if (!me.acting) return null
  const d = x => x ? new Date(x).toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' }) : ''
  return <div className="card acting"><span className="tag">и.о.</span>
    <h2>Ты — и.о. {gen(me.role_code)}</h2>
    <p>{me.acting_since ? `С ${d(me.acting_since)}. ` : ''}Права, меню и задачи — {gen(me.role_code)}. Ставка пока — {gen(me.role_main)}.</p>
    {me.acting_promo && <p><b>Повышение — {d(me.acting_promo)}.</b> {me.acting_note || ''}</p>}
    <p className="small muted">Ниже — «Правила игры» обеих ролей и что нужно для ступени.</p></div>
}

// «Правила игры» (HEAD 08.11 — вместо «Должностной»): роль, кому подчиняешься, что делаешь; ниже — как вырасти на ступень.
// «Правила игры» в «Кабинете» у всех (HEAD 08.11): свёрнуто одной карточкой, раскрывается целиком.
function DutyFold({ d, g, me, code }) {
  const [open, setOpen] = useState(false)
  return <div className="card dutyfold">
    <div className="head" onClick={() => setOpen(!open)} style={{ cursor: 'pointer' }}>
      <div><span className="tag">Правила игры</span><h3>{d.title}</h3><p className="small muted">{d.about}</p></div>
      <button className="ghost mini">{open ? 'Свернуть' : 'Открыть'}</button></div>
    {open && <div className="dutybody"><Duty d={d} g={g} me={me} code={code} /></div>}
  </div>
}

// «Как тебе платят» (HEAD 05.12) — сразу после обязанностей; personId — HEAD открыл человека в «Команде».
function Duty({ d, g, me, code, personId }) {
  return <div className="wrap"><div className="card duty">
    <span className="tag">{d.step}</span><h2>Правила игры · {d.title}</h2><p>{d.about}</p><p className="small muted">{d.boss}</p>
    {d.goal && <><h3>Зачем ты в команде{dr(d, 'goal')}</h3><p>{d.goal}</p></>}
    <h3>Что ты делаешь</h3><ul>{d.duty.map((x, i) => <li key={i}>{x}</li>)}</ul>
  </div>
  <PayRules code={code} personId={personId} />
  <DutyList d={d} k="req" t="Требования" />
  <DutyList d={d} k="kpi" t="Показатели: как понять, что ты молодец" />
  <DutyList d={d} k="rights" t="Твои права" />
  <DutyList d={d} k="resp" t="За что отвечаешь" />
  {d.skills && <div className="card duty"><h3>Какой ты: команда, управление, мастерство</h3>
    {d.skills.map(([t, x]) => <div key={t} className="skill"><b>{t}</b><p className="small">{x}</p></div>)}</div>}
  {d.rules && <div className="card duty"><h3>Правила</h3>
    {d.rules.map(([t, x]) => <div key={t} className="skill"><b>{t}</b><p className="small">{x}</p></div>)}</div>}
  <div className="card duty forbid"><h3>Что запрещено{dr(d, 'forbidden')}</h3>
    <ul>{POLICY.forbidden.concat(d.forbidden || []).map((x, i) => <li key={i}>{x}</li>)}</ul>
    <p className="small">{POLICY.after}</p></div>
  <Policy />
  {d.next && <div className="card duty"><h3>Куда дальше</h3><p className="small">{d.next}</p></div>}
  {g && <Grow g={g} me={me} code={code} />}
  <p className="small muted">Источник: {d.src}{d.drafts?.length ? ' «Черновик» — нет в документах компании, ждёт утверждения HEAD.' : ''}</p></div>
}

// Полная должностная (HEAD 08.11): разделы без источника помечены «черновик».
const dr = (d, k) => d.drafts?.includes(k) ? <span className="tag draft">черновик</span> : null
function DutyList({ d, k, t }) {
  if (!d[k]?.length) return null
  return <div className="card duty"><h3>{t}{dr(d, k)}</h3><ul>{d[k].map((x, i) => <li key={i}>{x}</li>)}</ul></div>
}

// Политика ARTGAME — одна для всех ролей (HEAD 08.11).
function Policy() {
  return <div className="card duty policy"><h3>Политика ARTGAME — для всех</h3>
    {POLICY.principles.map(([t, x]) => <div key={t} className="skill"><b>{t}</b><p className="small">{x}</p></div>)}
    <h3>Правила для всех</h3><ul>{POLICY.all.map((x, i) => <li key={i}>{x}</li>)}</ul></div>
}

// ТБ (HEAD 08.11): главное по безопасности с цифрами из «Значений» (safety.*). Полная глава — «База знаний», глава 10.
function Safety({ print }) {
  const [v, setV] = useState(null)
  useEffect(() => { api('/work/dict').then(d => setV(d.safety || {}), () => setV({})) }, [])
  const n = (k, d) => String(v?.[k] ?? d).replace('.', ',')
  if (!v) return <div className="wrap"><div className="card muted">Загрузка…</div></div>
  const rows = [[`${n('safety.harness_from', '1,8')} м`, 'С этой высоты без ограждения — только со страховкой. Анкер выше плеч, не к трубам и перилам.'],
    [`${n('safety.anchor_from', 4)} м`, 'Вышки и леса выше — опоры и анкер к стене, колёса на тормозах.'],
    [`${n('safety.wind.tower_stop', 12)} м/с`, 'Ветер сильнее — на вышке не работаем.'],
    [`${n('safety.wind.move_stop', 10)} м/с`, 'Ветер сильнее — вышку не передвигаем; люлька и автовышка — стоп.'],
    [`${n('safety.rescue_min', 10)}–${n('safety.rescue_max', 15)} мин`, 'За столько эвакуировать человека, повисшего в привязи. Сразу — скорая.'],
    ['1 + 1', 'Один на высоте не работает: внизу всегда второй.'],
    ['Очки', 'Всегда. Респиратор — распыление, аэрозоль, шлифовка.'],
    ['Стоп', 'Дым, искрение, вибрация, повреждённый кабель — остановить, отключить, сообщить ' + (print ? 'Мастеру печати' : 'Главному') + '. Самим не чинить.']]
  return <div className="wrap"><div className="card tbcard">
    <span className="tag">Техника безопасности</span><h2>ТБ на объекте</h2>
    <p className="small muted">Никто не работает на оборудовании без обучения и сданной ТБ. Допуск даёт {print ? 'Мастер настенной печати (принтер), к вышкам и инструменту — Главный художник или Художник-Про' : 'Главный художник или Художник-Про'}.</p>
    {rows.map(([k, t]) => <div key={k} className="tbrow"><b>{k}</b><span>{t}</span></div>)}
    <p className="small muted">Подробно — «Учебник», глава {print ? 11 : 10} «Техника безопасности». Цифры — из «Значений».</p>
  </div></div>
}

const ICON = {
  xt: 'M5 4h14v16H5zM8.5 9l1.5 1.5L12.5 8M14.5 9.5h2M8.5 15l1.5 1.5 2.5-2.5M14.5 15.5h2',
  game: 'M7 8h10a4 4 0 0 1 4 4v3a3 3 0 0 1-5.4 1.8L14.5 15h-5l-1.1 1.8A3 3 0 0 1 3 15v-3a4 4 0 0 1 4-4zM8 11v3M6.5 12.5h3M15.5 11.5h.01M17.5 13.5h.01',   // игра (HEAD 10.12)
  today: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 5v5l3 2', leads: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm-7 9a7 7 0 0 1 14 0',
  deals: 'M3 4h18l-7 8v6l-4 2v-8z', month: 'M4 20v-8m6 8V5m6 15v-5M3 20h18', place: 'M4 4h7v7H4zm9 0h7v7h-7zM4 13h7v7H4zm9 0h7v7h-7z',
  gip: 'M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11zM9 10l2 2 4-4',
  projects: 'M3 21V8l9-5 9 5v13M9 21v-7h6v7M3 12h18', study: 'M4 5h7a2 2 0 0 1 2 2v13H6a2 2 0 0 1-2-2zm9 2a2 2 0 0 1 2-2h5v13a2 2 0 0 1-2 2h-5',
  shift: 'M4 8h16v11H4zM9 8V5h6v3', expense: 'M3 6h18v12H3zm0 4h18', objects: 'M3 11l9-7 9 7v10H3zm6 10v-6h6v6',
  mine: 'M3 5h18v14H3zM8 11a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm-3 5a3 3 0 0 1 6 0M14 9h4M14 13h4',
  // «Продакшн» (HEAD 08.11): камера с кнопкой записи
  mkt: 'M3 10v4h3l6 4V6L6 10zm13-1.5a4 4 0 0 1 0 7M18.5 6a7.5 7.5 0 0 1 0 12', prod: 'M3 7h12v10H3zm12 3.5 6-3.5v10l-6-3.5M7 10.5l3 1.5-3 1.5z', review: 'M20 6 9 17l-5-5', journal: 'M5 3h11a3 3 0 0 1 3 3v15H8a3 3 0 0 1-3-3zm4 5h6', scripts: 'M4 5h16v11H8l-4 4zm4 4h8m-8 3h5',
  fin: 'M12 3v18M16 7H10a3 3 0 0 0 0 6h4a3 3 0 0 1 0 6H7', stock: 'M3 7l9-4 9 4v10l-9 4-9-4zm0 0 9 4 9-4M12 11v10',
  people: 'M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm7 0a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM2 20a7 7 0 0 1 14 0zm11 0a6 6 0 0 1 9 0',
  kit: 'M9 4h6l1 3h4v13H4V7h4zm-1 8 3 3 5-5', design: 'M12 3a9 9 0 1 0 0 18c1 0 1.5-.7 1.5-1.5 0-1-.8-1.4-.8-2.3 0-.9.7-1.6 1.6-1.6H17a4 4 0 0 0 4-4c0-4.7-4-8.6-9-8.6zM7.5 12h.01M10 7.5h.01M15 7.5h.01',
  home: 'M4 13a8 8 0 1 1 16 0M12 13l4-4M4 17h16',
  digest: 'M5 20V10M12 20V4M19 20v-7',   // «Сводка недели» (HEAD 29.12)
  chat: 'M4 5h16v11H9l-5 4zM8 9h8M8 12h5',   // «Диалог с HEAD» (09.11)
  viewas: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  pays: 'M6 3h12v18l-2-1.5-2 1.5-2-1.5-2 1.5-2-1.5-2 1.5zM9 7.5h6M9 10.5h6M12 10.5v6',   // «Оплаты» (HEAD 10.11): чек со знаком ₸
  closing: 'M5 11h14v10H5zM8 11V7a4 4 0 0 1 8 0v4M9 16l2 2 4-4',   // «Закрытие» (HEAD 12.11): замок с галочкой
  tools: 'M5 3h14v18H5zM8 7h8M8 11h2m3 0h3M8 15h2m3 0h3M8 18h2m3 0h3',   // «Расчёт» (26.11): калькулятор
  cats: 'M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h4',   // «Каталоги» (HEAD 30.11): PDF-файл
  tabel: 'M3 5h18v15H3zM3 10h18M3 15h18M9 5v15M15 5v15',   // «Табель» (HEAD 01.12): сетка дней
  more: 'M5 12h.01M12 12h.01M19 12h.01' }
const Icon = ({ k }) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={ICON[k] || ICON.more} /></svg>
const MAX = 6   // кнопок в меню без листа «Ещё»
// scroll (HEAD 08.11, у всех): все кнопки внизу одной лентой без «Ещё», лента листается пальцем; открытая вкладка — в поле зрения.
function Nav({ tabs, tab, setTab, counts = {}, scroll, groups }) {
  const [more, setMore] = useState(false)
  const wide = useWide()
  const fold = !scroll && !wide && tabs.length > MAX
  const main = fold ? tabs.slice(0, MAX - 1) : tabs
  const rest = fold ? tabs.slice(MAX - 1) : []
  const inRest = rest.find(([k]) => k === tab)
  const restN = rest.reduce((n, [k]) => n + (counts[k] || 0), 0)   // HEAD 04.12: «Чат» у HEAD в «Ещё» — цифра непрочитанного и на «Ещё»
  // лента листается (HEAD 14.11): у края, за которым ещё кнопки, — затемнение со стрелкой (только рисунок, нажатия проходят к кнопкам); точка — если там непрочитанное
  const ref = useRef(null)
  const [edge, setEdge] = useState({ l: false, r: false, dot: false })
  const on = scroll && !wide && tabs.length > MAX
  useEffect(() => {
    const n = ref.current
    if (!on || !n) return
    const upd = () => {
      const r = n.scrollLeft + n.clientWidth < n.scrollWidth - 4
      const dot = [...n.querySelectorAll('button')].some(b => b.querySelector('.cnt') && b.offsetLeft + b.offsetWidth / 2 > n.scrollLeft + n.clientWidth)
      setEdge(e => (e.l === n.scrollLeft > 4 && e.r === r && e.dot === dot) ? e : { l: n.scrollLeft > 4, r, dot })
    }
    upd()
    n.addEventListener('scroll', upd, { passive: true })
    window.addEventListener('resize', upd)
    return () => { n.removeEventListener('scroll', upd); window.removeEventListener('resize', upd) }
  }, [on, tabs.length, tab, JSON.stringify(counts)])
  // Открытая вкладка — в поле зрения, но только когда вкладку сменили, и двигаем саму ленту. Раньше scrollIntoView звался на каждой
  // перерисовке: лента отпрыгивала назад из-под пальца, а на iPhone вместе с ней дёргалась страница (Маликов 23.12)
  useEffect(() => {
    const n = ref.current, b = on && n?.querySelector('button.on')
    if (!b) return
    const a = n.getBoundingClientRect(), r = b.getBoundingClientRect(), pad = 30   // 30 — под затемнением у края
    if (r.left < a.left + pad) n.scrollLeft += r.left - a.left - pad
    else if (r.right > a.right - pad) n.scrollLeft += r.right - a.right + pad
  }, [on, tabs.length, tab])
  return <>
    {more && <div className="sheet" onClick={() => setMore(false)}><div className="sheetbox" onClick={e => e.stopPropagation()}>
      {(groups ? groups.map(([g, keys]) => [g, rest.filter(([k]) => keys.includes(k))]).filter(([, l]) => l.length) : [[null, rest]]).map(([g, list]) => <React.Fragment key={g || '-'}>
        {g && <h4 className="sheetgrp">{g}</h4>}
        {list.map(([k, t]) => <button key={k} className={'ghost' + (tab === k ? ' on' : '')} onClick={() => { setTab(k); setMore(false) }}><Icon k={k} />{t}{counts[k] ? <i className="cnt" aria-hidden="true">{counts[k]}</i> : null}</button>)}</React.Fragment>)}
    </div></div>}
    <div className="navspace" aria-hidden="true" />{/* место под панель: она закреплена у нижнего края (HEAD 09.11: «везде прыгает») */}
    {on && edge.l && <div className="navhint l" aria-hidden="true">‹</div>}
    {on && edge.r && <div className={'navhint r' + (edge.dot ? ' dot' : '')} aria-hidden="true">›</div>}
    <nav ref={ref} className={on ? 'scroll' : ''}>
      {main.map(([k, t]) => <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}><Icon k={k} />{t}{counts[k] ? <i className="cnt" aria-hidden="true">{counts[k]}</i> : null}</button>)}
      {rest.length > 0 && <button className={inRest ? 'on' : ''} onClick={() => setMore(true)}><Icon k={inRest ? inRest[0] : 'more'} />{inRest ? inRest[1] : 'Ещё'}{restN && !inRest ? <i className="cnt" aria-hidden="true">{restN}</i> : null}</button>}
    </nav>
  </>
}

// Бриф клиента по ссылке (HEAD 26.11): /?brief=ТОКЕН открывается без входа — клиент не сотрудник, приложение ему не показываем
// Анкета кандидата (HEAD 26.11 «отдел HR»): /?job=art&src=instagram — тоже без входа, кандидат ещё не сотрудник
const qs = new URLSearchParams(location.search)
const briefToken = qs.get('brief'), job = qs.get('job'), meToken = qs.get('me')   // ?me= — личная страница кандидата (HEAD 28.11)
registerSW()   // работа без сети (HEAD 04.12): копия приложения, Расчёта, КП и каталогов на устройстве
createRoot(document.getElementById('root')).render(briefToken ? <ClientBriefPage token={briefToken} /> : job === 'co' ? <CoJobPage src={qs.get('src')} /> : job ? <JobPage dir={job} src={qs.get('src')} lead={qs.get('lead')} /> : meToken ? <CandStatus token={meToken} /> : <App />)
