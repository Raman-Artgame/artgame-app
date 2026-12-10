import React, { useEffect, useRef, useState } from 'react'
import { api, uuid } from './api.js'
import { enqueue } from './queue.js'
import { shrink } from './work.jsx'
import { CamLabel } from './camera.jsx'
import { UpList, isImg, isVid, useUpQueue } from './upq.jsx'

// Разделы проекта (HEAD 09.11: «что за что отвечает», плашка «Видео»)
export const KIND = { design: 'Эскизы', photo: 'Фото', video: 'Видео', media: 'Продакшн', doc: 'Документы' }
const ABOUT = {
  design: 'Эскизы от дизайнера — из папки сделки «ДИЗАЙН». Утверждённый — первым.',
  photo: 'Всё, что сняли на объекте: фото до и после из смен и добавленные вручную.',
  video: 'Видео с объекта: снятое на смене и загруженное в «Продакшн». Видят все на проекте.',
  media: 'Продакшн — лучшее, что HEAD утвердил для соцсетей и портфолио: фото, видео, рилс.',
  doc: 'Договор, счета, акты. Видят HEAD, МОП, Про и главные.' }
const PROD = new Set(['head', 'lead_artist', 'artist_pro', 'print_master'])
const DZ_ROLES = new Set(['lead_designer', 'designer_asst'])
const DOC_ROLES = new Set(['head', 'mop', 'mop_vip', 'artist_pro', 'lead_artist', 'print_master', 'lead_designer'])
const size = b => b > 1e6 ? (b / 1e6).toFixed(1) + ' МБ' : Math.ceil(b / 1e3) + ' КБ'

// Большой файл грузится с телефона прямо в Google; сервер только выдаёт ссылку и проверяет результат.
// Большой файл — прямо в Google, частями (HEAD 24.11: «видео не загружаются»). Раньше файл шёл одним куском: на телефоне
// любой обрыв связи на видео в сотни мегабайт рвал загрузку целиком. Теперь части по 8 МБ: обрыв — ждём, спрашиваем у Google,
// сколько уже принято, и продолжаем с этого места (до 8 попыток подряд). Экран на время загрузки не гаснет, где это возможно.
const CHUNK = 8 * 1024 * 1024   // кратно 256 КБ — требование Google
const wait = ms => new Promise(r => setTimeout(r, ms))
const put = (url, body, headers = {}, onLoaded = null) => new Promise((ok, fail) => {
  const x = new XMLHttpRequest()
  x.open('PUT', url)
  for (const [k, v] of Object.entries(headers)) x.setRequestHeader(k, v)
  if (onLoaded) x.upload.onprogress = e => onLoaded(e.loaded)
  x.onload = () => ok(x)
  x.onerror = x.onabort = x.ontimeout = () => fail(new Error('нет сети'))
  x.send(body)
})
const accepted = (x, fallback) => { let r = null; try { r = x.getResponseHeader('Range') } catch { /* заголовок не отдан */ } const m = /-(\d+)$/.exec(r || ''); return m ? +m[1] + 1 : fallback }
export async function sendToGoogle(url, file, onProgress) {
  if (file.size <= CHUNK) {   // маленький файл — одним запросом, как раньше
    for (let t = 0; ; t++) {
      try {
        const x = await put(url, file, {}, n => onProgress(n / file.size))
        if (x.status < 300) return JSON.parse(x.responseText)
        if (x.status < 500 && x.status !== 429) throw Object.assign(new Error('Google ' + x.status), { fatal: true })
      } catch (e) { if (e.fatal || t >= 4) throw e }
      await wait(1500 * (t + 1))
    }
  }
  let off = 0, tries = 0
  for (;;) {
    const end = Math.min(file.size, off + CHUNK)
    let x = null
    try { x = await put(url, file.slice(off, end), { 'Content-Range': `bytes ${off}-${end - 1}/${file.size}` }, n => onProgress(Math.min(1, (off + n) / file.size))) } catch { /* обрыв — ниже */ }
    if (x && x.status < 300) return JSON.parse(x.responseText)
    if (x && x.status === 308) { off = accepted(x, end); tries = 0; continue }
    if (x && [400, 401, 403, 404, 410].includes(x.status)) throw new Error(x.status === 404 || x.status === 410 ? 'загрузка устарела — выбери файл ещё раз' : 'Google ' + x.status)
    if (++tries > 8) throw new Error('нет сети')
    await wait(Math.min(30000, 1000 * 2 ** tries))
    try {   // сколько Google уже принял
      const q = await put(url, null, { 'Content-Range': `bytes */${file.size}` })
      if (q.status < 300) return JSON.parse(q.responseText)
      if (q.status === 308) off = accepted(q, 0)
    } catch { /* сети всё ещё нет — следующая попытка */ }
  }
}
export function uploadBig(objectId, kind, file, onProgress, extra = {}) {
  let lock = null
  try { navigator.wakeLock?.request('screen').then(l => { lock = l }, () => {}) } catch { /* не поддерживается */ }
  return api(`/objects/${objectId}/uploads`, { method: 'POST',
    body: { client_uid: uuid(), kind, name: file.name, mime: file.type || 'application/octet-stream', size: file.size, ...extra } })
    .then(r => r.done ? r : sendToGoogle(r.upload_url, file, onProgress)
      .then(g => api(`/files/${r.file_id}/done`, { method: 'POST', body: { drive_id: g.id } })))
    .finally(() => { try { lock?.release() } catch { /* уже отпущен */ } })
}

