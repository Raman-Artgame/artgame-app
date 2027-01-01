import React, { useEffect, useRef, useState } from 'react'
import { uuid } from './api.js'
import { enqueue, enqueueBig } from './queue.js'

// Видео «до» и «после» смены (HEAD 03.12: «чтобы ребята делали фотографии и видео короткие до и после обязательно каждый день…
// с подсказками»; «строго, как с фото»). Запись в приложении: задняя камера, 720p, ~1,2 Мбит/с — 10 с ≈ 1,5 МБ, сама
// останавливается на 10-й секунде. Нет записи в приложении (старый телефон) — камера телефона (capture), до 20 МБ.
// Камера не работает — «Не могу снять» с причиной: смена идёт, в «Проверке» ⚠.
export const VIDEO_SEC = 8    // HEAD 03.12: «давай 8 секунд минимум»
export const VIDEO_MAX = 30   // дольше — сама останавливается; 30 с — HEAD 12.12: одно видео на смену, пройти по всем стенам
const MAX_FILE = 20 * 1024 * 1024
const canRecord = () => typeof window !== 'undefined' && !!window.MediaRecorder && !!navigator.mediaDevices?.getUserMedia
const pickMime = () => ['video/mp4;codecs=avc1', 'video/mp4', 'video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm']
  .find(m => { try { return MediaRecorder.isTypeSupported(m) } catch { return false } }) || ''

// у файла из галереи тип бывает пустым (Android) — сервер принимает только video/…: ставим по расширению
const vtype = f => /^video\//.test(f.type || '') ? f.type.split(';')[0] : /\.(mov|qt)$/i.test(f.name || '') ? 'video/quicktime' : 'video/mp4'
// HEAD 18.12 («загрузка фото и видео очень медленная»): видео больше не превращаем в текст (base64, +33 % к размеру) и не гоним
// через наш сервер. Файл лежит в телефоне как есть и уходит прямо в Google частями (queue.enqueueBig), сервер только выдаёт ссылку.
const asVideo = b => new Blob([b], { type: vtype(b) })

// Подсказка: как снять, чтобы и куратор понял, и маркетингу пригодилось
export function VideoTips({ tag }) {
  return <ul className="vtips">
    <li><i>📱</i><span><b>Телефон вертикально</b> — горизонтальное уйдёт с пометкой ⚠: для рилс и сторис нужно вертикальное</span></li>
    <li><i>👣</i><span><b>Отойди на 3 шага</b>, чтобы вся стена была в кадре</span></li>
    <li><i>↔️</i><span><b>Медленно веди слева направо</b>, не меньше {VIDEO_SEC} секунд, без зума</span></li>
    {tag === 'after' && <li><i>🎯</i><span><b>С той же точки, что утром</b> — фото «до» будет просвечивать на экране</span></li>}
  </ul>
}

// длительность и размер кадра файла (запись в приложении сама держит минимум); поворот из файла браузер уже учёл
const probe = url => new Promise(ok => {
  const v = document.createElement('video'); v.preload = 'metadata'
  v.onloadedmetadata = () => ok({ sec: v.duration, w: v.videoWidth, h: v.videoHeight }); v.onerror = () => ok({}); v.src = url
  setTimeout(() => ok({}), 5000)
})
// HEAD 14.12: «чтобы были в вертикальном формате, а не в горизонтальном» ; 27.12: отклонённое видео терялось, и смена
// закрывалась совсем без видео — теперь горизонтальное принимаем с ⚠ (проверяющий видит) и просим переснять (размер не узнали — без ⚠)
export const isWide = m => !!(m?.w && m?.h && m.w > m.h * 1.05)

