import { HeadXTasks, xtName } from './xtasks.jsx'
import React, { useEffect, useState } from 'react'
import { FeedbackInbox } from './feedback.jsx'
import { api, setViewAs, viewAs } from './api.js'
import { flush } from './queue.js'
import { cleanTitle, money } from './crm.jsx'
import { Bills, LedgerForm } from './finance.jsx'
import { ExpenseForm } from './work.jsx'
import { ProjectSpend } from './shiftmove.jsx'
import { openContract } from './mopforms.jsx'
import { Spark, mln } from './charts.jsx'
import { closeAsks, useClosing } from './closing.jsx'
import { useWide } from './ui.jsx'
import { SalesDesk } from './salesdesk.jsx'
import { HotStrip } from './hot.jsx'

// Кабинет HEAD — «Пульт» (HEAD 08.11): сверху то, что ждёт решения, дальше деньги месяца, кто сегодня на объектах,
// команда и последние действия. Отсюда же — «Смотреть как сотрудник».
const tm = s => new Date(s).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })
const ym = () => new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Almaty' }).slice(0, 7)
const ZONE = { mural: 'Роспись', print: 'Печать', design: 'Дизайн', sales: 'Продажи', marketing: 'Маркетинг' }

export function usePulse(on) {
  const [p, setP] = useState(null)
  useEffect(() => {
    if (!on) return
    const load = () => api('/head/pulse').then(setP, () => setP(p => p || false))
    load()
    window.addEventListener('artgame:pulse', load)   // решение принято (утвердил публикацию) — счётчики обновляются сразу
    return () => window.removeEventListener('artgame:pulse', load)
  }, [on])
  return p
}