const isVideo = f => (f.mime || '').startsWith('video/') || f.media_type === 'video' || f.media_type === 'reels'
const isImage = f => (f.mime || '').startsWith('image/')

// Скачать сразу (HEAD 09.11): в Telegram — его загрузкой, в браузере — файлом, без перехода на страницу
export function download(f) {
  const url = new URL(f.url + (f.url.includes('?') ? '&' : '?') + 'dl=1', location.href).href
  const tg = window.Telegram?.WebApp
  if (tg?.downloadFile && tg.isVersionAtLeast?.('8.0')) { try { tg.downloadFile({ url, file_name: f.name || 'file' }); return } catch { /* ниже — обычной ссылкой */ } }
  const a = document.createElement('a'); a.href = url; a.download = f.name || ''; document.body.appendChild(a); a.click(); a.remove()
}

// Просмотр внутри приложения: фото — крупно, видео — плеером, остальное — «Скачать»
// HEAD 18.11: «нормально сделать, чтобы можно было отчёты листать» — list + onNav: свайп влево/вправо, стрелки, счётчик «2 из 5»
export function Viewer({ f, onClose, extra = null, list = null, onNav = null }) {
  // тип не известен (ссылка из ленты, чек) — сначала картинкой, не вышло — видео, не вышло — карточка «Скачать»
  const [mode, setMode] = useState(null)
  const touch = useRef(null)
  useEffect(() => setMode(null), [f])
  const many = !!(f && onNav && list && list.length > 1)
  const i = many ? Math.max(0, list.findIndex(x => x === f || (x.url && x.url === f.url))) : 0
  const go = d => many && onNav(list[(i + d + list.length) % list.length])
  useEffect(() => {
    if (!f) return
    const k = e => { if (e.key === 'ArrowRight') go(1); else if (e.key === 'ArrowLeft') go(-1); else if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', k)
    if (many) [1, -1].forEach(d => { const x = list[(i + d + list.length) % list.length]; if (x && !isVideo(x)) new Image().src = x.url })   // соседние — заранее
    return () => document.removeEventListener('keydown', k)
  }, [f, list])
  if (!f) return null
  const m = mode || (isVideo(f) ? 'video' : isImage(f) || !f.mime ? 'img' : 'file')
  const ts = e => { touch.current = { x: e.touches[0].clientX, y: e.touches[0].clientY } }
  const te = e => {
    const t = touch.current; touch.current = null
    if (!t || !many) return
    const dx = e.changedTouches[0].clientX - t.x, dy = e.changedTouches[0].clientY - t.y
    if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy) * 1.3) go(dx < 0 ? 1 : -1)
  }
  return <div className="lightbox viewer" onClick={onClose} onTouchStart={ts} onTouchEnd={te}>
    {many && <div className="vcount" onClick={e => e.stopPropagation()}>{i + 1} из {list.length}</div>}
    {many && <button className="vnav prev" aria-label="Назад" onClick={e => { e.stopPropagation(); go(-1) }}>‹</button>}
    {many && <button className="vnav next" aria-label="Дальше" onClick={e => { e.stopPropagation(); go(1) }}>›</button>}
    <div className="vbox" onClick={e => e.stopPropagation()}>
      {m === 'video' ? <video src={f.url} controls playsInline autoPlay preload="metadata" onError={() => setMode('file')} /> :
        m === 'img' ? <img src={f.url} alt={f.name || ''} onError={() => setMode(f.mime ? 'file' : 'video')} /> : <div className="vfile">📄<b>{f.name || 'Файл'}</b></div>}
    </div>
    {f.name && <p>{f.name}{f.size ? ` · ${size(f.size)}` : ''}</p>}
    <div className="vbtns" onClick={e => e.stopPropagation()}>
      <button className="mini" onClick={() => download(f)}>⬇ Скачать</button>
      <button className="ghost mini" onClick={onClose}>Закрыть</button></div>
    {extra && <div className="vextra" onClick={e => e.stopPropagation()}>{extra}</div>}
  </div>
}