// HEAD 08.12 (Арслан Уразалинов: видео 22 МБ не брало, обрезал — «меньше 8 с», 40 минут сжимал на сторонних сайтах):
// большое видео из галереи телефон сам пережимает — проигрывает его в фоне и записывает заново 720p, ~1,2 Мбит/с, первые
// VIDEO_MAX секунд (20 с ≈ 3 МБ). Человеку ничего обрезать и сжимать не надо. Не вышло (старый телефон) — честная просьба.
export const shrink = (file, onSec) => new Promise((ok, no) => {
  const url = URL.createObjectURL(file), v = document.createElement('video')
  v.muted = true; v.playsInline = true; v.setAttribute('playsinline', ''); v.preload = 'auto'
  v.style.cssText = 'position:fixed;left:0;top:0;width:2px;height:2px;opacity:0;pointer-events:none'
  document.body.appendChild(v)
  let rec, raf, done = false
  const end = err => { if (done) return; done = true; cancelAnimationFrame(raf); clearTimeout(guard); v.pause(); v.remove(); URL.revokeObjectURL(url); err && no(err) }
  const guard = setTimeout(() => end(new Error('timeout')), (VIDEO_MAX + 25) * 1000)
  v.onerror = () => end(new Error('video'))
  v.onloadedmetadata = async () => {
    try {
      const k = Math.min(1, 1280 / Math.max(v.videoWidth || 1280, v.videoHeight || 720))
      const c = document.createElement('canvas'); c.width = Math.round((v.videoWidth || 1280) * k / 2) * 2; c.height = Math.round((v.videoHeight || 720) * k / 2) * 2
      const g = c.getContext('2d'), mime = pickMime(), chunks = []
      rec = new MediaRecorder(c.captureStream(25), { ...(mime ? { mimeType: mime } : {}), videoBitsPerSecond: 1_200_000 })
      rec.ondataavailable = e => e.data.size && chunks.push(e.data)
      rec.onstop = () => { const b = new Blob(chunks, { type: (rec.mimeType || mime || 'video/mp4').split(';')[0] }); end(); b.size ? ok(b) : no(new Error('empty')) }
      const limit = Math.min(isFinite(v.duration) ? v.duration : VIDEO_MAX, VIDEO_MAX)
      const draw = () => {
        g.drawImage(v, 0, 0, c.width, c.height)
        onSec?.(Math.min(Math.floor(v.currentTime), Math.floor(limit)), Math.round(limit))
        if (v.currentTime >= limit || v.ended) return rec.state === 'recording' && rec.stop()
        raf = requestAnimationFrame(draw)
      }
      v.onended = () => rec.state === 'recording' && rec.stop()
      await v.play()
      g.drawImage(v, 0, 0, c.width, c.height); rec.start(500); draw()
    } catch (e) { end(e) }
  }
  v.src = url
})

// Отправить видео стены в очередь телефона: обычное (сжатое) — одним запросом, большой оригинал — частями прямо в Google
export const hasVid = v => !!(v?.data || v?.big)
export function sendVideo(shiftUid, { wall, tag, close_kept = false, reason }, vid, opts) {
  const base = `/shifts/by-uid/${shiftUid}/video`, meta = { client_uid: uuid(), wall, tag, close_kept, ...(vid?.wide ? { wide: true } : {}) }
  if (vid?.big) return enqueueBig(base + '-big', meta, asVideo(vid.big))   // любое видео — прямо в Google (HEAD 18.12)
  // vid.data — старый черновик формы (до 18.12), видео уже текстом: уходит как раньше, через сервер
  return enqueue(base, { ...meta, ...(vid?.data ? { video: vid.data } : { reason: reason || vid?.reason }) }, opts)
}

