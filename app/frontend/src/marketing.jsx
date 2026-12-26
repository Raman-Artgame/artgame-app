import React, { useEffect, useMemo, useState } from 'react'
import { ShootRoom, ScenFields, scenBody } from './shootroom.jsx'
import { api, uuid, webToken } from './api.js'
import { Viewer, download, uploadBig, sendToGoogle } from './objects.jsx'
import { Sheet } from './ui.jsx'
import { Vid } from './vid.jsx'
import { Kit, StoryHome } from './mktkit.jsx'
import { Stats } from './mktstats.jsx'
import { AdReports } from './adreports.jsx'
import { Places } from './mktplaces.jsx'

// Рабочее место маркетинга (HEAD 14.11): «План» — контент-план месяца, «Медиа» — материал с объектов,
// HEAD — «На утверждение». Каждую публикацию утверждает HEAD: черновик → «Отправить HEAD» → «Утверждаю» / «Вернуть»
// → после выхода «Опубликовано» со ссылкой. Неутверждённое отметить вышедшим нельзя (проверяет сервер).
const ST = { draft: ['черновик', ''], check: ['на проверке', 'warn'], pending: ['у HEAD', 'warn'], approved: ['утверждено', 'ok'], rejected: ['вернул', 'hot'], published: ['вышло', 'ok'] }
const MTYPES = [['reels', 'Рилс'], ['video', 'Видео'], ['photo', 'Фото']]
// «Медиа» галереей (HEAD 03.12): откуда материал и как группировать сетку
const MSRC = [['', 'Всё'], ['proj', 'Проекты'], ['shift', 'Живое со смен'], ['rub', 'Рубрики'], ['out', 'Вышло'], ['brand', 'Бренд']]
const MGROUP = [['proj', 'по проекту'], ['month', 'по месяцу'], ['rub', 'по рубрике']]
const MONTHS = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь']
function mgroup(x, by, rname) {
  const d = new Date(x.created_at), month = `${MONTHS[d.getMonth()]} ${d.getFullYear()}`
  if (by === 'month') return [`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`, month[0].toUpperCase() + month.slice(1)]
  if (by === 'rub') {
    const t = x.tags.length ? rname(x.tags[0]) : null
    return t ? ['r' + x.tags[0], `Рубрика «${t}»`] : x.kind === 'media' ? ['zz', 'Без рубрики'] : ['f' + (x.src_folder || '').split('/').slice(0, 2).join('/'), (x.src_folder || 'Без папки').split('/').slice(0, 2).join(' / ')]
  }
  if (x.kind === 'media' || x.kind === 'photo') return ['o' + x.object_id, `№${x.object_id} ${x.object_title || ''}${x.object_city ? ' · ' + x.object_city : ''}`]
  return ['f' + (x.src_folder || '').split('/').slice(0, 2).join('/'), (x.src_folder || (x.kind === 'pub' ? 'Готовое из публикаций' : 'Исходники')).split('/').slice(0, 2).join(' / ')]
}

