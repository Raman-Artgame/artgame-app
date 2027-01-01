import React, { useEffect, useRef, useState } from 'react'

// Видео в приложении (HEAD 27.12: рилс 258 МБ «вообще не загружается»): тяжёлое играет лёгкой копией с сервера.
// Копии ещё нет — «готовим», проверяем сами; можно открыть оригинал. Скачивание и публикация — всегда оригинал.
const OURS = /^\/api\/files\/\d+\/content\?/
const mb = n => `${Math.round((n || 0) / 1048576)} МБ`
const POLL = 10000

export function Vid({ src, onError, poster, ...rest }) {
  const ours = OURS.test(src || '')
  const [v, setV] = useState(ours ? null : { src })
  const alive = useRef(0)
  const ask = () => {
    const me = ++alive.current
    fetch(src.replace('/content?', '/view?')).then(r => r.ok ? r.json() : Promise.reject(new Error(r.status))).then(r => {
      if (me === alive.current) setV(r.state === 'ready' ? { src: r.url, light: true } : r.state === 'wait' ? { wait: true, size: r.size } : { src })
    }).catch(() => { if (me === alive.current) setV(o => o?.wait ? { ...o } : { src }) })   // не ответил — играем оригинал, как раньше
  }
  useEffect(() => {
    if (ours) { setV(null); ask() } else setV({ src })
    return () => { alive.current++ }
  }, [src])
  useEffect(() => {
    if (!v?.wait) return
    const t = setTimeout(ask, POLL)
    return () => clearTimeout(t)
  }, [v])
  if (v?.wait) return <div className="vidwait" style={poster ? { backgroundImage: `linear-gradient(#000a, #000a), url("${poster}")` } : null}>
    <b>Готовим лёгкую копию</b>
    <span>Видео весит {mb(v.size)}. Обычно это несколько минут, откроется само.</span>
    <button className="ghost mini" onClick={() => { alive.current++; setV({ src }) }}>Открыть оригинал</button>
  </div>
  return <video key={v?.src || 'wait'} src={v?.src} poster={poster} {...rest}
    onError={e => { if (!v?.src) return; if (v.light) setV({ src }); else onError?.(e) }} />
}