// HEAD 13.12 (Елизавета 12.12: «опять не даёт загрузить», попытка 1 — «Нет доступа к камере»): у Telegram на её телефоне нет
// разрешения на камеру, а запасной путь (галерея) она не нашла. Теперь при отказе камеры — сразу как включить и крупно
// «Снять камерой телефона» (обычная камера → выбрать видео) и «Выбрать из галереи»: галерее разрешение камеры не нужно.
const NO_CAM = 'Нет доступа к камере.'
const ios = () => { const p = window.Telegram?.WebApp?.platform; return p ? p === 'ios' : /iPhone|iPad|iPod/.test(navigator.userAgent) }
function CamHelp({ pick }) {
  return <div className="closebox camhelp">
    <b>📵 Telegram не пускают к камере</b>
    <span>{ios() ? 'Включи: Настройки iPhone → Telegram → Камера (зелёный). Потом закрой и открой приложение.'
      : 'Включи: Настройки → Приложения → Telegram → Разрешения → Камера → «Разрешить». Потом закрой и открой приложение.'}</span>
    <span><b>Или прямо сейчас, без настроек:</b> сними видео обычной камерой телефона (от {VIDEO_SEC} с) и выбери его здесь.</span>
    <label className="btnlike vbtn">🖼 Выбрать видео из галереи<input type="file" accept="video/*" hidden onChange={pick} /></label>
  </div>
}

// «Не могу снять» (HEAD 12.12: «чтобы херней не занимались, а нормально загружали»)
// HEAD 27.12: «Нет доступа к объекту» убрали — во всех 12 сменах с этой причиной было фото «после»
const REASONS = ['Камера не работает', 'Стену закрыли — снимать нечего']
export const LATER = 'дошлю сегодня'   // сервер вечером напомнит (notify → prodnudge.video_late)
const FORGOT = /забы|не усп|потом|позже|лень|некогда|нет времени|завтра|дошл/i
const FORGOT_MSG = '«Забыл» — не причина. Сними сейчас или нажми «Дошлю сегодня»: дошлёшь из «Кабинета». Без видео смену не утвердят.'

