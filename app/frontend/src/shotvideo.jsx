import React, { useEffect, useRef, useState } from 'react'

// Видео «до» и «после» смены (HEAD 03.12: «чтобы ребята делали фотографии и видео короткие до и после обязательно каждый день…
// с подсказками»; «строго, как с фото»). Запись в приложении: задняя камера, 720p, ~1,2 Мбит/с — 10 с ≈ 1,5 МБ, сама
// останавливается на 10-й секунде. Нет записи в приложении (старый телефон) — камера телефона (capture), до 20 МБ.
// Камера не работает — «Не могу снять» с причиной: смена идёт, в «Проверке» ⚠.
export const VIDEO_SEC = 10
const MAX_FILE = 20 * 1024 * 1024
const canRecord = () => typeof window !== 'undefined' && !!window.MediaRecorder && !!navigator.mediaDevices?.getUserMedia
const pickMime = () => ['video/mp4;codecs=avc1', 'video/mp4', 'video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm']
  .find(m => { try { return MediaRecorder.isTypeSupported(m) } catch { return false } }) || ''

const toData = blob => new Promise((ok, no) => {
  const r = new FileReader()
  r.onload = () => ok(String(r.result).replace(/^data:([^;,]+)[^,]*,/, 'data:$1;base64,'))   // «;codecs=…» серверу не нужен
  r.onerror = () => no(r.error)
  r.readAsDataURL(blob)
})

// Подсказка: как снять, чтобы и куратор понял, и маркетингу пригодилось
export function VideoTips({ tag }) {
  return <ul className="vtips">
    <li><i>📱</i><span><b>Телефон горизонтально</b> — так видео подходит и для проверки, и для рилс</span></li>
    <li><i>👣</i><span><b>Отойди на 3 шага</b>, чтобы вся стена была в кадре</span></li>
    <li><i>↔️</i><span><b>Медленно веди слева направо</b> {VIDEO_SEC} секунд, без зума</span></li>
    {tag === 'after' && <li><i>🎯</i><span><b>С той же точки, что утром</b> — фото «до» будет просвечивать на экране</span></li>}
  </ul>
}

export function VideoSnap({ value, set, tag, ghost }) {
  const [open, setOpen] = useState(false)
  const [why, setWhy] = useState(null)   // «Не могу снять»: поле причины
  const [err, setErr] = useState('')
  const label = tag === 'after' ? 'Снять видео «после»' : 'Снять видео «до»'
  const fromFile = async e => {
    const f = e.target.files?.[0]; e.target.value = ''
    if (!f) return
    if (f.size > MAX_FILE) return setErr(`Видео большое (${Math.round(f.size / 1048576)} МБ) — сними короче, ${VIDEO_SEC} секунд.`)
    setErr(''); set({ data: await toData(f), url: URL.createObjectURL(f) })
  }
  if (value?.data) return <div className="vsnap done">
    <video src={value.url} playsInline muted controls preload="metadata" />
    <div className="row small"><span>✓ Видео «{tag === 'after' ? 'после' : 'до'}» снято</span><a onClick={() => { URL.revokeObjectURL(value.url); set(null) }}>Переснять</a></div>
  </div>
  if (value?.reason) return <div className="vsnap skip small"><span>⚠ Без видео: {value.reason}</span> <a onClick={() => set(null)}>Снять всё-таки</a></div>
  return <div className="vsnap">
    {canRecord() ? <button type="button" className="vbtn" onClick={() => setOpen(true)}>🎬 {label} · {VIDEO_SEC} с</button>
      : <label className="btnlike vbtn">🎬 {label} · {VIDEO_SEC} с<input type="file" accept="video/*" capture="environment" hidden onChange={fromFile} /></label>}
    {err && <p className="small why">{err}</p>}
    {why == null ? <a className="small vskip" onClick={() => setWhy('')}>Не могу снять видео</a>
      : <div className="vwhy"><input autoFocus value={why} onChange={e => setWhy(e.target.value)} placeholder="Почему? Например: камера не открывается" />
        <button className="mini" disabled={why.trim().length < 3} onClick={() => set({ reason: why.trim() })}>Ок</button></div>}
    {open && <Recorder ghost={ghost} tag={tag} close={() => setOpen(false)} done={async b => { setOpen(false); set({ data: await toData(b), url: URL.createObjectURL(b) }) }}
      fail={m => { setOpen(false); setErr(m) }} />}
  </div>
}

function Recorder({ ghost, tag, close, done, fail }) {
  const video = useRef(null)
  const rec = useRef(null)
  const [left, setLeft] = useState(null)   // секунд до конца записи; null — ещё не начали
  const [ready, setReady] = useState(false)
  useEffect(() => {
    let stream, gone = false
    navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } } })
      .then(s => {
        stream = s
        if (gone) return s.getTracks().forEach(t => t.stop())
        video.current.srcObject = s
        video.current.play().catch(() => {})
      }, () => fail('Нет доступа к камере. Разреши камеру для Telegram в настройках телефона или нажми «Не могу снять видео».'))
    return () => { gone = true; rec.current?.state === 'recording' && rec.current.stop(); stream && stream.getTracks().forEach(t => t.stop()) }
  }, [])
  const go = () => {
    const s = video.current?.srcObject
    if (!s) return
    const mime = pickMime(), chunks = []
    let r
    try { r = new MediaRecorder(s, { ...(mime ? { mimeType: mime } : {}), videoBitsPerSecond: 1_200_000 }) } catch { return fail('Телефон не умеет записывать видео в приложении. Нажми «Не могу снять видео».') }
    rec.current = r
    r.ondataavailable = e => e.data.size && chunks.push(e.data)
    r.onstop = () => chunks.length ? done(new Blob(chunks, { type: (r.mimeType || mime || 'video/mp4').split(';')[0] })) : fail('Видео не записалось — попробуй ещё раз.')
    r.start(500)
    let n = VIDEO_SEC
    setLeft(n)
    const t = setInterval(() => { n -= 1; setLeft(n); if (n <= 0) { clearInterval(t); r.state === 'recording' && r.stop() } }, 1000)
  }
  const rec_on = left != null
  return <div className="shooter vrec" role="dialog" aria-label="Запись видео">
    <video ref={video} playsInline muted autoPlay onPlaying={() => setReady(true)} />
    {ghost && <img className="vghost" src={ghost} alt="" />}
    <div className="vrec-top">{rec_on ? <span className="vrec-dot">● {left} с</span>
      : <span>{tag === 'after' ? 'Встань туда же, где снимал «до»' : 'Вся стена в кадре, телефон горизонтально'}</span>}</div>
    {rec_on && <div className="vrec-bar"><i style={{ width: `${(VIDEO_SEC - left) / VIDEO_SEC * 100}%` }} /></div>}
    <div className="shooter-bar">
      <button className="ghost" onClick={close} disabled={rec_on}>✕</button>
      <button className={'shutter' + (rec_on ? ' on' : '')} aria-label="Записать" disabled={!ready || rec_on} onClick={go} />
      <span className="shooter-gap small">{rec_on ? 'веди слева направо' : `${VIDEO_SEC} с`}</span>
    </div>
  </div>
}