// Фото не с этого объекта (HEAD 14.11, 1611): HEAD переносит фото — одно или все фото этого человека за тот день — в нужный проект
function MoveFile({ f, from, onMoved }) {
  const [list, setList] = useState(null)
  const [to, setTo] = useState('')
  const [all, setAll] = useState(true)
  const [msg, setMsg] = useState('')
  if (!list) return <button className="ghost mini" onClick={() => api('/head/move-targets').then(r => setList(r.filter(o => o.id !== from)), e => setMsg(e.message))}>
    Не с этого объекта? Перенести{msg ? ' · ' + msg : ''}</button>
  const go = () => api(`/files/${f.id}/move`, { method: 'POST', body: { object_id: +to, same_day: all } })
    .then(r => { setMsg(`Перенесено в №${r.object_id} ${r.object_title}: ${r.files} фото.`); setTimeout(onMoved, 1200) }, e => setMsg(e.message))
  return <div className="moveshift">
    <select value={to} onChange={e => setTo(e.target.value)}><option value="">— в какой проект —</option>
      {list.map(o => <option key={o.id} value={o.id}>№{o.id} · {o.title}{o.city ? ` — ${o.city}` : ''}</option>)}</select>
    <label className="check"><input type="checkbox" checked={all} onChange={e => setAll(e.target.checked)} /> и все фото {f.by || 'этого человека'} за этот день</label>
    <button className="mini" disabled={!to} onClick={go}>Перенести</button>
    {msg && <p className="small">{msg}</p>}
  </div>
}

// Галерея проекта (HEAD 08.11, «Проекты» и «Объекты» — один раздел): эскизы, фото с объекта, видео, продакшн, документы.
// Миниатюра файла; не загрузилась (HEAD 22.11: у PNG эскизов был значок «?») — аккуратный значок с типом файла
function Thumb({ f }) {
  const [st, setSt] = useState('')   // '' — грузится, 'ok', 'bad'
  const ext = (f.name || '').split('.').pop()
  const badge = <span className={f.thumb ? 'mext' : ''}>{isVideo(f) ? '▶' : f.thumb && ext.length <= 4 ? ext.toUpperCase() : '📄'}</span>
  if (!f.thumb || st === 'bad') return badge
  // пока превью грузится (большой файл сервер готовит несколько секунд) — значок типа, а не пустой квадрат
  return <>{st !== 'ok' && badge}<img src={f.thumb} alt="" style={st === 'ok' ? null : { position: 'absolute', opacity: 0 }} onLoad={() => setSt('ok')} onError={() => setSt('bad')} /></>
}