export function VideoSnap({ value, set, tag, ghost, optional, title }) {
  const [open, setOpen] = useState(false)
  const [why, setWhy] = useState(null)   // «Не могу снять»: поле причины
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(null)   // сжатие большого видео: [секунд готово, всего]
  // HEAD 09.12 («правда не загружалось или обманывает?»): неудачные попытки копим и сами дописываем к причине «Не могу снять» —
  // проверяющий видит, пытался ли человек и что ответило приложение, а не только его слова
  const tries = useRef([])
  const fault = m => { tries.current.push(m.replace(/\s*(Обрежь|Сними|Разреши|Нажми|попробуй).*$/i, '').trim()); setErr(m) }
  const proof = () => { const t = tries.current
    return t.length ? ` · приложение: попыток ${t.length}, последняя — «${t[t.length - 1]}»` : ' · приложение: попыток снять или выбрать видео не было' }
  const label = title || (tag === 'after' ? 'Снять видео «после»' : 'Снять видео «до»') + (optional ? ' · по желанию' : ` · от ${VIDEO_SEC} с`)
  const fromFile = async e => {
    const f = e.target.files?.[0]; e.target.value = ''
    if (!f) return
    // Елизавета 18.12: «не прикрепляются видео, ничего даже не выходит» — пока телефон открывал видео (до 5 с), а раньше ещё
    // и переводил его в текст, на экране не было ничего. Теперь сразу видно «Открываю видео…».
    setErr(''); setBusy('open')
    const url = URL.createObjectURL(f), m = await probe(url), sec = m.sec ?? null
    setBusy(null)
    const wide = isWide(m)
    if (sec != null && isFinite(sec) && sec < VIDEO_SEC - 0.5) { URL.revokeObjectURL(url); return fault(`Видео ${Math.round(sec)} с — нужно не меньше ${VIDEO_SEC} секунд. Сними ещё раз.`) }
    if (f.size > MAX_FILE) {   // большое — сжимаем сами, обрезать ничего не надо
      URL.revokeObjectURL(url); setErr(''); setBusy([0, Math.min(Math.round(sec || VIDEO_MAX), VIDEO_MAX)])
      try {
        const b = await shrink(f, (n, all) => setBusy([n, all]))
        setBusy(null); return set({ big: b, url: URL.createObjectURL(b), wide })
      } catch {
        // HEAD 10.12 (стена 2: «Видео большое (21 МБ), а этот телефон не смог его сжать» — видео не ушло совсем):
        // не сжалось — берём оригинал как есть; уйдёт после «Закончить» частями и в фоне, пока есть сеть
        setBusy(null); return set({ big: f, url: URL.createObjectURL(f), wide, mb: Math.round(f.size / 1048576) })
      }
    }
    setErr(''); set({ big: f, url, wide })
  }
  if (value?.data || value?.big) return <div className="vsnap done">
    <video src={value.url} playsInline muted controls preload="metadata" />
    {value.mb && <p className="small muted">Видео большое ({value.mb} МБ), телефон не сжал — уйдёт как есть, частями и в фоне. Догрузку видно в «Кабинете».</p>}
    {value.wide && <p className="small why vwide">⚠ Видео горизонтальное — примем с пометкой. Лучше переснять: телефон вертикально.</p>}
    <div className="row small"><span>✓ Видео «{tag === 'after' ? 'после' : 'до'}» снято</span><a onClick={() => { URL.revokeObjectURL(value.url); set(null) }}>Переснять</a></div>
  </div>
  if (value?.reason) return <div className="vsnap skip small"><span>⚠ Без видео: {value.reason}{value.reason.startsWith(LATER) && <b> Смену утвердят, только когда видео придёт.</b>}</span> <a onClick={() => set(null)}>Снять всё-таки</a></div>
  return <div className="vsnap">
    {canRecord() ? <button type="button" className={'vbtn' + (optional ? ' ghost' : '')} onClick={() => setOpen(true)}>🎬 {label}</button>
      : <label className={'btnlike vbtn' + (optional ? ' ghost' : '')}>🎬 {label}<input type="file" accept="video/*" capture="environment" hidden onChange={fromFile} /></label>}
    {/* HEAD 05.12: «Не могу прикрепить» — снял обычной камерой телефона, а прикрепить было некуда: теперь можно из галереи */}
    <label className="small vgal"><a>🖼 Или выбрать готовое видео из галереи</a><input type="file" accept="video/*" hidden onChange={fromFile} /></label>
    {busy === 'open' ? <p className="small muted vopen">⏳ Открываю видео…</p>
      : busy && <p className="small muted vbusy">⏳ Видео большое — сжимаю в телефоне: {busy[0]} из {busy[1]} с. Не закрывай приложение.</p>}
    {err === NO_CAM ? <CamHelp pick={fromFile} /> : err && <p className="small why">{err}</p>}
    {optional ? null : why == null ? <a className="small vskip" onClick={() => setWhy('')}>Не могу снять видео</a>
      : <div className="vwhy">
        {/* HEAD 12.12 (Куанышбек 09.12: «Забыл», попыток не было): только настоящие причины; забыл — дошли сегодня, вечером бот напомнит */}
        <div className="seg">{REASONS.map(r => <button key={r} type="button" className="mini ghost" onClick={() => set({ reason: (r + proof()).slice(0, 300) })}>{r}</button>)}
          {tag === 'after' && <button type="button" className="mini ghost" onClick={() => set({ reason: (LATER + proof()).slice(0, 300) })}>Дошлю сегодня</button>}
</div>
        {<><input value={why} onChange={e => { setWhy(e.target.value); setErr('') }} placeholder="Или своя причина: например, стену заставили мебелью" />
          <button className="mini" disabled={why.trim().length < 3} onClick={() => FORGOT.test(why) ? setErr(FORGOT_MSG)
            : set({ reason: (why.trim().slice(0, 150) + proof()).slice(0, 300) })}>Ок</button></>}</div>}
    {open && <Recorder ghost={ghost} tag={tag} close={() => setOpen(false)} done={async b => { setOpen(false); const url = URL.createObjectURL(b)
      set({ big: b, url, wide: isWide(await probe(url)) }) }}
      fail={m => { setOpen(false); fault(m) }} />}
  </div>
}