// week (HEAD 29.12): только строки «Сводки недели» — то, что не решение дня; на самом Пульте их нет
export function Pulse({ me, pulse, go, week }) {
  const wide = useWide()
  const p = pulse
  const [fin, setFin] = useState(null)
  const [fb, setFb] = useState(null)   // обращения после ответа — заново с сервера
  const [year, setYear] = useState(null)
  const [kpi, setKpi] = useState(null)
  const [open, setOpen] = useState(null)   // HEAD 10.11: каждая плитка «Деньги» раскрывает расшифровку
  const [det, setDet] = useState({})
  const cl = useClosing(!week)   // HEAD 12.11: сделки на закрытие и закрытые мимо паспорта — первыми
  const [spend, setSpend] = useState(null)   // «+ Расход» (HEAD 12.11): форма журнала денег прямо на Пульте
  const [spent, setSpent] = useState('')
  const [askOpen, setAskOpen] = useState(null)   // раскрытый список сделок в «Ждёт вашего решения»
  const [fbFocus, setFbFocus] = useState(null)   // бот «Открыть» обращение (HEAD 20.12): раскрыть «Обращения» на нём
  useEffect(() => {
    const pick = () => { try { const v = sessionStorage.getItem('artgame.fb.open'); if (v) { sessionStorage.removeItem('artgame.fb.open'); setFbFocus(+v); setAskOpen('fb') } } catch { /* */ } }
    pick(); window.addEventListener('artgame:fb', pick); return () => window.removeEventListener('artgame:fb', pick)
  }, [])
  const [remind, setRemind] = useState(null)     // «Напомнить МОП» про пустой «Объект» (HEAD 28.11): null | 'busy' | текст итога
  const [hints, setHints] = useState(null)   // подсказки ботов-аналитиков по МОП за сегодня (26.11)
  const [hall, setHall] = useState({})       // «ещё N» раскрыто у менеджера (28.11)
  const [kpSum, setKpSum] = useState({})   // своя сумма вместо суммы из КП (HEAD 04.12)
  const [hsent, setHsent] = useState({})     // «Отправить менеджеру»: mop_id → 'busy' | текст итога
  const [spendOn, setSpendOn] = useState(false)   // телефон (HEAD 08.12): блок «Расходы» — по кнопке «+ Расход» в шапке
  const [billD, setBillD] = useState(null)   // справочник счетов для «Оплачено» прямо на Пульте (HEAD 08.12)
  const openSpend = () => { setSpent(''); api('/fin/dict').then(setSpend, e => setSpent(e.message)) }
  const toggle = k => {
    setOpen(open === k ? null : k)
    if (open !== k && !['profit', 'lost'].includes(k) && !det[k])
      api(`/fin/kpi/${k}?ym=` + ym()).then(r => setDet(d => ({ ...d, [k]: r })), e => setDet(d => ({ ...d, [k]: { err: e.message } })))
  }
  useEffect(() => { if (week) return; api('/fin/summary?ym=' + ym()).then(setFin, e => setFin({ err: e.message })); api('/fin/year').then(setYear, () => {})
    api('/fin/kpi?ym=' + ym()).then(setKpi, () => {}); api('/bx/hints').then(setHints, () => {}) }, [])
  useEffect(() => { if (askOpen === 'bills' && !billD) api('/fin/dict').then(setBillD, e => setBillD({ err: e.message })) }, [askOpen])
  if (p === null) return <div className="card muted">Загрузка…</div>
  if (p === false) return <div className="card muted">Пульт не загрузился. Обновите страницу.</div>
  const r = p.review
  // Сторож папок (HEAD 27.11): папку сделки создать не удалось или «Объект» пуст — видно сразу, не через неделю
  const noFolder = (p.folders || []).filter(x => x.no_folder), noObj = (p.folders || []).filter(x => !x.no_folder && x.no_object)
  // Лимит людей на объекте (HEAD 30.11): запрос куратора ГИП решается здесь же
  const crewDecide = (x, approve) => { const note = approve ? '' : (prompt('Почему отказ? Куратор ГИП увидит.') || '').trim()
    if (!approve && note.length < 3) return
    api(`/crew-more/${x.id}/decide`, { method: 'POST', body: { approve, note } }).then(() => window.dispatchEvent(new Event('artgame:pulse')), e => alert(e.message)) }
  // Перерасход смен (HEAD 01.12 «что мне с этим делать?»): принять или спросить куратора ГИП
  const overDo = (x, action) => { if (action === 'accept' && !confirm(`Принять перерасход по № ${x.id}? Строка уйдёт с Пульта, смены оплатятся как обычно.`)) return
    api(`/objects/${x.id}/shifts-over`, { method: 'POST', body: { action } }).then(() => window.dispatchEvent(new Event('artgame:pulse')), e => alert(e.message)) }
  // Сумма из файла КП (HEAD 04.12 «по старым там могли быть другие суммы давай это утвердим»): в сделку — только отсюда
  const kpDo = (x, action) => { const own = (kpSum[x.deal_id] || '').replace(/\s/g, '')
    if (action === 'write' && own && !(+own > 0)) return alert('Сумма — только цифрами')
    api(`/head/kp-sum/${x.deal_id}`, { method: 'POST', body: { action, total: action === 'write' && own ? +own : null } })
      .then(() => window.dispatchEvent(new Event('artgame:pulse')), e => alert(e.message)) }
  // Запрос аванса от сотрудника (HEAD 13.12): решение здесь, выплата — в ФОТ
  const advDo = (x, approve) => { const reason = approve ? null : prompt(`Почему отказ? ${x.name.split(' ')[0]} увидит в боте. Можно пусто.`)
    if (!approve && reason === null) return
    api(`/fin/advances/requests/${x.id}/decide`, { method: 'POST', body: { approve, reason } }).then(() => window.dispatchEvent(new Event('artgame:pulse')), e => alert(e.message)) }
  // Договоры на утверждение (HEAD 04.12 «падали на пульт… утвердил или отправил обратно»)
  const cDo = (x, ok) => { const comment = ok ? '' : (prompt('Что поправить? МОП получит в бот.') || '').trim()
    if (!ok && comment.length < 3) return
    api(`/head/contracts/${x.id}/${ok ? 'approve' : 'return'}`, { method: 'POST', body: ok ? {} : { comment } })
      .then(() => window.dispatchEvent(new Event('artgame:pulse')), e => alert(e.message)) }
  const noSubs = (p.folders || []).filter(x => !x.no_folder && x.no_subs)
  const billSum = (p.bills || []).reduce((n, b) => n + (+b.amount || 0), 0), billLate = (p.bills || []).filter(b => b.status === 'overdue').length,
    billNoSum = (p.bills || []).filter(b => !b.amount).length
  const fbList = fb ?? p.feedback ?? [], fbNew = fbList.filter(f => f.status === 'new').length
  const allAsks = [...closeAsks(cl),
    noFolder.length && { list: noFolder, t: `Нет папки на Диске: ${noFolder.length}`, s: 'приложение пробует снова каждые 10 минут · нажмите — список сделок', hot: true, red: true },
    p.advances?.length && { act: 'adv', t: `Просят аванс: ${p.advances.length}`, s: 'в пределах наработанного за месяц · одобрить или отказать здесь, выплатить — в ФОТ', hot: true },
    p.xtasks > 0 && { k: 'xt', t: `${xtName()}: ${p.xtasks}`, s: 'поставить сумму или принять готовое — блок ниже', hot: true },
    p.contracts?.length && { act: 'contracts', t: `Договоры на утверждение: ${p.contracts.length}`, s: 'открыть файл · «Утвердить» — ляжет в сделку, МОП отправит клиенту · «Вернуть» — с комментарием', hot: true },
    p.kp_sums?.length && { act: 'kpsum', t: `Сумма из КП — записать в сделку? ${p.kp_sums.length}`, s: 'в сделке 0 ₸, в файле КП есть итог · сама не пишется, решаете вы', hot: true },
    p.crew_more?.length && { wk: 1, act: 'crew', t: `Люди сверх лимита: ${p.crew_more.length}`, s: 'куратор ГИП просит больше людей на объект · одобрить или отказать', hot: true },
    p.no_crew?.length && { wk: 1, list: p.no_crew, t: `Команда не набрана: ${p.no_crew.length}`, s: 'объект в работе, людей на нём нет · куратору ГИП бот напоминает каждый день · нажмите — список', hot: true },
    p.shifts_over?.length && { wk: 1, act: 'over', t: `Перерасход смен: ${p.shifts_over.length}`, s: 'отработано смен больше, чем заложено в КП · нажмите: принять или спросить куратора ГИП', hot: true },
    noSubs.length && { wk: 1, list: noSubs, t: `Нет подпапок в папке сделки: ${noSubs.length}`, s: 'ДИЗАЙН, МЕДИА, ДОКУМЕНТЫ, ЧЕКИ · приложение пробует снова каждые 10 минут', hot: true, red: true },
    noObj.length && { wk: 1, list: noObj, act: 'objects', t: `Сделки без «Объекта»: ${noObj.length}`, s: 'МОП каждое утро получает в бот список своих сделок, пока не впишет · нажмите — список и «Напомнить сейчас»' },
    r.shifts && { k: 'review:shifts', t: `Смены на утверждение: ${r.shifts}`, s: [r.rated_good ? `${r.rated_good} с оценкой 4–5★ — одним нажатием` : '',
      r.shifts_late ? `${r.shifts_late} дольше 2 суток` : ''].filter(Boolean).join(' · ') || 'в срок', hot: r.shifts_late },
    r.appeals && { k: 'review:appeals', t: `Обращения на правку: ${r.appeals}`, s: 'не внёс вовремя или ошибся — утвердить или отклонить' },
    r.expenses && { k: 'review:expenses', t: `Расходы на проверке: ${r.expenses}`, s: `на ${money(r.expenses_sum)}` + (r.over_cap ? ` · ${r.over_cap} выше потолка цены` : ''), hot: r.expenses_late || r.over_cap },
    r.payments && { k: 'review:pays', t: `Оплаты клиентов на сверку: ${r.payments}`, s: `на ${money(r.payments_sum)} · сверить чек и выписку` },
    // HEAD 08.12: не простыня названий — одна строка с суммой, внутри список с «Оплачено» у каждого
    p.bills?.length && { act: 'bills', t: `Оплатить сегодня: ${p.bills.length}` + (billSum ? ` на ${money(billSum)}` : ''),
      s: [billLate ? `${billLate} просрочено` : '', billNoSum ? `${billNoSum} без суммы` : '', 'нажмите — список с «Оплачено»'].filter(Boolean).join(' · '),
      hot: billLate > 0 },
    p.hr?.trial_done?.length && { act: 'trial', t: `Пробный день оценён — реши: ${p.hr.trial_done.length}`, s: p.hr.trial_done.map(x => `${x.name.split(' ')[0]} — ${x.noshow ? 'не пришёл' : x.verdict}`).join(' · '), hot: true },
    p.hr?.guest_wait && { k: 'people:hr', t: `Гостевая неделя — реши: ${p.hr.guest_wait}`, s: 'Принять в команду, продлить или отказ. Не решишь 2 дня — продлится само', hot: true },
    p.hr?.trial_late && { wk: 1, k: 'people:hr', t: `Пробный день без оценки: ${p.hr.trial_late}`, s: 'Куратор ещё не оценил кандидата — напомни или смени оценщика', hot: true },
    p.hr?.co_new && { k: 'people:co', t: `Подрядчики от команды: ${p.hr.co_new}`, s: 'Команда → Подрядчики · проверь контакт и нажми «Подтвердить»' },
    // HEAD 03.12: «ждут ответа» видно и без новых анкет; собеседование без итога; принят, а в приложение не вошёл
    (p.hr?.new || p.hr?.waiting) && { k: 'people:hr', t: p.hr.new ? `Новые кандидаты: ${p.hr.new}` : `Кандидаты ждут ответа: ${p.hr.waiting}`, s: p.hr.waiting ? `${p.hr.waiting} ждут ответа дольше 2 дней` : 'Команда → Кандидаты · ответить за 2 дня', hot: !!p.hr.waiting },
    p.hr?.interview_late && { k: 'people:hr', t: `Собеседование без итога: ${p.hr.interview_late}`, s: 'Команда → Кандидаты · пробная, резерв или отказ', hot: true },
    p.hr?.agree_late && { k: 'people:hr', t: `Договорённости с кандидатами просрочены: ${p.hr.agree_late}`, s: 'Команда → Кандидаты → карточка → «Договорились»', hot: true },
    p.hr?.noapp && { k: 'people:hr', t: `Приняты, но не вошли в приложение: ${p.hr.noapp}`, s: 'Отправь вход ещё раз из карточки кандидата', hot: true },
    p.pending.length && { k: 'people', t: `Ждут роли: ${p.pending.length}`, s: p.pending.map(x => x.full_name).join(', '), hot: true, red: true },
    p.catalogs && { k: 'design:cat', t: `Каталоги дизайна на утверждение: ${p.catalogs}`, s: 'утвердить или вернуть' },
    p.design_wait && { k: 'design:units', t: `Дизайн с объектов на утверждение: ${p.design_wait}`, s: 'правки и докидки → единицы дизайнеру' },
    p.script_props && { k: 'scripts', t: `Предложения по скриптам: ${p.script_props}`, s: 'от МОП · Было / Стало / Почему — принять в скрипт или отклонить' },
    // HEAD 08.12: обращения — строкой, ответ внутри (раньше целый блок с полями ответа на полэкрана)
    fbList.length && { act: 'fb', t: `Обращения команды: ${fbList.length}`, s: (fbNew ? `новых ${fbNew} · ` : '') + `«${(fbList[0].text || '').slice(0, 60)}${(fbList[0].text || '').length > 60 ? '…' : ''}» · нажмите — ответить`, hot: fbNew > 0 },
    p.dm?.unread && { k: 'chat', t: `Чат: новых ${p.dm.unread}`, s: `от ${p.dm.people} чел. · ответить`, hot: true, red: true },
    p.media && { k: 'review:prod', t: `В Продакшн — ждут решения: ${p.media}`, s: '«Проверка» → «В Продакшн»: загрузки, кадры из отчётов, подбор Claude' },
    p.adrep && { k: 'mkt:adrep', t: `Отчёты таргетолога: ${p.adrep}`, s: 'сверка с Meta и Битриксом — «Принято» или «Вернуть с вопросом»' },
    p.posts && { k: 'mkt', t: `Маркетинг на утверждение: ${p.posts}`, s: 'публикации и сценарии — «Утверждаю» или «Вернуть»' },
  ].filter(Boolean)
  const asks = allAsks.filter(a => !!a.wk === !!week)
  const curating = r.curating ? `Ещё ${r.curating} ждут оценки куратора (до 24 ч), потом придут сюда` : ''
  const name = (me.full_name || '').split(' ')[0]
  const revN = r.shifts + r.expenses + (r.appeals || 0) + (r.payments || 0)
  const active = p.team.reduce((n, t) => n + +t.active, 0)
  const td = fin?.today   // HEAD 14.11: месяц идёт — ФОТ и прибыль «на сегодня» (оклады по дням)
  const profit = td ? td.profit : fin?.profit
  // Компьютер (HEAD 26.11): те же блоки, но рабочим столом — слева решения и деньги, справа быстрые действия и команда.
  // На телефоне порядок и разметка прежние.
  const heroC = <div className="card dark pulse-hero">
      <span className="muted small">{new Date().toLocaleDateString('ru-RU', { weekday: 'long', day: 'numeric', month: 'long' })}</span>
      <h1>{name ? `${name}, ` : ''}{asks.length ? 'ждёт решения' : 'всё решено'}</h1>
      {/* HEAD 08.12: на телефоне — одна строка-итог вместо трёх плиток и две быстрые кнопки; на компьютере плитки справа, как было */}
      {!wide ? <><div className="pulse-line small">
        <button className={revN ? 'hot' : ''} onClick={() => go('review')}>на проверке <b>{revN}</b></button>
        <button className={p.pending.length ? 'hot' : ''} onClick={() => go('people')}>новых людей <b>{p.pending.length}</b></button>
        <button onClick={() => document.getElementById('pulse-today')?.scrollIntoView({ behavior: 'smooth' })}>смен сегодня <b>{p.today.length}</b></button></div>
        <div className="pulse-acts"><button className={'mini' + (spendOn ? ' on' : '')} onClick={() => { setSpendOn(!spendOn); setTimeout(() => document.querySelector('.spendcard')?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 50) }}>+ Расход</button>
          <button className="mini ghost" onClick={() => go('chat')}>📣 Написать команде</button></div></>
      : <div className="pulse-kpi">
        <button className={r.shifts + r.expenses + (r.appeals || 0) + (r.payments || 0) ? 'hot' : ''} onClick={() => go('review')}><b>{r.shifts + r.expenses + (r.appeals || 0) + (r.payments || 0)}</b><span>на проверке</span></button>
        <button className={p.pending.length ? 'hot' : ''} onClick={() => go('people')}><b>{p.pending.length}</b><span>новых людей</span></button>
        <button onClick={() => document.getElementById('pulse-today')?.scrollIntoView({ behavior: 'smooth' })}><b>{p.today.length}</b><span>смен сегодня</span></button>
      </div>}
    </div>
  const spendC = <div className="card spendcard"><h3>Расходы</h3>{spend === 'project' ? <><h3 className="small muted">На проект</h3>
      <ProjectSpend ExpenseForm={ExpenseForm} cancel={() => setSpend(null)} done={t => { setSpend(null); setSpent(t) }} /></>
      : spend ? <><h3 className="small muted">Общий расход</h3>
      <LedgerForm d={spend} spend cancel={() => setSpend(null)} done={() => { setSpend(null); setSpent('Записано в «Деньги».') }} /></>
      : <><div className="seg"><button onClick={() => { setSpent(''); setSpend('project') }}>+ На проект</button><button className="ghost" onClick={openSpend}>+ Общий</button></div>
        <p className="small muted">{spent || 'На проект — доставка, такси, докупка: проект поиском, сумма, чек; сразу в затратах проекта. Общий — аренда, коммуналка, своя трата, чек в «06 РАСХОДЫ HEAD».'}</p></>}</div>
  const asksC = asks.length > 0 && <div className="card">{!week && <h3>Ждёт вашего решения</h3>}
      {asks.map((a, i) => <React.Fragment key={i}><div className={'qrow' + (a.red ? ' hot' : '')} onClick={() => a.list || ['crew', 'over', 'trial', 'kpsum', 'contracts', 'bills', 'fb', 'adv'].includes(a.act) ? setAskOpen(askOpen === (a.act || a.t) ? null : (a.act || a.t)) : go(a.k)}>
        <div className="qmain"><b>{a.t}</b><div className={'small ' + (a.hot ? 'why' : 'muted')}>{a.s}</div></div><span className="muted">{a.list || ['crew', 'over', 'trial', 'kpsum', 'contracts', 'bills', 'fb', 'adv'].includes(a.act) ? (askOpen === (a.act || a.t) ? '▴' : '▾') : '›'}</span>
      </div>
      {/* HEAD 28.11: «при нажатии открывалось то, что нужно» — список этих сделок, каждая открывается своей карточкой */}
      {a.act === 'objects' && askOpen === (a.act || a.t) && <div className="askact">
        <button className="mini" disabled={remind === 'busy'} onClick={() => { setRemind('busy')
          api('/head/remind-objects', { method: 'POST' }).then(r => { const who = r.people.map(x => `${x.name.split(' ')[0]} (${x.n})`).join(', '), lost = r.missed.reduce((n, m) => n + m.deals.length, 0)
            setRemind([who && 'Отправлено: ' + who, lost && `не дошло по ${lost} сделкам — МОП нет в приложении или в боте, напишите ему сами`].filter(Boolean).join(' · ') || 'Отправлять некому') },
          e => setRemind('Не отправилось: ' + e.message)) }}>{remind === 'busy' ? 'Отправляю…' : 'Напомнить МОП сейчас'}</button>
        <span className="small muted">{remind && remind !== 'busy' ? remind : 'Каждому МОП — его сделки с кнопками на карточки. В «Сегодня» у МОП они уже висят задачей.'}</span></div>}
      {a.act === 'bills' && askOpen === (a.act || a.t) && <div className="crewasks">{!billD ? <p className="small muted">Загрузка…</p> : billD.err ? <p className="small why">{billD.err}</p>
        : <Bills d={billD} dueOnly onPaid={() => window.dispatchEvent(new Event('artgame:pulse'))} />}
        <button className="ghost mini" onClick={() => go('fin:cash')}>Все постоянные оплаты ›</button></div>}
      {a.act === 'fb' && askOpen === (a.act || a.t) && <FeedbackInbox bare focus={fbFocus} items={fbList} reload={() => api('/head/pulse').then(x => setFb(x.feedback))} />}
      {a.act === 'adv' && askOpen === (a.act || a.t) && <div className="crewasks">{p.advances.map(x => <div key={x.id} className="crewask">
        <b>{x.name} · {money(x.amount)}</b>
        <p className="small muted">{new Date(x.created_at).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Almaty' })} · можно было {money(x.can_at_ask)}</p>
        {x.note && <p className="small said">«{x.note}»</p>}
        {x.status === 'asked' ? <div className="seg"><button className="mini" onClick={() => advDo(x, true)}>Одобрить</button><button className="ghost mini" onClick={() => advDo(x, false)}>Отказать</button></div>
          : <div className="seg"><span className="small okc">✓ одобрен{x.payer_notified_at ? ' · ушло на оплату' : ''}</span><button className="mini" onClick={() => go('fin:pay')}>Выплатить в ФОТ ›</button></div>}
      </div>)}</div>}
      {a.act === 'contracts' && askOpen === (a.act || a.t) && <div className="crewasks">{p.contracts.map(x => <div key={x.id} className="crewask contractask">
        <b className="link" onClick={() => go('deal:' + x.deal_id)}>№ {x.deal_id} · {x.name}</b>
        <p className="small muted">{x.by}{x.sent_at ? ' · ' + new Date(x.sent_at).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Almaty' }) : ''}</p>
        {x.said && <p className="small said">Условия: «{x.said}»</p>}
        {x.terms?.done?.length > 0 && <p className="small">Вписано: {x.terms.done.join(' · ')}</p>}
        <p className={'small ' + (x.gaps?.length ? 'why' : 'okc')}>{x.gaps?.length ? `Не заполнено: ${x.gaps.length} — ` + x.gaps.slice(0, 4).map(g => g.where).join(', ') + (x.gaps.length > 4 ? '…' : '') : '✓ пустых пунктов нет'}</p>
        {x.checks?.some(c => !c.ok) ? <p className="small why">🤖 Бот: {x.checks.filter(c => !c.ok).map(c => c.text).join('; ')}</p>
          : <p className="small okc">🤖 Бот проверил: сумма, НДС, ИП и реквизиты сходятся со сделкой</p>}
        {x.terms?.send_note && <p className="small">МОП отправил с замечаниями: «{x.terms.send_note}»</p>}
        <div className="seg"><button className="ghost mini" onClick={() => openContract(x.id).catch(e => alert(e.message))}>Открыть файл</button>
          <button className="mini" onClick={() => cDo(x, true)}>Утвердить</button><button className="ghost mini" onClick={() => cDo(x, false)}>Вернуть</button></div>
      </div>)}</div>}
      {a.act === 'kpsum' && askOpen === (a.act || a.t) && <div className="crewasks">{p.kp_sums.map(x => <div key={x.deal_id} className="crewask">
        <b className="link" onClick={() => go('deal:' + x.deal_id)}>№ {x.deal_id} · {(x.title || '').replace(/^\d+\s*·\s*/, '')}</b>
        <p className="small">{x.in_work ? <b className="why">уже в работе</b> : 'ещё продажа'} · в сделке 0 ₸ · {x.note}: <b>{money(x.total)}</b></p>
        <label className="small muted">Другая итоговая сумма (если договорились иначе)<input inputMode="numeric" placeholder={String(Math.round(x.total))}
          value={kpSum[x.deal_id] || ''} onChange={e => setKpSum({ ...kpSum, [x.deal_id]: e.target.value })} /></label>
        <div className="seg"><button className="mini" onClick={() => kpDo(x, 'write')}>{kpSum[x.deal_id] ? 'Записать свою сумму' : `Записать ${money(x.total)}`}</button>
          <button className="ghost mini" onClick={() => kpDo(x, 'skip')}>Не записывать</button></div>
      </div>)}</div>}
      {a.act === 'crew' && askOpen === (a.act || a.t) && <div className="crewasks">{p.crew_more.map(x => <div key={x.id} className="crewask">
        <b>№ {x.object_id} · {x.title.replace(/^\d+\s*·\s*/, '')}</b>
        <p className="small">{x.by} просит ещё <b>{x.n} чел.</b> Сейчас {x.used} из {x.limit ?? '—'}{x.shifts?.norm ? ` · смен ${String(x.shifts.done).replace('.', ',')} из ${String(x.shifts.norm).replace('.', ',')}` : ''}</p>
        <p className="small muted">Причина: {x.reason}</p>
        <div className="seg"><button className="mini" onClick={() => crewDecide(x, true)}>Одобрить</button><button className="ghost mini" onClick={() => crewDecide(x, false)}>Отказать</button></div>
      </div>)}</div>}
      {/* HEAD 01.12 «ответ куратора пришёл, а на Пульте нет»: оценка целиком и вход в решение */}
      {a.act === 'trial' && askOpen === (a.act || a.t) && <div className="crewasks">{p.hr.trial_done.map(x => <div key={x.id} className={'crewask trialask v-' + (x.noshow ? 'no' : x.verdict_code)}>
        <b>{x.name}</b>
        <p className="small">{x.day ? `Пробная ${new Date(x.day).toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })} · ` : ''}{x.noshow ? <b className="why">не пришёл</b> : <><span className="trstars">{'★'.repeat(x.stars || 0)}</span> <b>{x.verdict}</b></>}{x.by ? ` · оценил ${x.by}` : ''}</p>
        {x.next && <p className="small">Следующий выход: <b className={x.next_kind === 'none' ? 'why' : ''}>{x.next}</b></p>}
        {x.comment && !x.noshow && <p className="small muted trcomment">«{x.comment}»</p>}
        <div className="seg"><button className="mini" onClick={() => go('cand:' + x.id)}>{x.noshow ? 'Отказ или перенос' : 'Решить: гость, в команду или отказ'}</button></div>
      </div>)}<p className="small muted">Пробная оплачивается, только если примешь — начислится в ФОТ, когда человек войдёт в приложение.</p></div>}
      {a.act === 'over' && askOpen === (a.act || a.t) && <div className="crewasks">{p.shifts_over.map(x => <div key={x.id} className="crewask">
        <b>№ {x.id} · {(x.name || '').replace(/^\d+\s*·\s*/, '')}</b>
        <p className="small">По норме <b>{String(x.norm).replace('.', ',')}</b> смен, отработано <b>{String(x.done).replace('.', ',')}</b> ({String(x.hours).replace('.', ',')} ч, смена — {x.per} ч). Сверх нормы: <b>{String(x.over).replace('.', ',')}</b>.</p>
        <p className="small muted">{x.gips?.length ? 'Куратор ГИП: ' + x.gips.join(', ') : 'Куратор ГИП не назначен'}{x.asked_at ? ' · спросили ' + new Date(x.asked_at).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Almaty' }) : ''}</p>
        <div className="seg"><button className="mini" onClick={() => overDo(x, 'accept')}>Принять перерасход</button>
          {x.gips?.length > 0 && <button className="ghost mini" onClick={() => overDo(x, 'ask')}>{x.asked_at ? 'Спросить ещё раз' : 'Спросить куратора ГИП'}</button>}</div>
      </div>)}</div>}
      {a.list && askOpen === (a.act || a.t) && <div className="asklist">{a.list.map(x => <button key={x.id} className="ghost" onClick={() => go('deal:' + x.id)}>
        <span>№ {x.id}{x.title ? ' · ' + x.title.replace(/^\d+\s*·\s*/, '') : ''}</span><span className="muted">›</span></button>)}</div>}</React.Fragment>)}
      {curating && <p className="small muted">{curating}</p>}
    </div>
  const dmC = <div className="qrow card dmpulse" onClick={() => go('chat')}><div className="qmain"><b>📣 Написать команде</b>
      <div className="small muted">всем или по ролям — придёт в приложение и в бот; одному — только в приложение</div></div><span className="muted">›</span></div>
  const moneyC = <div className="card pulse-money"><div className="head"><h3>Деньги · {new Date().toLocaleDateString('ru-RU', { month: 'long' })}</h3>
      <span className="muted" role="button" onClick={() => go('fin')}>Финансы ›</span></div>
      {!fin ? <p className="small muted">Считаю…</p> : fin.err ? <p className="small muted">{fin.err}</p> : <>
        <div className="kpis">
          {[['revenue', 'Выручка с НДС', mln(fin.revenue?.gross), '', 'сдано в этом месяце'],
            ['profit', 'Прибыль до ИПН', mln(profit), profit < 0 ? 'neg' : 'pos', td ? 'на сегодня' : 'как посчитано'],
            ['cash_in', 'Пришло', mln(fin.cash?.in), '', fin.cash?.in_undated > 0 ? `без даты в сделке ${mln(fin.cash.in_undated)}` : 'оплаты клиентов'],
            ['lost', 'Упущенная выручка', kpi?.lost ? mln(kpi.lost.sum) : kpi?.bx_error ? '—' : '…', kpi?.lost?.sum ? 'neg' : '', kpi?.lost ? `проиграно: ${kpi.lost.count}` : ''],
            ['support', 'Ждут оплаты: саппорт', kpi ? mln(kpi.due_support) : '…', '', 'в понедельник'],
            ['expenses', 'Ждут оплаты: расходы', kpi ? mln(kpi.due_expenses) : '…', '', 'свои деньги, чеки'],
            ['debt', 'Долг клиентов', kpi?.debt ? mln(kpi.debt.sum) : kpi?.bx_error ? '—' : '…', '', kpi?.debt ? `по сданным: ${kpi.debt.count}` : ''],
            ['in_work', 'В работе', kpi?.in_work ? mln(kpi.in_work.sum) : kpi?.bx_error ? '—' : '…', '', kpi?.in_work ? `сделок на выполнении: ${kpi.in_work.count}` : '']]
            .map(([k, t, v, cls, sub]) => <div key={k} role="button" className={open === k ? 'on' : ''} onClick={() => toggle(k)}>
              <span>{t}</span><b className={cls}>{v}</b><small>{sub} {open === k ? '▴' : '›'}</small></div>)}
        </div>
        {open === 'profit' && <div className="profitwhy small">
          <div className="row"><span>Выручка без НДС</span><b>{mln(fin.revenue?.net)}</b></div>
          {[['payroll', 'ФОТ (смены, оклады, % МОП)'], ['fixed', 'Постоянные (аренда, подписки)'], ['variable', 'Переменные (реклама и пр.)'], ['project', 'Расходы проектов (чеки)'],
            ['stock', 'Закупки склада'], ['canvas', 'Мастерская холстов'], ['sales', 'Отдел продаж'], ['materials', 'Материалы (история)']]
            .filter(([k]) => fin.costs?.[k]).map(([k, t]) => <div key={k} className="row"><span>− {t}{k === 'payroll' && td ? ' на сегодня' : ''}</span>
              <b>{mln(k === 'payroll' && td ? td.payroll : fin.costs[k])}</b></div>)}
          <div className="row"><span>= Прибыль до ИПН</span><b>{mln(profit)}</b></div>
          {td ? <p className="muted">Месяц идёт: выручка — только сданные проекты. Оклады и доплаты до минимума — за {td.days} из {td.days_month} дн.,
            смены и чеки — по факту. ФОТ за весь месяц будет ≈ {mln(td.payroll_month)} (если смен больше не будет).</p>
            : <p className="muted">Выручка — сданные проекты, расходы — всё начисленное и одобренное.</p>}</div>}
        {open === 'lost' && kpi?.lost && <div className="profitwhy lostlist small">
          <b>Проиграно в этом месяце</b>
          {!kpi.lost.items?.length ? <p className="muted">Проигранных сделок нет.</p> : kpi.lost.items.map(x => <div key={x.id} className="row">
            <div><b>№{x.id} {x.title}</b><div className={x.reason ? '' : 'why'}>{x.reason || 'причина не указана'}</div>
              <div className="muted">{x.stage}{x.day ? ' · ' + new Date(x.day + 'T12:00').toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }) : ''}{x.by_deal ? ' · «Упущено» пусто, взята сумма сделки' : ''}</div></div>
            <b className="nowrap">{x.amount ? mln(x.amount) : '—'}</b></div>)}
          <p className="muted">Причина — из поля причины отказа в сделке. Тестовые сделки не считаются.</p></div>}
        {open && !['profit', 'lost'].includes(open) && <div className="profitwhy lostlist small">
          {!det[open] ? <p className="muted">Загрузка…</p> : det[open].err ? <p className="why">{det[open].err}</p> : <>
            {!det[open].items.length && <p className="muted">Пусто.</p>}
            {det[open].items.map((x, i) => <div key={i} className="row">
              <div><b>{x.title}</b>{x.sub && <div className={x.warn ? 'why' : 'muted'}>{x.sub}</div>}
                {x.lines?.map((l, j) => <div key={j} className="muted">{l.t} · {money(l.amount)}{l.receipt_url && <> · <a href={l.receipt_url} target="_blank" rel="noreferrer">чек</a></>}</div>)}</div>
              <b className="nowrap">{mln(x.amount)}</b></div>)}
            <p className="muted">{det[open].note}</p>
            {['support', 'expenses'].includes(open) && <button className="mini" onClick={() => go('fin')}>К выплате в понедельник ›</button>}</>}
        </div>}
        {kpi?.bx_error && <p className="small muted">Битрикс не ответил — упущено, долг и «в работе» появятся позже.</p>}
        {year?.months?.length > 1 && <><Spark values={year.months.map(m => m.net)} /><p className="small muted">Выручка без НДС по месяцам {year.year}</p></>}
      </>}
    </div>
  const todayC = <div className="card" id="pulse-today"><h3>Сегодня на объектах</h3>
      {!p.today.length ? <p className="small muted">Смен сегодня пока нет.</p> : p.today.map(s => <div key={s.id} className="row">
        <div><b>{s.full_name}</b> <span className="small muted">{s.role_title}</span>
          <div className="small muted">{s.object_title} · {ZONE[s.zone_code] || s.zone_code}</div></div>
        <span className="small">{tm(s.started_at)}{s.ended_at ? '–' + tm(s.ended_at) : ''}</span>
      </div>)}
      <p className="small muted">За 7 дней: смен {(+p.week.approved) + (+p.week.rejected)} проверено ({p.week.rejected} отклонено), работали {p.week.people} чел.</p>
    </div>
  const teamC = <div className="card"><div className="head"><h3>Команда · {active}</h3><button className="ghost mini" onClick={() => go('people')}>Команда</button></div>
      <div className="teamgrid">{p.team.filter(t => +t.active).map(t => <div key={t.code}><b>{t.active}</b><span className="small muted">{t.title}</span></div>)}</div>
      {!active && <p className="small muted">Ролей ещё никому не назначено.</p>}
    </div>
  // Продажи (HEAD 26.11): сколько у каждого МОП «дожать сегодня» по разбору переписки; внутри — сами подсказки. Нет файла за сегодня — блока нет.
  // 28.11 (HEAD «Почему по 5 и где кнопка отправить?»): подпись «дожать: N сделок, M лидов», все подсказки по важности
  // (сначала 5, дальше «ещё N»), сделка открывается в карточке, «Отправить менеджеру» — список в его бот.
  const plural = (n, a, b, c) => n % 10 === 1 && n % 100 !== 11 ? a : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20) ? b : c
  const dozhat = m => 'дожать: ' + [m.deals ? `${m.deals} ${plural(m.deals, 'сделку', 'сделки', 'сделок')}` : '',
    m.leads ? `${m.leads} ${plural(m.leads, 'лид', 'лида', 'лидов')}` : ''].filter(Boolean).join(', ')
  const sendHints = m => { setHsent(h => ({ ...h, [m.mop_id]: 'busy' }))
    api('/bx/hints/send', { method: 'POST', body: { mop_id: m.mop_id } })
      .then(r => r.sent ? `Отправлено в бот: ${r.name}, ${r.n}` : r.reason, e => e.message)
      .then(t => setHsent(h => ({ ...h, [m.mop_id]: t }))) }
  const salesC = hints?.by_mop?.length > 0 && <div className="card pulse-sales"><div className="head"><h3>Продажи · дожать сегодня</h3><button className="ghost mini" onClick={() => go('deals')}>Сделки</button></div>
      <p className="small muted">По разбору переписки утром. Это подсказки менеджерам, не оценки.</p>
      {hints.by_mop.map(m => { const first = m.first || 5, all = hall[m.mop_id], list = all ? m.items : m.items.slice(0, first)
        return <details key={m.mop_id} className="hintmop"><summary className="row"><b>{m.name}</b><span className="small muted">{dozhat(m)} ›</span></summary>
        {list.map(x => <div key={x.entity + x.id} className={'small hintrow' + (x.rank === 1 ? ' hot' : '')} role="button"
            onClick={() => go((x.entity === 'lead' ? 'lead:' : 'deal:') + x.id)}>
          <b>{x.entity === 'lead' ? (x.title || 'Лид ' + x.id) : `№ ${x.id} ${cleanTitle(x.title, x.id)}`}</b><div>{x.hint}</div></div>)}
        {m.items.length > first && <button className="ghost mini" onClick={() => setHall(h => ({ ...h, [m.mop_id]: !all }))}>{all ? 'Свернуть' : `ещё ${m.items.length - first}`}</button>}
        <div className="hintsend"><button className="mini" disabled={hsent[m.mop_id] === 'busy'} onClick={() => sendHints(m)}>
          {hsent[m.mop_id] === 'busy' ? 'Отправляю…' : 'Отправить менеджеру'}</button>
          {hsent[m.mop_id] && hsent[m.mop_id] !== 'busy' && <span className="small muted">{hsent[m.mop_id]}</span>}</div>
      </details> })}
    </div>
  // «Отдел продаж» (HEAD 28.11): свёрнутая рубрика сразу после «Ждёт вашего решения»
  const deskC = <><SalesDesk go={go} /><HeadXTasks /></>   // доп. задания (HEAD 05.12)
  // HEAD видит, кто ждёт; «Беру» — у МОП (HEAD 02.12 «только мопам»). HEAD 08.12 «это больше мопам нужно»: у HEAD — внизу Пульта одной свёрнутой строкой
  const hotC = <HotStrip canTake={false} fold onOpen={x => go((x.entity === 'lead' ? 'lead:' : 'deal:') + x.id)} />
  if (week) return asksC || <div className="card muted">Людей хватает, перерасхода нет.</div>
  if (wide) return <>{heroC}
    <div className="desk"><div className="deskmain">{asksC}{deskC}{moneyC}</div><div className="deskside">{spendC}{dmC}{salesC}{todayC}{teamC}{hotC}</div></div></>
  // HEAD 01.12: на телефоне сначала «Ждёт вашего решения», кнопки расходов — ниже; рубрика продаж — сразу после решений (HEAD 28.11)
  // HEAD 08.12: «Расходы» и «Написать команде» — кнопками в шапке, обращения — строкой в «Ждёт вашего решения»
  return <>{heroC}{(spendOn || spend) && spendC}{asksC}{deskC}{salesC}{moneyC}{todayC}{teamC}{hotC}
  </>
}

