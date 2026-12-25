import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import { Copy } from './ui.jsx'
import { ProposeEdit, ScriptProps } from './scriptprop.jsx'

// «Что ответить» (HEAD 30.11 «блок скрипты… внедрим в лиды?» → «Давай»): реплики текущего шага воронки рядом с перепиской,
// русский / казахский, данные сделки подставлены. «В ответ» кладёт реплику в поле ответа, дальше «Отправить клиенту».
// Полный свод скриптов — в «Учёбе» (справочник), в «Расчёт и документы» его больше нет.
// скрипты рабочего места по шагам алгоритма (rm_extra.js STEP_SCR) → панели карточки
export const STEP_SCR = { '01': ['С1', 'С2', 'С3', 'Ж1', 'Ж2'], '03': ['С4', 'С5', 'С8', 'Ж3', 'Ж4', 'Ж5'], '05': ['С6', 'С7', 'Д1', 'Д2', 'Д3'], '06': ['С8', 'С26', 'С13', 'Ж16'],
  '07': ['Д4', 'Д5', 'Д6', 'Д7'], '08': ['Д7', 'Д8'], '09': ['С17', 'С23', 'С24', 'Ж17', 'Ж18'], '12': ['С25'] }

let scriptsCache = null
export const resetScripts = () => { scriptsCache = null }
export function useScripts(tick = 0) {
  const [s, setS] = useState(scriptsCache)
  useEffect(() => { if (!scriptsCache || tick) api('/bx/scripts').then(r => { scriptsCache = r; setS(r) }, () => setS({ scr: { p1: [], p2: [] }, algo: { steps: [] } })) }, [tick])
  return s
}
const allScr = s => [...(s?.scr?.p1 || []), ...(s?.scr?.p2 || [])].flatMap(([, items]) => items)

const DESIGN_SUM = new Set(['Д4', 'Д5'])
export function fillScript(t, ctx, code) {
  const map = DESIGN_SUM.has(code) ? { ...ctx, '[сумма]': ctx._design, '[сома]': ctx._design } : ctx
  const parts = (t || '').split(/(\[[^\]]{1,60}\])/)
  const out = parts.map(x => /^\[.*\]$/.test(x) && map[x] ? { t: map[x], ok: true } : { t: x, gap: /^\[.*\]$/.test(x) })
  return { text: out.map(x => x.t).join(''), parts: out, gaps: out.filter(x => x.gap).length }
}

const LANG = 'ag-rm-lang'
export function StepLines({ codes, algoStep, ctx, onPick }) {
  const s = useScripts()
  const [lang, setLang] = useState(() => { try { return localStorage.getItem(LANG) || 'ru' } catch { return 'ru' } })
  const pickLang = l => { setLang(l); try { localStorage.setItem(LANG, l) } catch { /* */ } }
  const byCode = Object.fromEntries(allScr(s).map(x => [x.c, x]))
  const list = codes.map(c => byCode[c]).filter(Boolean)
  const step = s?.algo?.steps?.find(x => x.n === algoStep)
  return <div className="steplines">
    <div className="slhead"><b>Реплики шага</b>
      <div className="segf"><button className={lang === 'ru' ? 'on' : ''} onClick={() => pickLang('ru')}>RU</button>
        <button className={lang === 'kz' ? 'on' : ''} onClick={() => pickLang('kz')}>KZ</button></div></div>
    {step && <p className="small muted">Шаг {+step.n}. {step.title}{step.result ? `. Результат: ${step.result}` : ''}</p>}
    {!s && <p className="small muted">Загружаю реплики…</p>}
    {ctx && list.length > 0 && <p className="small muted">Имя, сумма, площадь и срок уже подставлены. <mark className="gap">[В скобках]</mark> — допишите сами.</p>}
    {s && !list.length && <p className="small muted">Для этого шага готовых реплик нет — весь свод скриптов в «Учёбе».</p>}
    {list.map(x => { const t = lang === 'kz' && x.kz ? x.kz : x.ru
      const f = ctx ? fillScript(t, ctx, x.c) : { text: t, parts: [{ t }], gaps: 0 }
      return <div key={x.c} className="scr"><div><span className="code">{x.c}</span><b>{x.s}</b></div>
        <div className="st">{f.parts.map((p, i) => p.ok ? <b key={i} className="fill">{p.t}</b> : p.gap ? <mark key={i} className="gap">{p.t}</mark> : <React.Fragment key={i}>{p.t}</React.Fragment>)}</div>
        {x.n && <div className="sn">{x.n}</div>}
        <div className="dealbtns">{onPick ? <button className="ghost mini" onClick={() => onPick(f.text)}>В ответ</button> : <Copy text={f.text} />}
          {f.gaps > 0 && <span className="small muted">дописать: {f.gaps}</span>}{lang === 'kz' && !x.kz && <span className="small muted">только на русском</span>}</div></div> })}
  </div>
}