// «Как правильно делать продакшн» (HEAD 30.11): рядом с загрузкой в «Продакшн» и в карточке проекта; коротко — то же в напоминании куратору.
export const PROD_TIPS = [
  ['Подготовьте объект', 'уберите стремянки, плёнку, банки и скотч; включите весь свет; протрите пыль с пола в кадре.'],
  ['Общий план', '3–5 фото всей работы с разных точек: телефон ровно, без перекоса, и горизонтально, и вертикально.'],
  ['Детали', '5–10 фото крупно: лица, буквы, фактура, переходы цвета.'],
  ['Масштаб', '1–2 фото с человеком или мебелью рядом — чтобы было видно размер.'],
  ['Видео', 'проход вдоль стены 15–30 секунд: медленно, вертикально, без зума. Есть «до» или таймлапс процесса — тоже сюда.'],
  ['Оригиналы', 'без фильтров и надписей; не пересылайте через WhatsApp — он сжимает. Загружайте прямо с телефона.'],
  ['Куда', '«Продакшн» → «Загрузить» (Главный, Про, Мастер печати) или в карточке проекта «Фото в Продакшн» — любой из бригады, куратор ГИП подтверждает.'],
]
export function ProdTips({ open = false }) {
  return <details className="prodtips" open={open}><summary>Как снимать продакшн</summary>
    <ol>{PROD_TIPS.map(([t, x]) => <li key={t}><b>{t}:</b> {x}</li>)}</ol></details>
}

// HEAD 07.12 «что-то из отчётов может пойти в продакшн — где утверждать?»: ★ на любом кадре объекта.
// HEAD — сразу в «Продакшн»; Главный, Про, Мастер печати — предложение, HEAD решает в «Проверке» → «В Продакшн».
function StarProd({ f, head, onDone }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  if (f.review === 'approved') return <p className="small okc" style={{ margin: '0 0 6px' }}>✓ В Продакшне</p>
  if (f.review === 'pending' && (f.review_note || '').startsWith('Выбрал(а) куратор')) return <p className="small okc" style={{ margin: '0 0 6px' }}>★ В Продакшне — выбрал куратор ГИП{head ? '' : ', HEAD может вернуть'}</p>
  if (f.review === 'pending' && !head) return <p className="small muted" style={{ margin: '0 0 6px' }}>★ Предложено — ждёт HEAD</p>
  const go = () => { setBusy(true); setErr(''); api(`/files/${f.id}/to-prod`, { method: 'POST' }).then(r => onDone(r.review, r.curator), e => setErr(e.message)).finally(() => setBusy(false)) }
  return <div style={{ margin: '0 0 6px' }}><button className="mini" disabled={busy} onClick={go}>{busy ? 'Отправляю…' : head ? '★ В Продакшн' : '★ Предложить в Продакшн'}</button>
    {err && <span className="small why"> {err}</span>}</div>
}