// Посмотреть приложение глазами человека или роли. Только просмотр; вход и выход пишутся в журнал HEAD.
export function startViewAs(target) {
  return api('/view-as/start', { method: 'POST', body: { target: String(target) }, noView: true })
    .then(() => { setViewAs(String(target)); location.reload() })
}
export async function stopViewAs() {
  const t = viewAs()
  if (t.startsWith('test:')) await flush().catch(() => {})   // тест: отправить своё неотправленное от тестового сотрудника
  setViewAs('')
  try { Object.keys(sessionStorage).filter(k => /^artgame\.(where|open)\./.test(k)).forEach(k => sessionStorage.removeItem(k)) } catch { /* */ }   // «Вернуться к себе» — снова Пульт (не восстанавливаем раздел, 04.12)
  return api('/view-as/stop', { method: 'POST', body: { target: t || '-' }, noView: true }).catch(() => {}).finally(() => location.reload())
}

export function ViewAsCard() {
  const [o, setO] = useState(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState('')
  useEffect(() => { api('/view-as/options', { noView: true }).then(setO, e => setErr(e.message)) }, [])
  const go = t => { setBusy(String(t)); startViewAs(t).catch(e => { setErr(e.message); setBusy('') }) }
  const people = (o?.people || []).filter(x => x.status !== 'blocked')
  return <div className="card viewas-card">
    <h3>Смотреть глазами сотрудника</h3>
    <p className="small muted">Приложение откроется так, как его видит человек: его меню, его сделки и смены. Только просмотр — ничего от его имени не отправится. Вход и выход — в вашем журнале.</p>
    {err && <p className="small why">{err}</p>}
    {!o ? <p className="small muted">Загрузка…</p> : <>
      {people.length ? people.map(x => <div key={x.id} className="row">
        <div><b>{x.full_name}</b> <span className="small muted">{x.role_title || (x.status === 'pending' ? 'ждёт роли' : '—')}</span></div>
        <button className="ghost mini" disabled={!!busy} onClick={() => go(x.id)}>{busy === String(x.id) ? 'Открываю…' : 'Смотреть'}</button>
      </div>) : <p className="small muted">В приложении пока никого, кроме вас.</p>}
      <p className="small muted" style={{ marginTop: 14 }}>Или роль целиком — меню и разделы роли на ваших данных (если человека ещё нет):</p>
      <div className="chips">{o.roles.map(r => <button key={r.code} className="ghost" disabled={!!busy} onClick={() => go('role:' + r.code)}>{r.title}</button>)}</div>
      {o.test && <div className="testas">
        <h3>Пройти как сотрудник · тест</h3>
        <p className="small muted">Здесь можно действовать: начать и закончить смену, загрузить фото, отправить расход. Всё идёт по-настоящему — в базу, на Диск в папку сделки, на проверку — от тестового сотрудника «Тест · роль». Только на test.</p>
        <div className="chips">{o.roles.map(r => <button key={r.code} disabled={!!busy} onClick={() => go('test:' + r.code)}>{r.title}</button>)}</div>
        <button className="ghost mini" disabled={!!busy} onClick={() => confirm('Удалить всех «Тест · …» и всё, что они сделали: смены, фото, расходы, записи журнала?') &&
          api('/view-as/purge', { method: 'POST', noView: true }).then(r => setErr(r.people ? `Удалено тестовых сотрудников: ${r.people} — со всеми сменами и расходами.` : 'Тестовых данных нет.'), e => setErr(e.message))}>
          Стереть тестовые данные</button>
        <p className="small muted">После теста нажмите — «Тест · …» исчезнет отовсюду: проверка, проекты, журнал, финансы.</p>
      </div>}
    </>}
  </div>
}

// Полоса сверху на всех экранах, пока HEAD смотрит чужими глазами: кто, что это только просмотр, выход одним нажатием.
export function ViewAsBar({ me, ROLE = {} }) {
  const v = me?._view_as
  const [msg, setMsg] = useState('')
  useEffect(() => {
    document.body.classList.toggle('viewas', !!v)
    const on = e => { setMsg(e.detail); setTimeout(() => setMsg(''), 3500) }
    window.addEventListener('artgame:ro', on)
    return () => window.removeEventListener('artgame:ro', on)
  }, [v])
  if (!v) return null
  return <div className="viewas-bar" role="status">
    <div className="vtext"><span className="eye">{v.kind === 'test' ? '🧪' : '👁'}</span><span>{v.kind === 'test' ? 'Тест: вы работаете как ' : 'Вы смотрите как '}<b>{me.full_name}</b>{v.kind === 'person' && me.role_code ? ` · ${ROLE[me.role_code] || me.role_code}` : ''}{v.note ? ` · ${v.note}` : ''}
      <i>{msg || (v.kind === 'test' ? 'всё сохраняется по-настоящему' : 'только просмотр')}</i></span></div>
    <button onClick={stopViewAs}>Вернуться к себе</button>
  </div>
}
