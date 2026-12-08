import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { startViewAs } from './head.jsx'
import { DossierBtn } from './dossier.jsx'

const MKT_JOB = { lead: 'руководитель отдела', smm: 'контент и публикации', stories: 'сторис и баннеры', target: 'таргет', video: 'съёмка' }
const ROLE_ZONE = { support: 'mural', artist: 'mural', artist_pro: 'mural', lead_artist: 'mural', print_operator: 'print', print_master: 'print',
  mop: 'sales', mop_vip: 'sales', lead_designer: 'design', designer_asst: 'design', marketer: 'marketing' }
const DZ_ROLES = new Set(['lead_designer', 'designer_asst'])
// Связь с пользователем Битрикса: МОП — свои сделки, дизайнеры — единицы по сделкам, где они «Ответственный дизайнер».
const BX_ROLES = new Set(['mop', 'mop_vip', 'head', ...DZ_ROLES])   // head — Алина ведёт сделки (HEAD 01.12)

// Только HEAD: назначить роль и зоны, закрыть вход ушедшему (история остаётся).
export function People({ ROLE, ZONE, openViewAs, rulesOf }) {
  const [list, setList] = useState(null)
  const [bx, setBx] = useState(null)
  const [err, setErr] = useState('')
  const [opened, setOpened] = useState(new Set())
  const [depts, setDepts] = useState(new Set())
  const load = () => api('/people').then(setList, () => setList([]))
  useEffect(() => { load(); api('/bx/users').then(setBx, () => setBx([])) }, [])
  if (!list) return <div className="card muted">Загрузка…</div>
  const save = (id, body) => api(`/people/${id}`, { method: 'POST', body }).then(load, e => setErr(e.message))
  // Роль без зоны не пускает в «Смену»: при первой роли сразу ставим её зону, HEAD может поменять кнопками ниже.
  const setRole = (p, role) => (setOpened(o => new Set([...o, p.id])), save(p.id, { role_code: role, ...(p.zones.length || !ROLE_ZONE[role] ? {} : { zones: [ROLE_ZONE[role]] }) }))
  // Плашки отделов (HEAD 11.11): «ждут роли» сверху, потом отделы, внизу — у кого вход закрыт.
  const groups = DEPTS.map(([t, roles]) => [t, list.filter(p => p.status !== 'blocked' && p.status !== 'pending' && roles.includes(p.role_code || ''))])
  const known = new Set(DEPTS.flatMap(([, r]) => r))
  const other = list.filter(p => p.status === 'active' && !known.has(p.role_code || ''))
  const all = [['Ждут роли', list.filter(p => p.status === 'pending')], ...groups, ['Без отдела', other], ['Вход закрыт', list.filter(p => p.status === 'blocked')]]
  // кто раскрыт — помним здесь: после смены роли человек переезжает в другой отдел и остаётся раскрытым
  const isOpen = p => opened.has(p.id) || (p.status === 'pending' && !opened.has(-p.id))
  const flip = p => setOpened(o => { const n = new Set(o); if (isOpen(p)) { n.delete(p.id); n.add(-p.id) } else { n.add(p.id); n.delete(-p.id) } return n })
  const one = p => <PersonRow key={p.id} p={p} open={isOpen(p)} flip={() => flip(p)} ROLE={ROLE} ZONE={ZONE} bx={bx} save={save} setRole={setRole} rulesOf={rulesOf} />
  const dOpen = (t, l) => depts.has(t) || l.some(isOpen)
  const dFlip = (t, l) => { if (dOpen(t, l)) { setDepts(d => { const n = new Set(d); n.delete(t); return n }); setOpened(o => { const n = new Set(o); l.forEach(p => { n.delete(p.id); n.add(-p.id) }); return n }) }
    else setDepts(d => new Set([...d, t])) }
  return <><div className="card"><h2>Команда · {list.filter(p => p.status === 'active').length}</h2>{err && <p className="muted">{err}</p>}
    {openViewAs && <p className="small"><a className="seeas" onClick={openViewAs}>Посмотреть приложение глазами роли →</a></p>}</div>
    {all.filter(([, l]) => l.length).map(([t, l]) => <Dept key={t} title={t} list={l} open={dOpen(t, l)} flip={() => dFlip(t, l)} warn={t === 'Ждут роли'} closed={t === 'Вход закрыт'} ROLE={ROLE}>{l.map(one)}</Dept>)}
  </>
}

