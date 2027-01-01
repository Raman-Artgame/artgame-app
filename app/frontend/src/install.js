import { useEffect, useState } from 'react'

// Иконка ARTGAME на экран телефона и компьютера (HEAD 07.12): Chrome/Edge/Android дают кнопку «Установить»,
// iPhone/iPad — только через «Поделиться → На экран «Домой»», поэтому там показываем подсказку.
let prompt = null
const subs = new Set()
const ping = () => subs.forEach(f => f())
if (typeof window !== 'undefined') {
  addEventListener('beforeinstallprompt', e => { e.preventDefault(); prompt = e; ping() })
  addEventListener('appinstalled', () => { prompt = null; ping() })
}

export const installed = () => typeof window !== 'undefined' &&
  (matchMedia?.('(display-mode: standalone)').matches || navigator.standalone === true)
export const isIOS = () => /iPad|iPhone|iPod/.test(navigator.userAgent) ||
  (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)

export function useInstall() {
  const [, set] = useState(0)
  useEffect(() => { const f = () => set(n => n + 1); subs.add(f); return () => subs.delete(f) }, [])
  return {
    installed: installed(),
    canPrompt: !!prompt,
    ios: isIOS(),
    run: async () => { if (!prompt) return; const p = prompt; prompt = null; ping(); await p.prompt().catch(() => {}) },
  }
}