function Recorder({ ghost, tag, close, done, fail }) {
  const video = useRef(null)
  const rec = useRef(null)
  const [sec, setSec] = useState(null)   // секунд записано; null — ещё не начали
  const timer = useRef(null)
  const [ready, setReady] = useState(false)
  const [wide, setWide] = useState(false)   // камера сейчас даёт горизонтальный кадр
  const secRef = useRef(0), cut = useRef(false)
  useEffect(() => {
    let stream, gone = false
    navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 720 }, height: { ideal: 1280 } } })   // вертикально (HEAD 14.12)
      .then(s => {
        stream = s
        if (gone) return s.getTracks().forEach(t => t.stop())
        video.current.srcObject = s
        video.current.play().catch(() => {})
      }, () => fail(NO_CAM))
    // свернули приложение во время записи (Маликов 05.12): камера у Telegram отключается — записанное от 8 с сохраняем,
    // короче — честно просим переснять, а не молча теряем
    const hide = () => { if (document.visibilityState !== 'hidden' || rec.current?.state !== 'recording') return
      if (secRef.current >= VIDEO_SEC) stop(); else { cut.current = true; stop() } }
    document.addEventListener('visibilitychange', hide)
    return () => { gone = true; document.removeEventListener('visibilitychange', hide); clearInterval(timer.current); rec.current?.state === 'recording' && rec.current.stop(); stream && stream.getTracks().forEach(t => t.stop()) }
  }, [])
  const go = () => {
    const s = video.current?.srcObject
    if (!s) return
    const mime = pickMime(), chunks = []
    let r
    try { r = new MediaRecorder(s, { ...(mime ? { mimeType: mime } : {}), videoBitsPerSecond: 1_200_000 }) } catch { return fail('Телефон не умеет записывать видео в приложении. Нажми «Не могу снять видео».') }
    rec.current = r
    r.ondataavailable = e => e.data.size && chunks.push(e.data)
    r.onstop = () => cut.current ? fail(`Запись прервалась: приложение свернули раньше ${VIDEO_SEC} секунд. Сними ещё раз.`) : chunks.length ? done(new Blob(chunks, { type: (r.mimeType || mime || 'video/mp4').split(';')[0] })) : fail('Видео не записалось — попробуй ещё раз.')
    r.start(500)
    let n = 0
    setSec(0); secRef.current = 0; cut.current = false
    timer.current = setInterval(() => { n += 1; setSec(n); secRef.current = n; if (n >= VIDEO_MAX) stop() }, 1000)
  }
  const stop = () => { clearInterval(timer.current); rec.current?.state === 'recording' && rec.current.stop() }
  const rec_on = sec != null, short = rec_on && sec < VIDEO_SEC
  return <div className="shooter vrec" role="dialog" aria-label="Запись видео">
    <video ref={video} playsInline muted autoPlay onPlaying={() => setReady(true)} onResize={e => setWide(isWide({ w: e.target.videoWidth, h: e.target.videoHeight }))}
      onLoadedMetadata={e => setWide(isWide({ w: e.target.videoWidth, h: e.target.videoHeight }))} />
    {wide && !rec_on && <div className="vrec-turn">📱 Поверни телефон вертикально — иначе видео уйдёт с пометкой ⚠</div>}
    {ghost && <img className="vghost" src={ghost} alt="" />}
    <div className="vrec-top">{rec_on ? <span className="vrec-dot">● 0:{String(sec).padStart(2, '0')}</span>
      : <span>{tag === 'after' ? 'Встань туда же, где снимал «до»' : 'Вся стена в кадре, телефон вертикально'}</span>}</div>
    {rec_on && <div className="vrec-bar"><i style={{ width: `${Math.min(1, sec / VIDEO_SEC) * 100}%` }} className={short ? '' : 'ok'} /></div>}
    <div className="shooter-bar">
      <button className="ghost" onClick={close} disabled={rec_on}>✕</button>
      {rec_on ? <button className="shutter on" aria-label="Стоп" disabled={short} onClick={stop} />
        : <button className="shutter" aria-label="Записать" disabled={!ready} onClick={go} />}
      <span className="shooter-gap small">{!rec_on ? `от ${VIDEO_SEC} с` : short ? `ещё ${VIDEO_SEC - sec} с · веди слева направо` : 'можно остановить'}</span>
    </div>
  </div>
}