// Полный свод скриптов — справочник во вкладке «Скрипты» «Учёбы» МОП (HEAD 30.11: из «Расчёт и документы» сюда, ничего не удаляя).
// Цифры цен здесь не показываем: они меняются в «Значениях», считаются в «Расчёт и документы».
// propose — МОП предлагает правку реплики (Было / Стало / Почему → HEAD, 30.11); head — над сводом блок предложений.
export function ScriptBook({ propose = false, head = false }) {
  const [tick, setTick] = useState(0)
  const s = useScripts(tick)
  const [lang, setLang] = useState(() => { try { return localStorage.getItem(LANG) || 'ru' } catch { return 'ru' } })
  const pickLang = l => { setLang(l); try { localStorage.setItem(LANG, l) } catch { /* */ } }
  if (!s) return <div className="card"><p className="small muted">Загружаю скрипты…</p></div>
  const x = s.scr || {}
  const item = it => { const t = lang === 'kz' && it.kz ? it.kz : it.ru
    return <div key={it.c} className="scr"><div><span className="code">{it.c}</span><b>{it.s}</b></div><div className="st">{t}</div>
      {it.n && <div className="sn">{it.n}</div>}<div className="dealbtns"><Copy text={t} />{lang === 'kz' && !it.kz && <span className="small muted">только на русском</span>}
        {it.upd && <span className="tag st-approved">обновлено {it.upd.slice(8, 10)}.{it.upd.slice(5, 7)}</span>}</div>
      {propose && lang === 'ru' && <ProposeEdit it={it} onSent={() => setTick(tick + 1)} />}</div> }
  const rules = (title, list) => list?.length ? <div className="card"><h3>{title}</h3>{list.map((r, i) => <p key={i} className="small">{r}</p>)}</div> : null
  const part = (title, secs) => secs?.length ? <><h2 className="sbpart">{title}</h2>{secs.map(([t, items]) => <div key={t} className="card"><h3>{t}</h3>{items.map(item)}</div>)}</> : null
  return <div className="scriptbook">
    {(head || propose) && <ScriptProps head={head} tick={tick} onDone={() => { resetScripts(); setTick(tick + 1) }} />}
    <div className="card">
      <div className="slhead"><h2>Скрипты</h2><div className="segf"><button className={lang === 'ru' ? 'on' : ''} onClick={() => pickLang('ru')}>Русский</button>
        <button className={lang === 'kz' ? 'on' : ''} onClick={() => pickLang('kz')}>Қазақша</button></div></div>
      {x.how && <p className="small muted">{x.how}</p>}
      {x.rule && <div className="hint"><div><b>Главное правило.</b> {x.rule}</div></div>}
      <p className="small muted">В сделке и лиде реплики своего шага — в блоке «Что ответить», там же «Отправить клиенту». Цифры цен — в «Расчёт и документы».</p>
      {propose && <p className="small muted">Знаете, как сказать лучше? «Предложить правку» у реплики — HEAD увидит Было / Стало / Почему и примет в скрипт.</p>}
    </div>
    {rules('Правила переписки', x.msgRules)}
    {part('Переписка: WhatsApp, Instagram', x.p1)}
    {rules('Правила живого разговора', x.talkRules)}
    {part('Живой разговор', x.p2)}
    {x.example?.length > 0 && <div className="card"><h3>Пример разговора</h3>{x.example.map(([who, t], i) => <p key={i} className="small"><b>{who}:</b> {t}</p>)}</div>}
    {x.dont?.length > 0 && <div className="card sbdont"><h3>Чего не говорим</h3>{x.dont.map(([no, yes], i) => <div key={i} className="row"><span className="small muted"><s>{no}</s></span><span className="small">{yes}</span></div>)}</div>}
  </div>
}