// Плитка сетки: превью с Диска (фото — само фото, видео — кадр), значок ▶, «★» у лучшего, вертикальный рилс — высокий
function MTile({ x, onOpen, sel }) {
  const [bad, setBad] = useState(false)
  const src = x.thumb || x.poster
  return <button className={'mtile' + (x.media_type === 'reels' ? ' tall' : '') + (sel ? ' msel' : '')} onClick={onOpen} title={x.name}>
    {sel && <span className="mtck">✓</span>}
    {src && !bad ? <img src={src} alt="" loading="lazy" onError={() => setBad(true)} /> : <span className="mtname">{x.name}</span>}
    {isVid(x) && <span className="mtplay">▶</span>}
    {x.review === 'approved' && <span className="mtstar">★</span>}
    {x.ai?.ok === false && <span className="mtbad" title={x.ai.issue}>⚠</span>}
    <span className="mtbd">{x.media_type === 'reels' ? 'рилс' : isVid(x) ? 'видео' : 'фото'}{x.state === 'out' ? ' · вышло' : x.state === 'work' ? ' · в работе' : ''}</span>
  </button>
}
const ymNow = () => new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Almaty' }).slice(0, 7)
const shift = (ym, d) => { const [y, m] = ym.split('-').map(Number); const t = new Date(y, m - 1 + d, 1); return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}` }
const monthName = ym => { const [y, m] = ym.split('-').map(Number); return new Date(y, m - 1, 1).toLocaleDateString('ru-RU', { month: 'long' }) + ' ' + y }
const day = s => s ? new Date(s + 'T00:00').toLocaleDateString('ru-RU', { weekday: 'short', day: 'numeric', month: 'short' }) : 'Без даты'

// Задача в отделе (HEAD 14.11): руководитель видит всё и проверяет первой; остальные — свои вкладки и свои действия.
const JOB = { lead: 'Руководитель отдела', smm: 'Контент и публикации', stories: 'Сторис и баннеры', target: 'Таргет', video: 'Съёмка' }
// Евгения (таргет) 22.12 не видела «Медиа» и искала новое на Диске — таргету нужен материал для креативов
const TABS = { stories: ['plan', 'story', 'media', 'places', 'brand'], target: ['ads', 'adrep', 'plan', 'media', 'places', 'brand'], video: ['shoots', 'ideas', 'media', 'plan', 'places', 'brand'] }
// «Как тут работать» по ролям (HEAD 07.12: «подробную инструкцию механики… чтобы не было трудностей»). Та же инструкция — документом у HEAD.
const PATH = '\n\nПуть публикации: «+ Публикация» → заполнить → «Сохранить» → открыть → «Отправить на утверждение» → ответ HEAD придёт в бот → выложить в срок → «Вышло» со ссылкой. Вернули — «Править», исправить, отправить снова.'
const ABOUT = {
  all: 'Ты руководитель: видишь все вкладки и всю работу отдела. Публикации коллег идут сразу HEAD, твоей отдельной проверки нет.\n• Утром: «Контент-план» → «Недели» — что стоит, что ждёт HEAD, что вернули.\n• Раз в неделю: «Итоги» и «Отчёты таргета» — что дало заявки.\n• Можешь сама ставить публикации, сценарии и съёмки.' + PATH,
  lead: 'Ты видишь всё. Публикации коллег сначала приходят тебе в «Проверку», после твоего «Проверено» уходят HEAD.' + PATH,
  smm: 'Веди «Контент-план»: каждая публикация — карточка с датой, текстом и материалом.\n• Сданный объект — плитка «ещё N в план»: открой и нажми «В план» у нужного.\n• Материал — в «Медиа», для сторис и закулисья — «Живое со смен».\n• После выхода — «Вышло» со ссылкой, через пару дней — просмотры и заявки в «Итог».' + PATH,
  stories: '1. «Сторис» → рамка → «Собрать сторис в этой рамке».\n2. «Фото» из «Медиа», «Элемент» и «Текст» из пака бренда.\n3. «В публикацию, на утверждение» → дата → «Сохранить» → «Отправить на утверждение».\n4. Выкладывай только утверждённое, после — «Вышло».',
  target: '• «Реклама» → «Креативы» → «+ Креатив»: загрузи макеты, заполни бриф, «Отправить HEAD на утверждение». Запуск в Ads Manager — только после «Утверждаю».\n• «Реклама» → «Кампании» — расход, заявки и цена заявки, «Сейчас в Meta» — связь объявлений с креативом.\n• «Кодовое слово для заявок» — одно короткое слово: по нему считаются заявки.\n• Отчёт: «Отчёты таргета» → «+ Загрузить отчёт» → «Отправить HEAD».',
  video: '1. «Съёмки»: сверху — съёмки на этой неделе, ниже все проекты месяца с подсказкой, что снять. Назначенные съёмки видны и в «Контент-плане» меткой 🎬.\n2. «Идеи» → «В работе»: утверждённый сценарий → «В съёмку» → дата → «Поставить съёмку».\n3. Сняли — там же «⬆ Загрузить снятое». Первый файл переводит сценарий в «Отснято» сам.' }

export function Marketing({ me, pending }) {
  const head = me.role_code === 'head'
  const job = head ? 'head' : (me.mkt_job || null)
  const can = { post: head || [null, 'lead', 'smm', 'stories', 'target'].includes(job), onlyAd: job === 'target', all: head || [null, 'lead', 'smm'].includes(job),
    idea: job !== 'target', shoot: head || [null, 'lead', 'smm', 'video'].includes(job), result: head || [null, 'lead', 'smm', 'target'].includes(job) }
  const tabs = [['plan', 'Контент-план'], ...(can.post && !can.onlyAd ? [['story', 'Сторис']] : []), ['shoots', 'Съёмки'], ['ideas', 'Идеи'], ['media', 'Медиа'], ['ads', 'Реклама'], ...(head || me.mkt_places?.length ? [['places', 'Площадки']] : []), ...(head || !job || job === 'lead' || job === 'target' ? [['adrep', 'Отчёты таргета']] : []), ...(head || !job || job === 'lead' ? [['stats', 'Итоги']] : []), ['brand', 'Бренд']].filter(([k]) => !TABS[job] || TABS[job].includes(k))
    .sort((a, b) => TABS[job] ? TABS[job].indexOf(a[0]) - TABS[job].indexOf(b[0]) : 0)
  const [toCheck, setToCheck] = useState(0)
  const [view, setView] = useState(() => { let v = null; try { v = sessionStorage.getItem('artgame.mkt.v'); sessionStorage.removeItem('artgame.mkt.v') } catch { /* */ }
    return v && tabs.some(([k]) => k === v) ? v : head && pending ? 'review' : tabs[0][0] })
  const [edit, setEdit] = useState(null)   // {} — новая, {…post} — правка
  const [open, setOpen] = useState(null)
  const [tick, setTick] = useState(0)
  const reload = () => setTick(t => t + 1)
  // Сторис из редактора: файл уходит в «Готовые публикации»; дальше — в новую публикацию или просто скачать
  const publishStory = async (file, how) => { const f = await uploadReady(file, () => {}); how === 'post' ? setEdit({ kind: 'stories', files: [f] }) : download(f) }
  useEffect(() => { try { document.querySelector('.mktnav .on')?.scrollIntoView({ inline: 'center', block: 'nearest' }) } catch { /* */ } }, [view])
  useEffect(() => { if (job === 'lead') api('/mkt/posts?status=check').then(d => setToCheck(d.items.length), () => {}) }, [tick, view])
  return <>
    <div className="card dark prodhead"><span className="kick">Маркетинг{JOB[job] ? ` · ${JOB[job]}` : ''}</span>
      <h2>{head ? 'Публикации и материал' : job === 'video' ? 'Что и где снимать' : job === 'target' ? 'Реклама' : 'Контент-план'}</h2>
      {head ? <p className="small muted">Каждая публикация выходит только после твоего «Утверждаю».</p>
        : <details className="mkthow"><summary className="small">Как тут работать</summary><p className="small muted mkthowt">{ABOUT[job || 'all'] || ABOUT.smm}</p></details>}
    </div>
    <div className="segf mktnav">
      {head && <button className={view === 'review' ? 'on' : ''} onClick={() => setView('review')}>На утверждение{pending ? <span>{pending}</span> : null}</button>}
      {job === 'lead' && <button className={view === 'check' ? 'on' : ''} onClick={() => setView('check')}>Проверка{toCheck ? <span>{toCheck}</span> : null}</button>}
      {tabs.map(([k, t]) => <button key={k} className={view === k ? 'on' : ''} onClick={() => setView(k)}>{t}</button>)}
    </div>
    {view === 'review' || view === 'check' ? <>{view === 'review' && <IdeaQueue key={'i' + tick} />}<Review key={view + tick} lead={view === 'check'} onOpen={setOpen} /></> : view === 'media' ? <Media canUp={job !== 'target'} head={head} /> : view === 'brand' ? <Brand canPost={can.post && !can.onlyAd} onPublish={publishStory} /> : view === 'ads' ? <Ads key={'ads' + tick} head={head} onOpen={setOpen} onNew={() => setEdit({ kind: 'ad', plan_date: isoD(new Date()) })} /> : view === 'stats' ? <Stats /> : view === 'adrep' ? <AdReports /> : view === 'places' ? <Places /> : view === 'story' ? <StoryHome canPost onPublish={publishStory} /> :
      view === 'shoots' ? <Shoots can={can.shoot} /> : view === 'ideas' ? <Ideas can={can.idea} /> : <Plan key={view + tick} can={can.post} onOpen={setOpen} onNew={(dt, out) => setEdit({ ...(dt ? { plan_date: dt } : {}), ...(out ? { out: true } : {}) })} />}
    {edit && <Editor post={edit} onlyAd={can.onlyAd} onClose={() => setEdit(null)} onSaved={x => { setEdit(null); setOpen(x); reload() }} />}
    {open && !edit && <PostSheet post={open} head={head} mine={can.post && (can.all || open.author_id === me.id)} canResult={can.result} onClose={() => setOpen(null)} onEdit={() => setEdit(open)}
      onChanged={x => { setOpen(x.status === 'cancelled' ? null : x); reload() }} />}
  </>
}

// «Бренд»: книга бренда и паки из папки Диска «06 МАРКЕТИНГ / 01 Бренд» — смотреть и скачивать, без доступа к Диску.
const fsize = b => !b ? '' : b > 1e6 ? (b / 1e6).toFixed(1) + ' МБ' : Math.ceil(b / 1e3) + ' КБ'
// «Бренд» (HEAD 14.11): книга как история по главам + полки по задачам. Из главы — сразу к нужной полке и скачать.
export function Brand({ canPost, onPublish }) {
  const [kit, setKit] = useState(false)
  const [root, setRoot] = useState(null)
  const [ch, setCh] = useState(null)        // открытая глава
  const [shelf, setShelf] = useState('')
  useEffect(() => { api('/mkt/brand').then(setRoot, e => setRoot({ err: e.message, shelves: [], book: [] })) }, [])
  const top = () => window.scrollTo(0, 0)
  if (!root) return <div className="card"><p className="muted">Загрузка…</p></div>
  if (kit) return <Kit canPost={canPost} onPublish={onPublish} onBack={() => { setKit(false); top() }} />
  if (shelf) return <Shelf k={shelf} sources={root.sources} onBack={() => { setShelf(''); top() }} />
  const names = Object.fromEntries(root.shelves.map(x => [x.key, x]))
  if (ch) {
    const i = root.book.findIndex(x => x.key === ch), c = root.book[i]
    return <div className="card bbook">
      <div className="mktcrumbs"><button className="ghost mini" onClick={() => { setCh(null); top() }}>‹ Книга бренда</button><span>Глава {c.n} из {root.book.length}</span></div>
      <div className="bbcover"><span className="bbnum">{String(c.n).padStart(2, '0')}</span><h2>{c.title}</h2><em>{c.word}</em><img src={'/kit/' + c.art} alt="" /></div>
      <p className="bblead">{c.lead}</p>
      {c.blocks.map((b, j) => <Block key={j} b={b} />)}
      <div className="bbrules"><b>Из этого следует</b>{c.rules.map((r, j) => <div key={j}><i>{j + 1}</i><span>{r}</span></div>)}</div>
      {c.shelves.length > 0 && <div className="bbget"><b>Что скачать к этой главе</b>
        {c.shelves.map(k => <div key={k} className="mktfolder" onClick={() => { setShelf(k); top() }}><span className="bbico">{names[k].icon}</span><b>{names[k].title}</b><i>⬇</i></div>)}</div>}
      <div className="seg">{i > 0 && <button className="ghost" onClick={() => { setCh(root.book[i - 1].key); top() }}>‹ Назад</button>}
        {i < root.book.length - 1 ? <button onClick={() => { setCh(root.book[i + 1].key); top() }}>Дальше ›</button> : <button onClick={() => { setCh(null); top() }}>К полкам</button>}</div>
    </div>
  }
  return <>
    {root.err && <div className="card"><p className="small why">{root.err}</p></div>}
    <div className="card bbhome">
      <div className="bbhero"><img className="bblogo" src="/kit/t_logo/logo_pill_outline_white.png" alt="ARTGAME" /><h2>Книга <span>бренда</span></h2><em>искусство, которое живёт на стенах</em>
        <img className="bbst a" src="/kit/t_stickers/star_3d_crimson.png" alt="" /><img className="bbst b" src="/kit/t_stickers/cloud_white_1.png" alt="" /></div>
      <p className="small muted">Восемь коротких глав. По ней строится каждая публикация и каждая реклама.</p>
      <div className="bbchs">{root.book.map(c => <button key={c.key} className="bbch" onClick={() => { setCh(c.key); top() }}><i>{String(c.n).padStart(2, '0')}</i><img src={'/kit/' + c.art.replace('t_stickers/', 't/t_stickers/').replace('.png', '.webp')} alt="" /><b>{c.title}</b></button>)}</div>
    </div>
    <div className="card">
      <h3>Пак элементов</h3>
      <p className="small muted">Стикеры, плашки, логотипы в плашке, рамки сторис, фоны, элементы для видео. Каждый можно скачать отдельно{canPost ? '. Сторис собирается во вкладке «Сторис».' : ' или собрать сторис прямо здесь.'}</p>
      <button onClick={() => { setKit(true); top() }}>Открыть пак элементов</button>
    </div>
    <div className="card">
      <h3>Скачать для работы</h3>
      <p className="small muted">{root.sources ? 'Готовые файлы и исходники. Берём только отсюда.' : 'Готовые файлы для работы. Берём только отсюда, ничего не рисуем заново.'}</p>
      <div className="bbshelves">{root.shelves.map(x => <button key={x.key} className="bbshelf" onClick={() => { setShelf(x.key); top() }}>
        <span className="bbico">{x.icon}</span><b>{x.title}</b><span className="small muted">{x.hint}</span>
        {x.who !== 'all' && <span className="badge">{x.who === 'head' ? 'только HEAD' : 'дизайн и HEAD'}</span>}</button>)}</div>
    </div>
  </>
}

function Block({ b }) {
  if (b.t === 'h') return <h4>{b.x}</h4>
  if (b.t === 'ok' || b.t === 'no') return <div className={'bbsay ' + b.t}><u>{b.t === 'ok' ? 'Так' : 'Не так'}</u><span>{b.x}</span>{b.why && <em>{b.why}</em>}</div>
  if (b.t === 'imgs') return <div className={'bbimgs' + (b.tall ? ' tall' : '')}>{b.x.map(([f, t]) => <figure key={f}><img src={'/kit/' + f} alt="" loading="lazy" /><figcaption>{t}</figcaption></figure>)}</div>
  if (b.t === 'colors') return <div className="bbcolors">{b.x.map(([n, hex, use]) => <div key={hex}><i style={{ background: hex }} /><b>{n}</b><span className="small muted">{hex} · {use}</span></div>)}</div>
  if (b.t === 'steps') return <ol className="bbsteps">{b.x.map((x, i) => <li key={i}>{x}</li>)}</ol>
  if (b.t === 'zone') return <div className={'bbzone ' + b.c}><b>{b.title}</b><ul>{b.x.map((x, i) => <li key={i}>{x}</li>)}</ul></div>
  if (b.t === 'test') return <Test items={b.x} />
  return <p>{b.x}</p>
}

function Test({ items }) {
  const [on, setOn] = useState({})
  const n = items.filter((_, i) => on[i]).length
  return <div className="bbtest">{items.map((x, i) => <label key={i} className="check"><input type="checkbox" checked={!!on[i]} onChange={e => setOn({ ...on, [i]: e.target.checked })} /> <span>{x}</span></label>)}
    <div className={'bbverdict ' + (n === items.length ? 'ok' : '')}>{n === items.length ? 'Все семь на месте. Можно отправлять на утверждение.' : `Отмечено ${n} из ${items.length}. Не публикуем.`}</div></div>
}

function Shelf({ k, sources, onBack }) {
  const [folder, setFolder] = useState('')
  const [d, setD] = useState(null)
  const [view, setView] = useState(null)
  useEffect(() => { setD(null); api(`/mkt/brand?shelf=${k}` + (folder ? `&folder=${encodeURIComponent(folder)}` : '')).then(setD, e => setD({ err: e.message, path: [], folders: [], files: [] })) }, [k, folder])
  return <div className="card">
    <div className="mktcrumbs"><button className="ghost mini" onClick={onBack}>‹ Бренд</button>
      {d?.shelf && <><span>›</span><button className={'ghost mini' + (!folder ? ' on' : '')} onClick={() => setFolder('')}>{d.shelf.title}</button></>}
      {d?.path.map(x => <React.Fragment key={x.id}><span>›</span><button className={'ghost mini' + (x.id === folder ? ' on' : '')} onClick={() => setFolder(x.id)}>{x.name}</button></React.Fragment>)}</div>
    {d?.shelf && !folder && <p className="small muted">{d.shelf.hint}</p>}
    {view === 'pub' ? <PubArchive onOpen={onOpen} /> : !d ? <p className="muted">Загрузка…</p> : d.err ? <p className="small why">{d.err}</p> : !d.folders.length && !d.files.length ? <p className="muted small">{d.hidden ? 'Здесь только исходники. Они у дизайнеров.' : 'Здесь пока пусто.'}</p> : <>
      {d.folders.map(x => <div key={x.id} className="mktfolder" onClick={() => setFolder(x.id)}><span>📁</span><b>{x.name}</b><i>›</i></div>)}
      {d.files.length > 0 && <div className="mktgrid">{d.files.map(f => <div key={f.id} className="mktfile">
        <button className="mthumb" onClick={() => setView(f)}>{f.thumb ? <img src={f.thumb} alt="" loading="lazy" onError={e => { e.target.style.display = 'none' }} /> : null}<span>{(f.name.split('.').pop() || '').slice(0, 4).toUpperCase()}</span></button>
        <div className="small">{f.name}</div><div className="small muted">{fsize(f.size)}{f.source ? ' · исходник' : ''}</div>
        <button className="ghost mini" onClick={() => download(f)}>⬇ Скачать</button></div>)}</div>}
      {d.hidden > 0 && <p className="small muted">Исходники ({d.hidden}) лежат у дизайнеров. Нужен исходник: напиши в чат HEAD.</p>}</>}
    <Viewer f={view} onClose={() => setView(null)} />
  </div>
}

// «Реклама» (HEAD 14.11): по каждой площадке — расход, заявки, сделки, цена заявки; что работает, а что сливает бюджет.
const tg = n => Math.round(n || 0).toLocaleString('ru-RU') + ' ₸'
const usd = n => '$' + (+n || 0).toLocaleString('ru-RU', { maximumFractionDigits: n >= 100 ? 0 : 2 })
const VERDICT = { works: ['работает', 'ok'], weak: ['заявки есть, сделок нет', 'warn'], burns: ['сливает бюджет', 'hot'] }
function AdChannels() {
  const [ym, setYm] = useState(ymNow())
  const [d, setD] = useState(null)
  const [edit, setEdit] = useState(null)   // площадка: расход, фраза, ссылка
  const [phone, setPhone] = useState(null)
  const [msg, setMsg] = useState('')
  const load = () => api(`/mkt/ads?ym=${ym}`).then(setD, e => setD({ items: [], err: e.message, unknown: { leads: 0 }, total: { leads: 0, spend: 0 } }))
  useEffect(() => { setD(null); load() }, [ym])
  return <div className="card">
    <div className="mktmonth"><button className="ghost mini" aria-label="Прошлый месяц" onClick={() => setYm(shift(ym, -1))}>‹</button>
      <b>{monthName(ym)}</b><button className="ghost mini" aria-label="Следующий месяц" onClick={() => setYm(shift(ym, 1))}>›</button></div>
    {!d ? <p className="muted">Загрузка…</p> : <>
      {d.err && <p className="small why">{d.err}</p>}
      <div className="mstats mkt4 mkt2"><div><b>{tg(d.total.spend)}</b><span>расход за месяц{d.total.spend_usd ? ` · ${usd(d.total.spend_usd)}` : ''}</span></div><div><b>{d.total.leads}</b><span>заявок всего</span></div></div>
      {d.rate && <p className="small muted">Курс: $1 = {d.rate.toLocaleString('ru-RU')} ₸, {d.rate_src}.</p>}
      {d.unknown.leads > 0 && <p className="small why">Без площадки: {d.unknown.leads} из {d.total.leads} заявок. МОП отмечает «Откуда клиент» в лиде, а со своих ссылок площадка ставится сама.</p>}
      {d.can_edit && !d.wa_phone && <p className="small muted">Чтобы площадки считались сами, укажи номер WhatsApp для заявок. <a onClick={() => setPhone('')}>Указать</a></p>}
      {d.items.map(x => <div key={x.id} className="mktad" onClick={() => d.can_edit && setEdit(x)}>
        <div className="mktadh"><b>{x.title}</b>{VERDICT[x.verdict] && <span className={'badge ' + VERDICT[x.verdict][1]}>{VERDICT[x.verdict][0]}</span>}</div>
        <div className="mktadn"><div><b>{x.paid ? tg(x.spend) : '—'}</b><span>расход{x.paid && x.spend_usd ? ` · ${usd(x.spend_usd)}` : ''}</span></div><div><b>{x.leads}</b><span>заявки</span></div>
          <div><b>{x.deals}</b><span>сделки</span></div><div><b>{x.cpl ? tg(x.cpl) : '—'}</b><span>цена заявки</span></div></div>
        {x.won > 0 && <div className="small muted">Выиграно: {x.won} на {tg(x.won_sum)}</div>}
        {x.paid && !x.spend && d.can_edit && <div className="small muted">Расход не внесён. Нажми, чтобы внести.</div>}
      </div>)}
      {d.can_edit && <div className="seg"><button className="ghost" onClick={() => setEdit({ paid: true, active: true })}>+ Площадка</button>
        {d.wa_phone && <button className="ghost" onClick={() => setPhone(d.wa_phone)}>Номер WhatsApp</button>}</div>}
      <p className="small muted">Заявки и сделки берутся из Битрикса. Расход «Таргет Instagram» приходит из Meta сам каждую ночь, по остальным площадкам вносится раз в месяц.</p>
    </>}
    <MetaBox ym={ym} onChange={load} />
    {msg && <p className="small muted">{msg}</p>}
    {edit && <AdSheet x={edit} ym={ym} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load() }} />}
    {phone !== null && <Sheet title="Номер WhatsApp для заявок" onClose={() => setPhone(null)}>
      <p className="small muted">Номер, на который пишут клиенты. По нему собираются ссылки для объявлений.</p>
      <input inputMode="tel" placeholder="7 705 123 45 67" value={phone} onChange={e => setPhone(e.target.value)} />
      <button onClick={() => api('/mkt/wa_phone', { method: 'POST', body: { phone } }).then(() => { setPhone(null); load() }, e => setMsg(e.message))}>Сохранить</button>
    </Sheet>}
  </div>
}

// «Реклама» целиком (HEAD 24.11: «чтобы у меня всегда была статистика по всем процессам и рекомендации у таргетолога»):
// сверху подсказки «антислив», ниже — площадки, кампании Meta или отчёт за неделю/месяц.
function Ads({ head, onOpen, onNew }) {
  const [tab, setTab] = useState('cr')
  return <>
    <div className="chips adtabs">{[['cr', 'Креативы'], ['ch', 'Площадки'], ['camp', 'Кампании'], ['rep', 'Отчёт']].map(([k, t]) =>
      <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{t}</button>)}</div>
    {tab === 'cr' ? <Creatives head={head} onOpen={onOpen} onNew={onNew} /> : <>
      <AdHints head={head} />
      <AdLive head={head} />
      {tab === 'ch' ? <AdChannels /> : tab === 'camp' ? <AdCampaigns /> : <AdReport />}</>}
  </>
}

// HEAD 24.12: памятка по Книге бренда там, где грузят макеты («нам прислали нейрослоп»). Строки — только из книги (сервер).
function BrandMemo({ open }) {
  const [m, setM] = useState(null)
  useEffect(() => { api('/mkt/brand_memo').then(setM, () => {}) }, [])
  if (!m) return null
  return <details className="brandmemo" open={open}><summary><b>Памятка по Книге бренда</b> · используем / не используем</summary>
    {m.sections.map(sc => <div key={sc.title} className="bmsec"><h4>{sc.title}</h4>
      {sc.use.length > 0 && <div className="bmcol ok">{sc.use.map(x => <p key={x} className="small">✅ {x}</p>)}</div>}
      {sc.avoid.length > 0 && <div className="bmcol no">{sc.avoid.map(x => <p key={x} className="small">⛔ {x}</p>)}</div>}</div>)}
    <p className="small muted">Целиком — во вкладке «Бренд».</p></details>
}

// HEAD 24.12: «для таргета отдельную историю» — креативы своим списком во вкладке «Реклама», а не среди рилс и сторис.
// Это те же публикации вида «Реклама» (бриф, разбор ИИ, «Утверждаю», связь с объявлениями Meta) — второго учёта нет.
function Creatives({ head, onOpen, onNew }) {
  const [d, setD] = useState(null)
  const [f, setF] = useState('')
  useEffect(() => { api('/mkt/creatives').then(setD, e => setD({ items: [], err: e.message })) }, [])
  const cur = (s, n) => s.currency === 'USD' ? '$' + (+n).toLocaleString('ru-RU', { maximumFractionDigits: 2 }) : tg(n)
  const GR = [['', 'Все'], ['wait', 'Ждут HEAD'], ['ok', 'Утверждены'], ['back', 'Вернул'], ['draft', 'Черновики']]
  const grp = x => ['check', 'pending'].includes(x.status) ? 'wait' : ['approved', 'published'].includes(x.status) ? 'ok' : x.status === 'rejected' ? 'back' : 'draft'
  const items = (d?.items || []).filter(x => !f || grp(x) === f)
  return <div className="card creatives">
    <div className="mktadh"><b>Рекламные креативы</b>{d?.can_new && <button className="mini" onClick={onNew}>+ Креатив</button>}</div>
    <p className="small muted">{head ? 'Макеты таргета до запуска. Нажми на креатив — «Утверждаю» или «Вернуть».'
      : 'Загрузи макеты (можно несколько сразу), заполни бриф и отправь HEAD. В Ads Manager запускай только после «Утверждаю». Цена заявки появится, когда креатив связан с объявлением Meta.'}</p>
    <BrandMemo />
    <div className="chips">{GR.map(([k, t]) => <button key={k} className={f === k ? 'on' : ''} onClick={() => setF(k)}>{t}{k && d ? ` · ${d.items.filter(x => grp(x) === k).length}` : ''}</button>)}</div>
    {!d ? <p className="muted">Загрузка…</p> : d.err ? <p className="small why">{d.err}</p> : !items.length ? <p className="small muted">{f ? 'Здесь пусто.' : 'Креативов пока нет. Нажми «+ Креатив».'}</p>
      : items.map(x => <div key={x.id} className="crrow" onClick={() => onOpen(x)}>
        <div className="crthumbs">{x.files.slice(0, 3).map(fl => <span key={fl.id} className="mthumb">{fl.thumb ? <img loading="lazy" src={fl.thumb} alt="" /> : <span>▶</span>}</span>)}
          {x.files.length > 3 && <span className="small muted">+{x.files.length - 3}</span>}{!x.files.length && <span className="small muted">нет макета</span>}</div>
        <div className="crbody">
          <div className="mktadh"><b>{x.title}</b><span className={'badge ' + (ST[x.status]?.[1] || '')}>{ST[x.status]?.[0] || x.status}</span></div>
          <div className="small muted">{[x.plan_date && 'запуск ' + dm(x.plan_date), x.ad_brief?.budget_day && `$${x.ad_brief.budget_day}/день`, x.author].filter(Boolean).join(' · ')}</div>
          {x.status === 'rejected' && x.review_note && <div className="small why">{x.reviewer || 'HEAD'}: {x.review_note}</div>}
          {x.stats ? <div className="small">В Meta: {cur(x.stats, x.stats.spend)} · заявок {x.stats.msgs} · <b>{x.stats.cpl != null ? cur(x.stats, x.stats.cpl) + ' за заявку' : 'заявок нет'}</b></div>
            : ['approved', 'published'].includes(x.status) && <div className="small muted">Ещё не связан с объявлением Meta: «Кампании» → «Сейчас в Meta» → «Связать».</div>}
        </div></div>)}
  </div>
}

// HEAD 07.12: реклама запускается в Ads Manager, а креатив до запуска утверждают HEAD или Алина. Здесь — что крутится в Meta сейчас:
// объявление, которое тратит деньги без утверждённого креатива, подсвечено. Таргетолог связывает его с утверждённым креативом.
function AdLive({ head }) {
  const [d, setD] = useState(null)
  const [msg, setMsg] = useState('')
  const [open, setOpen] = useState(false)
  const load = () => api('/mkt/ads/live').then(setD, () => setD(null))
  useEffect(() => { load() }, [])
  if (!d || !d.items.length) return null
  const bad = d.items.filter(x => !x.approved)
  const link = (pid, adId) => { const c = d.creatives.find(x => x.id === +pid); if (!c) return
    api(`/mkt/posts/${pid}/ad_link`, { method: 'POST', body: { ad_ids: [...new Set([...(c.ad_ids || []), adId])] } }).then(load, e => setMsg(e.message)) }
  const money = x => x.currency === 'USD' ? '$' + x.spend.toLocaleString('ru-RU', { maximumFractionDigits: 2 }) : tg(x.spend)
  return <div className={'card adlive' + (bad.length ? ' bad' : '')}>
    <div className="mktadh"><b>Сейчас в Meta</b>{bad.length ? <span className="badge hot">без утверждения: {bad.length}</span> : <span className="badge ok">всё согласовано</span>}</div>
    <p className="small muted">Объявления с расходом за 3 дня. Каждое должно идти от креатива, который утвердили HEAD или Алина.{bad.length && d.can_link ? ' Свяжи объявление с утверждённым креативом.' : ''}</p>
    {(open ? d.items : bad.length ? bad : d.items.slice(0, 3)).map(x => <div key={x.ad_id} className={'adrow' + (x.approved ? '' : ' unok')}>
      <div className="mktadh"><span>{x.ad_name || x.ad_id}</span><span className="small">{money(x)}</span></div>
      <div className="small muted">{x.campaign_name}{x.adset_name ? ` · ${x.adset_name}` : ''}</div>
      {x.approved ? <div className="small">✓ Креатив: {x.post_title}</div>
        : <div className="small why">{x.post_title ? `Креатив «${x.post_title}» ещё не утверждён.` : 'Креатив не утверждён в приложении.'}</div>}
      {!x.approved && d.can_link && d.creatives.length > 0 && <select aria-label="Связать с креативом" value="" onChange={e => link(e.target.value, x.ad_id)}>
        <option value="">Связать с утверждённым креативом…</option>{d.creatives.map(c => <option key={c.id} value={c.id}>{c.title}</option>)}</select>}
    </div>)}
    {d.items.length > (bad.length || 3) && <button className="ghost mini" onClick={() => setOpen(!open)}>{open ? 'Свернуть' : `Все объявления (${d.items.length})`}</button>}
    {msg && <p className="small why">{msg}</p>}
  </div>
}

function AdHints({ head }) {
  const [d, setD] = useState(null)
  const [msg, setMsg] = useState('')
  const load = () => api('/mkt/adstats?days=7').then(setD, () => setD(null))
  useEffect(() => { load() }, [])
  if (!d || (!d.hints.length && !d.missing.length)) return null
  return <div className="card adhints">
    {d.hints.length > 0 && <div className="mktadh"><b>Подсказки по рекламе</b><span className="badge hot">{d.hints.length}</span></div>}
    {d.hints.map(h => <div key={h.id} className="adhint">
      <div className="mktadh"><b>{h.rule_ru}</b><span className="small muted">{new Date(h.created_at).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })}</span></div>
      <p className="small">{h.text}</p>
      <p className="small why">Что сделать: {h.advice}</p>
      {d.can_edit && <button className="ghost mini" onClick={() => api(`/mkt/adhints/${h.id}/done`, { method: 'POST', body: {} }).then(load, e => setMsg(e.message))}>Сделано</button>}
    </div>)}
    {head && d.missing.length > 0 && <p className="small muted">{d.missing.length === 5 ? 'Подсказки пока молчат' : 'Часть подсказок молчит'}: в листе «Значения» не заданы {d.missing.map(m => m.what).join('; ')}.</p>}
    {msg && <p className="small why">{msg}</p>}
  </div>
}

function AdCampaigns() {
  const [days, setDays] = useState(7)
  const [d, setD] = useState(null)
  const [open, setOpen] = useState(null)
  useEffect(() => { setD(null); api(`/mkt/adstats?days=${days}`).then(setD, e => setD({ campaigns: [], err: e.message })) }, [days])
  const usd = d?.currency && d.currency !== 'KZT'      // кабинет в долларах — показываем как есть (HEAD 25.11)
  const mon = n => usd ? '$' + (+n).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : tg(n)
  const nums = x => <div className="mktadn"><div><b>{mon(x.spend)}</b><span>расход</span></div><div><b>{x.results}</b><span>обращения</span></div>
    <div><b>{x.cpr ? mon(x.cpr) : '—'}</b><span>цена обращения</span></div><div><b>{x.ctr != null ? x.ctr + '%' : '—'}</b><span>CTR</span></div></div>
  return <div className="card">
    <div className="chips">{[[1, 'Сегодня'], [7, '7 дней'], [30, '30 дней']].map(([k, t]) => <button key={k} className={days === k ? 'on' : ''} onClick={() => setDays(k)}>{t}</button>)}</div>
    {!d ? <p className="muted">Загрузка…</p> : <>
      {d.err && <p className="small why">{d.err}</p>}
      {d.plan_cpl ? <p className="small muted">Плановая цена заявки: {mon(d.plan_cpl)}. По ней подсказка у кампании: масштабировать, наблюдать, дорого или стоп.</p>
        : <p className="small muted">Подсказки «масштабировать / стоп» включатся, когда в «Значениях» будет плановая цена заявки (mkt.cpl_plan).</p>}
      {usd && <p className="small muted">Рекламный кабинет ведётся в долларах, суммы показаны как в Meta.</p>}
      {!d.campaigns.length && <p className="muted">За этот период в Meta нет расхода. Данные обновляются каждую ночь.</p>}
      {d.campaigns.map(c => <div key={c.campaign_id} className="mktad" onClick={() => setOpen(open === c.campaign_id ? null : c.campaign_id)}>
        <div className="mktadh"><b>{c.name}</b>{c.verdict && <span className={'badge ' + ({ scale: 'ok', stop: 'hot', fix: 'warn' }[c.verdict.key] || '')}>{c.verdict.title}</span>}
          {c.unapproved > 0 && <span className="badge hot">без утверждения</span>}{c.ads.some(a => a.hint) && <span className="badge hot">есть подсказка</span>}</div>
        {nums(c)}
        {c.verdict && <div className="small">{c.verdict.text}</div>}
        <div className="small muted">{num(c.impressions)} показов · {num(c.clicks)} кликов · объявлений: {c.ads.length}{open === c.campaign_id ? '' : ' · нажми, чтобы раскрыть'}</div>
        {open === c.campaign_id && c.ads.map(a => <div key={a.ad_id} className="adrow">
          <div className="mktadh"><span>{a.ad_name || a.ad_id}</span>{a.approved === false && <span className="badge hot">без утверждения</span>}{a.hint && <span className="badge hot">проверь</span>}</div>
          {a.post_title && <div className="small muted">Креатив: {a.post_title}</div>}
          {nums(a)}
          <div className="small muted">{a.adset_name || ''}{a.frequency ? ` · частота ${a.frequency.toFixed(1)}` : ''} · {num(a.clicks)} кликов</div>
        </div>)}
      </div>)}
      <p className="small muted">Обращения считает сама Meta: начатые переписки и заявки с форм. Заявки и продажи по Битриксу смотри в «Отчёте».</p>
    </>}
  </div>
}

const dm = iso => new Date(iso).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' })
function AdReport() {
  const [period, setPeriod] = useState('week')
  const [shiftN, setShiftN] = useState(0)
  const [r, setR] = useState(null)
  useEffect(() => { setR(null); api(`/mkt/report?period=${period}&shift=${shiftN}`).then(setR, e => setR({ err: e.message, channels: [], total: {}, unknown: {}, meta: {}, ig: {} })) }, [period, shiftN])
  return <div className="card">
    <div className="chips">{[['week', 'Неделя'], ['month', 'Месяц']].map(([k, t]) => <button key={k} className={period === k ? 'on' : ''} onClick={() => { setPeriod(k); setShiftN(0) }}>{t}</button>)}</div>
    <div className="mktmonth"><button className="ghost mini" aria-label="Раньше" onClick={() => setShiftN(shiftN - 1)}>‹</button>
      <b>{r && r.from ? `${dm(r.from)} — ${dm(r.to)}` : '…'}</b><button className="ghost mini" aria-label="Позже" disabled={shiftN >= 0} onClick={() => setShiftN(shiftN + 1)}>›</button></div>
    {!r ? <p className="muted">Загрузка…</p> : <>
      {r.err && <p className="small why">{r.err}</p>}
      <div className="repflow"><div><b>{tg(r.total.spend)}</b><span>потрачено</span></div><i>→</i><div><b>{r.total.leads ?? 0}</b><span>заявок</span></div><i>→</i>
        <div><b>{r.total.won ?? 0}</b><span>продаж</span></div><i>→</i><div><b>{r.total.cpl ? tg(r.total.cpl) : '—'}</b><span>цена заявки</span></div></div>
      {r.total.won_sum > 0 && <p className="small muted">Продано на {tg(r.total.won_sum)}</p>}
      {r.channels.map(c => <div key={c.id} className="mktad static">
        <div className="mktadh"><b>{c.title}</b>{c.paid && c.spend > 0 && !c.leads && <span className="badge hot">расход без заявок</span>}</div>
        <div className="mktadn"><div><b>{c.spend ? (c.approx ? '≈ ' : '') + tg(c.spend) : '—'}</b><span>потрачено</span></div><div><b>{c.leads}</b><span>заявок</span></div>
          <div><b>{c.won}</b><span>продаж</span></div><div><b>{c.cpl ? tg(c.cpl) : '—'}</b><span>цена заявки</span></div></div>
        {c.won > 0 && <div className="small muted">Продано на {tg(c.won_sum)}{c.cps ? ` · цена продажи ${tg(c.cps)}` : ''}</div>}
      </div>)}
      {r.unknown.leads > 0 && <p className="small why">Без площадки: {r.unknown.leads} заявок. Пока МОП не отметит «Откуда клиент», цена заявки по площадкам занижена.</p>}
      {r.channels.some(c => c.approx) && <p className="small muted">«≈» — расход внесён раз в месяц, на неделю взята его доля по дням.</p>}
      <div className="mktadh"><b>Meta и Instagram за период</b></div>
      {r.meta.spend_usd > 0 && <p className="small muted">Расход рекламного кабинета Meta: ${r.meta.spend_usd.toLocaleString('ru-RU', { maximumFractionDigits: 2 })}. В тенге выше он не входит, пока расход «Таргет Instagram» за месяц не внесён.</p>}
      <div className="mktadn"><div><b>{num(r.meta.impressions)}</b><span>показы рекламы</span></div><div><b>{num(r.meta.clicks)}</b><span>клики</span></div>
        <div><b>{num(r.meta.results)}</b><span>обращения</span></div><div><b>{r.ig.delta != null ? (r.ig.delta >= 0 ? '+' : '') + r.ig.delta : '—'}</b><span>подписчики</span></div></div>
      <div className="mktadn"><div><b>{num(r.ig.reach)}</b><span>охват Instagram</span></div><div><b>{num(r.ig.views)}</b><span>просмотры</span></div>
        <div><b>{num(r.ig.profile_views)}</b><span>в профиль</span></div><div><b>{num(r.ig.followers)}</b><span>всего подписчиков</span></div></div>
      <p className="small muted">Заявки и продажи — из Битрикса по дате заявки. По понедельникам отчёт за прошлую неделю сам ложится файлом на Диск в «04 ОТЧЁТЫ / Неделя».</p>
    </>}
  </div>
}

// Meta напрямую (HEAD 24.11): расход кабинета и статистика Instagram, собирается ночью и по кнопке.
const num = n => n == null ? '—' : Math.round(n).toLocaleString('ru-RU')
const when = iso => new Date(iso).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
function MetaBox({ ym, onChange }) {
  const [m, setM] = useState(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const load = () => api(`/mkt/meta?ym=${ym}`).then(setM, () => setM(null))
  useEffect(() => { load() }, [ym])
  const bg = !!m?.busy   // сбор идёт на сервере в фоне — спрашиваем, пока не закончит
  useEffect(() => { if (!bg) return; const t = setTimeout(() => { load(); onChange() }, 4000); return () => clearTimeout(t) }, [bg, m])
  if (!m) return null
  const run = (url, ok) => { setBusy(true); setMsg(''); api(url, { method: 'POST' }).then(r => { setMsg(r.status === 'running' ? 'Собираю в фоне, до минуты. Можно уйти — цифры обновятся сами.' : r.errors?.length ? '' : ok); load(); onChange() }, e => setMsg(e.message)).finally(() => setBusy(false)) }
  const kzt = m.ads.find(a => a.currency === 'KZT'), other = m.ads.filter(a => a.currency !== 'KZT')
  const w = m.ig.week
  return <div className="metabox">
    <div className="mktadh"><b>Meta и Instagram</b>{m.last && <span className={'badge ' + (m.last.ok && !m.last.errors.length ? 'ok' : 'warn')}>{m.last.ok && !m.last.errors.length ? 'собрано' : 'собрано не всё'}</span>}</div>
    {!m.on ? <p className="small why">Токен Meta на сервере не найден, цифры не обновляются.</p> : !m.last && <p className="small muted">Ещё ни разу не собиралось. Первый сбор пройдёт ночью.</p>}
    {m.last && <p className="small muted">Обновлено {when(m.last.at)}</p>}
    {(m.last?.errors || []).map((e, i) => <p key={i} className="small why">{e}</p>)}
    {kzt && <><div className="mktadn"><div><b>{tg(kzt.spend)}</b><span>расход в Meta</span></div><div><b>{num(kzt.impressions)}</b><span>показы</span></div>
      <div><b>{num(kzt.clicks)}</b><span>клики</span></div><div><b>{kzt.clicks ? tg(kzt.spend / kzt.clicks) : '—'}</b><span>цена клика</span></div></div>
      <p className="small muted">За {monthName(ym)}, данные по {kzt.upto.slice(8)}-е число.{kzt.usd ? ` В кабинете ${usd(kzt.usd)}, в тенге по курсу ${m.rate_src || 'Нацбанка'}.` : ''}</p></>}
    {other.map(a => <p key={a.currency} className="small why">Кабинет в валюте {a.currency || '?'}: {a.spend.toLocaleString('ru-RU')} {a.currency}. В расход площадки в тенге не входит: внеси его за месяц в «Таргет Instagram».</p>)}
    {m.manual && <p className="small why">За этот месяц расход «Таргет Instagram» внесён руками, Meta его не меняет.
      {m.can_edit && <> <a onClick={() => run(`/mkt/meta/take?ym=${ym}`, 'Расход взят из Meta.')}>Взять из Meta</a></>}</p>}
    {m.ig.followers != null && <div className="mktadn"><div><b>{num(m.ig.followers)}</b><span>подписчики{m.ig.delta7 != null ? ` (${m.ig.delta7 >= 0 ? '+' : ''}${m.ig.delta7} за 7 дн.)` : ''}</span></div>
      <div><b>{num(w.reach)}</b><span>охват, {w.days || 0} дн.</span></div><div><b>{num(w.views)}</b><span>просмотры</span></div><div><b>{num(w.profile_views)}</b><span>в профиль</span></div></div>}
    {m.ig.top.length > 0 && <><p className="small muted">Лучшее за 30 дней по просмотрам</p>
      {m.ig.top.map(t => <a key={t.id} className="metatop" href={t.permalink} target="_blank" rel="noreferrer">
        <span>{t.kind === 'REELS' ? 'Рилс' : 'Пост'} · {(t.caption || 'без подписи').slice(0, 40)}</span><b>{num(t.views)}</b></a>)}</>}
    {m.can_edit && m.on && <button className="ghost" disabled={busy || bg} onClick={() => run('/mkt/meta/sync', 'Обновлено.')}>{busy || bg ? 'Собираю, до минуты…' : 'Обновить сейчас'}</button>}
    {msg && <p className="small muted">{msg}</p>}
  </div>
}

// Метки кампаний (HEAD 24.11): у каждой кампании своя фраза WhatsApp и ссылка на сайт — видно, какая реклама привела заявку.
function AdLabels({ channel, onMsg }) {
  const [list, setList] = useState(null)
  const [title, setTitle] = useState('')
  useEffect(() => { api(`/mkt/labels?channel_id=${channel}`).then(setList, () => setList([])) }, [channel])
  const copy = (t, what) => copyText(t).then(ok => onMsg(ok ? `${what} скопирована.` : 'Выдели и скопируй вручную.'))
  return <div className="adlabels">
    <label className="muted small">Метки кампаний</label>
    {(list || []).map(l => <div key={l.id} className={'adlabel' + (l.active ? '' : ' off')}>
      <div className="mktadh"><b>№{l.id} {l.title}</b><span className="small muted">заявок: {l.leads}</span></div>
      <p className="small mktcap">{l.phrase}</p>
      <div className="seg">{l.wa_link && <button className="ghost mini" onClick={() => copy(l.wa_link, 'Ссылка WhatsApp')}>WhatsApp</button>}
        <button className="ghost mini" onClick={() => copy(l.site_link, 'Ссылка на сайт')}>Сайт</button>
        <button className="ghost mini" onClick={() => api(`/mkt/labels/${l.id}`, { method: 'POST', body: { active: !l.active } }).then(setList)}>{l.active ? 'Выключить' : 'Включить'}</button></div>
    </div>)}
    <div className="seg"><input placeholder="Новая кампания, например: Кафе, декабрь" value={title} onChange={e => setTitle(e.target.value)} />
      <button className="ghost mini" disabled={title.trim().length < 2} onClick={() => api('/mkt/labels', { method: 'POST', body: { channel_id: channel, title } }).then(r => { setList(r); setTitle('') }, e => onMsg(e.message))}>+</button></div>
  </div>
}

function AdSheet({ x, ym, onClose, onSaved }) {
  const [b, setB] = useState({ title: x.title || '', phrase: x.phrase || '', paid: x.paid !== false, active: x.active !== false, amount: x.spend ? String(Math.round(x.spend)) : '', cur: 'KZT' })
  const [msg, setMsg] = useState('')
  const save = async () => {
    if (b.title.trim().length < 2) return setMsg('Назови площадку.')
    try {
      const r = await api(x.id ? `/mkt/channels/${x.id}` : '/mkt/channels', { method: 'POST', body: { title: b.title, phrase: b.phrase || null, paid: b.paid, active: b.active } })
      if (b.paid && b.amount !== '' && (b.cur === 'USD' || +b.amount !== Math.round(x.spend || 0))) await api('/mkt/spend', { method: 'POST', body: { channel_id: r.id, ym, amount: +b.amount || 0, currency: b.cur } })
      onSaved()
    } catch (e) { setMsg(e.message) }
  }
  return <Sheet title={x.id ? x.title : 'Новая площадка'} onClose={onClose}>
    <label className="muted small">Название</label>
    <input value={b.title} placeholder="Например: Крыша.kz" onChange={e => setB({ ...b, title: e.target.value })} />
    <label className="small muted check"><input type="checkbox" checked={b.paid} onChange={e => setB({ ...b, paid: e.target.checked })} /> Платная площадка</label>
    {b.paid && <><label className="muted small">Расход за {monthName(ym)}</label>
      <div className="chips">{[['KZT', '₸ тенге'], ['USD', '$ доллары']].map(([k, t]) => <button key={k} className={b.cur === k ? 'on' : ''} onClick={() => setB({ ...b, cur: k, amount: '' })}>{t}</button>)}</div>
      <input inputMode="decimal" placeholder={b.cur === 'USD' ? 'Сумма в $' : 'Сумма в ₸'} value={b.amount} onChange={e => setB({ ...b, amount: e.target.value.replace(',', '.').replace(b.cur === 'USD' ? /[^\d.]/g : /[^\d]/g, '') })} />
      {b.cur === 'USD' && <p className="small muted">Переведу в тенге по курсу Нацбанка на сегодня, в списке будут видны обе суммы.</p>}
      {x.spend_note && <p className="small muted">{x.spend_note}</p>}</>}
    <label className="muted small">Первая фраза клиента в ссылке</label>
    <textarea rows={2} placeholder="Здравствуйте! Пишу с …" value={b.phrase} onChange={e => setB({ ...b, phrase: e.target.value })} />
    {x.link && <><label className="muted small">Ссылка для объявления</label><p className="mktcap mktlink">{x.link}</p>
      <button className="ghost" onClick={() => copyText(x.link).then(ok => setMsg(ok ? 'Ссылка скопирована. Поставь её в объявление кнопкой «Написать в WhatsApp».' : 'Выдели ссылку и скопируй вручную.'))}>Скопировать ссылку</button></>}
    {x.id && <AdLabels channel={x.id} onMsg={setMsg} />}
    {x.id && <label className="small muted check"><input type="checkbox" checked={b.active} onChange={e => setB({ ...b, active: e.target.checked })} /> Площадка работает <span>· выключенная пропадает из списка, история остаётся</span></label>}
    {msg && <p className="small why">{msg}</p>}
    <button onClick={save}>Сохранить</button>
  </Sheet>
}

const isVid = f => (f.mime || '').startsWith('video/') || (!(f.mime || '').startsWith('image/') && (f.media_type === 'video' || f.media_type === 'reels'))
const copyText = t => { try { return navigator.clipboard.writeText(t).then(() => true, () => false) } catch { return Promise.resolve(false) } }

// Готовый файл от агентства — прямо в Google, в «06 МАРКЕТИНГ / 02 КОНТЕНТ / 00 В работе»; сервер сверяет результат.
function uploadReady(file, onProgress) {
  return api('/mkt/uploads', { method: 'POST', body: { client_uid: uuid(), name: file.name, mime: file.type || 'application/octet-stream', size: file.size } })
    .then(r => r.done ? r.file : new Promise((ok, fail) => {
      const x = new XMLHttpRequest()
      x.open('PUT', r.upload_url)
      x.upload.onprogress = e => onProgress(e.loaded / e.total)
      x.onload = () => x.status < 300 ? ok(JSON.parse(x.responseText)) : fail(new Error('Google ' + x.status))
      x.onerror = () => fail(new Error('нет сети'))
      x.send(file)
    }).then(g => api(`/mkt/uploads/${r.file_id}/done`, { method: 'POST', body: { drive_id: g.id } })))
}

// HEAD 22.12: сценарии и ТЗ агентства — тоже в «На утверждение», рядом с публикациями (без WhatsApp)
function IdeaQueue() {
  const [items, setItems] = useState([])
  const [note, setNote] = useState({})
  const [msg, setMsg] = useState('')
  const [open, setOpen] = useState({})
  useEffect(() => { api('/mkt/ideas').then(r => setItems(r.items.filter(x => x.status === 'pending')), () => {}) }, [])
  if (!items.length) return null
  const go = (x, approve) => api(`/mkt/ideas/${x.id}/review`, { method: 'POST', body: { approve, note: note[x.id] || null } })
    .then(() => { setItems(v => v.filter(y => y.id !== x.id)); setMsg(''); window.dispatchEvent(new Event('artgame:pulse')) }, e => setMsg(e.message))
  return <div className="card ideaq">
    <h3 className="mktpart">Сценарии на утверждение · {items.length}</h3>
    {items.map(x => <div key={x.id} className="ideaqi">
      <b>{x.title}</b>
      <div className="small muted">{x.author}{x.object_title ? ` · №${x.object_id} ${x.object_title}` : ''}{x.for_shoot ? ` · к съёмке ${day(x.for_shoot.date)}${x.for_shoot.status === 'proposed' ? ' (ждёт ГИП)' : ''}` : ''}{x.rubric ? ` · ${x.rubric}` : ''}</div>
      {x.doc_url && <a className="small" href={x.doc_url} target="_blank" rel="noreferrer">📄 Открыть ТЗ ↗</a>}
      {x.text && <p className={'mktcap' + (open[x.id] ? '' : ' clamp')} onClick={() => setOpen({ ...open, [x.id]: !open[x.id] })}>{x.text}</p>}
      {note[x.id] === undefined ? <div className="seg"><button onClick={() => go(x, true)}>Утверждаю</button><button className="ghost" onClick={() => setNote({ ...note, [x.id]: '' })}>Вернуть с правкой</button></div>
        : <><textarea rows={2} autoFocus placeholder="Что поправить — увидит автор" value={note[x.id]} onChange={e => setNote({ ...note, [x.id]: e.target.value })} />
          <div className="seg"><button disabled={!note[x.id].trim()} onClick={() => go(x, false)}>Вернуть автору</button>
            <button className="ghost" onClick={() => { const n = { ...note }; delete n[x.id]; setNote(n) }}>Отмена</button></div></>}
    </div>)}
    {msg && <p className="small why">{msg}</p>}
  </div>
}

// HEAD: лента «На утверждение» вместо WhatsApp — публикация на весь экран, «Утверждаю» / «Вернуть», следующая сама.
function Review({ onOpen, lead }) {
  const [d, setD] = useState(null)
  const [i, setI] = useState(0)
  const [fi, setFi] = useState(0)
  const [back, setBack] = useState(false)
  const [note, setNote] = useState('')
  const [msg, setMsg] = useState('')
  const [del, setDel] = useState(false)
  const load = () => api(`/mkt/posts?status=${lead ? 'check' : 'pending'}`).then(setD, e => setD({ items: [], err: e.message }))
  useEffect(() => { load() }, [])
  if (!d) return <div className="card"><p className="muted">Загрузка…</p></div>
  if (d.err) return <div className="card"><p className="small why">{d.err}</p></div>
  if (!d.items.length) return <div className="card"><p className="muted small">{lead ? 'Всё проверено. Новое от коллег появится здесь.' : 'Всё утверждено. Новое появится здесь.'}</p></div>
  const n = d.items.length, x = d.items[Math.min(i, n - 1)], f = x.files[Math.min(fi, x.files.length - 1)]
  const sameDay = d.items.filter(y => y.plan_date === x.plan_date).length
  const go = k => { setI(Math.max(0, Math.min(n - 1, k))); setFi(0); setBack(false); setNote(''); setMsg(''); setDel(false) }
  const drop = ids => { const items = d.items.filter(y => !ids.includes(y.id)); setD({ ...d, items }); setI(v => Math.max(0, Math.min(v, items.length - 1))); setFi(0); setBack(false); setNote(''); setMsg(''); setDel(false); window.dispatchEvent(new Event('artgame:pulse')) }
  const stale = e => { if (e.status === 409) { load(); setI(0); setFi(0); setBack(false) } setMsg(e.message) }   // HEAD 08.12: шаг уже другой — список обновляем, а не стоим
  const review = body => api(`/mkt/posts/${x.id}/${lead ? 'check' : 'review'}`, { method: 'POST', body }).then(() => drop([x.id]), stale)
  const remove = () => api(`/mkt/posts/${x.id}/cancel`, { method: 'POST', body: {} }).then(() => drop([x.id]), e => setMsg(e.message))
  const all = () => api('/mkt/review_day', { method: 'POST', body: { plan_date: x.plan_date } })
    .then(() => drop(d.items.filter(y => y.plan_date === x.plan_date).map(y => y.id)), e => setMsg(e.message))
  return <div className="card mktfeed">
    <div className="mktbars">{d.items.map((y, k) => <span key={y.id} className={k === Math.min(i, n - 1) ? 'on' : ''} onClick={() => go(k)} />)}</div>
    <div className="mktstage">
      {!f ? <div className="mkttext">{x.caption}</div> : isVid(f) ? <Vid key={f.id} src={f.url} poster={f.poster || undefined} controls playsInline preload="metadata" /> : <img key={f.id} src={f.url} alt="" />}
      <div className="mkttop"><b>{d.kinds[x.kind]} · {x.author}</b><span>{d.channels[x.channel]} · выход {day(x.plan_date)}</span></div>
      {n > 1 && <><button className="mktarr l" aria-label="Назад" disabled={i === 0} onClick={() => go(i - 1)}>‹</button>
        <button className="mktarr r" aria-label="Дальше" disabled={i >= n - 1} onClick={() => go(i + 1)}>›</button></>}
    </div>
    {x.files.length > 1 && <div className="mktfiles">{x.files.map((y, k) => <button key={y.id} className={'mthumb' + (k === fi ? ' on' : '')} onClick={() => setFi(k)}>
      {y.thumb ? <img src={y.thumb} alt="" loading="lazy" /> : <span>▶</span>}</button>)}</div>}
    <b className="mkttitle" onClick={() => onOpen(x)}>{x.title}{x.object_title ? ` · №${x.object_id} ${x.object_title}` : ''}</b>
    {f && x.caption && <p className="mktcap">{x.caption}</p>}
    {msg && <p className="small why">{msg}</p>}
    {back ? <><input autoFocus placeholder="Что не так — увидит автор" value={note} onChange={e => setNote(e.target.value)} />
      <div className="seg"><button onClick={() => note.trim() ? review({ approve: false, note }) : setMsg('Напиши, что поправить.')}>Вернуть на доработку</button>
        <button className="ghost" onClick={() => { setBack(false); setMsg('') }}>Отмена</button></div></> :
      <div className="seg"><button onClick={() => review({ approve: true })}>{lead ? 'Проверено' : 'Утверждаю'}</button><button className="ghost" onClick={() => setBack(true)}>Вернуть</button>
        {!lead && <button className="ghost" onClick={() => del ? remove() : setDel(true)}>{del ? 'Точно удалить?' : '🗑 Удалить'}</button>}</div>}
    {!back && !lead && sameDay > 1 && <button className="ghost" onClick={all}>Утвердить все {sameDay} на {day(x.plan_date)}</button>}
    <p className="small muted mktcount">{Math.min(i, n - 1) + 1} из {n}{x.checked ? ` · проверено: ${x.checked}` : ''}</p>
  </div>
}

// Контент-план (HEAD 03.12): главное — календарь месяца и недели: что, где, как и в каком статусе; советы по плану; «С объектов» — дополнение
const PCOL = ['#E60041', '#8B5CF6', '#F59E0B', '#10B981', '#3B82F6']
const KIC = { reels: '▶', video: '▶', post: '▦', carousel: '▤', stories: '◐', ad: '$' }
const WD = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
const isoD = dt => `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`
function monthDays(ym) {
  const [y, m] = ym.split('-').map(Number)
  const n = new Date(y, m, 0).getDate(), lead = (new Date(y, m - 1, 1).getDay() + 6) % 7
  return [...Array(lead).fill(null), ...Array.from({ length: n }, (_, i) => isoD(new Date(y, m - 1, i + 1)))]
}

// HEAD 07.12: «пометить Threads, TikTok, Instagram — чтобы не было каши»: у каждой публикации метка площадки и фильтр
const CHS = { instagram: ['IG', '#d62976'], threads: ['@', '#e8e8ee'], tiktok: ['TT', '#25f4ee'], youtube: ['YT', '#ff3b30'], '2gis': ['2Г', '#2fb34a'], olx: ['OLX', '#3a77ff'], site: ['W', '#f5a524'], other: ['•', '#8a8a96'] }
const ChTag = ({ ch }) => { const [t, c] = CHS[ch] || CHS.other; return <i className="chtag" style={{ '--chc': c }} aria-label={ch}>{t}</i> }

function Plan({ can, onOpen, onNew }) {
  // HEAD 24.12: реклама — во вкладке «Реклама» → «Креативы», в контент-плане не мешает публикациям
  const noAd = r => setD({ ...r, items: (r.items || []).filter(x => x.kind !== 'ad') })
  // HEAD 01.12: на телефоне шесть полосок закрывали план — свёрнуто в строку «отстаём по N из M», на компьютере раскрыто
  const [normsOpen, setNormsOpen] = useState(() => typeof window !== 'undefined' && window.innerWidth >= 1100)
  const [ym, setYm] = useState(ymNow())
  const [d, setD] = useState(null)
  const [view, setView] = useState(() => { try { return localStorage.getItem('mkt.planView') || 'month' } catch { return 'month' } })
  const [sel, setSel] = useState(null)
  const pick = v => { setView(v); try { localStorage.setItem('mkt.planView', v) } catch { /* без памяти */ } }
  useEffect(() => { setD(null); setSel(null); api(`/mkt/posts?ym=${ym}`).then(noAd, e => setD({ items: [], err: e.message })) }, [ym])
  const [tick, setTick] = useState(0)
  useEffect(() => { if (tick) api(`/mkt/posts?ym=${ym}`).then(noAd, () => {}) }, [tick])
  const pils = (d?.pillars?.items || []).map(x => x.title)
  const pcol = x => { const i = pils.indexOf(x.pillar || x.pillar_auto); return i >= 0 ? PCOL[i % PCOL.length] : '#6b6b78' }
  const [ch, setCh] = useState(() => { try { return localStorage.getItem('mkt.planCh') || '' } catch { return '' } })
  const pickCh = v => { setCh(v); try { localStorage.setItem('mkt.planCh', v) } catch { /* без памяти */ } }
  const chans = [...new Set((d?.items || []).map(x => x.channel))]
  const [stf, setStf] = useState('')   // HEAD 07.12: «что выложено, что не выложено»
  const items = (d?.items || []).filter(x => (!ch || x.channel === ch) && (!stf || (stf === 'out' ? x.status === 'published' : x.status !== 'published')))
  const by = useMemo(() => items.reduce((m, x) => m.set(x.plan_date || '', [...(m.get(x.plan_date || '') || []), x]), new Map()), [d, ch, stf])
  // HEAD 07.12 «всё должно попадать в контент-план, и съёмки»: назначенные съёмки — в том же календаре меткой 🎬
  const shs = useMemo(() => (d?.shoots || []).reduce((m, x) => m.set(x.shoot_date, [...(m.get(x.shoot_date) || []), x]), new Map()), [d])
  const groups = [...new Set([...by.keys(), ...shs.keys()])].sort().map(k => [k, by.get(k) || []])
  const nodate = by.get('') || []
  return <><div className="card mktplan">
    <div className="mktmonth"><button className="ghost mini" aria-label="Прошлый месяц" onClick={() => setYm(shift(ym, -1))}>‹</button>
      <b>{monthName(ym)}</b><button className="ghost mini" aria-label="Следующий месяц" onClick={() => setYm(shift(ym, 1))}>›</button></div>
    <div className="segf planview">{[['month', 'Месяц'], ['weeks', 'Недели'], ['list', 'Список'], ['pub', 'Вышло']].map(([k, t]) =>
      <button key={k} className={view === k ? 'on' : ''} onClick={() => pick(k)}>{t}</button>)}</div>
    {d && chans.length > 1 && <div className="chips chfilter"><button className={!ch ? 'on' : ''} onClick={() => pickCh('')}>Все площадки</button>
      {chans.map(k => <button key={k} className={ch === k ? 'on' : ''} onClick={() => pickCh(k)}><ChTag ch={k} /> {d.channels?.[k] || k} <span className="muted">{(d.items || []).filter(x => x.channel === k).length}</span></button>)}</div>}
    {d && <div className="chips stfilter">{[['', 'Всё'], ['out', '✓ Вышло'], ['plan', 'Запланировано']].map(([k, t]) =>
      <button key={k} className={stf === k ? 'on' : ''} onClick={() => setStf(k)}>{t} <span className="muted">{(d.items || []).filter(x => (!ch || x.channel === ch) && (!k || (k === 'out' ? x.status === 'published' : x.status !== 'published'))).length}</span></button>)}</div>}
    {d && <div className="mstats mkt4">
      <div><b>{d.counts.draft + d.counts.rejected}</b><span>черновики</span></div><div><b>{d.counts.pending + (d.counts.check || 0)}</b><span>на утверждении</span></div>
      <div><b>{d.counts.approved}</b><span>к выходу</span></div><div><b>{d.counts.published}</b><span>вышло</span></div></div>}
    {!d ? <p className="muted">Загрузка…</p> : d.err ? <p className="small why">{d.err}</p> : <>
      {view === 'month' && <MonthCal ym={ym} by={by} shs={shs} sel={sel} setSel={setSel} pcol={pcol} gaps={d.gaps || []} />}
      {view === 'month' && sel && <div className="calday-panel"><h3>{day(sel)}</h3>
        {(shs.get(sel) || []).map(x => <ShootLine key={'s' + x.id} x={x} />)}
        {(by.get(sel) || []).length ? by.get(sel).map(x => <PostRow key={x.id} x={x} d={d} onOpen={onOpen} />) : !(shs.get(sel) || []).length && <p className="small muted">В этот день ничего не выходит.</p>}
        {can && <div className="seg"><button className="ghost mini" onClick={() => onNew(sel)}>+ Публикация на {day(sel)}</button>
          {sel <= isoD(new Date()) && <button className="ghost mini" onClick={() => onNew(sel, true)}>+ Уже вышло {day(sel)}</button>}</div>}</div>}
      {view === 'weeks' && <Weeks ym={ym} by={by} d={d} pcol={pcol} onOpen={onOpen} onNew={can ? onNew : null} />}
      {view === 'list' && (!items.length && !shs.size ? <p className="muted small">В этом месяце пока пусто.</p> :
        groups.map(([dt, list]) => <div key={dt} className="mktday"><h3>{day(dt)}</h3>{(shs.get(dt) || []).map(x => <ShootLine key={'s' + x.id} x={x} />)}
          {list.map(x => <PostRow key={x.id} x={x} d={d} onOpen={onOpen} />)}</div>))}
      {view !== 'list' && !items.length && <p className="muted small">В этом месяце пока пусто. Нажми на день или «+ Публикация».</p>}
      {view !== 'list' && nodate.length > 0 && <p className="small muted">Без даты: {nodate.length}. Они в «Списке».</p>}
      {view !== 'list' && <div className="callegend">{pils.map((t, i) => <span key={t}><i style={{ background: PCOL[i % PCOL.length] }} />{t}</span>)}
        <span className="calst"><b className="st-draft">▶</b>черновик</span><span className="calst"><b className="st-pending">▶</b>у HEAD</span>
        <span className="calst"><b className="st-approved">▶</b>утверждено</span><span className="calst"><b className="st-published">▶</b>вышло</span>
        <span className="small muted">▶ рилс · ▦ пост · ▤ карусель · ◐ сторис · 🎬 съёмка</span></div>}
    </>}
    <div className="seg">{can && <button onClick={() => onNew()}>+ Публикация</button>}{can && <button className="ghost" onClick={() => onNew(null, true)}>+ Уже вышло</button>}
      <button className="ghost" onClick={() => exportCsv(ym)}>⬇ Выгрузить</button></div>
    {can && <p className="small muted">«+ Уже вышло» — внести то, что уже выложили (например сторис с 1-го числа): сразу «Вышло», без утверждения. Посты и рилс Instagram встают сами после ночного сбора.</p>}
  </div>
  {d?.recs?.length > 0 && <div className="card planrecs"><h3>Советы по плану</h3>
    {d.recs.map((r, i) => <div key={i} className={'planrec ' + r.tone}><span>{r.icon}</span><p>{r.text}</p></div>)}
    {d?.norms?.length > 0 && <div className="mktnorms"><button className="mktnormsum" aria-expanded={normsOpen} onClick={() => setNormsOpen(o => !o)}>
        <span className="small muted">Объём месяца по договору</span>
        <span className="small">{(() => { const b = d.norms.filter(n => n.behind).length; return b ? `отстаём по ${b} из ${d.norms.length}` : 'всё по плану' })()} {normsOpen ? '▴' : '▾'}</span></button>
      {normsOpen && d.norms.map(n => <div key={n.kind} className="mktnorm"><div><b>{n.title}{n.behind && <span className="badge hot">отстаёт</span>}</b><span className="small muted">в плане {n.planned} из {n.per_month} · вышло {n.done}</span></div>
        <i><em className={n.planned >= n.per_month ? 'ok' : ''} style={{ width: Math.min(100, n.per_month ? n.planned / n.per_month * 100 : 0) + '%' }} /><u style={{ width: Math.min(100, n.per_month ? n.done / n.per_month * 100 : 0) + '%' }} /></i></div>)}</div>}
    {d?.pillars && <Pillars g={d.pillars} />}
  </div>}
  <Conveyor onAdded={() => setTick(t => t + 1)} /></>
}

// «Вышло» (HEAD 07.12: «те что выложены тоже где-то должны храниться»): все вышедшие публикации за всё время —
// дата, площадка, текст, фото и ссылка на пост. Новые сверху, фильтр по площадке.
function PubArchive({ onOpen }) {
  const [d, setD] = useState(null)
  const [ch, setCh] = useState('')
  useEffect(() => { api('/mkt/posts?status=published').then(setD, e => setD({ items: [], err: e.message })) }, [])
  if (!d) return <p className="muted">Загрузка…</p>
  if (d.err) return <p className="small why">{d.err}</p>
  const chans = [...new Set(d.items.map(x => x.channel))]
  const items = d.items.filter(x => !ch || x.channel === ch).sort((a, b) => String(b.published_at || b.plan_date || '').localeCompare(String(a.published_at || a.plan_date || '')))
  return <>
    {chans.length > 1 && <div className="chips chfilter"><button className={!ch ? 'on' : ''} onClick={() => setCh('')}>Все площадки</button>
      {chans.map(k => <button key={k} className={ch === k ? 'on' : ''} onClick={() => setCh(k)}><ChTag ch={k} /> {d.channels?.[k] || k}</button>)}</div>}
    {!items.length ? <p className="muted small">Пока ничего не вышло.</p> : items.map(x => <div key={x.id}>
      <PostRow x={x} d={d} onOpen={onOpen} />
      {x.url && <a className="small pubLink" href={x.url} target="_blank" rel="noreferrer">открыть пост ↗</a>}</div>)}
  </>
}

const SHST = { proposed: 'ждёт ГИП', planned: 'стоит', done: 'снято' }
const ShootLine = ({ x }) => <div className="shootline small"><b>🎬 Съёмка{x.at_time ? ' ' + x.at_time : ''}</b> · {x.title}{x.object_id ? ` · №${x.object_id} ${x.object_title || ''}` : ''}
  <span className={'badge ' + (x.status === 'done' ? 'ok' : x.status === 'proposed' ? 'warn' : '')}>{SHST[x.status] || x.status}</span></div>

function MonthCal({ ym, by, shs = new Map(), sel, setSel, pcol, gaps }) {
  const today = isoD(new Date())
  const gap = new Set(gaps)
  return <div className="cal">
    <div className="calhd">{WD.map(w => <span key={w}>{w}</span>)}</div>
    <div className="calgrid">{monthDays(ym).map((dt, i) => {
      if (!dt) return <span key={'e' + i} className="calempty" />
      const xs = by.get(dt) || [], ss = shs.get(dt) || [], more = xs.length + ss.length - 4
      return <button key={dt} className={'calday' + (dt === today ? ' today' : '') + (dt === sel ? ' on' : '') + (dt < today ? ' past' : '') + (gap.has(dt) ? ' gap' : '')}
        aria-label={day(dt) + (xs.length ? `, публикаций ${xs.length}` : '') + (ss.length ? `, съёмок ${ss.length}` : '')} onClick={() => setSel(dt === sel ? null : dt)}>
        <span className="caln">{+dt.slice(8)}</span>
        <span className="calits">{ss.slice(0, 2).map(x => <span key={'s' + x.id} className="calit calshoot" title={'Съёмка: ' + x.title}><b>🎬</b><em>{x.title}</em></span>)}
          {xs.slice(0, 4 - Math.min(2, ss.length)).map(x => <span key={x.id} className={'calit st-' + x.status} style={{ '--pc': pcol(x) }} title={x.title + (x.person ? ` · в кадре ${x.person}` : '')}>
          <b>{x.status === 'published' ? '✓' : KIC[x.kind] || '•'}</b><ChTag ch={x.channel} /><em>{x.title}</em></span>)}
          {more > 0 && <span className="calmore">+{more}</span>}</span>
      </button>
    })}</div>
  </div>
}

function Weeks({ ym, by, d, pcol, onOpen, onNew }) {
  const days = monthDays(ym).filter(Boolean)
  const weeks = []
  days.forEach(dt => { const wd = (new Date(dt + 'T00:00').getDay() + 6) % 7; if (!weeks.length || wd === 0) weeks.push([]); weeks[weeks.length - 1].push(dt) })
  const per = Object.fromEntries((d.norms || []).map(n => [n.kind, n.per_month]))
  const KW = [['reels', 'рилс'], ['post', 'посты'], ['stories', 'сторис']]
  const today = isoD(new Date())
  return <div className="weeks">{weeks.map((w, i) => {
    const xs = w.flatMap(dt => by.get(dt) || [])
    const cnt = k => xs.filter(x => (k === 'post' ? ['post', 'carousel'] : [k]).includes(x.kind)).length
    const now = w.includes(today)
    return <div key={w[0]} className={'week' + (now ? ' now' : '')}>
      <div className="weekhd"><b>Неделя {i + 1}</b><span className="small muted">{+w[0].slice(8)}–{+w[w.length - 1].slice(8)} · {monthName(ym).split(' ')[0].toLowerCase()}</span>
        {now && <span className="badge ok">сейчас</span>}</div>
      <div className="weekbars">{KW.map(([k, t]) => { const need = per[k] ? Math.max(1, Math.round(per[k] * w.length / days.length)) : 0, n = cnt(k)
        return <div key={k} className={'weekbar' + (need && n < need ? ' short' : '')}><span>{t}</span><b>{n}{need ? ` из ${need}` : ''}</b>
          <i><em style={{ width: need ? Math.min(100, n / need * 100) + '%' : n ? '100%' : 0 }} /></i></div> })}</div>
      <div className="weekdays">{w.map(dt => { const ys = by.get(dt) || []
        return <div key={dt} className={'wday' + (ys.length ? '' : ' none') + (dt === today ? ' today' : '')}>
          <span className="wdl">{WD[(new Date(dt + 'T00:00').getDay() + 6) % 7]}<b>{+dt.slice(8)}</b></span>
          <div className="wdits">{ys.length ? ys.map(x => <button key={x.id} className={'wit st-' + x.status} style={{ '--pc': pcol(x) }} onClick={() => onOpen(x)}>
            <span className="witk">{KIC[x.kind] || '•'}</span><span className="witt"><b><ChTag ch={x.channel} /> {x.title}</b>
              <span className="small">{d.channels[x.channel]} · {d.kinds[x.kind]}{x.rubric ? ` · ${x.rubric}` : ''}</span>{x.person && <span className="small wcam">🎥 {x.person}</span>}</span>
            <span className={'badge ' + ST[x.status][1]}>{ST[x.status][0]}</span></button>)
            : onNew && dt >= today ? <button className="wadd" onClick={() => onNew(dt)}>+ добавить</button> : <span className="small muted">—</span>}</div></div> })}</div>
    </div>
  })}</div>
}

// Конвейер «объект → контент» (HEAD 03.12; Книга бренда, глава 6): сдали проект — набор публикаций из одной съёмки
function Conveyor({ onAdded }) {
  const [d, setD] = useState(null)
  const [msg, setMsg] = useState('')
  const [open, setOpen] = useState(null)
  const load = () => api('/mkt/conveyor').then(setD, () => setD({ items: [] }))
  useEffect(() => { load() }, [])
  if (!d?.items?.length) return null
  const act = async (o, x, what) => {
    setMsg('')
    try {
      const r = await api(`/mkt/conveyor/${o.id}/${what}`, { method: 'POST', body: { key: x.key } })
      if (what === 'plan') { setMsg(r.n > 1 ? `Сторис-пакет: ${r.n} сторис из лучших фото объекта — в плане на ${day(r.plan_date)}, черновиками. Открой в «Сторис», поправь и отправь на «Утверждаю».` : `«${x.title}» — в плане на ${day(r.plan_date)}, черновиком`); onAdded && onAdded() }
      load()
    } catch (e) { setMsg(e.message) }
  }
  return <div className="card conv">
    <b>С объектов: что выложить</b>
    <p className="small muted">Проект сдан — из одной съёмки делаем 5–8 публикаций (Книга бренда, глава 6). Красная метка — сколько публикаций с объекта ещё не поставлено в план, ниже — на какие площадки. Это не оценка «крутости». Нажми на объект — «В план» ставит черновик с датой.</p>
    {msg && <p className="small">{msg}</p>}
    {/* HEAD 03.12: «красивее, не списком» — галерея крупных плиток с лучшим фото объекта; на телефоне листается пальцем */}
    <div className="convgal">{d.items.map(o => <button key={o.id} className={'convtile' + (open === o.id ? ' on' : '')} aria-expanded={open === o.id}
        onClick={() => setOpen(open === o.id ? null : o.id)}>
      <span className="convimg" style={o.cover ? { backgroundImage: `url(${o.cover})` } : null}>{!o.cover && <span className="convph">{(o.title || '?')[0]}</span>}</span>
      <span className="convtop"><span className="convleft">{o.todo ? `ещё ${o.todo} в план` : 'всё в плане'}</span>
        {o.review?.status === 'got' && <span className="convstar">⭐ отзыв</span>}</span>
      <span className="convcap"><b>{o.title}</b><span className="small">№{o.id} · {o.city} · сдан {day(o.done_on)}</span>
        <span className="convchs">{Object.entries(o.items.filter(x => !x.post && !x.skip).reduce((m, x) => ({ ...m, [x.channel]: (m[x.channel] || 0) + 1 }), {}))
          .map(([k, n]) => <span key={k}><ChTag ch={k} />{n}</span>)}</span>
        <span className="convmat">{[['фото', o.material.photos], ['до', o.material.before], ['после', o.material.after], ['процесс', o.material.process], ['видео', o.material.video]]
          .map(([t, n]) => <i key={t} className={n ? '' : 'none'}>{t} {n}</i>)}</span></span>
    </button>)}</div>
    {d.items.filter(o => o.id === open).map(o => <div key={o.id} className="convpanel">
      <b>№{o.id} {o.title}: что выложить</b>
      {o.review?.status === 'got' ? <div className="small convrev">⭐ Отзыв клиента: «{o.review.answer || 'без текста'}»{o.review.files ? ` · файлов ${o.review.files}` : ''}</div>
        : o.review?.status === 'sent' ? <div className="small muted">⭐ Просьба об отзыве отправлена, ждём ответ</div> : null}
      <div className="convitems">{o.items.map(x => <div key={x.key} className={'convit' + (x.post ? ' done' : x.skip ? ' skip' : '')}>
        <div><span>{x.title}</span><div className="small muted">нужно: {x.need}</div></div>
        {x.post ? <span className="badge">в плане</span> : x.skip ? <span className="small muted">не будем</span> : d.can && <div className="convbtns">
          <button className="mini" onClick={() => act(o, x, 'plan')}>В план</button>
          <button className="ghost mini" onClick={() => act(o, x, 'skip')}>Не будем</button></div>}</div>)}</div>
    </div>)}
  </div>
}

// Сетка столпов (Книга бренда, HEAD 03.12): доля месяца по пяти столпам — сколько надо и сколько в плане. Реклама не считается.
function Pillars({ g }) {
  const [open, setOpen] = useState(false)
  const short = g.items.filter(x => x.short > 0)
  return <div className="mktnorms pillars"><button className="mktnormsum" aria-expanded={open} onClick={() => setOpen(o => !o)}>
      <span className="small muted">Столпы Книги бренда (лента и рилс)</span>
      <span className="small">{!g.total ? 'пока пусто' : short.length ? 'не хватает: ' + short.map(x => `${x.title} +${x.short}`).join(', ') : 'баланс ок'} {open ? '▴' : '▾'}</span></button>
    {open && <>{g.items.map(x => <div key={x.title} className="mktnorm"><div><b>{x.title} <span className="small muted">{x.share}%</span>{x.short > 0 && <span className="badge hot">+{x.short}</span>}</b>
        <span className="small muted">в плане {x.planned} из {x.need} · вышло {x.done}</span></div>
      <i><em className={x.planned >= x.need ? 'ok' : ''} style={{ width: Math.min(100, x.need ? x.planned / x.need * 100 : x.planned ? 100 : 0) + '%' }} /><u style={{ width: Math.min(100, x.need ? x.done / x.need * 100 : 0) + '%' }} /></i>
      <span className="small muted">{x.about}</span></div>)}
      {g.none > 0 && <p className="small why">Без столпа и рубрики: {g.none}. Поставь рубрику или столп в публикации.</p>}</>}
  </div>
}

function PostRow({ x, d, onOpen }) {
  const f = x.files[0] || x.srcs?.[0]
  return <div className="mitem mktrow" onClick={() => onOpen(x)}>
    <span className="mthumb">{f?.thumb ? <img src={f.thumb} alt="" loading="lazy" /> : <span>{x.kind === 'stories' ? '◐' : x.kind === 'post' || x.kind === 'carousel' ? '▦' : '▶'}</span>}</span>
    <div className="mbody"><b><ChTag ch={x.channel} /> {x.title}</b>
      <div className="small muted">{d.channels[x.channel]} · {d.kinds[x.kind]}{x.rubric ? ` · ${x.rubric}` : ''}{x.pillar || x.pillar_auto ? ` · ${x.pillar || x.pillar_auto}` : ''}{x.object_title ? ` · №${x.object_id} ${x.object_title}` : ''}{x.person ? ` · 🎥 ${x.person}` : ''}{x.code ? ` · «${x.code}»${x.code_leads ? ` → заявок ${x.code_leads}` : ''}` : ''}</div>
      <span className={'badge ' + ST[x.status][1]} style={{ marginLeft: 0 }}>{ST[x.status][0]}</span>
      {x.result && <span className={'badge ' + (x.result === 'good' ? 'ok' : 'hot')}>{x.result === 'good' ? 'дала результат' : 'без результата'}</span>}
      {x.status === 'rejected' && x.review_note && <div className="small why">{x.reviewer || 'HEAD'}: {x.review_note}</div>}
    </div>
  </div>
}

// Реклама (HEAD 07.12): бриф и разбор креатива ИИ по Книге бренда — видят автор и тот, кто утверждает.
const ADV = { 'запускать': 'ok', 'поправить': 'warn', 'не запускать': 'hot' }
function AdBriefView({ x }) {
  const [r, setR] = useState({ review: x.ad_review, running: false })
  const [tick, setTick] = useState(0)
  const load = () => api(`/mkt/posts/${x.id}/ad_review`).then(setR, () => {})
  useEffect(() => { if (!r.running) return; const t = setTimeout(() => { load(); setTick(n => n + 1) }, 4000); return () => clearTimeout(t) }, [r.running, tick])
  useEffect(() => { if (x.status !== 'draft' && !x.ad_review) load() }, [x.id])
  const go = () => api(`/mkt/posts/${x.id}/ad_review`, { method: 'POST', body: {} }).then(() => setR(v => ({ ...v, running: true, error: null })), e => setR(v => ({ ...v, error: e.message })))
  const b = x.ad_brief || {}, v = r.review
  return <div className="adbrief">
    <p className="small"><b>Аудитория:</b> {b.audience || '—'}</p>
    <p className="small muted">Бюджет {b.budget_day ? `${b.budget_day} $ в день` : '—'}{b.days ? ` · ${b.days} дн. (≈ ${Math.round(b.budget_day * b.days)} $)` : ''}{b.goal ? ` · цель: ${b.goal}` : ''}</p>
    {v ? <div className="adrev"><div className="mktadh"><b>Разбор креатива: {v.score}/10</b><span className={'badge ' + (ADV[v.verdict] || '')}>{v.verdict}</span></div>
      {v.strong && <p className="small">👍 {v.strong}</p>}
      {v.issues?.length > 0 && <ul className="small">{v.issues.map((t, i) => <li key={i}>{t}</li>)}</ul>}
      {v.fix && <p className="small why">Что поменять: {v.fix}</p>}</div>
      : r.running ? <p className="small muted">ИИ разбирает креатив по Книге бренда, до минуты. Можно закрыть — разбор сохранится.</p> : null}
    {r.error && <p className="small why">{r.error}</p>}
    {!r.running && <button className="ghost mini" onClick={go}>{v ? '↻ Разобрать заново' : '🔍 Разобрать креатив'}</button>}
  </div>
}

function PostSheet({ post, head, mine, canResult, onClose, onEdit, onChanged }) {
  const [d, setD] = useState(null)
  const [msg, setMsg] = useState('')
  const [url, setUrl] = useState('')
  const [note, setNote] = useState('')
  const [del, setDel] = useState(false)
  const [view, setView] = useState(null)
  useEffect(() => { api('/mkt/dict').then(setD, () => setD({ channels: {}, kinds: {} })) }, [])
  const x = post
  const act = (path, body) => { setMsg(''); api(`/mkt/posts/${x.id}/${path}`, { method: 'POST', body: body || {} }).then(onChanged, e => setMsg(e.message)) }
  return <Sheet title={x.title} onClose={onClose}>
    <span className={'badge ' + ST[x.status][1]} style={{ marginLeft: 0 }}>{ST[x.status][0]}</span>
    <p className="small muted">{day(x.plan_date)} · {d?.channels[x.channel]} · {d?.kinds[x.kind]}{x.rubric ? ` · ${x.rubric}` : ''}{x.object_title ? ` · №${x.object_id} ${x.object_title}` : ''} · {x.author}</p>
    {x.caption && <p className="mktcap">{x.caption}</p>}
    {x.files.length > 0 && <div className="mktfiles">{x.files.map(f => <button key={f.id} className="mthumb" onClick={() => setView(f)}>
      {f.thumb ? <img src={f.thumb} alt="" loading="lazy" /> : <span>▶</span>}</button>)}</div>}
    {[['srcs', 'Исходники'], ['drafts', 'Монтаж']].map(([k, t]) => x[k]?.length > 0 && <div key={k}><p className="small muted">{t} · {x[k].length}</p>
      <div className="mktfiles">{x[k].map(f => <button key={f.id} className="mthumb" onClick={() => setView(f)}>{f.thumb ? <img src={f.thumb} alt="" loading="lazy" /> : <span>▶</span>}</button>)}</div></div>)}
    {x.kind === 'ad' && <AdBriefView x={x} />}
    {x.out_saved && <p className={'small ' + (x.out_saved.startsWith('не ') ? 'why' : 'muted')}>Финал: {x.out_saved}</p>}
    {x.review_note && <p className="small why">{x.reviewer || 'HEAD'}: {x.review_note}</p>}
    {x.checked && <p className="small muted">Проверено: {x.checked}</p>}
    {x.url && <p className="small"><a href={x.url} target="_blank" rel="noreferrer">Открыть публикацию ›</a></p>}
    {msg && <p className="small why">{msg}</p>}
    {head && x.status === 'pending' && <>
      <div className="seg"><button onClick={() => act('review', { approve: true })}>Утверждаю</button>
        <button className="ghost" onClick={() => note.trim() ? act('review', { approve: false, note }) : setMsg('Напиши, что не так, — увидит автор.')}>Вернуть</button></div>
      <input placeholder="Что не так (для «Вернуть»)" value={note} onChange={e => setNote(e.target.value)} /></>}
    {mine && ['draft', 'rejected'].includes(x.status) && <div className="seg"><button onClick={() => act('submit')}>Отправить на утверждение</button><button className="ghost" onClick={onEdit}>Править</button></div>}
    {mine && x.status === 'approved' && <><label className="muted small">Ссылка на вышедшую публикацию</label>
      <input placeholder="https://instagram.com/…" value={url} onChange={e => setUrl(e.target.value)} />
      <button onClick={() => act('published', { url })}>Вышло</button></>}
    {['approved', 'published'].includes(x.status) && x.files.some(isVid) && <button className="ghost" onClick={() => {
      download(x.files.find(isVid)); copyText(x.caption || '').then(ok => setMsg(ok ? 'Видео скачивается, текст скопирован. Открой TikTok и вставь.' : 'Видео скачивается. Текст скопируй из блока выше.')) }}>♪ Для TikTok: видео и текст</button>}
    {canResult && x.status === 'published' && <Result x={x} act={act} />}
    {mine && x.status !== 'published' && <button className="ghost mini" onClick={() => del ? act('cancel') : setDel(true)}>{del ? 'Точно удалить? Нажми ещё раз' : '🗑 Удалить публикацию'}</button>}
    <Viewer f={view} onClose={() => setView(null)} />
  </Sheet>
}

function Editor({ post, onlyAd, onClose, onSaved }) {
  const [d, setD] = useState(null)
  const [objs, setObjs] = useState([])
  const [b, setB] = useState({ title: post.title || '', channel: post.channel || 'instagram', kind: post.kind || (onlyAd ? 'ad' : 'reels'), plan_date: post.plan_date || '',
    caption: post.caption || '', url: '', brief: { audience: '', budget_day: '', days: '', goal: 'переписки', ...(post.ad_brief || {}) }, object_id: post.object_id || '', rubric_id: post.rubric_id || '', pillar: post.pillar || '', code: post.code || '', person_id: post.person_id || '', files: post.files || [], srcs: post.srcs || [], drafts: post.drafts || [] })
  const [rubs, setRubs] = useState([])
  const [cam, setCam] = useState([])   // кто в кадре: люди с «ролью в кадре» сверху
  const [pick, setPick] = useState(null)   // 'srcs' | 'files' — что выбираем из «Медиа»
  const [msg, setMsg] = useState('')
  const [up, setUp] = useState(null)   // доля загруженного, пока файл идёт на Диск
  const addReady = async (list, slot) => {   // slot: 'drafts' — монтаж, 'files' — финал
    setMsg('')
    for (const file of list) {
      setUp(0)
      try { const f = await uploadReady(file, setUp); setB(s => ({ ...s, [slot]: [...s[slot], f] })) }
      catch (e) { setMsg(`${file.name}: ${e.message}`) }
    }
    setUp(null)
  }
  useEffect(() => { api('/mkt/dict').then(setD, e => setMsg(e.message)); api('/objects').then(setObjs, () => {}); api('/mkt/rubrics').then(setRubs, () => {}); api('/mkt/series').then(r => setCam(r.people || []), () => {}) }, [])
  const set = (k, v) => setB(s => ({ ...s, [k]: v }))
  const save = then => {
    if (up !== null) return setMsg('Дождись конца загрузки.')
    if (!b.title.trim()) return setMsg('Напиши, что это за публикация.')
    if (post.out && !b.plan_date) return setMsg('Укажи, когда вышло.')
    const body = { title: b.title, channel: b.channel, kind: b.kind, plan_date: b.plan_date || null, caption: b.caption || null, ...(post.out ? { out: true, url: b.url.trim() || null } : {}), ...(b.kind === 'ad' ? { ad_brief: b.brief } : {}),
      object_id: b.object_id ? +b.object_id : null, rubric_id: b.rubric_id && b.kind !== 'ad' ? +b.rubric_id : null, pillar: b.kind !== 'ad' && b.pillar || null, code: b.code.trim() || null, person_id: b.person_id ? +b.person_id : null, file_ids: b.files.map(f => f.id), src_ids: b.srcs.map(f => f.id), draft_ids: b.drafts.map(f => f.id) }
    api(post.id ? `/mkt/posts/${post.id}` : '/mkt/posts', { method: 'POST', body }).then(then || onSaved, e => setMsg(e.message))
  }
  if (pick) return <Sheet title={pick === 'srcs' ? 'Исходники из «Медиа»' : 'Финал из «Медиа»'} onClose={() => setPick(null)}>
    <Media picked={b[pick]} onPick={files => { set(pick, files); setPick(null) }} /></Sheet>
  const row = k => b[k].length > 0 && <div className="mktfiles">{b[k].map(f => <span key={f.id} className="mthumb">{f.thumb ? <img loading="lazy" src={f.thumb} alt="" /> : <span>▶</span>}
    <button className="mktdel" aria-label="Убрать" onClick={() => set(k, b[k].filter(x => x.id !== f.id))}>×</button></span>)}</div>
  const upBtn = (slot, text) => <label className={'photo mktup' + (up !== null ? ' busy' : '')}>{up !== null ? `Загрузка… ${Math.round(up * 100)}%` : text}
    <input type="file" accept="video/*,image/*" multiple hidden disabled={up !== null} onChange={e => { const fs = [...e.target.files]; e.target.value = ''; addReady(fs, slot) }} /></label>
  const ad = b.kind === 'ad'
  const send = () => {   // креатив: сохранить и сразу HEAD (HEAD 24.12)
    if (up !== null) return setMsg('Дождись конца загрузки.')
    if (!b.title.trim()) return setMsg('Напиши название креатива.')
    if (!b.files.length) return setMsg('Загрузи хотя бы один макет.')
    if (!String(b.brief.audience || '').trim() || !b.brief.budget_day) return setMsg('Заполни бриф: аудитория и бюджет в день.')
    if (!b.plan_date) return setMsg('Поставь дату запуска.')
    save(x => api(`/mkt/posts/${x.id}/submit`, { method: 'POST' }).then(onSaved, e => { setMsg(e.message); onSaved(x) }))
  }
  return <Sheet title={ad ? (post.id ? 'Правка креатива' : 'Новый креатив') : post.id ? 'Правка публикации' : post.out ? 'Уже вышло' : 'Новая публикация'} onClose={onClose}>
    {post.out && <p className="small muted">Внеси то, что уже выложено: сразу встанет «Вышло» с пометкой «внесено задним числом», утверждать не нужно. Скрин или файл можно приложить ниже, в «Финал».</p>}
    <label className="muted small">{ad ? 'Креатив' : post.out ? 'Что вышло' : 'Что выходит'}</label>
    <input placeholder={ad ? 'Например: «Роспись стен для бизнеса», 5 макетов' : 'Например: рилс «Кафе до/после»'} value={b.title} onChange={e => set('title', e.target.value)} />
    {ad && <><BrandMemo open={!post.id} /><h3 className="mktpart">Макеты · {b.files.length}</h3>{row('files')}{upBtn('files', '⬆ Загрузить макеты (можно несколько)')}
      <button className="ghost" onClick={() => setPick('files')}>🎬 Макет из «Медиа»</button></>}
    {d && <><label className="muted small">Где</label>
      <div className="chips">{Object.entries(d.channels).map(([k, t]) => <button key={k} className={b.channel === k ? 'on' : ''} onClick={() => set('channel', k)}>{t}</button>)}</div>
      <label className="muted small">Формат</label>
      <div className="chips">{Object.entries(d.kinds).filter(([k]) => !onlyAd || k === 'ad').map(([k, t]) => <button key={k} className={b.kind === k ? 'on' : ''} onClick={() => set('kind', k)}>{t}</button>)}</div></>}
    {b.kind !== 'ad' && rubs.length > 0 && <><label className="muted small">Рубрика</label>
      <select value={b.rubric_id} onChange={e => set('rubric_id', e.target.value)}><option value="">Без рубрики (не попадёт в «Итоги» по рубрикам)</option>
        {rubs.map(r => <option key={r.id} value={r.id}>{r.title}</option>)}</select>
      <label className="muted small">Столп контента</label>
      <div className="chips">{['', 'Работы', 'Экспертность', 'Закулисье', 'Продажа', 'Вовлечение'].map(t => <button key={t} className={b.pillar === t ? 'on' : ''} onClick={() => set('pillar', t)}>
        {t || 'по рубрике' + ((x => x ? ` (${x})` : '')(rubs.find(r => r.id === +b.rubric_id)?.pillar))}</button>)}</div></>}
    {b.kind !== 'ad' && cam.length > 0 && <><label className="muted small">Кто в кадре</label>
      <select aria-label="Кто в кадре в публикации" value={b.person_id} onChange={e => set('person_id', e.target.value)}><option value="">— никто / не важно —</option>
        {cam.map(x => <option key={x.id} value={x.id}>{x.full_name}{x.on_camera ? ` — ${x.on_camera}` : ''}</option>)}</select></>}
{!post.out && <><label className="muted small">Кодовое слово для заявок</label>
    <input placeholder="Одно слово, скажем ЛОФТ — в призыв «Напишите «ЛОФТ»»" maxLength={20} value={b.code} onChange={e => set('code', e.target.value.toUpperCase().replace(/\s/g, ''))} />
    <p className="small muted">Клиент напишет слово в директ или WhatsApp — бот засчитает заявку этой публикации («Итоги» → «Откуда заявки»).</p></>}
    {b.kind === 'ad' && <div className="adbrief"><h3 className="mktpart">Бриф рекламы</h3>
      <p className="small muted">Запускаешь в Ads Manager сама. Сюда — что запускаешь: креатив утвердят HEAD или Алина, ИИ заранее разберёт его по Книге бренда.</p>
      <label className="muted small">Аудитория</label>
      <textarea rows={2} placeholder="Кто: владельцы кафе и ресторанов, Астана, 25–55, интересы: ресторанный бизнес" value={b.brief.audience} onChange={e => set('brief', { ...b.brief, audience: e.target.value })} />
      <div className="pair"><div><label className="muted small">Бюджет в день, $</label>
        <input inputMode="decimal" placeholder="10" value={b.brief.budget_day ?? ''} onChange={e => set('brief', { ...b.brief, budget_day: e.target.value.replace(',', '.').replace(/[^\d.]/g, '') })} /></div>
        <div><label className="muted small">Дней</label>
        <input inputMode="numeric" placeholder="7" value={b.brief.days ?? ''} onChange={e => set('brief', { ...b.brief, days: e.target.value.replace(/[^\d]/g, '') })} /></div></div>
      <label className="muted small">Цель</label>
      <div className="chips">{['переписки', 'заявки с формы', 'охват'].map(g => <button key={g} className={b.brief.goal === g ? 'on' : ''} onClick={() => set('brief', { ...b.brief, goal: g })}>{g}</button>)}</div></div>}
    <label className="muted small">{ad ? 'Когда запуск' : post.out ? 'Когда вышло' : 'Дата выхода'}</label>
    <input type="date" value={b.plan_date} max={post.out ? isoD(new Date()) : undefined} onChange={e => set('plan_date', e.target.value)} />
    {post.out && <><label className="muted small">Ссылка на пост или сторис (если есть)</label>
      <input placeholder="https://www.instagram.com/…" value={b.url} onChange={e => set('url', e.target.value)} /></>}
    <label className="muted small">{ad ? 'Текст объявления (если есть)' : 'Текст публикации'}</label>
    <textarea rows={4} placeholder="Подпись, хэштеги, призыв" value={b.caption} onChange={e => set('caption', e.target.value)} />
    <label className="muted small">Проект (если про объект)</label>
    <select value={b.object_id} onChange={e => set('object_id', e.target.value)}><option value="">Не про проект</option>
      {objs.map(o => <option key={o.id} value={o.id}>№{o.id} {o.title}</option>)}</select>
    {!ad && <><h3 className="mktpart">1 · Исходники · {b.srcs.length}</h3>
    <p className="small muted">Из чего монтируешь. В «Медиа» они станут «в работе», после выхода — «вышло».</p>
    {row('srcs')}
    <button className="ghost" onClick={() => setPick('srcs')}>🎬 Выбрать исходники из «Медиа»</button>
    <h3 className="mktpart">2 · Монтаж · {b.drafts.length}</h3>
    <p className="small muted">Черновые версии. Лежат в «02 КОНТЕНТ / 00 В работе».</p>
    {row('drafts')}
    {upBtn('drafts', '⬆ Загрузить черновую версию')}
    <h3 className="mktpart">3 · Финал · {b.files.length}</h3>
    <p className="small muted">Что выходит. После «Утверждаю» HEAD файл сам ляжет в «03 ВЫШЛО / год / месяц» с именем «сделка_дата_формат_название».</p>
    {row('files')}
    {upBtn('files', '⬆ Загрузить финал (рилс, сторис, баннер)')}
    <button className="ghost" onClick={() => setPick('files')}>🎬 Финал из «Медиа»</button></>}
    {msg && <p className="small why">{msg}</p>}
    {ad && ['draft', 'rejected', undefined].includes(post.status) && <button onClick={send}>Отправить HEAD на утверждение</button>}
    <button className={ad ? 'ghost' : ''} onClick={() => save()}>{ad ? 'Сохранить черновиком' : 'Сохранить'}</button>
    {!ad && <p className="small muted">Сохранится черновиком. На утверждение уйдёт, когда нажмёшь «Отправить на утверждение».</p>}
  </Sheet>
}

// «Медиа»: весь материал с объектов от команды (кроме возвращённого HEAD); «Лучшее» — только утверждённое HEAD (Продакшн).
// С onPick — выбор материала для публикации.
// Исходник от агентства — прямо в рубрику на Диске («02 КОНТЕНТ / рубрика / Исходники / дата название»), частями, с докачкой.
function uploadSrc(file, where, onProgress) {
  return api('/mkt/src/uploads', { method: 'POST', body: { client_uid: uuid(), name: file.name, mime: file.type || 'application/octet-stream', size: file.size, ...where } })
    .then(r => r.done ? r : sendToGoogle(r.upload_url, file, onProgress).then(g => api(`/mkt/src/uploads/${r.file_id}/done`, { method: 'POST', body: { drive_id: g.id } })))
}

const MSTATE = { free: ['Свободно', ''], work: ['В работе', 'warn'], out: ['Вышло', 'ok'] }   // статус материала (HEAD 26.11)

function Media({ picked, onPick, canUp, head }) {
  const [sync, setSync] = useState(null)   // HEAD 26.11: подтянуть «МЕДИА» сделок с Диска — {added, left, busy, err}
  const pull = async () => {
    let added = 0
    setSync({ added, left: null, busy: true })
    try {
      for (let i = 0; i < 200; i++) {
        const r = await api('/mkt/library/sync?limit=15', { method: 'POST' })
        added += r.added
        setSync({ added, left: r.left, busy: r.left > 0 })
        if (!r.left || !r.done) break
      }
      // HEAD 30.11: рубрики «02 КОНТЕНТ» и готовое «03 ВЫШЛО» — тоже в «Медиа», чтобы агентству не нужен был Диск
      for (let c = 0, i = 0; c != null && i < 100; i++) {
        setSync({ added, left: null, busy: true, drive: true })
        const r = await api('/mkt/library/sync_drive?cursor=' + c, { method: 'POST' })
        added += r.added; c = r.next
      }
      setSync({ added, left: 0, busy: false })
    } catch (e) { setSync(s => ({ ...s, busy: false, err: e.message })) }
    setSync(s => ({ ...s, busy: false })); setTick(t => t + 1)
  }
  const [up, setUp] = useState(null)   // {mode: obj|rub, obj, rub, title, type, pct, msg}
  const [objsAll, setObjsAll] = useState(null)
  const [type, setType] = useState(onPick ? 'reels' : '')
  const [best, setBest] = useState(false)
  const [src, setSrc] = useState('')
  const [by, setBy] = useState('proj')
  const [d, setD] = useState(null)
  const [f, setF] = useState({ q: '', year: '', city: '', tag: '', cat: '', sub: '', vid: '', state: '', stage: '' })    // поиск и фильтры (HEAD 24.11; вид и статус — 26.11)
  const [tagsOf, setTagsOf] = useState(null)
  const [outOf, setOutOf] = useState(null)   // «Уже выходило» (HEAD 01.12): готовый ролик → вышедшая публикация
  const [open, setOpen] = useState(null)
  const [sel, setSel] = useState(picked || [])
  const [tick, setTick] = useState(0)
  const [hs, setHs] = useState(null)       // HEAD 07.12: выбор хлама — Set id; null — обычный просмотр
  useEffect(() => { setHs(null) }, [src])
  const hideIds = async (ids, hide) => { await api('/mkt/files/hide', { method: 'POST', body: { ids, hide } }); setHs(null); setOpen(null); setTick(t => t + 1) }
  useEffect(() => {
    const t = setTimeout(() => {
      const qs = new URLSearchParams({ ...(type ? { type } : {}), ...(src ? { src } : {}), ...(best ? { best: 1 } : {}), ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)) })
      api('/mkt/library?' + qs).then(setD, e => setD({ items: [], err: e.message, rubrics: [], years: [], cities: [] }))
    }, f.q ? 350 : 0)
    return () => clearTimeout(t)
  }, [type, src, best, f, tick])
  const items = d ? d.items : []
  const rname = id => (d?.rubrics || []).find(r => r.id === id)?.title
  const groups = useMemo(() => {
    const m = new Map()
    for (const x of items) { const [k, t] = mgroup(x, by, rname); if (!m.has(k)) m.set(k, [k, t, []]); m.get(k)[2].push(x) }
    const out = [...m.values()]
    return by === 'month' ? out.sort((a, b) => b[0].localeCompare(a[0])) : out
  }, [d, by])
  const on = x => sel.some(s => s.id === x.id)
  const flip = x => setSel(s => on(x) ? s.filter(y => y.id !== x.id) : [...s, x])
  const send = async e => {
    const fs = [...e.target.files]; e.target.value = ''; let msg = ''
    for (const file of fs) {
      setUp(u => ({ ...u, pct: 0 }))
      try {
        if (up.mode === 'rub') await uploadSrc(file, { rubric_id: +up.rub, title: up.title }, pct => setUp(u => ({ ...u, pct })))
        else await uploadBig(+up.obj, 'media', file, pct => setUp(u => ({ ...u, pct })), { media_type: up.type })
      } catch (err) { msg = `${file.name}: ${err.message}` }
    }
    setUp(u => ({ ...u, pct: null, msg: msg || `Загружено: ${fs.length}. ${up.mode === 'rub' ? 'Лежит в папке рубрики «Исходники».' : 'Лежит в папке сделки «МЕДИА / Отчёты».'}` }))
    setType(up.type); setBest(false); setTick(t => t + 1)
  }
  return <div className={onPick ? '' : 'card'}>
    {!onPick && <p className="small muted">Материал с объектов и исходники по рубрикам. Ищи по проекту, городу, году или метке. «Лучшее» — то, что HEAD утвердил в «Продакшн».</p>}
    {!onPick && head && <div className="small">{sync?.busy ? <span className="muted">{sync.drive ? 'Читаю рубрики и «Вышло»…' : 'Читаю папки сделок…'} добавлено {sync.added}{sync.left != null ? `, осталось сделок ${sync.left}` : ''}</span>
      : <><button className="ghost" onClick={pull}>⟳ Подтянуть с Диска</button>{sync && <span className="muted"> {sync.err || `Добавлено файлов: ${sync.added}`}</span>}</>}</div>}
    {!onPick && canUp && !up && <button className="ghost" onClick={() => { setUp({ mode: 'obj', obj: '', rub: '', title: '', type: 'video', pct: null, msg: '' }); if (!objsAll) api('/objects').then(setObjsAll, () => setObjsAll([])) }}>⬆ Загрузить снятое</button>}
    {up && <div className="mktupbox">
      <label className="muted small">Где снимали?</label>
      <div className="chips">{[['obj', 'На проекте (объект)'], ['rub', 'Без проекта: студия, улица, бренд']].map(([k, t]) => <button key={k} className={up.mode === k ? 'on' : ''} onClick={() => setUp({ ...up, mode: k, msg: '' })}>{t}</button>)}</div>
      <p className="small muted">{up.mode === 'rub' ? 'Ляжет на Диск: «02 КОНТЕНТ / рубрика / Исходники / дата + что снимали».' : 'Ляжет на Диск в папку сделки: «МЕДИА / Отчёты». В «Медиа» — в карточке этого проекта.'}</p>
      {up.mode === 'rub' ? <>
        <label className="muted small">Рубрика</label>
        <select value={up.rub} onChange={e => setUp({ ...up, rub: e.target.value })}><option value="">— выбери рубрику —</option>
          {(d?.rubrics || []).filter(r => !r.project).map(r => <option key={r.id} value={r.id}>{r.title}</option>)}</select>
        <label className="muted small">Что снимали</label>
        <input placeholder="Например: интервью с художником" maxLength={80} value={up.title} onChange={e => setUp({ ...up, title: e.target.value })} />
      </> : <>
        <label className="muted small">Проект</label>
        <select value={up.obj} onChange={e => setUp({ ...up, obj: e.target.value })}><option value="">— выбери проект —</option>
          {(objsAll || []).map(o => <option key={o.id} value={o.id}>№{o.id} {o.title}</option>)}</select>
      </>}
      <div className="chips">{[['video', 'Видео'], ['photo', 'Фото']].map(([k, t]) => <button key={k} className={up.type === k ? 'on' : ''} onClick={() => setUp({ ...up, type: k })}>{t}</button>)}</div>
      {(up.mode === 'rub' ? up.rub && up.title.trim() : up.obj) ? <label className={'photo mktup' + (up.pct !== null ? ' busy' : '')}>{up.pct !== null ? `Загрузка… ${Math.round(up.pct * 100)}%` : '⬆ Выбрать файлы'}
        <input type="file" accept={up.type === 'photo' ? 'image/*' : 'video/*'} multiple hidden disabled={up.pct !== null} onChange={send} /></label>
        : <p className="small muted">{up.mode === 'rub' ? 'Выбери рубрику и напиши, что снимали: так назовётся папка.' : 'Выбери проект.'}</p>}
      {up.msg && <p className="small muted">{up.msg}</p>}
      <button className="ghost mini" onClick={() => setUp(null)}>Закрыть</button></div>}
    {!onPick && d?.counts && <div className="mcounts">{[['total', 'Всего'], ['proj', 'Проекты'], ['shift', 'Живое со смен'], ['rub', 'Рубрики'], ['out', 'Вышло'], ['brand', 'Бренд'], ...(d.can_hide ? [['hidden', '🙈 Скрытые']] : [])].map(([k, t]) =>
      <button key={k} className={'mstat' + ((src || 'total') === k ? ' on' : '')} onClick={() => setSrc(k === 'total' ? '' : k)}><span>{t}</span><b>{(d.counts[k] || 0).toLocaleString('ru-RU')}</b></button>)}
      <span className="small muted mlast">Подтягивается с Диска сам каждую ночь{d.last_sync ? ` · последний раз ${new Date(d.last_sync.at).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}, новых ${d.last_sync.added}` : ''}</span></div>}
    <div className="seg">{(onPick ? MTYPES : [['', 'Всё'], ...MTYPES]).map(([k, t]) => <button key={k} className={type === k ? '' : 'ghost'} onClick={() => setType(k)}>{t}</button>)}</div>
    {src === 'shift' && <p className="small muted">Живое со смен: фото и видео, которые бригада снимает до, во время и после работы. Сырое, зато настоящее — для сторис и закулисья. В обложки и Threads не берётся.</p>}
    <input className="mktsearch" type="search" placeholder="Поиск: проект, город, название" value={f.q} onChange={e => setF({ ...f, q: e.target.value })} />
    <div className="mktfilters">
      <select aria-label="Категория проекта" value={f.cat} onChange={e => setF({ ...f, cat: e.target.value, sub: '' })}><option value="">Категория проекта</option>
        {(d?.cats || []).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
      {f.cat && <select aria-label="Подкатегория" value={f.sub} onChange={e => setF({ ...f, sub: e.target.value })}><option value="">Все подкатегории</option>
        {((d?.cats || []).find(c => c.id === f.cat)?.subs || []).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select>}
      <select aria-label="Рубрика" value={f.tag} onChange={e => setF({ ...f, tag: e.target.value })}><option value="">Рубрика</option>
        {(d?.rubrics || []).map(r => <option key={r.id} value={r.id}>{r.title}</option>)}</select>
      <select aria-label="Год" value={f.year} onChange={e => setF({ ...f, year: e.target.value })}><option value="">Год</option>
        {(d?.years || []).map(y => <option key={y} value={y}>{y}</option>)}</select>
      <select aria-label="Город" value={f.city} onChange={e => setF({ ...f, city: e.target.value })}><option value="">Город</option>
        {(d?.cities || []).map(c => <option key={c} value={c}>{c}</option>)}</select>
      <select aria-label="Вид" value={f.vid} onChange={e => setF({ ...f, vid: e.target.value })}><option value="">Сырое и готовое</option>
        <option value="raw">Сырое</option><option value="ready">Готовое</option></select>
      <select aria-label="Статус" value={f.state} onChange={e => setF({ ...f, state: e.target.value })}><option value="">Любой статус</option>
        {Object.entries(MSTATE).map(([k, [t]]) => <option key={k} value={k}>{t}</option>)}</select>
      <select aria-label="Этап" value={f.stage} onChange={e => setF({ ...f, stage: e.target.value })}><option value="">Любой этап</option>
        {['до', 'процесс', 'после', 'готово'].map(k => <option key={k} value={k}>{k[0].toUpperCase() + k.slice(1)}</option>)}<option value="брак">⚠ Брак по Книге бренда</option></select></div>
    <div className="chips"><button className={best ? '' : 'on'} onClick={() => setBest(false)}>Всё</button><button className={best ? 'on' : ''} onClick={() => setBest(true)}>★ Лучшее</button>
      {!onPick && <><span className="small muted mgl">Группировать:</span>{MGROUP.map(([k, t]) => <button key={k} className={by === k ? 'on' : ''} onClick={() => setBy(k)}>{t}</button>)}</>}
      {!onPick && d?.can_hide && <button className={hs ? 'on' : ''} onClick={() => setHs(hs ? null : new Set())}>{hs ? 'Отмена выбора' : src === 'hidden' ? '↩ Выбрать, чтобы вернуть' : '🙈 Выбрать хлам'}</button>}</div>
    {hs && <div className="mhidebar"><span className="small">{hs.size ? `Выбрано: ${hs.size}` : 'Нажимай на плитки, чтобы выбрать'}</span>
      <button className="mini" disabled={!hs.size} onClick={() => hideIds([...hs], src !== 'hidden')}>{src === 'hidden' ? `Вернуть в «Медиа» (${hs.size})` : `Скрыть (${hs.size})`}</button></div>}
    {src === 'hidden' && <p className="small muted">Скрытое не видно никому в «Медиа» и не возвращается ночной подтяжкой. На Диске файлы на месте.</p>}
    {!d ? <p className="muted">Загрузка…</p> : d.err ? <p className="small why">{d.err}</p> : !items.length ? <p className="muted small">Пока пусто.</p> :
      !onPick ? groups.map(([k, title, xs]) => <div key={k} className="mgrp">
        <div className="mgrph"><b>{title}</b><span className="small muted">{xs.filter(x => !isVid(x)).length} фото · {xs.filter(isVid).length} видео</span></div>
        <div className="mgrid">{xs.map(x => <MTile key={x.id} x={x} sel={hs?.has(x.id)} onOpen={() => hs ? setHs(h => { const n = new Set(h); n.has(x.id) ? n.delete(x.id) : n.add(x.id); return n }) : setOpen(x)} />)}</div></div>) :
      items.map(x => <div key={x.id} className={'mitem' + (onPick && on(x) ? ' picked' : '')}>
        <button className="mthumb" onClick={() => onPick ? flip(x) : setOpen(x)}>{x.thumb ? <img src={x.thumb} alt="" loading="lazy" /> : <span>{onPick && on(x) ? '✓' : '▶'}</span>}</button>
        <div className="mbody"><a onClick={() => onPick ? flip(x) : setOpen(x)}><b>{x.name}</b></a>
          <div className="small muted">{x.state && x.state !== 'free' && <span className={'badge ' + MSTATE[x.state][1]} style={{ marginLeft: 0, marginRight: 6 }}>{MSTATE[x.state][0]}</span>}{x.kind === 'src' ? `Исходники · ${x.src_folder}` : x.kind === 'pub' ? (x.src_folder ? `Готовое · ${x.src_folder}` : 'Готовое · из публикации') : `№${x.object_id} ${x.object_title}`} · {(x.note || '').startsWith('Диск:') ? 'с Диска' : x.by} · {new Date(x.created_at).toLocaleDateString('ru-RU')}{x.review === 'approved' ? ' · в Продакшн' : ''}</div>
          {(x.tags.length > 0 || (d.can_tag && !onPick)) && <div className="mtags">{x.tags.map(t => <span key={t}>{rname(t)}</span>)}
            {d.can_tag && !onPick && <a onClick={() => setTagsOf(x)}>{x.tags.length ? 'изменить' : '+ метка'}</a>}</div>}
          {!onPick && canUp && x.kind === 'pub' && x.state === 'free' && <a className="small mout" onClick={() => setOutOf(x)}>✓ Уже выходило</a>}</div>
        {onPick ? <button className={'mini' + (on(x) ? '' : ' ghost')} aria-label="Выбрать" onClick={() => flip(x)}>{on(x) ? '✓' : '+'}</button>
          : <button className="ghost mini" aria-label="Скачать" onClick={() => download(x)}>⬇</button>}
      </div>)}
    {d?.more && <button className="ghost" disabled={d.loadingMore} onClick={() => {
      const qs = new URLSearchParams({ ...(type ? { type } : {}), ...(src ? { src } : {}), ...(best ? { best: 1 } : {}), ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)), offset: d.items.length })
      setD(x => ({ ...x, loadingMore: true }))
      api('/mkt/library?' + qs).then(r => setD(x => ({ ...x, items: [...x.items, ...r.items], more: r.more, loadingMore: false })), () => setD(x => ({ ...x, loadingMore: false })))
    }}>{d.loadingMore ? 'Загружаю…' : 'Показать ещё'}</button>}
    {onPick && <button onClick={() => onPick(sel)}>Готово · выбрано {sel.length}</button>}
    {tagsOf && <Sheet title="Метки" onClose={() => setTagsOf(null)}>
      <p className="small muted">{tagsOf.name}</p>
      <div className="chips">{d.rubrics.map(r => <button key={r.id} className={tagsOf.tags.includes(r.id) ? 'on' : ''}
        onClick={() => setTagsOf({ ...tagsOf, tags: tagsOf.tags.includes(r.id) ? tagsOf.tags.filter(t => t !== r.id) : [...tagsOf.tags, r.id] })}>{r.title}</button>)}</div>
      <button onClick={() => api(`/mkt/files/${tagsOf.id}/tags`, { method: 'POST', body: { rubric_ids: tagsOf.tags } }).then(() => { setTagsOf(null); setTick(t => t + 1) })}>Сохранить</button>
    </Sheet>}
    {outOf && <WasOut f={outOf} onClose={done => { setOutOf(null); if (done) setTick(t => t + 1) }} />}
    <Viewer f={open} onClose={() => setOpen(null)} list={onPick ? null : items} onNav={setOpen}
      extra={open && !onPick && <div className="mvinfo">
        <div className="small muted">{open.kind === 'media' || open.kind === 'photo' ? `№${open.object_id} ${open.object_title || ''}` : open.src_folder || 'Готовое'} · {new Date(open.created_at).toLocaleDateString('ru-RU')} · {(open.note || '').startsWith('Диск:') ? 'с Диска' : open.by}</div>
        <div className="mvbtns">
          {d?.can_tag && <button className="ghost mini" onClick={() => { setTagsOf(open); setOpen(null) }}>🏷 {open.tags.length ? open.tags.map(rname).join(', ') : 'Метка / рубрика'}</button>}
          {canUp && open.kind === 'pub' && open.state === 'free' && <button className="ghost mini" onClick={() => { setOutOf(open); setOpen(null) }}>✓ Уже выходило</button>}
          {d?.can_hide && <button className="ghost mini" onClick={() => hideIds([open.id], src !== 'hidden')}>{src === 'hidden' ? '↩ Вернуть в «Медиа»' : '🙈 Скрыть'}</button>}
          {open.drive_url && <a className="ghost mini btnlink" href={open.drive_url} target="_blank" rel="noreferrer">📁 Открыть на Диске</a>}
        </div></div>} />
  </div>
}

// «Уже выходило» (HEAD 01.12, «Вышло» полноценно): ролик до приложения — выбрать пост из Instagram или вставить ссылку.
// Приложение заводит вышедшую публикацию (в «Итоги») и переносит файл в «03 ВЫШЛО / год / месяц».
function WasOut({ f, onClose }) {
  const [ig, setIg] = useState(null)
  const [pick, setPick] = useState('')
  const [url, setUrl] = useState('')
  const [when, setWhen] = useState('')
  const [st, setSt] = useState(null)   // {busy, err, ok}
  useEffect(() => { api('/mkt/ig/unlinked').then(setIg, () => setIg([])) }, [])
  const KIND = { REELS: 'Рилс', FEED: 'Пост' }
  const go = async () => {
    setSt({ busy: true })
    try {
      const r = await api(`/mkt/files/${f.id}/was_published`, { method: 'POST', body: pick ? { ig_id: pick } : { url, when: when || null } })
      setSt({ ok: `Готово: «${r.title}», ${new Date(r.when).toLocaleDateString('ru-RU')}. ${r.saved && !r.saved.startsWith('не ') ? 'Файл лёг в ' + r.saved + '.' : r.saved || ''}` })
    } catch (e) { setSt({ err: e.message }) }
  }
  return <Sheet title="Уже выходило" onClose={() => onClose(!!st?.ok)}>
    <p className="small muted">{f.name}</p>
    {st?.ok ? <><p className="small">{st.ok}</p><button onClick={() => onClose(true)}>Закрыть</button></> : <>
      <p className="small muted">Выбери пост, в котором вышел этот ролик. Приложение отметит его «Вышло» и само переложит файл в «03 ВЫШЛО» по дате поста.</p>
      {!ig ? <p className="muted small">Загружаю посты Instagram…</p> : !ig.length ? <p className="muted small">Постов Instagram без пары нет — вставь ссылку ниже.</p> :
        <div className="igpick">{ig.map(m => <button key={m.id} className={'igrow' + (pick === m.id ? ' on' : '')} onClick={() => { setPick(pick === m.id ? '' : m.id); setUrl('') }}>
          <b>{new Date(m.posted_at).toLocaleDateString('ru-RU')} · {m.media_type === 'CAROUSEL_ALBUM' ? 'Карусель' : KIND[m.kind] || m.kind}{m.views != null ? ` · ${m.views.toLocaleString('ru-RU')} просм.` : ''}</b>
          <span>{m.caption || 'без подписи'}</span></button>)}</div>}
      <label className="muted small">Или ссылка на пост</label>
      <input placeholder="https://instagram.com/reel/…" value={url} onChange={e => { setUrl(e.target.value); setPick('') }} />
      {url && <><label className="muted small">Дата выхода</label><input type="date" value={when} onChange={e => setWhen(e.target.value)} /></>}
      {st?.err && <p className="small why">{st.err}</p>}
      <button disabled={st?.busy || !(pick || (url && when))} onClick={go}>{st?.busy ? 'Отмечаю…' : 'Отметить «Вышло»'}</button>
    </>}
  </Sheet>
}

// Итог вышедшей публикации (HEAD 14.11: «что даёт результат, а что нет»): просмотры, заявки, «дала результат» / «без результата».
function Result({ x, act }) {
  const [v, setV] = useState({ views: x.views ?? '', leads: x.leads ?? '', note: x.result_note || '' })
  const num = t => t === '' ? null : Math.max(0, parseInt(t, 10) || 0)
  const save = result => act('result', { result, views: num(v.views), leads: num(v.leads), note: v.note || null })
  return <div className="mktres"><h3>Итог</h3>
    <div className="seg"><input inputMode="numeric" placeholder="Просмотры" value={v.views} onChange={e => setV({ ...v, views: e.target.value })} />
      <input inputMode="numeric" placeholder="Заявки" value={v.leads} onChange={e => setV({ ...v, leads: e.target.value })} /></div>
    <input placeholder="Что сработало / что нет" value={v.note} onChange={e => setV({ ...v, note: e.target.value })} />
    <div className="seg"><button className={x.result === 'good' ? '' : 'ghost'} onClick={() => save('good')}>Дала результат</button>
      <button className={x.result === 'weak' ? '' : 'ghost'} onClick={() => save('weak')}>Без результата</button></div>
  </div>
}

// Выгрузка плана месяца в таблицу (CSV: Excel, Google Таблицы)
async function exportCsv(ym) {
  const init = window.Telegram?.WebApp?.initData
  const h = init ? { 'X-Telegram-Init-Data': init } : webToken() ? { Authorization: `Bearer ${webToken()}` } : {}
  const r = await fetch(`/api/mkt/posts.csv?ym=${ym}`, { headers: h })
  if (!r.ok) return
  const a = document.createElement('a'); a.href = URL.createObjectURL(await r.blob()); a.download = `content-plan-${ym}.csv`
  document.body.appendChild(a); a.click(); a.remove()
}

// «Идеи»: сценарии и задумки (по проекту и вне). Взяли в съёмку — «в работе», сняли — «снято».
const IST = { new: ['черновик', ''], pending: ['у HEAD', 'warn'], approved: ['утверждено', 'ok'], rejected: ['вернул', 'hot'], work: ['в съёмке', ''], done: ['снято', 'ok'], dropped: ['отложено', ''] }
function Ideas({ can }) {
  const [d, setD] = useState(null)
  const [sr, setSr] = useState(null)          // постоянные рубрики (HEAD 03.12)
  const [only, setOnly] = useState(null)      // фильтр по рубрике
  const [edit, setEdit] = useState(null)
  const [gen, setGen] = useState(null)        // генератор сценария: {series_id}
  const [ser, setSer] = useState(null)        // HEAD: кто в кадре у рубрики
  const load = () => {
    api('/mkt/ideas').then(setD, e => setD({ items: [], err: e.message }))
    api('/mkt/series').then(setSr, () => setSr({ items: [], people: [] }))
  }
  useEffect(() => { load() }, [])
  const items = (d?.items || []).filter(x => !only || x.series_id === only)
  return <><Trends can={can} onTaken={load} /><div className="card">
    <p className="small muted">Постоянные рубрики — у каждой свой человек в кадре. «⚡ Сценарий» пишет сценарий под рубрику и человека. Путь: черновик → «На утверждение» → HEAD → «В съёмку».</p>
    {sr?.items?.length > 0 && <div className="sergrid">{sr.items.map(x => <div key={x.id} className={'sercard' + (only === x.id ? ' on' : '')} onClick={() => setOnly(only === x.id ? null : x.id)}>
      <div className="serh"><b>{x.title}</b>{x.lang === 'kz' && <span className="badge">KZ</span>}</div>
      <div className="small muted">{x.person || (x.person_hint || 'кто подходит по роли').split(' — ')[0]} · идей {x.ideas}</div>
      <p className="small serabout">{x.about}</p>
      <div className="serbtns" onClick={e => e.stopPropagation()}>
        {can && <button className="mini" onClick={() => setGen({ series_id: x.id })}>⚡ Сценарий</button>}
        {sr.head && <button className="ghost mini" onClick={() => setSer(x)}>Кто в кадре</button>}</div></div>)}</div>}
    <div className="seg">{can && <button onClick={() => setEdit({ series_id: only })}>+ Идея</button>}{can && <button className="ghost" onClick={() => setGen({ series_id: only || sr?.items?.[0]?.id })}>⚡ Сгенерировать сценарий</button>}</div>
    {only && <p className="small muted">Показаны идеи рубрики «{sr.items.find(x => x.id === only)?.title}». <a onClick={() => setOnly(null)}>Показать все</a></p>}
    {!d ? <p className="muted">Загрузка…</p> : d.err ? <p className="small why">{d.err}</p> : !items.length ? <p className="muted small">Идей пока нет.</p> :
      <IdeaSections items={items} d={d} open={x => (can || d.head) && setEdit(x)} reload={load} />}
    {gen && <ScenarioGen start={gen} sr={sr} onClose={() => setGen(null)} onTake={x => { setGen(null); setEdit(x) }} onSaved={load} />}
    {ser && <SeriesSheet x={ser} people={sr.people} onClose={() => setSer(null)} onSaved={() => { setSer(null); load() }} />}
    {edit && <IdeaEditor x={edit} d={d} sr={sr} can={can} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load() }} />}
  </div></>
}

// Агент трендов (HEAD 03.12): раз в неделю Instagram → Opus отбирает и пишет идеи под Книгу бренда → 👍 / 👎 / «В идеи»
const TPILL = { 'Работы': 'p-work', 'Экспертность': 'p-exp', 'Закулисье': 'p-back', 'Продажа': 'p-sale', 'Вовлечение': 'p-eng' }
function Trends({ can, onTaken }) {
  const [d, setD] = useState(null)
  const [open, setOpen] = useState(null)
  const [nope, setNope] = useState(null)     // {id, reason}
  const [cfg, setCfg] = useState(null)
  const [show, setShow] = useState('new')
  const [msg, setMsg] = useState('')
  const load = () => api('/mkt/trends').then(setD, e => setD({ items: [], err: e.message }))
  useEffect(() => { load() }, [])
  useEffect(() => { if (d?.run?.running) { const t = setTimeout(load, 8000); return () => clearTimeout(t) } }, [d])
  const vote = async (x, v, reason) => { await api(`/mkt/trends/${x.id}/vote`, { method: 'POST', body: { v, reason } }); setNope(null); load() }
  const take = async x => { await api(`/mkt/trends/${x.id}/take`, { method: 'POST' }); setMsg(`«${x.title}» — в идеях, черновиком`); load(); onTaken && onTaken() }
  const runNow = async () => { setMsg(''); try { await api('/mkt/trends/run', { method: 'POST' }); setTimeout(load, 1500) } catch (e) { setMsg(e.message) } }
  if (!d) return null
  const items = (d.items || []).filter(x => show === 'all' ? true : show === 'like' ? ['like', 'taken'].includes(x.status) : ['new', 'like'].includes(x.status))
  const r = d.run
  // HEAD 07.12 «жёлтая надпись — ошибка?»: сырые ответы Meta — одной понятной строкой
  const errs = [...new Set((r?.errors || []).map(e => /Public Content Access|\(#10\)/.test(e) ? 'Поиск по хэштегам Instagram откроется после проверки Meta; пока идеи собираются из аккаунтов' : e))]
  return <div className="card trends">
    <div className="trh"><div><b>🔥 Тренды недели</b>
      <div className="small muted">{r?.running ? 'Собираю подборку… это пара минут' : r ? `Подборка ${new Date(r.at).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })} · идей ${r.ideas}` : 'Агент смотрит Instagram раз в неделю, по понедельникам'}</div></div>
      <div className="trbtns">{d.can_run && <button className="mini" disabled={r?.running} onClick={runNow}>{r?.running ? 'Собираю…' : 'Собрать сейчас'}</button>}
        {d.head && <button className="ghost mini" onClick={() => setCfg({ hashtags: d.cfg.hashtags.join(', '), accounts: d.cfg.accounts.join(', '), per_week: d.cfg.per_week })}>⚙ Настройки</button>}</div></div>
    {d.budget && <p className="small muted">Бюджет ИИ маркетинга на месяц (сценарии, тренды, автометки): потрачено {d.budget.spent} $ из {d.budget.budget} $</p>}
    {errs.length > 0 && !r.running && <p className="small why">{errs.slice(0, 3).join(' · ')}{errs.length > 3 ? ` · и ещё ${errs.length - 3}` : ''}</p>}
    {msg && <p className="small">{msg}</p>}
    <div className="chips">{[['new', 'Свежие'], ['like', '👍 Понравились'], ['all', 'Все']].map(([k, t]) => <button key={k} className={show === k ? 'on' : ''} onClick={() => setShow(k)}>{t}</button>)}</div>
    {!items.length ? <p className="muted small">{show === 'new' ? 'Новых карточек нет. Следующая подборка — в понедельник.' : 'Пока пусто.'}</p> :
      <div className="trgrid">{items.map(x => <div key={x.id} className={'trcard st-' + x.status}>
        <div className="trtop">{x.pillar && <span className={'pill ' + (TPILL[x.pillar] || '')}>{x.pillar}</span>}{x.series && <span className="small muted">{x.series}</span>}</div>
        <b className="trt">{x.title}</b>
        {x.trend && <p className="small"><span className="muted">Тренд:</span> {x.trend}</p>}
        {x.adapt && <p className="small"><span className="muted">По-нашему:</span> {x.adapt}</p>}
        {x.ref_url && <a className="small trref" href={x.ref_url} target="_blank" rel="noreferrer">Референс {x.ref_source || ''} ↗</a>}
        {open === x.id ? <pre className="small trtext">{x.text}</pre> : <a className="small" onClick={() => setOpen(x.id)}>Сценарий ▾</a>}
        {x.status === 'nope' && x.reason && <p className="small why">👎 {x.reason}</p>}
        {x.status === 'taken' ? <p className="small muted">✓ В идеях</p> : can && <div className="trvote">
          <button className={'mini' + (x.status === 'like' ? '' : ' ghost')} aria-label="Нравится" onClick={() => vote(x, x.status === 'like' ? 'new' : 'like')}>👍</button>
          <button className={'mini' + (x.status === 'nope' ? '' : ' ghost')} aria-label="Не то" onClick={() => x.status === 'nope' ? vote(x, 'new') : setNope({ id: x.id, reason: '' })}>👎</button>
          <button className="mini" onClick={() => take(x)}>В идеи</button></div>}
        {nope?.id === x.id && <div className="scnope"><input autoFocus placeholder="Почему не то: банально, не про нас, сложно снять…" maxLength={300} value={nope.reason} onChange={e => setNope({ ...nope, reason: e.target.value })} />
          <button className="mini" onClick={() => vote(x, 'nope', nope.reason.trim() || null)}>Убрать</button></div>}
      </div>)}</div>}
    {cfg && <Sheet title="⚙ Настройки агента трендов" onClose={() => setCfg(null)}>
      <p className="small muted">Где искать: хэштеги (без #, до 30 — лимит Meta на неделю) и аккаунты брендов с сильной подачей (без @, только бизнес-аккаунты). Решения 👍 и 👎 агент учитывает сам.</p>
      <label className="muted small">Хэштеги</label><textarea rows={3} value={cfg.hashtags} onChange={e => setCfg({ ...cfg, hashtags: e.target.value })} />
      <label className="muted small">Аккаунты</label><textarea rows={4} value={cfg.accounts} onChange={e => setCfg({ ...cfg, accounts: e.target.value })} />
      <label className="muted small">Идей в неделю (3–15)</label><input type="number" min={3} max={15} value={cfg.per_week} onChange={e => setCfg({ ...cfg, per_week: e.target.value })} />
      <button onClick={async () => { const sp = v => v.split(/[,\s]+/).filter(Boolean)
        await api('/mkt/trends/cfg', { method: 'POST', body: { hashtags: sp(cfg.hashtags), accounts: sp(cfg.accounts), per_week: +cfg.per_week } }); setCfg(null); load() }}>Сохранить</button>
    </Sheet>}
  </div>
}

// HEAD 07.12: «то что реально выбрали — просто списком по рубрике; утвердили и снимают — в выполнение; журнал того, что отсняли;
// без механических действий». Статусы меняются сами: выбрали → у HEAD → утвердил → «В работе»; первый исходник в папке съёмки → «Отснято».
const ISEC = [['pick', 'Выбрано · ждёт HEAD', ['pending']], ['work', 'В работе', ['approved', 'work']], ['done', 'Отснято', ['done']],
  ['draft', 'Черновики и сгенерированное', ['new', 'rejected', 'dropped']]]
const idm = v => v ? new Date(v).toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }) : ''
// Снятое к съёмке сценария (HEAD 07.12): файлы ложатся в папку этой съёмки, первый файл переводит сценарий в «Отснято»
function ShotUpload({ x, onDone }) {
  const [st, setSt] = useState('')
  const go = async fs => {
    for (let i = 0; i < fs.length; i++) {
      try { await uploadSrc(fs[i], { shoot_id: x.shoot_id }, p => setSt(`Загружаю ${i + 1} из ${fs.length}: ${Math.round(p * 100)}%`)) }
      catch (e) { setSt(`${fs[i].name}: ${e.message}`); return }
    }
    setSt(''); onDone()
  }
  return <label className="btnlike mini" onClick={e => e.stopPropagation()}>{st || '⬆ Загрузить снятое'}
    <input type="file" accept="video/*,image/*,audio/*" multiple hidden disabled={!!st} onChange={e => { const fs = [...e.target.files]; e.target.value = ''; fs.length && go(fs) }} /></label>
}

function IdeaSections({ items, d, open, reload }) {
  const [drafts, setDrafts] = useState(() => { try { return localStorage.getItem('mkt.drafts') !== '0' } catch { return true } })
  const flip = () => { setDrafts(!drafts); try { localStorage.setItem('mkt.drafts', drafts ? '0' : '1') } catch {} }
  return ISEC.map(([k, t, sts]) => {
    const xs = items.filter(x => sts.includes(x.status))
    if (!xs.length && k !== 'work') return null
    const hide = k === 'draft' && !drafts
    const by = {}
    xs.forEach(x => { const g = x.series || x.rubric || 'Без рубрики'; (by[g] = by[g] || []).push(x) })
    return <div key={k} className={'isec isec-' + k}>
      <h3 className="isech" onClick={() => k === 'draft' && flip()}>{t} <span className="muted small">{xs.length}{k === 'draft' ? (drafts ? ' ▴' : ' ▾') : ''}</span></h3>
      {!xs.length ? <p className="muted small">Пока пусто. Утверждённые сценарии появятся здесь сами.</p> : !hide && Object.entries(by).map(([g, ys]) => <div key={g} className="isecg">
        <div className="small muted isecr">{g}</div>
        {ys.map(x => <div key={x.id} className="mktidea irow" onClick={() => open(x)}>
          <b>{x.title}</b>
          <span className="small muted">{x.person ? `в кадре ${x.person}` : ''}{x.object_title ? ` · ${x.object_title}` : ''}</span>
          <span className="small irst">{k === 'done' ? `${idm(x.shoot_date)}${x.shot_files ? ` · файлов ${x.shot_files}` : ''}${x.on_cam ? ` · ${x.on_cam}` : ''} `
            : k === 'work' && x.shoot_date ? `съёмка ${idm(x.shoot_date)} ` : ''}<span className={'badge ' + IST[x.status][1]}>{IST[x.status][0]}</span></span>
          {k === 'work' && x.shoot_id && d.can_shoot && <ShotUpload x={x} onDone={reload} />}
          {k === 'done' && x.drive_folder && <a className="small" href={`https://drive.google.com/drive/folders/${x.drive_folder}`} target="_blank" rel="noreferrer" onClick={e => e.stopPropagation()}>Материал ↗</a>}
          {x.status === 'rejected' && x.review_note && <span className="small why">HEAD: {x.review_note}</span>}
        </div>)}</div>)}
    </div>
  })
}