// HEAD 08.12: Саппорты — отдельным блоком, не вместе с художниками
const DEPTS = [['HEAD', ['head']], ['Роспись', ['lead_artist', 'artist_pro', 'artist']], ['Саппорты', ['support']], ['Печать', ['print_master', 'print_operator']],
  ['Дизайн', ['lead_designer', 'designer_asst']], ['Продажи', ['mop_vip', 'mop']], ['Маркетинг', ['marketer']], ['Плотники', ['carpenter']]]
const RANK = Object.fromEntries(DEPTS.flatMap(([, r]) => r).map((r, i) => [r, i]))

function Dept({ title, list, open, flip, warn, closed, children }) {
  const names = [...list].sort((a, b) => (RANK[a.role_code] ?? 99) - (RANK[b.role_code] ?? 99))
  return <div className={'card dept' + (closed ? ' closed' : '')}>
    <div className="head" onClick={flip}><div><h3>{title} <span className={warn ? 'tag st-rejected' : 'tag'}>{list.length}</span></h3>
      {!open && <p className="small muted">{names.map(p => p.full_name.split(' ')[0] + (p.guest_until ? ' (гость)' : p.newbie ? ' (новичок)' : '')).join(', ')}</p>}</div>
      <span className="muted">{open ? '▴' : '▾'}</span></div>
    {open && [...children].sort((a, b) => (RANK[a.props.p.role_code] ?? 99) - (RANK[b.props.p.role_code] ?? 99))}
  </div>
}

// HEAD 27.11: имена — «Имя Фамилия» и никнейм. HEAD правит сам, не дожидаясь, пока человек перезаполнит анкету.
function NameEdit({ p, save }) {
  const init = { first_name: p.first_name || '', last_name: p.last_name || '', nickname: p.nickname || '' }
  const [v, set] = useState(init)
  const f = k => ({ value: v[k], onChange: e => set({ ...v, [k]: e.target.value }) })
  const changed = Object.keys(init).some(k => v[k].trim() !== init[k])
  const ok = v.first_name.trim().length >= 2 && v.last_name.trim().length >= 2
  return <div className="nameedit">
    <div className="pair"><input {...f('first_name')} placeholder="Имя" aria-label="Имя" /><input {...f('last_name')} placeholder="Фамилия" aria-label="Фамилия" /></div>
    <div className="pair"><input {...f('nickname')} placeholder="Никнейм (если есть)" aria-label="Никнейм" maxLength={30} />
      <button className="mini" disabled={!changed || !ok} onClick={() => save(p.id, { first_name: v.first_name, last_name: v.last_name, nickname: v.nickname })}>Сохранить имя</button></div>
    {p.name_issue && <p className="small why">Сейчас показывается «{p.full_name}»: {p.name_issue}. Впишите имя и фамилию по-русски.</p>}
  </div>
}

function OnboardAsk({ p }) {
  const [msg, setMsg] = useState('')
  const ask = () => { setMsg('Отправляю…'); api(`/onboard/send/${p.id}`, { method: 'POST', body: {} }).then(r => setMsg(r.sent ? 'Отправлено в бот ✓' : 'Запрошено ✓ · бот ему не написал: нет Telegram, скажите открыть приложение'), e => setMsg(e.message)) }
  return <div className="seg"><button className="ghost mini" onClick={ask}>📜 Попросить принять соглашение о неразглашении и ИС</button>{msg && <span className="small muted"> {msg}</span>}</div>
}

