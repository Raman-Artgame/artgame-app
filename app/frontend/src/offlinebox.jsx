import React, { useState } from 'react'
import { downloadPack, fmtWhen, useOnline, usePack } from './offline.js'

// «Скачать для работы без сети» (HEAD 04.12): одна кнопка над «Расчётом» — и на планшете есть всё для встречи с клиентом.
export function OfflineBox({ places }) {
  const pack = usePack()
  const online = useOnline()
  const [run, setRun] = useState(null)
  const [err, setErr] = useState('')
  const go = () => {
    setErr(''); setRun({ n: 0, of: 1 })
    downloadPack(places, (n, of) => setRun({ n, of })).then(i => {
      setRun(null)
      if (i.failed.length) setErr('Не скачалось: ' + i.failed.join(', ') + '. Остальное есть на устройстве.')
    }, e => { setRun(null); setErr(e.message) })
  }
  return <div className={'offbox' + (pack ? ' ready' : '')} role="status">
    <span className="offdot" aria-hidden="true" />
    <span className="offtxt">{run ? <>Сохраняю на устройство… {run.n} из {run.of}</> : pack
      ? <><b>Без сети работает</b> · сохранено {fmtWhen(pack.at)}{pack.prices ? <> · цены от {fmtWhen(pack.prices)}</> : null}</>
      : <><b>Для встречи без интернета</b> — сохраните Расчёт, КП, цены и каталоги на устройство</>}
      {err && <span className="offerr"> {err}</span>}</span>
    {online && !run && <button className={pack ? 'ghost mini' : 'mini'} onClick={go}>{pack ? 'Обновить' : 'Скачать для работы без сети'}</button>}
  </div>
}

// Полоса «Нет сети» поверх всего приложения: что работает и от какой даты цены.
export function NetBar() {
  const online = useOnline()
  const pack = usePack()
  if (online) return null
  return <div className="netbar" role="status"><b>Нет сети.</b> <span>{pack
    ? <>Работают Расчёт, КП и каталоги{pack.prices ? <>, цены от {fmtWhen(pack.prices)}</> : null}. Остальное — последняя загруженная копия, изменения уйдут, когда появится сеть.</>
    : <>Показана последняя загруженная копия. Изменения уйдут, когда появится сеть.</>}</span></div>
}