// Генератор сценария (HEAD 03.12): рубрика + человек + объект (или не на объекте) → сценарий; «Ещё вариант» — другой
function ScenarioGen({ start, sr, onClose, onTake, onSaved }) {
  const [b, setB] = useState({ series_id: start.series_id || '', person_id: '', object_id: '', hint: '' })
  const [objs, setObjs] = useState([])
  const [out, setOut] = useState(null)
  const [seen, setSeen] = useState([])
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [nope, setNope] = useState(null)
  const [bud, setBud] = useState(sr?.budget || null)     // общий бюджет ИИ маркетинга на месяц (HEAD 03.12: 15 $)
  const left = bud ? (bud.left >= 0.1 ? 1 : 0) : 1
  useEffect(() => { api('/objects').then(setObjs, () => {}) }, [])
  const s = (sr?.items || []).find(x => x.id === +b.series_id)
  // HEAD 07.12 «нажимал, а он нигде не появлялся»: сценарий пишется в фоне, экран спрашивает готовность,
  // готовый сразу лежит в «Идеях» черновиком
  const go = async (more, why, idea) => {
    setBusy(true); setMsg('')
    try {
      const { job } = await api('/mkt/scenario', { method: 'POST', body: { series_id: +b.series_id, person_id: b.person_id ? +b.person_id : null,
        object_id: b.object_id ? +b.object_id : null, hint: idea ? `Разверни эту задумку: ${idea.title} — ${idea.idea}. Хук: ${idea.hook}` : b.hint || null,
        seen: more ? seen : [], nope: why || null, bg: true } })
      let r = { status: 'running' }
      for (let i = 0; i < 100 && r.status === 'running'; i++) {
        await new Promise(ok => setTimeout(ok, 3000))
        r = await api(`/mkt/scenario/${job}`)
      }
      if (r.status === 'error') throw new Error(r.error)
      if (r.status === 'running') throw new Error('Сценарий пишется дольше обычного — загляни в «Идеи» через пару минут')
      setOut(r); setNope(null); setBud(r.budget); setSeen(x => [...(more ? x : []), r.title].slice(-10)); onSaved && onSaved()
    } catch (e) { setMsg(e.message) }
    setBusy(false)
  }
  return <Sheet title="⚡ Сценарий" onClose={onClose}>
    <label className="muted small">Рубрика</label>
    <select aria-label="Рубрика сценария" value={b.series_id} onChange={e => setB({ ...b, series_id: e.target.value, person_id: '' })}>
      {(sr?.items || []).map(x => <option key={x.id} value={x.id}>{x.title}</option>)}</select>
    {s && <p className="small muted">{s.about}</p>}
    <label className="muted small">Кто в кадре</label>
    <select aria-label="Кто в кадре" value={b.person_id} onChange={e => setB({ ...b, person_id: e.target.value })}>
      <option value="">{s?.person ? `${s.person} (по рубрике)` : s?.person_hint ? `${s.person_hint.split(' — ')[0]} (по рубрике)` : 'Кто подходит по роли'}</option>
      {(sr?.people || []).map(p => <option key={p.id} value={p.id}>{p.full_name}{p.on_camera ? ` — ${p.on_camera}` : ''}</option>)}</select>
    <label className="muted small">Где снимаем</label>
    <select aria-label="Где снимаем" value={b.object_id} onChange={e => setB({ ...b, object_id: e.target.value })}>
      <option value="">Не на объекте: студия, мастерская, улица</option>
      {objs.map(o => <option key={o.id} value={o.id}>№{o.id} {o.title}</option>)}</select>
    <input placeholder="Пожелание (необязательно): про зиму, ответ на вопрос клиента…" maxLength={500} value={b.hint} onChange={e => setB({ ...b, hint: e.target.value })} />
    {bud && <p className="small muted">Бюджет ИИ маркетинга на месяц: осталось {bud.left} $ из {bud.budget} ${left === 0 ? ' — исчерпан, с 1-го числа снова можно' : ''}</p>}
    {!out && <button disabled={busy || !b.series_id || left === 0} onClick={() => go(false)}>{busy ? 'Пишу сценарий… 1–2 минуты, можно не ждать: он сам ляжет в «Идеи»' : 'Сгенерировать'}</button>}
    {msg && <p className="small why">{msg}</p>}
    {out && <div className="scen">
      <p className="small ok">✓ Сохранён в «Черновики». Понравился — «Выбрать этот», уйдёт HEAD.</p>
      <h3>{out.title}</h3>
      {out.pillar && <p className="small"><span className="pill">{out.pillar}</span> {out.why}</p>}
      <p><b>Зацепка, первые 3 с:</b> {out.hook}</p>
      <ol>{(out.shots || []).map((x, i) => <li key={i}>{x}</li>)}</ol>
      {out.voice && out.voice !== 'без голоса' && <p><b>Говорит:</b> {out.voice}</p>}
      <p><b>Текст в кадре:</b> {out.on_screen}</p>
      <p><b>Звук:</b> {out.sound}</p>
      <p><b>Призыв:</b> {out.cta}</p>
      <p className="small muted"><b>Советы:</b> {out.tips}</p>
      <div className="seg">{out.idea_id && <button onClick={async () => { setBusy(true); try { const r = await api(`/mkt/ideas/${out.idea_id}/submit`, { method: 'POST' }); setMsg(r.status === 'approved' ? '✓ Утверждено — в «В работе»' : '✓ Выбрано — ушло HEAD на утверждение'); setOut({ ...out, picked: true }); onSaved && onSaved() } catch (e) { setMsg(e.message) } setBusy(false) }}
          disabled={busy || out.picked}>{out.picked ? '✓ Выбрано' : '✓ Выбрать этот'}</button>}
        <button className="ghost" onClick={() => onTake({ id: out.idea_id, title: out.title, text: out.text, kind: 'reels', status: 'new', series_id: out.series_id, person_id: out.person_id, object_id: out.object_id })}>Поправить текст</button>
        <button className="ghost" disabled={busy || left === 0} onClick={() => go(true)}>{busy ? 'Пишу…' : 'Ещё вариант'}</button>
        <button className="ghost" disabled={busy || left === 0} onClick={() => setNope(nope === null ? '' : null)}>👎 Не то</button></div>
      {nope !== null && <div className="scnope"><input autoFocus placeholder="Что не так: скучно, не про нас, сложно снять…" maxLength={300} value={nope} onChange={e => setNope(e.target.value)} />
        <button disabled={busy || !nope.trim()} onClick={() => go(true, nope.trim())}>{busy ? 'Пишу…' : 'Переписать с учётом'}</button></div>}
      {(out.concepts || []).length > 1 && <div className="scalt"><p className="small muted"><b>Другие задумки</b> — понравилась? Разверну её в полный сценарий</p>
        {out.concepts.filter((_, i) => i !== out.best).map((c, i) => <div key={i} className="card small">
          <b>{c.title}</b> <span className="muted">· {c.format}</span><p>{c.idea}</p><p className="muted">Хук: {c.hook}</p>
          <button className="mini" disabled={busy || left === 0} onClick={() => go(true, null, c)}>{busy ? 'Пишу…' : 'Развернуть эту'}</button></div>)}</div>}</div>}
  </Sheet>
}

