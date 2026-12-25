import React, { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import { CityPicker, Sheet } from './ui.jsx'
import { shrink } from './work.jsx'

// HEAD 25.11 «давай делаем»: МОП вводит всё в приложении, в Битриксе у него остаётся только переписка с клиентом.
// Здесь: заявка по звонку, клиент и реквизиты сделки, подписанный договор.

// ---------- заявка по звонку ----------
export function NewLeadSheet({ onClose, onDone }) {
  const [dict, setDict] = useState(null)
  const [f, setF] = useState({ name: '', phone: '', city: '', service: '', source: 'CALL', note: '' })
  const [dups, setDups] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { api('/bx/leads-new/dict').then(setDict, e => setErr(e.message)) }, [])
  const digits = f.phone.replace(/\D/g, '').length
  const ok = f.name.trim() && digits >= 10
  const send = force => {
    setBusy(true); setErr('')
    api('/bx/leads-new', { method: 'POST', body: { ...f, city: f.city || null, service: f.service || null, force } })
      .then(r => onDone(r.lead), e => { if (e.status === 409 && e.detail?.dups) setDups(e.detail.dups); else setErr(e.message) })
      .finally(() => setBusy(false))
  }
  return <Sheet title="Заявка по звонку" onClose={onClose}>
    {!dict ? <p className="muted small">{err || 'Загрузка…'}</p> : dups ? <div className="dealedit">
      <p className="small why">Этот номер уже есть в Битриксе:</p>
      {dups.map(x => <div key={x.kind + x.id} className="row"><span>{x.kind === 'lead' ? 'Лид' : 'Контакт'} № {x.id} · {x.name || 'без имени'}</span>
        <span className="small muted">{x.manager}</span></div>)}
      <p className="small muted">Если это тот же клиент — откройте его лид в «Лидах». Новый лид — только если это другой запрос.</p>
      <div className="dealbtns"><button className="mini" disabled={busy} onClick={() => send(true)}>{busy ? 'Завожу…' : 'Всё равно завести'}</button>
        <button className="ghost mini" onClick={() => setDups(null)}>Назад</button></div>
    </div> : <div className="dealedit newlead">
      <label><span>Имя клиента</span><input value={f.name} onChange={e => setF({ ...f, name: e.target.value })} placeholder="Как обращаться" /></label>
      <label><span>Телефон</span><input value={f.phone} type="tel" inputMode="tel" onChange={e => setF({ ...f, phone: e.target.value })} placeholder="+7 7__ ___ __ __" /></label>
      <span className="cplabel">Откуда клиент</span>
      <div className="chips">{dict.sources.map(s => <button key={s.id} className={f.source === s.id ? 'on' : ''} onClick={() => setF({ ...f, source: s.id })}>{s.name}</button>)}</div>
      <CityPicker cities={dict.cities} value={f.city} onPick={id => setF({ ...f, city: id })} label="Город (если знаете)" />
      {!!dict.services.length && <label><span>Услуга</span><select value={f.service} onChange={e => setF({ ...f, service: e.target.value })}>
        <option value="">— пока не знаю —</option>{dict.services.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>}
      <label><span>Что хочет клиент</span><textarea rows={3} value={f.note} onChange={e => setF({ ...f, note: e.target.value })} placeholder="Помещение, площадь, сроки — что сказал по телефону" /></label>
      {err && <p className="small why">{err}</p>}
      <button disabled={busy || !ok} onClick={() => send(false)}>{busy ? 'Завожу…' : 'Завести заявку'}</button>
      <p className="small muted">Лид появится в Битриксе на вас, со звонком в источнике. Дальше — как обычно: квалификация и «В сделку».</p>
    </div>}
  </Sheet>
}

// ---------- сделка сразу, без лида (HEAD 30.11) ----------
// Одна форма: клиент + то, что нужно для «В сделку». Лид в Битриксе сервер заводит сам, за кадром — статистика лидов цела.
export function NewDealSheet({ onClose, onDone }) {
  const [dict, setDict] = useState(null)
  const [f, setF] = useState({ name: '', phone: '', source: 'CALL', city: '', object: '', service: '', area: '', address: '', sum: '', note: '', manager: '' })
  const [mops, setMops] = useState([])          // МОП сделки (HEAD 30.11): сразу при создании, по умолчанию — кто создаёт
  const [given, setGiven] = useState(null)      // сделку отдали другому МОП — у себя она не откроется
  const [dups, setDups] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { Promise.all([api('/bx/leads-new/dict'), api('/bx/dict')]).then(([a, b]) => setDict({ sources: a.sources, cities: a.cities, services: b.services }), e => setErr(e.message))
    api('/bx/managers').then(setMops, () => {}) }, [])
  const set = (k, v) => setF({ ...f, [k]: v })
  const miss = [!f.name.trim() && 'имя клиента', f.phone.replace(/\D/g, '').length < 10 && 'телефон', !f.city && 'город', !f.object.trim() && 'объект', !f.service && 'услуга'].filter(Boolean)
  const send = force => {
    setBusy(true); setErr('')
    api('/bx/deals-new', { method: 'POST', body: { ...f, area: +f.area || null, sum: +f.sum || null, address: f.address.trim() || null, manager: +f.manager || null, force } })
      .then(r => r.mine === false ? setGiven(r) : onDone(r.deal), e => { if (e.status === 409 && e.detail?.dups) setDups(e.detail.dups); else { setDups(null); setErr(e.message) } })
      .finally(() => setBusy(false))
  }
  const hasContact = dups?.some(x => x.kind === 'contact')
  return <Sheet title="Новая сделка" onClose={onClose}>
    {given ? <div className="dealedit"><p className="ok">Сделка № {given.deal} создана, МОП — {given.manager}.</p>
      <p className="small muted">Она теперь в его «Сделках», у вас в списке её не будет.</p><button onClick={onClose}>Готово</button></div> :
    !dict ? <p className="muted small">{err || 'Загрузка…'}</p> : dups ? <div className="dealedit">
      <p className="small why">Этот номер уже есть в Битриксе:</p>
      {dups.map(x => <div key={x.kind + x.id} className="row"><span>{x.kind === 'lead' ? 'Лид' : 'Клиент'} № {x.id} · {x.name || 'без имени'}</span>
        <span className="small muted">{x.manager}</span></div>)}
      <p className="small muted">{dups.some(x => x.kind === 'lead') ? 'Если это тот же запрос — закройте окно и откройте его лид в «Лидах». ' : ''}
        {hasContact ? 'Новая сделка привяжется к этому клиенту — второй раз он не заведётся.' : 'Новая сделка — только если это другой запрос.'}</p>
      <div className="dealbtns"><button className="mini" disabled={busy} onClick={() => send(true)}>{busy ? 'Создаю сделку…' : 'Всё равно создать сделку'}</button>
        <button className="ghost mini" onClick={() => setDups(null)}>Назад</button></div>
    </div> : <div className="dealedit newlead newdeal">
      <label><span>Имя клиента</span><input value={f.name} onChange={e => set('name', e.target.value)} placeholder="Как обращаться" /></label>
      <label><span>Телефон</span><input value={f.phone} type="tel" inputMode="tel" onChange={e => set('phone', e.target.value)} placeholder="+7 7__ ___ __ __" /></label>
      <span className="cplabel">Откуда клиент</span>
      <div className="chips">{dict.sources.map(s => <button key={s.id} className={f.source === s.id ? 'on' : ''} onClick={() => set('source', s.id)}>{s.name}</button>)}</div>
      <label><span>Объект</span><input value={f.object} onChange={e => set('object', e.target.value)} placeholder="Что за место: «Школа №12», «Кофейня Daily»" /></label>
      <CityPicker cities={dict.cities} value={f.city} onPick={id => set('city', id)} />
      <label><span>Услуга</span><select value={f.service} onChange={e => set('service', e.target.value)}>
        <option value="">— выберите —</option>{dict.services.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
      <label><span>Площадь, м² <i className="muted small">можно позже</i></span><input type="number" min="1" inputMode="decimal" value={f.area} onChange={e => set('area', e.target.value)} /></label>
      <label><span>Адрес объекта <i className="muted small">можно позже</i></span><input value={f.address} onChange={e => set('address', e.target.value)} placeholder="Улица, дом" /></label>
      <label><span>Бюджет, ₸ <i className="muted small">можно позже</i></span><input type="number" min="0" inputMode="numeric" value={f.sum} onChange={e => set('sum', e.target.value)} /></label>
      <label><span>Что хочет клиент</span><textarea rows={2} value={f.note} onChange={e => set('note', e.target.value)} placeholder="Что сказал клиент — сроки, пожелания" /></label>
      {mops.length > 0 && <label><span>МОП сделки</span><select value={f.manager} onChange={e => set('manager', e.target.value)}>
        <option value="">{mops.find(m => m.me) ? mops.find(m => m.me).name + ' · я' : 'На меня'}</option>
        {mops.filter(m => !m.me).map(m => <option key={m.bx} value={m.bx}>{m.name}</option>)}</select></label>}
      {err && <p className="small why">{err}</p>}
      <button disabled={busy || !!miss.length} onClick={() => send(false)}>{busy ? 'Создаю сделку…' : 'Создать сделку'}</button>
      {miss.length ? <p className="small muted">🔒 Заполните: {miss.join(', ')}.</p>
        : <p className="small muted">{+f.manager ? `Сделка появится в Битриксе на МОП ${mops.find(m => m.bx === +f.manager)?.name || ''}.` : 'Сделка появится в Битриксе на вас и сразу откроется.'} Лид для статистики приложение заведёт само.</p>}
    </div>}
  </Sheet>
}

// ---------- клиент и реквизиты ----------
const TYPES = ['Физлицо', 'ТОО', 'ИП']
const FIELDS = ['type', 'name', 'phone', 'email', 'company', 'bin', 'signer', 'signer_pos', 'bank', 'bik', 'iik', 'address']
const fileUrl = file => file.type.startsWith('image/') ? shrink(file) : new Promise((ok, fail) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = fail; r.readAsDataURL(file) })
const REG = { ok: 'есть в реестре', notfound: 'нет в реестре', offline: 'реестр не ответил', bad: 'не сходится контрольная цифра' }