// ---------- Стены смены (HEAD 03.12: «не только для одной стенки — работа может вестись сразу на нескольких стенах»;
// «фотография стены до не должна быть просто близко сфотканной стенкой») ----------
export const MAX_WALLS = 4

// маленькая копия фото «до» — просвечивать при «после» (в памяти телефона, чтобы не занимать место большим фото)
export const tiny = src => new Promise(ok => {
  if (!src) return ok('')
  const im = new Image()
  im.onload = () => {
    const k = Math.min(1, 360 / Math.max(im.width, im.height)), c = document.createElement('canvas')
    c.width = Math.round(im.width * k); c.height = Math.round(im.height * k)
    c.getContext('2d').drawImage(im, 0, 0, c.width, c.height)
    ok(c.toDataURL('image/jpeg', 0.6))
  }
  im.onerror = () => ok('')
  im.src = src
})

// готова ли стена: фото + видео (или «Не могу снять»), фото — общий план (или человек оставил крупный, будет ⚠)
export const wallReady = (w, vid = true) =>   // vid — нужно ли видео у этой стены (HEAD 12.12: только у первой)
  !!(w && w.photo && (w.vid || !vid) && w.frame !== 'checking' && w.frame !== 'close')   // «до»: видео по желанию

export function WallShot({ n, many, tag, w, set, Photo, api, onRemove }) {
  const t = tag === 'after' ? 'после' : 'до'
  const setPhoto = async photo => {
    if (!photo) return set({ ...w, photo: '', frame: null })
    set({ ...w, photo, frame: 'checking', hint: '' })
    let r = { wide: true }
    try { r = await Promise.race([api('/shifts/frame-check', { method: 'POST', body: { photo } }), new Promise(ok => setTimeout(() => ok({ wide: true }), 25000))]) }
    catch { /* нет сети — не держим, смену потом проверят */ }
    set(cur => cur.photo !== photo ? cur : { ...cur, frame: r.wide === false ? 'close' : r.checked ? 'wide' : 'unchecked', hint: r.hint || '' })
  }
  return <div className={'wallshot' + (w.frame === 'close' ? ' bad' : '')}>
    {many && <div className="wallhd"><b>Стена {n}</b>{onRemove && <a className="small" onClick={onRemove}>убрать</a>}</div>}
    <Photo value={w.photo} set={setPhoto} label={`Общий план «${t}»${many ? ` · стена ${n}` : ''}`} />
    {w.frame === 'checking' && <p className="small muted">⏳ Смотрю, видна ли вся стена…</p>}
    {w.frame === 'close' && <div className="closebox">
      <b>📏 Слишком близко</b><span>{w.hint || 'Отойди дальше: нужна вся стена и немного помещения вокруг'}</span>
      <div className="seg"><button className="mini" onClick={() => set({ ...w, photo: '', frame: null })}>Переснять</button>
        <a className="small" onClick={() => set({ ...w, frame: 'kept' })}>Это общий план, оставить</a></div></div>}
    {w.frame === 'kept' && <p className="small why">Оставлено как есть — куратор увидит ⚠ «снято вблизи».</p>}
    {w.frame === 'wide' && <p className="small okline">✓ Общий план — видно всю стену</p>}
    {/* HEAD 12.12: одно видео на смену, но обязательное — у первой стены; несколько стен — пройти камерой по всем */}
    {n === 1 && <VideoSnap value={w.vid} set={vid => set({ ...w, vid })} tag={tag} ghost={w.ghost} optional={tag === 'before'}
      title={many ? `Одно видео «${t}» на смену — пройди по всем стенам` + (tag === 'before' ? ' · по желанию' : ` · от ${VIDEO_SEC} с`) : undefined} />}
  </div>
}