// HEAD: кто в кадре у рубрики и его «роль в кадре»
function SeriesSheet({ x, people, onClose, onSaved }) {
  const [pid, setPid] = useState(x.person_id || '')
  const [role, setRole] = useState((people.find(p => p.id === x.person_id) || {}).on_camera || (x.person_hint || '').split(' — ')[1] || '')
  const [msg, setMsg] = useState('')
  return <Sheet title={x.title} onClose={onClose}>
    <p className="small muted">{x.about}</p>
    {x.person_hint && !x.person_id && <p className="small">Вы сказали: {x.person_hint}. Выберите человека из «Команды».</p>}
    <select aria-label="Человек" value={pid} onChange={e => { setPid(e.target.value); const p = people.find(p => p.id === +e.target.value); if (p?.on_camera) setRole(p.on_camera) }}>
      <option value="">Кто подходит по роли</option>{people.map(p => <option key={p.id} value={p.id}>{p.full_name}</option>)}</select>
    <input placeholder="Роль в кадре: например, контент на казахском" maxLength={200} value={role} onChange={e => setRole(e.target.value)} />
    {msg && <p className="small why">{msg}</p>}
    <button onClick={() => api(`/mkt/series/${x.id}`, { method: 'POST', body: { person_id: pid ? +pid : null, on_camera: role } }).then(onSaved, e => setMsg(e.message))}>Сохранить</button>
  </Sheet>
}