// HEAD 03.12 «реквизиты автоматически в карточки компаний, максимально автоматизированно»: карточку предприятия,
// фото, PDF или текст из переписки Claude разбирает в поля; по БИН подтягивается реестр (название, директор, адрес).
// БИН подтвердил реестр — пишется в Битрикс сразу (HEAD 03.12 «Само, если БИН верный»), иначе — МОП «Сохранить».
function AutoFill({ dealId, onFill }) {
  const inp = useRef(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const go = async files => {
    setBusy(true); setMsg('')
    try {
      const data = await Promise.all([...(files || [])].slice(0, 5).map(fileUrl))
      const r = await api(`/bx/deals/${dealId}/client/parse`, { method: 'POST', body: { text, files: data } })
      onFill(r.client, r.auto)
      const n = FIELDS.filter(k => k !== 'type' && r.client[k]).length
      // HEAD 03.12 «Само, если БИН верный»: реестр подтвердил БИН — уже в Битриксе; иначе — причина и «Сохранить»
      setMsg(r.auto?.saved ? `✓ БИН подтверждён реестром — записано в Битрикс само: ${r.auto.done.join(', ') || 'всё уже было'}.`
        : n ? `Заполнено полей: ${n}. ${r.auto?.why ? 'Само не записал: ' + r.auto.why + '. ' : ''}Проверьте и нажмите «Сохранить».` + (r.note ? ' ' + r.note : '')
        : 'Реквизитов не нашёл.' + (r.note ? ' ' + r.note : ''))
    } catch (e) { setMsg(e.message) } finally { setBusy(false); if (inp.current) inp.current.value = '' }
  }
  return <div className="autofill">
    <b>Заполнить само</b>
    <span className="small muted">Карточка предприятия, фото, PDF, Word/Excel или текст из переписки — достану реквизиты, проверю БИН по реестру и, если он верный, сам запишу в Битрикс.</span>
    <textarea rows={2} value={text} onChange={e => setText(e.target.value)} placeholder="Вставьте текст с реквизитами (необязательно)" />
    <input ref={inp} type="file" multiple hidden accept="image/*,application/pdf,.pdf,.docx,.xlsx" onChange={e => go(e.target.files)} />
    <div className="row2">
      <button className="ghost" disabled={busy} onClick={() => inp.current?.click()}>{busy ? 'Читаю…' : '📎 Из файла или фото'}</button>
      <button className="ghost" disabled={busy || text.trim().length < 8} onClick={() => go([])}>Из текста</button>
    </div>
    {msg && <p className="small">{msg}</p>}
  </div>
}

export function ClientSheet({ dealId, onClose, onDone }) {
  const [f, setF] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [reg, setReg] = useState(null)
  const [warn, setWarn] = useState([])
  useEffect(() => { api(`/bx/deals/${dealId}/client`).then(c => setF({ ...c, company: c.company || '', address: c.address || '' }), e => setErr(e.message)) }, [dealId])
  const set = (k, v) => setF({ ...f, [k]: v })
  // 12 цифр БИН/ИИН → реестр: пустые поля заполняются сами, введённое не трогаем
  useEffect(() => {
    if (!f || (f.bin || '').length !== 12) { setReg(null); return }
    let live = true
    api(`/requisites/bin/${f.bin}`).then(r => {
      if (!live) return
      setReg(r)
      if (r.check === 'ok') setF(x => ({ ...x,
        type: x.type === 'Физлицо' && !x.company ? r.kind : x.type,
        company: x.company || r.company, signer: x.signer || (r.kind === 'ТОО' ? r.signer : ''), address: x.address || r.address }))
    }, () => {})
    return () => { live = false }
  }, [f?.bin])
  const fill = (c, auto) => {
    setWarn(c.warnings || [])
    if (auto?.saved) return api(`/bx/deals/${dealId}/client`).then(x => setF({ ...x, company: x.company || '', address: x.address || '' }), () => {})
    setF(x => { const y = { ...x }; FIELDS.forEach(k => { if (c[k]) y[k] = c[k] }); return y })
  }
  const save = () => {
    setBusy(true); setErr('')
    const body = Object.fromEntries(FIELDS.map(k => [k, f[k] || '']))
    api(`/bx/deals/${dealId}/client`, { method: 'POST', body })
      .then(r => onDone((r.done.length ? 'Записано в Битрикс: ' + r.done.join(', ') + '.' : 'Ничего не поменялось.') + (r.warnings?.length ? ' ⚠ ' + r.warnings.join('; ') : '')), e => setErr(e.message))
      .finally(() => setBusy(false))
  }
  const firm = f && f.type !== 'Физлицо'
  return <Sheet title="Клиент и реквизиты" onClose={onClose}>
    {!f ? <p className="muted small">{err || 'Загрузка…'}</p> : <div className="dealedit client">
      <AutoFill dealId={dealId} onFill={fill} />
      {warn.length > 0 && <div className="small why">{warn.map((w, i) => <div key={i}>⚠ {w}</div>)}</div>}
      <div className="seg">{TYPES.map(t => <button key={t} className={f.type === t ? '' : 'ghost'} onClick={() => set('type', t)}>{t}</button>)}</div>
      {firm && <label><span>{f.type === 'ИП' ? 'ИП (как в документах)' : 'Название ТОО'}</span>
        <input value={f.company} onChange={e => set('company', e.target.value)} placeholder={f.type === 'ИП' ? 'ИП Иванов' : 'ТОО «Ромашка»'} /></label>}
      <label><span>{firm ? 'Контактное лицо' : 'ФИО клиента'}</span><input value={f.name} onChange={e => set('name', e.target.value)} placeholder="Фамилия Имя" /></label>
      <label><span>Телефон</span><input value={f.phone} type="tel" inputMode="tel" onChange={e => set('phone', e.target.value)} placeholder="+7 7__ ___ __ __" /></label>
      <label><span>Почта</span><input value={f.email} type="email" inputMode="email" onChange={e => set('email', e.target.value)} placeholder="для договора и счёта" /></label>
      <h4>Реквизиты для договора</h4>
      <label><span>{f.type === 'ТОО' ? 'БИН' : 'ИИН'}{reg && <em className={'small ' + (reg.check === 'ok' ? 'okc' : 'why')}> · {REG[reg.check]}</em>}</span>
        <input value={f.bin} inputMode="numeric" onChange={e => set('bin', e.target.value.replace(/\D/g, '').slice(0, 12))} placeholder="12 цифр — остальное подтянется из реестра" /></label>
      {reg?.check === 'ok' && f.company && reg.company && <p className="small muted">По реестру: {reg.company}{reg.signer ? ', руководитель ' + reg.signer : ''}</p>}
      {f.type === 'ТОО' && <div className="row2">
        <label><span>Кто подписывает</span><input value={f.signer} onChange={e => set('signer', e.target.value)} placeholder="ФИО директора" /></label>
        <label><span>Должность</span><input value={f.signer_pos} onChange={e => set('signer_pos', e.target.value)} placeholder="Директор" /></label></div>}
      <label><span>{firm ? 'Юридический адрес' : 'Адрес регистрации'}</span><input value={f.address} onChange={e => set('address', e.target.value)} placeholder="город, улица, дом" /></label>
      {firm && <>
        <label><span>Банк</span><input value={f.bank} onChange={e => set('bank', e.target.value)} placeholder="АО «Kaspi Bank»" /></label>
        <div className="row2">
          <label><span>БИК</span><input value={f.bik} onChange={e => set('bik', e.target.value.toUpperCase().slice(0, 8))} placeholder="CASPKZKA" /></label>
          <label><span>ИИК</span><input value={f.iik} onChange={e => set('iik', e.target.value.toUpperCase().replace(/\s/g, '').slice(0, 20))} placeholder="KZ…" /></label></div></>}
      {err && <p className="small why">{err}</p>}
      <button disabled={busy} onClick={save}>{busy ? 'Записываю…' : 'Сохранить'}</button>
      <p className="small muted">Записывается в Битрикс: в контакт{firm ? ', компанию и её реквизиты (с юр. адресом и банком)' : ''}. Договор и счёт возьмут их сами.</p>
    </div>}
  </Sheet>
}

// ---------- подписанный договор ----------
const readFile = file => new Promise((ok, fail) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = fail; r.readAsDataURL(file) })
// Блок «Документы» (HEAD 01.12 «доработаем личные кабинеты»: Ануар не понимал, куда грузить счёт и акт — в «Подписанный договор»?).
// Три места — у каждого своя кнопка и ✓: файл ложится в своё поле сделки в Битриксе и в папку «ДОКУМЕНТЫ».
// У «Без ИП, без документов» договор, счёт и АВР не нужны — так и написано. Пункты закрытия ведут сюда.
const DOCS = [
  ['signed', 'Договор подписанный', 'Договор подписанный', 'скан или фото с подписями'],
  ['invoice', 'Счёт', 'Счета', 'счёт на оплату, который ушёл клиенту'],
  ['avr', 'АВР', 'АВР', 'акт выполненных работ с подписью клиента'],
]
function DocRow({ d, kind, title, field, hint, onDone }) {
  const inp = useRef(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const have = (d.files || []).filter(x => (x.title || '') === field || (x.title || '').startsWith(field + ' '))
  const pick = async file => {
    if (!file) return
    setBusy(true); setErr('')
    try {
      if (file.size > 12 * 1024 * 1024 && file.type === 'application/pdf') throw new Error('PDF больше 12 МБ — сожмите его или снимите фото')
      const data = file.type.startsWith('image/') ? await shrink(file) : await readFile(file)
      const r = await api(`/bx/deals/${d.id}/signed`, { method: 'POST', body: { name: file.name, data, kind } })
      onDone(r, `${title}: файл в сделке` + (r.drive ? ' и в папке «ДОКУМЕНТЫ».' : '.') + (r.held?.length ? ' Стадия не сменилась — не хватает: ' + r.held.join(', ') : ''))
    } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  return <div className={'docrow' + (have.length ? ' ok' : '')}>
    <i aria-hidden="true">{have.length ? '✓' : ''}</i>
    <div><b>{title}</b><span className="small muted">{have.length ? <>в сделке: {have.map((f, i) => f.url
        ? <a key={i} href={f.url} target="_blank" rel="noreferrer">{have.length > 1 ? `файл ${i + 1}` : 'открыть'}</a> : <span key={i}>файл{have.length > 1 ? ` ${i + 1}` : ''}</span>)
        .reduce((a, x) => a.length ? [...a, ' · ', x] : [x], [])}</> : hint}</span>
      {err && <span className="small why">{err}</span>}</div>
    <input ref={inp} type="file" hidden accept="application/pdf,image/jpeg,image/png" onChange={e => { pick(e.target.files[0]); e.target.value = '' }} />
    <button className="ghost mini" disabled={busy} onClick={() => inp.current?.click()}>{busy ? 'Загружаю…' : have.length ? '+ Ещё' : 'Загрузить файл'}</button>
  </div>
}
export const DOC_FIELDS = DOCS.map(x => x[2])
// HEAD 03.12: перед отправкой клиенту Claude сверяет КП/договор/счёт со сделкой: итог (согласованное КП), НДС из
// «Значений», исполнитель (ИП Яковлев; ИП Артамонов — пока действует), БИН клиента, № договора.
function DocCheck({ d }) {
  const inp = useRef(null)
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState(null)
  const [last, setLast] = useState([])
  const [err, setErr] = useState('')
  useEffect(() => { api(`/bx/deals/${d.id}/doccheck`).then(r => setLast(r.checks || []), () => {}) }, [d.id])
  const pick = async file => {
    if (!file) return
    setBusy(true); setErr(''); setRes(null)
    try {
      const data = file.type.startsWith('image/') ? await shrink(file) : await readFile(file)
      const r = await api(`/bx/deals/${d.id}/doccheck`, { method: 'POST', body: { name: file.name, data } })
      setRes(r); setLast(l => [r, ...l.filter(x => x.kind !== r.kind)])
    } catch (e) { setErr(e.message) } finally { setBusy(false); if (inp.current) inp.current.value = '' }
  }
  return <div className="doccheck">
    <div className="docrow">
      <i aria-hidden="true">🔎</i>
      <div><b>Проверить перед отправкой</b><span className="small muted">КП, договор или счёт — сверю сумму, НДС, ИП и реквизиты со сделкой</span></div>
      <input ref={inp} type="file" hidden accept="application/pdf,.pdf,.docx,.xlsx,image/*" onChange={e => pick(e.target.files[0])} />
      <button className="ghost" disabled={busy} onClick={() => inp.current?.click()}>{busy ? 'Проверяю…' : 'Проверить'}</button>
    </div>
    {err && <p className="small why">{err}</p>}
    {res && <div className={'checkres ' + (res.ok ? 'ok' : res.ok === false ? 'bad' : '')}>
      <b>{res.ok ? `✓ ${res.title}: можно отправлять` : res.ok === false ? `⚠ ${res.title}: не отправляйте — исправьте` : `${res.title}: не проверено. ${res.note}`}</b>
      {res.items.map((x, i) => <div key={i} className="small">{x.ok ? '✓' : '✗'} {x.text}</div>)}
    </div>}
    {!res && last.length > 0 && <p className="small muted">Проверено: {last.map(x => `${x.title} ${x.ok ? '✓' : x.ok === false ? '⚠ ' + (x.bad?.[0] || '') : '—'}`).join(' · ')}</p>}
  </div>
}

// Скачать версию договора (docx) — МОП и HEAD
export async function openContract(id) {
  const f = await api(`/contracts/${id}/file`)
  const bin = Uint8Array.from(atob(f.data), c => c.charCodeAt(0))
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([bin], { type: f.mime })); a.download = f.name
  document.body.appendChild(a); a.click(); a.remove()
}

const C_STATUS = { draft: 'черновик', sent: 'у HEAD на утверждении', approved: '✓ утвердил HEAD — можно отправлять клиенту', returned: '↩ Вернули на доработку' }

// Помощник по договору (HEAD 04.12): условия словами → договор собран, пустое — жёлтым, дальше — HEAD на утверждение
function ContractHelper({ d }) {
  const inp = useRef(null)
  const [list, setList] = useState(null)
  const [said, setSaid] = useState('')
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const load = () => api(`/bx/deals/${d.id}/contract`).then(r => setList(r.items), e => setErr(e.message))
  useEffect(() => { load() }, [d.id])
  useEffect(() => { if (list?.[0]?.said && !said) setSaid(list[0].said) }, [list])   // условия — целиком, правим прошлые
  const build = async file => {
    setBusy('build'); setErr('')
    try {
      const body = { said }
      if (file) { body.name = file.name; body.data = await readFile(file) }
      await api(`/bx/deals/${d.id}/contract`, { method: 'POST', body }); await load()
    } catch (e) { setErr(e.message) } finally { setBusy(''); if (inp.current) inp.current.value = '' }
  }
  // Бот проверяет перед HEAD (HEAD 06.12 «что бы мне все проверенное приходило»): есть замечания — исправить или объяснить
  const [bot, setBot] = useState(null)
  const [why, setWhy] = useState('')
  const send = id => { setBusy('send'); setErr('')
    api(`/contracts/${id}/send`, { method: 'POST', body: { reason: bot ? why : '' } })
      .then(r => { if (r.ok) { setBot(null); setWhy(''); load() } else { setBot(r); load() } }, e => setErr(e.message)).finally(() => setBusy('')) }
  const v = list?.[0]
  const t = v?.terms || {}
  return <div className="contracthelp">
    <div className="docrow">
      <i aria-hidden="true">✍️</i>
      <div><b>Помощник по договору</b><span className="small muted">Напишите условия словами — договор соберётся сам, пустые пункты подсвечу. Потом — HEAD на утверждение.</span></div>
    </div>
    {list && !v && <p className="small muted">Сначала скачайте договор ниже («Договор» в генераторе) — он придёт сюда черновиком. Или загрузите свой .docx.</p>}
    {v && <div className={'cstatus s-' + v.status}><b>{C_STATUS[v.status]}</b>{v.status === 'returned' && v.comment && <div className="small">«{v.comment}»</div>}
      <div className="small muted">{v.name} · {new Date(v.created_at).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Almaty' })}{v.by ? ' · ' + v.by : ''}</div></div>}
    <textarea rows={3} value={said} onChange={e => setSaid(e.target.value)} placeholder="Например: 500 000 бартером (ужины в ресторане), остальное 50/50, срок 10 дней, гарантия 12 месяцев" />
    <div className="seg">
      <button disabled={!!busy || (!v && !said)} onClick={() => build()}>{busy === 'build' ? 'Собираю…' : 'Собрать договор'}</button>
      <input ref={inp} type="file" hidden accept=".docx" onChange={e => e.target.files[0] && build(e.target.files[0])} />
      <button className="ghost" disabled={!!busy} onClick={() => inp.current?.click()}>Свой .docx</button>
    </div>
    {err && <p className="small why">{err}</p>}
    {v && <>
      {t.done?.length > 0 && <p className="small okc">✓ Вписал: {t.done.join(' · ')}</p>}
      {t.unclear?.length > 0 && <p className="small why">Уточните: {t.unclear.join('; ')}</p>}
      {v.gaps?.length > 0 ? <div className="gaps"><b className="small">Не заполнено: {v.gaps.length} (в файле — жёлтым)</b>
        {v.gaps.slice(0, 12).map((g, i) => <div key={i} className="small"><span className="gapw">{g.where}</span> {g.what}</div>)}
        {v.gaps.length > 12 && <div className="small muted">и ещё {v.gaps.length - 12}</div>}</div>
        : <p className="small okc">✓ Пустых пунктов нет</p>}
      {v.checks?.some(x => !x.ok) && <div className="checkres bad">{v.checks.filter(x => !x.ok).map((x, i) => <div key={i} className="small">✗ {x.text}</div>)}</div>}
      <div className="seg">
        <button className="ghost" onClick={() => openContract(v.id).catch(e => setErr(e.message))}>Скачать</button>
        {(v.status === 'draft' || v.status === 'returned') && <button disabled={!!busy} onClick={() => send(v.id)}>{busy === 'send' ? 'Бот проверяет…' : bot ? (why.trim().length >= 10 ? 'Отправить с замечаниями' : 'Проверить снова') : 'На утверждение HEAD'}</button>}
      </div>
      {bot && (v.status === 'draft' || v.status === 'returned') && <div className="checkres bad botsay">
        <b>🤖 {bot.bot}</b>
        {bot.problems.map((x, i) => <div key={i} className="small">✗ {x}</div>)}
        <textarea rows={2} value={why} onChange={e => setWhy(e.target.value)} placeholder="Если так и надо — почему (HEAD увидит)" />
      </div>}
      {v.status !== 'approved' && <p className="small muted">Перед HEAD договор проверяет бот. Клиенту — только после «Утвердить» HEAD.</p>}
    </>}
  </div>
}

export function DocsBox({ d, onDone }) {
  return <div className="card docsbox" id="docsbox">
    <h3>Документы</h3>
    {d.no_docs ? <p className="small muted">Сделка «Без ИП, без документов»: договор, счёт и АВР не нужны. Закрытие — оплата с чеком и фото.</p>
      : <><p className="small muted">Каждый файл — в своё место: договор, счёт и акт не смешиваем. Ляжет в сделку в Битриксе и в папку «ДОКУМЕНТЫ».</p>
        <ContractHelper d={d} />
        <DocCheck d={d} />
        {DOCS.map(([kind, title, field, hint]) => <DocRow key={kind} d={d} kind={kind} title={title} field={field} hint={hint} onDone={onDone} />)}</>}
  </div>
}