function PersonRow({ p, open, flip, ROLE, ZONE, bx, save, setRole, rulesOf }) {
  const [rules, setRules] = useState(false)
  return <div className="person">
    <div className="prow" onClick={flip}><div><b>{p.full_name}</b>{p.nickname && <span className="nick"> · {p.nickname}</span>} {p.status === 'pending' && <span className="tag st-rejected">ждёт роли</span>}
      {/* HEAD 03.12: в «Команде» видно гостей и новичков */}
      {p.guest_until && <span className="tag hrwarn">гость до {p.guest_until.slice(8, 10)}.{p.guest_until.slice(5, 7)}</span>}
      {!p.guest_until && p.newbie && <span className="tag okt">новичок</span>}
      {p.onboard_left > 0 && <span className="tag st-rejected">не прошёл ознакомление</span>}
      <div className="small muted">{[p.acting_role ? `${ROLE[p.role_code] || '—'} · и.о. ${ROLE[p.acting_role]}` : (ROLE[p.role_code] || 'роль не назначена') + (p.role_code === 'marketer' && MKT_JOB[p.mkt_job] ? ` · ${MKT_JOB[p.mkt_job]}` : ''),
        (p.extra_roles || [])[0] && `+ ${ROLE[p.extra_roles[0]]}`, p.city].filter(Boolean).join(' · ')}{!p.profile_at && <span className="why"> · анкета не заполнена</span>}{p.name_issue && <span className="why"> · имя: {p.name_issue}</span>}</div></div>
      <span className="muted">{open ? '▴' : '›'}</span></div>
    {open && <div className="pedit">
      <NameEdit key={`${p.full_name}|${p.nickname || ""}`} p={p} save={save} />
      {p.role_code !== 'head' && <div><DossierBtn q={{ person: p.id }} label="Досье: анкета, смены, оценки" /></div>}
      {/* HEAD 05.12: «зашёл к Глебу и не увидел правила» — правила игры и оплата каждой роли человека прямо здесь */}
      {rulesOf && p.role_code && p.role_code !== 'head' && <div><button className="ghost mini" onClick={() => setRules(!rules)}>{rules ? 'Скрыть правила игры' : 'Правила игры и оплата'}</button></div>}
      {rules && <div className="dutybody">{[...new Set([p.acting_role, p.role_code, ...(p.extra_roles || [])].filter(Boolean))]
        .map(r => <React.Fragment key={r}>{rulesOf(r, p.id) || <p className="small muted">Для роли «{ROLE[r] || r}» правил игры ещё нет.</p>}</React.Fragment>)}</div>}

      <div>{p.tg_username && <span className="muted small">@{p.tg_username} </span>}
        {p.profile_at ? <div className="small muted">{[[p.last_name, p.first_name, p.middle_name].filter(Boolean).join(' '),
          p.birth_date && new Date(p.birth_date).toLocaleDateString('ru-RU'), p.phone, p.city, p.clothes_size && `размер ${p.clothes_size}`,
          p.emergency_phone && `экстренно: ${[p.emergency_name, p.emergency_phone].filter(Boolean).join(' ')}`].filter(Boolean).join(' · ')}</div>
          : <div className="small why">анкета не заполнена — заполнит при следующем входе</div>}</div>
      <select disabled={p.role_code === 'head'} value={p.role_code || ''} onChange={e => setRole(p, e.target.value)}>
        <option value="" disabled>— роль —</option>
        {Object.entries(ROLE).map(([k, t]) => <option key={k} value={k}>{t}</option>)}
      </select>
      {p.role_code && p.role_code !== 'head' && <label className="small muted">Вторая роль <span>· напр. оператор печати + саппорт: сам переключает «Я сейчас», смена — по ставке своей роли</span>
        <select value={(p.extra_roles || [])[0] || ''} onChange={e => { const r = e.target.value
          save(p.id, { extra_roles: r ? [r] : [], ...(r && ROLE_ZONE[r] && !p.zones.includes(ROLE_ZONE[r]) ? { zones: [...p.zones, ROLE_ZONE[r]] } : {}) }) }}>
          <option value="">— нет —</option>
          {Object.entries(ROLE).filter(([k]) => k !== 'head' && k !== p.role_code).map(([k, t]) => <option key={k} value={k}>{t}</option>)}
        </select></label>}
      {p.role_code === 'marketer' && <label className="small muted">Задача в отделе маркетинга <span>· руководитель видит всё, утверждаете публикации вы с Алиной; остальные видят только своё</span>
        <select value={p.mkt_job || ''} onChange={e => save(p.id, { mkt_job: e.target.value })}>
          <option value="">Руководитель — видит всё</option>{p.mkt_job === 'lead' && <option value="lead">Руководитель с первой проверкой (старое)</option>}<option value="smm">Контент и публикации</option>
          <option value="stories">Сторис и баннеры</option><option value="target">Таргет</option><option value="video">Съёмка</option>
        </select></label>}
      {/* HEAD 07.12: пришёл по общей ссылке (HANTSO) — соглашение о неразглашении и ИС не запрошено; одна кнопка */}
      {/* HEAD 07.12: кнопка видна и когда ознакомление уже запрошено, но не пройдено — тогда она шлёт человеку напоминание в бот */}
      {p.role_code && p.role_code !== 'head' && (!p.onboard_from || p.onboard_left > 0) && <OnboardAsk p={p} />}
      {p.role_code && p.role_code !== 'head' && <label className="small muted check"><input type="checkbox" checked={!!p.reels} onChange={e => save(p.id, { reels: e.target.checked })} /> Оплачиваемые рилс <span>· «Продакшн», рилс после вашего утверждения — в оплату по «Значениям»</span></label>}
      {p.role_code && p.role_code !== 'head' && <label className="small muted check"><input type="checkbox" checked={!!p.extra_tasks} onChange={e => save(p.id, { extra_tasks: e.target.checked })} /> Доп. задания от HEAD <span>· сам предлагает задачу, ты ставишь сумму, после «Принять» — в зарплату (HEAD 05.12)</span></label>}
      {p.role_code && p.role_code !== 'head' && <label className="small muted check"><input type="checkbox" checked={!!p.pays} onChange={e => save(p.id, { pays: e.target.checked })} /> Вносит оплаты клиентов <span>· вкладка «Оплаты»: любая сделка по номеру или названию, с фото чека; вы сверяете в «Проверке»</span></label>}
      {p.role_code && !['lead_artist', 'artist_pro', 'print_master'].includes(p.role_code) && <label className="small muted check"><input type="checkbox" checked={!!p.can_gip} onChange={e => save(p.id, { can_gip: e.target.checked })} /> Может быть куратором ГИП <span>· появится в списке «ГИП проекта» и «В производство»; на своём объекте — «Мои объекты», оценка смен, продакшн</span></label>}
      {p.role_code && p.role_code !== 'head' && <label className="small muted">Исполняет обязанности (и.о.) <span>· права и меню этой роли, ставка — прежняя до дня повышения</span>
        <select value={p.acting_role || ''} onChange={e => save(p.id, { acting_role: e.target.value })}>
          <option value="">— нет —</option>
          {Object.entries(ROLE).filter(([k]) => k !== 'head' && k !== p.role_code).map(([k, t]) => <option key={k} value={k}>{t}</option>)}
        </select></label>}
      {p.acting_role && <div className="acting-edit">
        <label className="small muted">День повышения <input type="date" defaultValue={p.acting_promo || ''} onBlur={e => e.target.value && e.target.value !== p.acting_promo && save(p.id, { acting_promo: e.target.value })} /></label>
        <label className="small muted">Что сказать человеку <input defaultValue={p.acting_note || ''} placeholder="15 декабря — день рождения команды" onBlur={e => e.target.value !== (p.acting_note || '') && save(p.id, { acting_note: e.target.value })} /></label>
        <p className="small muted">В день повышения поставь роль выше — «и.о.» снимется само, ставка станет новой.</p></div>}
      <div className="zones">{Object.entries(ZONE).map(([z, t]) => {
        const on = p.zones.includes(z)
        return <button key={z} className={on ? '' : 'ghost'} onClick={() => save(p.id, { zones: on ? p.zones.filter(x => x !== z) : [...p.zones, z] })}>{t}</button>
      })}</div>
      {BX_ROLES.has(p.role_code) && <label className="small muted">В Битриксе ({DZ_ROLES.has(p.role_code) ? 'по нему видит свои задачи в «Дизайне» и единицы' : 'его сделки увидит в «Сделках»'})
        <select value={p.bitrix_user_id || 0} onChange={e => save(p.id, { bitrix_user_id: +e.target.value })}>
          <option value={0}>— не связан —</option>
          {(bx || []).map(u => <option key={u.id} value={u.id}>{u.name}{u.position ? ` · ${u.position}` : ''}</option>)}
        </select></label>}
      {(p.role_code === 'print_operator' || (p.extra_roles || []).includes('print_operator')) && <label className="small muted">Сдал экзамен оператора <span>· с этого дня принтерные смены — по ставке после экзамена из «Значений»; саппортом — по-прежнему</span>
        <div className="pair"><input type="date" defaultValue={p.print_exam_on || ''} onBlur={e => e.target.value && e.target.value !== p.print_exam_on && save(p.id, { print_exam_on: e.target.value })} />
          {p.print_exam_on && <button className="ghost mini" onClick={() => confirm('Снять отметку экзамена?') && save(p.id, { no_print_exam: true })}>Снять</button>}</div></label>}
      {p.role_code && p.role_code !== 'head' && <label className="small muted">Личная ставка в час, ₸ <span>· если есть — каждая смена = часы × ставка (+ ночные), ставка смены роли не действует; пусто — по «Значениям»</span>
        <input type="number" inputMode="numeric" min="0" defaultValue={p.hour_rate ? +p.hour_rate : ''} placeholder="по ставкам роли"
          onBlur={e => (+e.target.value || 0) !== (+p.hour_rate || 0) && save(p.id, { hour_rate: +e.target.value || 0 })} /></label>}
      <label className="small muted">Город сотрудника <span>· объект в другом городе — командировка: дорога как смена и командировочные</span>
        <input defaultValue={p.city || ''} placeholder="Астана" onBlur={e => e.target.value.trim() !== (p.city || '') && save(p.id, { city: e.target.value })} /></label>
      <IssuedEdit person={p} />
      {p.role_code !== 'head' && p.status !== 'blocked' && <a className="seeas" onClick={() => startViewAs(p.id)}>смотреть как {p.full_name.split(' ')[0]}</a>}
      {p.role_code !== 'head' && (p.status === 'blocked'
        ? <a onClick={() => save(p.id, { status: 'active' })}>открыть вход</a>
        : p.status === 'active' && <a onClick={() => confirm(`Закрыть вход: ${p.full_name}?`) && save(p.id, { status: 'blocked' })}>закрыть вход</a>)}
    </div>}
  </div>
}