const FOLD = 3   // эскизов больше трёх — список свёрнут
export function Gallery({ obj, me, start = 'design', only, skip = [], bare = false, top = null }) {
  const [kind, setKind] = useState(start)
  const [list, setList] = useState(null)
  const [busy, setBusy] = useState('')
  const [open, setOpen] = useState(null)
  const [all, setAll] = useState(false)
  const load = () => (kind === 'media' ? api(`/media?scope=object&object_id=${obj.id}`).then(r => r.items) :
    kind === 'video' ? api(`/media?scope=object&type=video&object_id=${obj.id}`).then(r => r.items) : api(`/objects/${obj.id}/files?kind=${kind}`))
    .then(setList, () => setList([]))
  useEffect(() => { setList(null); load() }, [kind])
  useEffect(() => { window.addEventListener('artgame:queue', load); return () => window.removeEventListener('artgame:queue', load) }, [kind])
  const kinds = Object.keys(KIND).filter(k => (k !== 'doc' || DOC_ROLES.has(me.role_code)) && (!only || only.includes(k)) && !skip.includes(k))
  // дизайнер — по роли, не только по зоне (HEAD 03.12: у Глеба не было кнопки «Загрузить эскиз»; сервер пускает так же)
  const canBig = (kind === 'design' && (me.role_code === 'head' || DZ_ROLES.has(me.role_code) || (me.zones || []).includes('design'))) || (kind === 'doc' && DOC_ROLES.has(me.role_code))
  const canVideo = kind === 'video' && (PROD.has(me.role_code) || me.reels) && !me._view_as
  const canProd = kind === 'media' && PROD.has(me.role_code) && !me._view_as

  const addPhotos = async files => {
    setBusy(`Фото: 0 из ${files.length}`)
    let left = 0
    for (const [i, f] of [...files].entries()) {
      left = await enqueue(`/objects/${obj.id}/photos`, { data: await shrink(f) })
      setBusy(`Фото: ${i + 1} из ${files.length}`)
    }
    setBusy(left ? 'Фото сохранены на телефоне, отправятся, когда будет сеть.' : '')
    load()
  }
  const addBig = async (file, k = kind, extra = {}) => {
    try {
      await uploadBig(obj.id, k, file, p => setBusy(`${file.name}: ${Math.round(p * 100)}%`), extra)
      setBusy(k === 'media' ? 'Видео загружено — HEAD посмотрит и лучшее отправит в «Продакшн».' : ''); load()
    } catch (e) { setBusy(`Не загрузилось: ${e.message}. Нужна сеть, попробуй ещё раз.`) }
  }
  // HEAD 07.12: «в продакшн загружать сразу много видео» — видео пачкой, очередью с полосками (upq.jsx)
  // своя очередь у «Видео» и у «Продакшн» (07.12: загрузка из «Видео» показывалась и во вкладке «Продакшн» — HEAD путался)
  const vq = useUpQueue(q => { if (q.some(i => i.st === 'ok')) { window.dispatchEvent(new Event('artgame:prod')); setBusy(me.role_code === 'head' ? 'Видео загружены и сразу в «Продакшн».' : 'Видео загружены. Лучшее отметь ★ — HEAD решит в «Проверке».'); load() } })
  const pq = useUpQueue(q => { if (q.some(i => i.st === 'ok')) { window.dispatchEvent(new Event('artgame:prod')); setBusy(me.role_code === 'head' ? '' : 'Загружено — HEAD решит в «Проверке» → «В Продакшн».'); load() } })
  const grid = kind === 'photo'   // фото — сеткой; эскизы, видео, продакшн, документы — списком с названием
  const pics = list && (grid ? list.filter(f => f.thumb) : [])
  const rows = list ? list.filter(f => !grid || !f.thumb) : []
  const fold = kind === 'design' && rows.length > FOLD
  const empty = { design: 'Эскизов и файлов в печать пока нет — их загружает дизайнер.', video: 'Видео пока нет.', media: 'Утверждённого материала пока нет.' }
  return <div className={bare ? 'gbare' : 'card'}>
    {kinds.length > 1 && <div className="segf">{kinds.map(k => <button key={k} className={k === kind ? 'on' : ''} onClick={() => setKind(k)}>{KIND[k]}</button>)}</div>}
    {top}
    {!bare && <p className="small muted gabout">{ABOUT[kind]}</p>}
    {/* HEAD 16.11: на iPhone без capture — меню, на Samsung в Telegram — только галерея; поэтому две кнопки */}
    {kind === 'photo' && <div className="seg snapbtns"><CamLabel multi className="btnlike" onFiles={addPhotos}>📷 Снять фото с объекта</CamLabel>
      <label className="btnlike ghost">🖼 Из галереи
      <input type="file" accept="image/*" multiple hidden onChange={e => { const f = [...e.target.files]; e.target.value = ''; f.length && addPhotos(f) }} /></label></div>}
    {canBig && <label className="photo"><span>⬆ Загрузить {kind === 'design' ? 'эскизы или файлы в печать' : 'файл'}</span>
      {/* HEAD 26.11: эскизы пачкой — на крупном объекте стен много */}
      <input type="file" hidden multiple={kind === 'design'} onChange={async e => { const fs = [...e.target.files]; e.target.value = ''; for (const f of fs) await addBig(f) }} /></label>}
    {canVideo && <label className="photo"><span>🎥 Загрузить видео с объекта (можно сразу много)</span>
      <input type="file" accept="video/*" multiple hidden onChange={e => { const fs = [...e.target.files]; e.target.value = ''; fs.length && vq.add(fs.map(f => ({ file: f, obj: obj.id, type: 'video', err: isVid(f) ? '' : 'это не видео' }))) }} /></label>}
    {canVideo && <UpList uq={vq} />}
    {/* HEAD 07.12: «почему в Продакшн я не могу загрузить через проект?» — загрузка прямо во вкладке; у HEAD — сразу утверждено */}
    {canProd && <label className="photo"><span>⬆ Загрузить фото и видео в Продакшн (можно сразу много)</span>
      <input type="file" accept="image/*,video/*" multiple hidden onChange={e => { const fs = [...e.target.files]; e.target.value = ''; fs.length && pq.add(fs.map(f => ({ file: f, obj: obj.id,
        type: isImg(f) ? 'photo' : 'video', err: isImg(f) || isVid(f) ? '' : 'не фото и не видео' }))) }} /></label>}
    {canProd && <UpList uq={pq} />}
    {busy && <p className="muted small">{busy}</p>}
    {!list ? <p className="muted">Загрузка…</p> : !list.length ? <p className="muted small">{empty[kind] || 'Пока пусто.'}</p> : <>
      {pics.length > 0 && <div className="grid">{pics.map(f => <button key={f.id} className="gpic" onClick={() => setOpen(f)}><img src={f.thumb} alt={f.name} loading="lazy" /></button>)}</div>}
      {/* HEAD 26.11: длинный список эскизов неудобно листать — свёрнуто: счётчик и превью первых, по нажатию раскрывается */}
      {fold && <button className={'gfold' + (all ? ' on' : '')} aria-expanded={all} onClick={() => setAll(!all)}>
        <span className="gfoldt"><b>{KIND[kind] || 'Файлы'} · {rows.length}</b><i>{all ? 'Свернуть ▴' : 'Показать все ▾'}</i></span>
        {!all && <span className="gfoldp">{rows.slice(0, 4).map(f => <span key={f.id} className="mthumb"><Thumb f={f} /></span>)}{rows.length > 4 && <em>+{rows.length - 4}</em>}</span>}
      </button>}
      {(fold && !all ? [] : rows).map(f => <div key={f.id} className="mitem">
        <button className="mthumb" onClick={() => setOpen(f)}><Thumb f={f} /></button>
        <div className="mbody"><a onClick={() => setOpen(f)}><b>{f.media_type === 'reels' ? '🎬 ' : f.media_type === 'video' ? '▶ ' : ''}{f.name}</b></a>{kind === 'design' && (f.approved_at || /утвержд/i.test(f.note || '')) && <i className="okmark small"> ✓ в работу</i>}<br />
          <span className="muted small">{f.size ? size(f.size) + ' · ' : ''}{f.by} · {new Date(f.created_at).toLocaleDateString('ru-RU')}{kind === 'video' && f.review === 'approved' ? ' · в Продакшн' : ''}</span></div>
        {kind === 'design' && canBig && !me._view_as && <button className={'mini' + (f.approved_at ? ' ghost' : '')} title="Эстафета: утверждённый эскиз увидят МОП, ГИП и бригада"
          onClick={() => api(`/design/files/${f.id}/approve`, { method: 'POST', body: { on: !f.approved_at } }).then(load, e => setBusy(e.message))}>{f.approved_at ? 'Снять' : 'В работу'}</button>}
        <button className="ghost mini" aria-label="Скачать" onClick={() => download(f)}>⬇</button>
      </div>)}</>}
    <Viewer f={open} onClose={() => setOpen(null)} list={pics && pics.length > 1 && pics.includes(open) ? pics : null} onNav={setOpen} extra={open && !me._view_as && ['photo', 'video', 'media'].includes(kind)
      ? <>{['photo', 'video'].includes(kind) && (me.role_code === 'head' || PROD.has(me.role_code)) && <StarProd key={'s' + open.id} f={open} head={me.role_code === 'head'} onDone={(r, c) => { setOpen({ ...open, review: r, review_note: c ? 'Выбрал(а) куратор ' : open.review_note }); load(); window.dispatchEvent(new Event('artgame:prod')) }} />}
        {me.role_code === 'head' && <MoveFile key={open.id} f={open} from={obj.id} onMoved={() => { setOpen(null); load() }} />}</> : null} />
  </div>
}