function IdeaEditor({ x, d, sr, can, onClose, onSaved }) {
  const kinds = d?.kinds || {}
  const [b, setB] = useState({ title: x.title || '', text: x.text || '', kind: x.kind || 'reels', object_id: x.object_id || '', rubric_id: x.rubric_id || '',
    series_id: x.series_id || '', person_id: x.person_id || '', doc_url: x.doc_url || '' })
  const [objs, setObjs] = useState([])
  const [msg, setMsg] = useState('')
  const [note, setNote] = useState(null)      // HEAD возвращает: что поправить
  const [shoot, setShoot] = useState(null)    // «В съёмку»: дата, время, место
  useEffect(() => { api('/objects').then(setObjs, () => {}) }, [])
  const set = (k, v) => setB(s => ({ ...s, [k]: v }))
  const st = x.status || 'new'
  const body = () => ({ ...b, object_id: b.object_id ? +b.object_id : null, rubric_id: b.rubric_id ? +b.rubric_id : null,
    series_id: b.series_id ? +b.series_id : null, person_id: b.person_id ? +b.person_id : null, doc_url: b.doc_url.trim() || null })
  const fail = e => setMsg(e.message)
  const save = (then) => b.title.trim() ? api(x.id ? `/mkt/ideas/${x.id}` : '/mkt/ideas', { method: 'POST', body: body() }).then(r => then ? then(r.id) : onSaved(), fail) : setMsg('Назови идею.')
  const submit = () => !b.text.trim() && !b.doc_url.trim() ? setMsg('Напиши сценарий или вставь ссылку на ТЗ.') : b.doc_url.trim() && !/^https:\/\/\S+$/.test(b.doc_url.trim()) ? setMsg('Ссылка на ТЗ должна начинаться с https://') : !b.rubric_id ? setMsg('Выбери рубрику.') : save(id => api(`/mkt/ideas/${id}/submit`, { method: 'POST' }).then(onSaved, fail))
  const review = approve => api(`/mkt/ideas/${x.id}/review`, { method: 'POST', body: { approve, note } }).then(onSaved, fail)
  const toShoot = () => shoot.shoot_date ? api(`/mkt/ideas/${x.id}/shoot`, { method: 'POST', body: { shoot_date: shoot.shoot_date, at_time: shoot.at_time || null, place: shoot.place || null } })
    .then(r => r.warn ? setMsg(r.warn) || setShoot({ done: r }) : setShoot({ done: r }), fail) : setMsg('Поставь дату съёмки.')
  const gip = shoot?.done?.status === 'proposed'
  if (shoot?.done) return <Sheet title={gip ? 'Съёмка предложена' : 'Съёмка поставлена'} onClose={onSaved}>
    {gip && <p className="small">Куратор ГИП объекта получил сообщение: подтвердит или предложит другую дату. Ответ придёт тебе в бот, статус — в «Съёмках».</p>}
    <p>Папка исходников на Диске:</p><p className="mktcap">{shoot.done.folder}</p>
    <p className="small muted">Внутри лежит сценарий. Снятое грузи в «Медиа → Загрузить снятое» или прямо в эту папку.</p>
    {msg && <p className="small why">{msg}</p>}
    <button onClick={onSaved}>Готово</button></Sheet>
  return <Sheet title={x.id ? 'Идея' : 'Новая идея'} onClose={onClose}>
    {x.id && <p className="small muted">Статус: {IST[st][0]}{x.author ? ` · ${x.author}` : ''}</p>}
    {st === 'rejected' && x.review_note && <p className="small why">HEAD вернул: {x.review_note}</p>}
    <input placeholder="Например: говорящая голова — как мы рисуем" value={b.title} onChange={e => set('title', e.target.value)} />
    <div className="chips">{Object.entries(kinds).map(([k, t]) => <button key={k} className={b.kind === k ? 'on' : ''} onClick={() => set('kind', k)}>{t}</button>)}</div>
    {sr?.items?.length > 0 && <select aria-label="Постоянная рубрика" value={b.series_id} onChange={e => set('series_id', e.target.value)}><option value="">— постоянная рубрика —</option>
      {sr.items.map(r => <option key={r.id} value={r.id}>{r.title}</option>)}</select>}
    {sr?.people?.length > 0 && <select aria-label="Кто в кадре" value={b.person_id} onChange={e => set('person_id', e.target.value)}><option value="">— кто в кадре —</option>
      {sr.people.map(p => <option key={p.id} value={p.id}>{p.full_name}{p.on_camera ? ` — ${p.on_camera}` : ''}</option>)}</select>}
    <select aria-label="Рубрика" value={b.rubric_id} onChange={e => set('rubric_id', e.target.value)}><option value="">— рубрика на Диске —</option>
      {(d?.rubrics || []).map(r => <option key={r.id} value={r.id}>{r.title}</option>)}</select>
    <textarea rows={b.text.length > 300 ? 12 : 7} placeholder="Сценарий: кадры, текст, музыка, кто в кадре" value={b.text} onChange={e => set('text', e.target.value)} />
    <input placeholder="Ссылка на ТЗ (Google Doc), если сценарий там" inputMode="url" value={b.doc_url} onChange={e => set('doc_url', e.target.value)} />
    {/^https:\/\/\S+$/.test(b.doc_url.trim()) && <a className="small" href={b.doc_url.trim()} target="_blank" rel="noreferrer">📄 Открыть ТЗ ↗</a>}
    <select value={b.object_id} onChange={e => set('object_id', e.target.value)}><option value="">Вне проектов</option>
      {objs.map(o => <option key={o.id} value={o.id}>№{o.id} {o.title}</option>)}</select>
    {(st === 'pending' || st === 'approved') && !d?.head && <p className="small muted">Если поменять сценарий, он снова уйдёт в черновики и на утверждение.</p>}
    {msg && <p className="small why">{msg}</p>}
    {d?.head && st === 'pending' ? (note === null ? <div className="seg"><button onClick={() => review(true)}>Утверждаю</button><button className="ghost" onClick={() => setNote('')}>Вернуть</button></div>
      : <><textarea rows={2} placeholder="Что поправить" value={note} onChange={e => setNote(e.target.value)} />
        <div className="seg"><button disabled={!note.trim()} onClick={() => review(false)}>Вернуть автору</button><button className="ghost" onClick={() => setNote(null)}>Отмена</button></div></>)
      : st === 'approved' && d?.can_shoot ? (shoot ? <>
        <label className="muted small">Дата съёмки</label><input type="date" value={shoot.shoot_date || ''} onChange={e => setShoot({ ...shoot, shoot_date: e.target.value })} />
        <input placeholder="Время, например 10:00" value={shoot.at_time || ''} onChange={e => setShoot({ ...shoot, at_time: e.target.value })} />
        <input placeholder="Место" value={shoot.place || ''} onChange={e => setShoot({ ...shoot, place: e.target.value })} />
        <button onClick={toShoot}>Поставить съёмку</button></> : <button onClick={() => setShoot({})}>В съёмку</button>)
      : null}
    {(can || d?.head) && ['new', 'rejected', 'dropped'].includes(st) && <button onClick={submit}>{d?.head ? 'Утвердить и сохранить' : 'На утверждение HEAD'}</button>}
    {(can || d?.head) && <button className="ghost" onClick={() => save()}>{['new', 'rejected', 'dropped'].includes(st) ? 'Сохранить черновик' : 'Сохранить'}</button>}
  </Sheet>
}

