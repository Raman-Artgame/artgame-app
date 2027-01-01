import React, { useState } from 'react'
import { Copy } from './ui.jsx'

// «Работа в ARTGAME» (HEAD 28.11 «на основной номер много пишут — нужно, чтобы МОП им ссылки скидывали, чтобы нормально база собиралась»):
// МОП выбирает направление и копирует готовый ответ со ссылкой на анкету — заполнивший сам попадает в «Кандидаты» и «Базу».
const DIRS = [['art', 'Художник / саппорт'], ['print', 'Печать'], ['design', 'Дизайнер'], ['video', 'Видео'], ['mop', 'Продажи']]
export const jobText = dir => `Здравствуйте! Спасибо за интерес к работе в ARTGAME. Заполните, пожалуйста, анкету — 5–7 минут, с фото ваших работ: ` +
  `${location.origin}/?job=${dir}&src=mop\nМы посмотрим и ответим в течение 2 дней.`

export function JobReply({ close }) {
  const [dir, setDir] = useState('art')
  return <div className="jobreply">
    <div className="head"><b>Пишут о работе?</b><button className="ghost mini" onClick={close}>Закрыть</button></div>
    <p className="small muted">Не веди переписку сам — отправь ссылку на анкету. Кто заполнит, попадёт в «Кандидаты» к HEAD.</p>
    <div className="jrchips">{DIRS.map(([k, t]) => <button key={k} className={dir === k ? 'on' : ''} onClick={() => setDir(k)}>{t}</button>)}</div>
    <p className="hrpre">{jobText(dir)}</p>
    <Copy text={jobText(dir)} label="Скопировать ответ" className="mini" />
  </div>
}