// «Выдано и допуски» (HEAD 08.11): что у человека на руках. HEAD выдаёт, человек в «Кабинете» жмёт «Получил».
export const ITEM_KINDS = [['key', 'Ключи'], ['clothes', 'Одежда'], ['tool', 'Инструмент'], ['access', 'Доступы'], ['permit', 'Допуски'], ['other', 'Другое']]
const IST = { issued: 'на руках', returned: 'вернул', lost: 'утеряно' }
export function IssuedEdit({ person, onlyPermit }) {
  const [open, setOpen] = useState(false)
  const [l, setL] = useState(null)
  const [v, set] = useState({ kind: onlyPermit ? 'permit' : 'key', title: '', qty: 1, note: '' })
  const [err, setErr] = useState('')
  const load = () => api(`/people/${person.id}/items`).then(r => setL(r.items), e => setErr(e.message))
  useEffect(() => { if (open) load() }, [open])
  const add = () => api(`/people/${person.id}/items`, { method: 'POST', body: { ...v, qty: +v.qty || 1, note: v.note || null } })
    .then(() => { set({ ...v, title: '', note: '' }); load() }, e => setErr(e.message))
  const close = (it, status) => confirm(status === 'lost' ? `Отметить «${it.title}» утерянным?` : `«${it.title}» вернули?`) &&
    api(`/items/${it.id}/close`, { method: 'POST', body: { status } }).then(load, e => setErr(e.message))
  const kinds = onlyPermit ? ITEM_KINDS.filter(k => k[0] === 'permit') : ITEM_KINDS
  return <div className="issued">
    <a onClick={() => setOpen(!open)}>{open ? '▴' : '▾'} Выдано и допуски</a>
    {open && <div className="issued-box">
      {err && <p className="small why">{err}</p>}
      {!l ? <p className="small muted">Загрузка…</p> : !l.length ? <p className="small muted">Пока ничего не выдано.</p> :
        l.map(it => <div key={it.id} className={'row it-' + it.status}><div><b>{it.title}</b>{it.qty > 1 ? ` × ${it.qty}` : ''}
          <div className="small muted">{(ITEM_KINDS.find(k => k[0] === it.kind) || [, ''])[1]} · {IST[it.status]}{it.ack_at ? ' · получил ✓' : it.status === 'issued' ? ' · ещё не подтвердил' : ''}{it.note ? ` · ${it.note}` : ''}</div></div>
          {it.status === 'issued' && <span className="acts"><a onClick={() => close(it, 'returned')}>вернул</a> <a onClick={() => close(it, 'lost')}>утеряно</a></span>}</div>)}
      <div className="chips">{kinds.map(([k, t]) => <button key={k} className={v.kind === k ? 'on' : ''} onClick={() => set({ ...v, kind: k })}>{t}</button>)}</div>
      <input placeholder={v.kind === 'permit' ? 'К чему допуск: вышка, аэрограф, принтер…' : v.kind === 'access' ? 'Доступ к чему (без паролей)' : 'Что выдали'} value={v.title} onChange={e => set({ ...v, title: e.target.value })} />
      <div className="seg"><input type="number" min="1" value={v.qty} onChange={e => set({ ...v, qty: e.target.value })} style={{ maxWidth: 90 }} />
        <input placeholder="Примечание" value={v.note} onChange={e => set({ ...v, note: e.target.value })} /></div>
      <button className="mini" disabled={v.title.trim().length < 2} onClick={add}>Выдать</button>
    </div>}
  </div>
}