// Любая ссылка на файл приложения (/api/files/…/content) открывается здесь же, а не в браузере (HEAD 09.11)
// HEAD 04.12: «не открываются отдельные ссылки, всё внутри приложения… приходится перезаходить» —
// любая ссылка на другой сайт (Битрикс, Диск, Meta, WhatsApp…) — только новой вкладкой (в Telegram — его браузером), приложение остаётся открытым
export function openOutside(href) {
  const t = window.Telegram?.WebApp
  if (t?.openLink && t.initData) { try { t.openLink(href); return } catch { /* ниже */ } }
  window.open(href, '_blank', 'noopener')
}
function outside(e) {
  if (e.defaultPrevented || e.button > 0 || e.metaKey || e.ctrlKey || e.shiftKey) return false
  const a = e.target.closest?.('a[href]')
  if (!a || a.hasAttribute('download')) return false
  let u; try { u = new URL(a.getAttribute('href'), location.href) } catch { return false }
  if (!/^https?:$/.test(u.protocol) || u.origin === location.origin) return false
  e.preventDefault(); openOutside(u.href); return true
}

export function FileLinks() {
  const [f, setF] = useState(null)
  const [list, setList] = useState(null)
  useEffect(() => {
    // HEAD 03.12: «открывается отдельной вкладкой… везде сделать, чтобы нормально открывалось» —
    // любой файл приложения (фото, чек, документ) — в просмотре поверх страницы; «Скачать» (dl=1, download) не трогаем
    const isFile = a => { const h = a.getAttribute('href') || ''; return /\/(content|thumb|hrthumb)\b/.test(h) && !/[?&]dl=1/.test(h) && !a.hasAttribute('download') }
    const item = a => ({ url: a.getAttribute('href'), name: a.getAttribute('title') || a.textContent.trim() || '' })
    const on = e => {
      if (outside(e)) return
      const a = e.target.closest?.('a[href*="/api/files/"], a[href*="/api/hr/files/"]')
      if (!a || !isFile(a) || e.defaultPrevented) return
      e.preventDefault()
      // фото отчёта листаются (HEAD 18.11): все фото-ссылки той же строки смены/проекта — до, после и доп. фото
      const box = a.querySelector('img') && a.closest('.row, .card')
      const links = box ? [...box.querySelectorAll('a[href*="/api/files/"], a[href*="/api/hr/files/"]')].filter(x => isFile(x) && x.querySelector('img')) : []
      const all = links.length > 1 ? links.map(item) : null
      setList(all)
      setF(all ? all[links.indexOf(a)] : item(a))
    }
    // перехват на погружении: окна поверх страницы (карточка сделки и др.) гасят всплытие клика, и ссылка уходила в новую вкладку
    document.addEventListener('click', on, true)
    return () => document.removeEventListener('click', on, true)
  }, [])
  return <Viewer f={f} list={list} onNav={setF} onClose={() => { setF(null); setList(null) }} />
}