// «Съёмки» (HEAD 03.12: «в формате карточек объектов… блок не на объектах… идея и сценарий приходят человеку, которого снимаем»).
// «Съёмки» (HEAD 07.12): сверху — на этой неделе, дальше проекты месяца с подсказкой, площадки не на объекте и все съёмки месяца.
const PLACE_IC = { studio: '🎙', workshop: '🎨', street: '🏙', photostudio: '📸', other: '📍', object: '🏗' }
const ANSW = { yes: ['буду', 'ok'], later: ['другое время', 'warn'], no: ['не хочет', 'hot'] }
const iso = d => d.toLocaleDateString('sv-SE')
const monday = d => { const t = new Date(d); t.setDate(t.getDate() - ((t.getDay() + 6) % 7)); return t }

function ShootCard({ x, can, onOpen }) {
  return <div className={'shcard pk-' + (x.place_kind || (x.object_id ? 'object' : 'other'))} onClick={() => can && onOpen(x)}>
    <div className="shtop"><b>{x.at_time ? `${x.at_time} · ` : ''}{x.title}</b>
      {x.status === 'done' && <span className="badge ok">снято</span>}
      {x.status === 'proposed' && <span className="badge warn">{x.alt_date ? 'ГИП предлагает ' + x.alt_date.slice(8, 10) + '.' + x.alt_date.slice(5, 7) : 'ждёт ГИП'}</span>}</div>
    <div className="small muted">{PLACE_IC[x.place_kind || (x.object_id ? 'object' : 'other')]} {x.object_title ? `№${x.object_id} ${x.object_title}` : (x.place || 'не на объекте')}</div>
    {x.idea_title && <div className="small">💡 {x.idea_title}</div>}
    {x.cam?.length > 0 && <div className="shcam">{x.cam.map(c => <span key={c.id} className={'badge ' + (ANSW[c.answer]?.[1] || '')}>{c.name}{c.answer ? ' · ' + ANSW[c.answer][0] : x.sent_at ? ' · ждём ответ' : ''}</span>)}</div>}
    {x.crew_names && <div className="small muted">🎥 {x.crew_names.join(', ')}</div>}
  </div>
}

