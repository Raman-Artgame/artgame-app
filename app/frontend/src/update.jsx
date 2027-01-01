import React, { useEffect, useState } from 'react'

// «Вышло обновление» (HEAD 01.12: правку выложили, а в Telegram висела старая копия — мини-приложение было открыто с утра).
// Сравниваем сборку страницы с той, что на сервере: при возврате в приложение и раз в 10 минут. Другая — полоса «Обновить».
const mine = () => (document.querySelector('script[src*="/assets/index-"]')?.getAttribute('src') || '').split('/').pop()

export function NewVersionBar() {
  const [fresh, setFresh] = useState(false)
  useEffect(() => {
    const cur = mine()
    if (!cur) return   // разработка: сборки нет
    const check = () => fetch('/', { cache: 'no-store' }).then(r => r.text()).then(t => {
      const m = t.match(/assets\/(index-[^"']+\.js)/)
      if (m && m[1] !== cur) setFresh(true)
    }).catch(() => {})
    const vis = () => { if (document.visibilityState === 'visible') check() }
    document.addEventListener('visibilitychange', vis)
    const t = setInterval(check, 10 * 60 * 1000)
    return () => { document.removeEventListener('visibilitychange', vis); clearInterval(t) }
  }, [])
  if (!fresh) return null
  return <div className="newver" role="status"><span>Вышло обновление приложения</span><button onClick={() => location.reload()}>Обновить</button></div>
}
