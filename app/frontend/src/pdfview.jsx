import React, { useEffect, useRef, useState } from 'react'
import * as pdfjs from 'pdfjs-dist/legacy/build/pdf.js'
import worker from 'pdfjs-dist/legacy/build/pdf.worker.min.js?url'
import { webToken } from './api.js'

// Просмотр PDF прямо в приложении (каталоги на планшете без сети, HEAD 04.12): страницы картинками, листаются пальцем.
// Файл берётся с сервера, а без сети — из копии планшета (sw.js). Встроенный просмотр Safari во фрейме показывает только 1-ю страницу.
pdfjs.GlobalWorkerOptions.workerSrc = worker
export const WORKER = worker   // «Скачать для работы без сети» кладёт и его

export default function PdfView({ url, title, onClose }) {
  const box = useRef(null)
  const [msg, setMsg] = useState('Открываю…')
  useEffect(() => {
    let stop = false, doc = null
    const d = window.Telegram?.WebApp?.initData
    const headers = d ? { 'X-Telegram-Init-Data': d } : webToken() ? { Authorization: `Bearer ${webToken()}` } : {}
    ;(async () => {
      try {
        const r = await fetch(url, { headers })
        if (!r.ok) throw new Error(r.status === 503 ? 'Файла нет на этом устройстве. Скачайте набор для работы без сети, пока есть интернет.' : 'Файл не открылся (' + r.status + ')')
        doc = await pdfjs.getDocument({ data: new Uint8Array(await r.arrayBuffer()), isEvalSupported: false }).promise
        setMsg('')
        const w = Math.min(box.current.clientWidth, 1100)
        for (let i = 1; i <= doc.numPages && !stop; i++) {
          const page = await doc.getPage(i)
          const v = page.getViewport({ scale: 1 })
          const k = w / v.width, dpr = Math.min(2, window.devicePixelRatio || 1)
          const vp = page.getViewport({ scale: k * dpr })
          const c = document.createElement('canvas'); c.width = vp.width; c.height = vp.height
          c.style.width = w + 'px'; c.className = 'pdfpg'
          await page.render({ canvasContext: c.getContext('2d'), viewport: vp }).promise
          if (!stop) box.current.appendChild(c)
        }
      } catch (e) { if (!stop) setMsg(e.message || 'Файл не открылся') }
    })()
    const k = e => e.key === 'Escape' && onClose()
    addEventListener('keydown', k)
    const ov = document.body.style.overflow; document.body.style.overflow = 'hidden'
    return () => { stop = true; doc?.destroy(); removeEventListener('keydown', k); document.body.style.overflow = ov }
  }, [url])
  return <div className="pdfview" role="dialog" aria-label={title}>
    <div className="pdfbar"><b>{title}</b><button className="ghost mini" onClick={onClose}>Закрыть</button></div>
    <div className="pdfpages" ref={box}>{msg && <p className="muted">{msg}</p>}</div>
  </div>
}