function Shoots({ can }) {
  // HEAD 07.12: вкладку «Неделя» убрали — сверху «Съёмки на этой неделе», ниже проекты месяца; всё назначенное видно и в «Контент-плане»
  const view = 'board'
  const [ym, setYm] = useState(ymNow())
  const wk = useMemo(() => monday(new Date()), [])
  const [wd, setWd] = useState(null)
  const [d, setD] = useState(null)
  const [edit, setEdit] = useState(null)
  const [hints, setHints] = useState(null)
  const [plan, setPlan] = useState(null)   // подсказка, по которой предлагаем съёмку
  const [hf, setHf] = useState({ city: '', stage: '' })   // HEAD 07.12: все проекты месяца, фильтр город / этап
  const loadHints = () => api(`/mkt/hints?ym=${ym}&city=${encodeURIComponent(hf.city)}&stage=${hf.stage}`).then(setHints, () => setHints(null))
  useEffect(() => { loadHints() }, [ym, hf.city, hf.stage])
  const days = [...Array(7)].map((_, i) => { const t = new Date(wk); t.setDate(t.getDate() + i); return iso(t) })
  // эта неделя может захватить два месяца — грузим оба
  const loadWk = () => Promise.all([...new Set([days[0], days[6]].map(x => x.slice(0, 7)))].map(m => api(`/mkt/shoots?ym=${m}`)))
    .then(rs => setWd(rs.flatMap(r => r.items).filter(x => x.shoot_date >= days[0] && x.shoot_date <= days[6])), () => setWd([]))
  const load = () => { loadWk(); return api(`/mkt/shoots?ym=${ym}`).then(setD, e => setD({ items: [], team: [], faces: [], places: {}, err: e.message })) }
  useEffect(() => { setD(null); load() }, [ym])
  const places = d?.places || {}
  const groups = d ? [...d.items.reduce((m, x) => m.set(x.shoot_date, [...(m.get(x.shoot_date) || []), x]), new Map())] : []
  const open = x => setEdit(x)
  return <>
    <div className="card shweek"><h3>Съёмки на этой неделе</h3><p className="small muted">{day(days[0])} — {day(days[6])}. Все съёмки видны и в «Контент-плане» меткой 🎬.</p>
      {!wd ? <p className="muted small">Загрузка…</p> : !wd.length ? <p className="small muted">На этой неделе съёмок нет. Выбери проект ниже и нажми «Предложить съёмку».</p>
        : days.filter(dt => wd.some(x => x.shoot_date === dt)).map(dt => <div key={dt} className="mktday"><h4>{day(dt)}</h4>
          <div className="shlist">{wd.filter(x => x.shoot_date === dt).map(x => <ShootCard key={x.id} x={x} can={can} onOpen={open} />)}</div></div>)}</div>
    {view === 'board' && hints && <div className="card mkthints"><h3>Проекты месяца: что снять</h3>
      <div className="mktmonth"><button className="ghost mini" aria-label="Прошлый месяц" onClick={() => setYm(shift(ym, -1))}>‹</button>
        <b>{monthName(ym)}</b><button className="ghost mini" aria-label="Следующий месяц" onClick={() => setYm(shift(ym, 1))}>›</button></div>
      <div className="chips">{[['', 'Все', (hints.counts?.before || 0) + (hints.counts?.work || 0) + (hints.counts?.done || 0)], ['before', 'Скоро старт', hints.counts?.before], ['work', 'В работе', hints.counts?.work], ['done', 'Сданы', hints.counts?.done]].map(([k, t, n]) =>
        <button key={k} className={hf.stage === k ? 'on' : ''} onClick={() => setHf({ ...hf, stage: k })}>{t} {n || 0}</button>)}
        {hints.cities?.length > 1 && <select aria-label="Город" value={hf.city} onChange={e => setHf({ ...hf, city: e.target.value })}><option value="">Все города</option>
          {hints.cities.map(c => <option key={c} value={c}>{c}</option>)}</select>}</div>
      <p className="small muted">Все проекты месяца: в работе и сданные. Подсказка — что снять на этом этапе. Съёмку на объекте подтверждает ГИП.</p>
      {!hints.items.length && <p className="small muted">В этом месяце проектов нет.</p>}
      <div className="objgrid">{hints.items.map(x => <div key={x.object_id} className={'objcard' + (x.no_publish ? ' dim' : '')}>
        <div className="objcover" style={x.cover ? { backgroundImage: `url(${x.cover})` } : null}>
          <span className={'badge ' + (x.why === 'final' ? 'hot' : x.group === 'work' ? '' : x.group === 'done' ? 'ok' : 'warn')}>{x.label}</span></div>
        <div className="objin"><b>№{x.object_id} {x.title}</b>
          <div className="small muted">{[x.city, x.gip && `ГИП ${x.gip}`, x.done_on && `сдан ${day(x.done_on)}`, x.media ? `в «Медиа»: ${x.media}` : 'в «Медиа» пусто'].filter(Boolean).join(' · ')}</div>
          {x.no_publish ? <div className="small why">Клиент против публикации: снимать только для себя.</div> : <div className="small">{x.what}</div>}
          {x.shoot && <div className="small muted">Съёмка {day(x.shoot.date)}{x.shoot.status === 'proposed' ? ' · ждёт ГИП' : x.shoot.status === 'done' ? ' · снято' : ''}</div>}
          {can && !x.no_publish && <button className="mini" onClick={() => setPlan(x)}>{x.shoot ? 'Ещё съёмка' : 'Предложить съёмку'}</button>}</div></div>)}</div>
      {hints.ideas.length > 0 && <><div className="small muted mkthsub">Идеи без съёмки</div>
        {hints.ideas.map(i => <div key={i.id} className="mkthint"><div><b>{i.title}</b></div>
          {can && <button className="mini ghost" onClick={() => setEdit({ title: i.title, idea_id: i.id })}>В график</button>}</div>)}</>}
    </div>}
    {view === 'board' && <div className="card"><h3>Не на объекте</h3>
      <div className="plgrid">{Object.entries(places).filter(([k]) => k !== 'object').map(([k, t]) => <button key={k} className={'pltile pk-' + k} onClick={() => can && setEdit({ place_kind: k, place: k === 'other' ? '' : t })}>
        <span className="plic">{PLACE_IC[k]}</span><b>{t}</b><span className="small">{(d?.items || []).filter(x => x.place_kind === k).length ? `съёмок: ${(d?.items || []).filter(x => x.place_kind === k).length}` : 'пока пусто'}</span></button>)}</div></div>}
    <div className="card">
      <h3>Все съёмки · {monthName(ym)}</h3>
      {can && <button onClick={() => setEdit({})}>+ Съёмка</button>}
      {!d ? <p className="muted">Загрузка…</p> : d.err ? <p className="small why">{d.err}</p> : !d.items.length ? <p className="muted small">Съёмок в этом месяце нет.</p> :
        groups.map(([dt, list]) => <div key={dt} className="mktday"><h3>{day(dt)}</h3>
          <div className="shlist">{list.map(x => <ShootCard key={x.id} x={x} can={can} onOpen={open} />)}</div></div>)}
      {edit && <ShootEditor x={edit} team={d?.team || []} faces={d?.faces || []} places={places} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load(); loadHints() }} />}
      {plan && <HintSheet x={plan} onClose={() => setPlan(null)} onSaved={() => { setPlan(null); load(); loadHints() }} />}
    </div></>
}