// В «Кабинете» человека: что у него на руках и допуски; «Получил» — подтверждение.
export function MyIssued() {
  const [l, setL] = useState(null)
  const load = () => api('/items/my').then(r => setL(r.items), () => setL([]))
  useEffect(() => { load() }, [])
  if (!l) return null
  const on = l.filter(x => x.status === 'issued')
  const permits = on.filter(x => x.kind === 'permit'), things = on.filter(x => x.kind !== 'permit')
  const ack = it => api(`/items/${it.id}/ack`, { method: 'POST' }).then(load)
  const Row = it => <div key={it.id} className="row"><div><b>{it.title}</b>{it.qty > 1 ? ` × ${it.qty}` : ''}
    <div className="small muted">{(ITEM_KINDS.find(k => k[0] === it.kind) || [, ''])[1]} · выдал {it.issued_by_name} {new Date(it.issued_at).toLocaleDateString('ru-RU')}{it.note ? ` · ${it.note}` : ''}</div></div>
    {it.ack_at ? <span className="tag st-approved">✓</span> : <button className="mini" onClick={() => ack(it)}>Получил</button>}</div>
  return <div className="card issued-my">
    <h2>Выдано мне</h2>
    {things.length ? things.map(Row) : <p className="small muted">Ключи, одежда, инструмент, доступы — когда выдадут, появятся здесь.</p>}
    <h3 style={{ marginTop: 14 }}>Допуски</h3>
    {permits.length ? permits.map(Row) : <p className="small muted">Допуск к оборудованию даёт Главный художник, Художник-Про или Мастер печати после ТБ.</p>}
    <p className="small muted">За выданное отвечаешь ты: вернуть при уходе, потерю — сразу сообщить.</p>
  </div>
}