// Съёмка по подсказке: дата и время → предложение ГИП объекта (он подтверждает или называет другую дату в карточке проекта).
function HintSheet({ x, onClose, onSaved }) {
  const [b, setB] = useState({ shoot_date: '', at_time: '', note: '', wish: '' })
  const [sc, setSc] = useState({ doc_url: '', scenarios: [] })   // HEAD 22.12: ТЗ и сценарии — в той же отправке
  const [msg, setMsg] = useState('')
  const save = () => { if (!b.shoot_date) return setMsg('Поставь дату.'); let pk; try { pk = scenBody(sc) } catch (e) { return setMsg(e.message) }
    api(`/objects/${x.object_id}/shoots`, { method: 'POST', body: { title: `${x.label}: ${x.title}`.slice(0, 200), shoot_date: b.shoot_date, at_time: b.at_time || null, note: b.note || null, wish: b.wish.trim() || null, ...pk } })
      .then(onSaved, e => setMsg(e.message)) }
  const many = sc.doc_url.trim() || sc.scenarios.length
  return <Sheet title={`Съёмка · №${x.object_id} ${x.title}`} onClose={onClose}>
    <p className="small muted">{x.what}</p>
    <label className="muted small">Когда</label>
    <input type="date" value={b.shoot_date} onChange={e => setB({ ...b, shoot_date: e.target.value })} />
    <input placeholder="Время, например 11:00" value={b.at_time} onChange={e => setB({ ...b, at_time: e.target.value })} />
    <textarea rows={2} placeholder="Что нужно от бригады (необязательно)" value={b.note} onChange={e => setB({ ...b, note: e.target.value })} />
    <input placeholder="Кого хотим снять (по желанию) — решит куратор ГИП" maxLength={300} value={b.wish} onChange={e => setB({ ...b, wish: e.target.value })} />
    <ScenFields v={sc} set={setSc} />
    {msg && <p className="small why">{msg}</p>}
    <button onClick={save}>{many ? 'Отправить: дату — ГИП, ТЗ и сценарии — HEAD' : 'Предложить ГИП'}</button>
    <p className="small muted">Куратор ГИП объекта снимется сам, назначит человека с объекта или предложит другую дату. HEAD утвердит сценарии или вернёт с правкой. Ответы, правки и переписка — в карточке этой съёмки.</p>
  </Sheet>
}

function ShootEditor({ x, team, faces, places, onClose, onSaved }) {
  const [b, setB] = useState({ title: x.title || '', shoot_date: x.shoot_date || '', at_time: x.at_time || '', object_id: x.object_id || '',
    place: x.place || '', crew: x.crew || [], idea_id: x.idea_id || '', note: x.note || '', status: x.status || 'planned',
    on_cam: x.on_cam || [], place_kind: x.place_kind || (x.object_id ? 'object' : '') })
  const [objs, setObjs] = useState([])
  const [ideas, setIdeas] = useState([])
  const [msg, setMsg] = useState('')
  const [sent, setSent] = useState(null)
  useEffect(() => { api('/objects').then(setObjs, () => {}); api('/mkt/ideas').then(r => setIdeas(r.items.filter(i => i.status !== 'dropped')), () => {}) }, [])
  const set = (k, v) => setB(s => ({ ...s, [k]: v }))
  const flip = (k, id) => set(k, b[k].includes(id) ? b[k].filter(c => c !== id) : [...b[k], id])
  const idea = ideas.find(i => i.id === +b.idea_id)
  const pickIdea = id => { const i = ideas.find(i => i.id === +id); setB(s => ({ ...s, idea_id: id, title: s.title || i?.title || '', on_cam: s.on_cam.length || !i?.person_id ? s.on_cam : [i.person_id] })) }
  const body = status => ({ ...b, status, object_id: b.place_kind === 'object' && b.object_id ? +b.object_id : null, place_kind: b.place_kind || null,
    idea_id: b.idea_id ? +b.idea_id : null, at_time: b.at_time || null, place: b.place || null, note: b.note || null })
  const save = (status = b.status) => {
    if (!b.title.trim() || !b.shoot_date) return setMsg('Нужны название и дата.')
    return api(x.id ? `/mkt/shoots/${x.id}` : '/mkt/shoots', { method: 'POST', body: body(status) }).then(r => r, e => { setMsg(e.message); throw e })
  }
  const send = async () => {
    if (!b.on_cam.length) return setMsg('Отметь, кого снимаем.')
    try {
      const r = await save(); const id = x.id || r.id
      const s = await api(`/mkt/shoots/${id}/send`, { method: 'POST' })
      setSent(s)
    } catch (e) { setMsg(e.message) }
  }
  if (sent) return <Sheet title="Сценарий отправлен" onClose={onSaved}>
    {sent.sent.length > 0 && <p>В бот ушло: {sent.sent.join(', ')}. Ответ «Буду / Другое время / Не хочу» придёт тебе и появится на карточке.</p>}
    {sent.miss.length > 0 && <p className="small why">Не дошло: {sent.miss.join(', ')} — нет связи с ботом. Позвони или напиши сам.</p>}
    <button onClick={onSaved}>Готово</button></Sheet>
  return <Sheet title={x.id ? 'Съёмка' : 'Новая съёмка'} onClose={onClose}>
    {x.id && <ShootRoom id={x.id} />}
    <input placeholder="Что снимаем" value={b.title} onChange={e => set('title', e.target.value)} />
    <label className="muted small">Дата и время</label>
    <input type="date" value={b.shoot_date} onChange={e => set('shoot_date', e.target.value)} />
    <input placeholder="Время, например 11:00" value={b.at_time} onChange={e => set('at_time', e.target.value)} />
    <label className="muted small">Где</label>
    <div className="chips">{Object.entries(places).map(([k, t]) => <button key={k} className={b.place_kind === k ? 'on' : ''} onClick={() => set('place_kind', k)}>{PLACE_IC[k]} {t}</button>)}</div>
    {b.place_kind === 'object' ? <select aria-label="Объект" value={b.object_id} onChange={e => set('object_id', e.target.value)}><option value="">— объект —</option>
      {objs.map(o => <option key={o.id} value={o.id}>№{o.id} {o.title}</option>)}</select>
      : <input placeholder="Адрес или название площадки" value={b.place} onChange={e => set('place', e.target.value)} />}
    <label className="muted small">Идея и сценарий</label>
    <select aria-label="Идея" value={b.idea_id} onChange={e => pickIdea(e.target.value)}><option value="">Без идеи</option>
      {ideas.map(i => <option key={i.id} value={i.id}>{i.title}{i.series ? ` · ${i.series}` : ''}</option>)}</select>
    {idea?.text && <p className="small mktclip shscen">{idea.text}</p>}
    <label className="muted small">Кто в кадре</label>
    <div className="chips">{faces.filter(f => f.on_camera || b.on_cam.includes(f.id)).map(f => <button key={f.id} className={b.on_cam.includes(f.id) ? 'on' : ''} title={f.on_camera || ''} onClick={() => flip('on_cam', f.id)}>{f.full_name}</button>)}</div>
    <select aria-label="Добавить в кадр" value="" onChange={e => e.target.value && flip('on_cam', +e.target.value)}><option value="">+ ещё человек</option>
      {faces.filter(f => !b.on_cam.includes(f.id)).map(f => <option key={f.id} value={f.id}>{f.full_name}{f.on_camera ? ` — ${f.on_camera}` : ''}</option>)}</select>
    {x.cam?.length > 0 && <div className="shcam">{x.cam.map(c => <span key={c.id} className={'badge ' + (ANSW[c.answer]?.[1] || '')}>{c.name}: {c.answer ? ANSW[c.answer][0] : x.sent_at ? 'ждём ответ' : 'не отправлено'}</span>)}</div>}
    <label className="muted small">Кто снимает</label>
    <div className="chips">{team.map(t => <button key={t.id} className={b.crew.includes(t.id) ? 'on' : ''} onClick={() => flip('crew', t.id)}>{t.full_name}</button>)}</div>
    <textarea rows={3} placeholder="Что взять, во что одеться, кого позвать" value={b.note} onChange={e => set('note', e.target.value)} />
    {msg && <p className="small why">{msg}</p>}
    <button onClick={() => save()?.then(onSaved, () => {})}>Сохранить</button>
    {b.status !== 'cancelled' && b.on_cam.length > 0 && <button className="ghost" onClick={send}>📩 {x.sent_at ? 'Отправить сценарий ещё раз' : 'Отправить сценарий в бот'}</button>}
    {x.id && b.status === 'planned' && <div className="seg"><button className="ghost" onClick={() => save('done')?.then(onSaved, () => {})}>Снято ✓</button>
      <button className="ghost" onClick={() => save('cancelled')?.then(onSaved, () => {})}>Отменить</button></div>}
  </Sheet>
}
