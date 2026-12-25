// Арслан Уразалинов 08.12: видео «после» 22 МБ не принималось (лимит 20 МБ), обрезал — «меньше 8 с», 40 минут сжимал на сайтах.
// Теперь большое видео из галереи телефон сжимает сам (shotvideo.shrink): 12 с, ~27 МБ → «✓ Видео снято», данные < 15 МБ (шумная тестовая картинка; обычное видео — 2–3 МБ).
// Большое видео делаем ffmpeg (в репозиторий 27 МБ не кладём); нет ffmpeg — тест пропускается. Запуск как smena_svernul.cjs.
const { chromium } = require('playwright')
const { execSync } = require('child_process')
const assert = require('assert')
const fs = require('fs')
const BE = __dirname + '/../backend'
const PY = process.env.PY || `${BE}/.venv/bin/python`
const sign = id => execSync(`cd ${BE} && ${PY} -c "import sys;sys.path+=['tests'];from conftest import make_init_data;print(make_init_data({'id':${id},'first_name':'Тест'}))"`).toString().trim()
const API = 'http://127.0.0.1:8100/api'
const call = async (id, path, body) => (await fetch(API + path, { method: body ? 'POST' : 'GET',
  headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': sign(id) }, body: body && JSON.stringify(body) })).json()
const shots = process.env.SHOTS || '/var/tmp'
const sql = q => execSync(`psql "${process.env.ARTGAME_DATABASE_URL}" -tAc "${q}"`).toString().trim()
const BIG = '/tmp/e2e-big-video-v.webm'

;(async () => {
  if (!fs.existsSync(BIG)) {
    try { execSync(`ffmpeg -y -loglevel error -f lavfi -i "testsrc2=size=1080x1920:rate=30,noise=alls=80:allf=t" -t 12 -c:v libvpx-vp9 -b:v 18M -minrate 18M -maxrate 18M -deadline realtime -cpu-used 8 ${BIG}`) }
    catch { console.log('skip video_bolshoe: нет ffmpeg'); return }
  }
  assert.ok(fs.statSync(BIG).size > 20 * 1048576, 'тестовое видео должно быть больше 20 МБ')
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 } })
  const p = await ctx.newPage()
  const d = sign(2300)
  await p.addInitScript(d => { window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Арслан' } }, ready() {} } } }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('**/api/shifts/frame-check', r => r.fulfill({ json: { wide: true, checked: true } }))
  await p.goto('http://127.0.0.1:4173/')
  const an = p.locator('.card.profile')
  await an.getByRole('button', { name: 'Сохранить' }).waitFor()
  await an.locator('input').nth(0).fill('Арслан'); await an.locator('input').nth(1).fill('Уразалинов')
  await an.locator('input[type=date]').fill('2000-05-01')
  await an.locator('input[inputmode=tel]').first().fill('+7 701 000 00 23')
  await an.getByRole('button', { name: 'Астана' }).click()
  await an.getByRole('button', { name: 'Сохранить' }).click()
  await p.getByText('Заявка у HEAD').waitFor()
  const me = +sql('SELECT id FROM people WHERE tg_id=2300')
  await call(1000, `/people/${me}`, { role_code: 'artist', zones: ['mural'] })
  sql("INSERT INTO objects (id, title, city, bitrix_stage, level, area_m2, drive_folder) VALUES (743, 'Садик e2e', 'Астана', 'UC_AV00QK', 'medium', 60, 'deal-743') ON CONFLICT (id) DO NOTHING")
  sql(`INSERT INTO object_crew (object_id, person_id) VALUES (743, ${me}) ON CONFLICT DO NOTHING`)
  await p.reload()
  const later = p.getByText('Позже — напомню завтра')   // селфи для «Команды» (08.12) — не мешает смене
  if (await later.waitFor({ timeout: 4000 }).then(() => true, () => false)) await later.click()
  await p.getByRole('button', { name: 'Начать смену' }).waitFor()
  const t0 = Date.now()
  await p.locator('.wallshot .vgal input[type=file]').first().setInputFiles(BIG)
  await p.locator('.vbusy').waitFor()
  await p.locator('.wallshot').first().screenshot({ path: `${shots}/video-1-szhimayu.png` })
  await p.locator('.vsnap.done video').first().waitFor({ timeout: 60000 })
  const sz = await p.locator('.vsnap.done video').first().evaluate(async v => (await (await fetch(v.src)).blob()).size)
  console.log(`сжато: ${(fs.statSync(BIG).size / 1048576).toFixed(1)} МБ → ${(sz / 1048576).toFixed(1)} МБ за ${Math.round((Date.now() - t0) / 1000)} с`)
  assert.ok(sz > 0 && sz < 15 * 1048576, 'после сжатия заметно меньше лимита сервера (~22 МБ)')
  assert.strictEqual(await p.locator('.why').count(), 0)
  await p.locator('.wallshot').first().screenshot({ path: `${shots}/video-2-gotovo.png` })
  // HEAD 09.12 «правда не загружалось?»: к «Не могу снять» приложение само дописывает попытки и последнюю ошибку
  const SHORT = '/tmp/e2e-short-video-v.webm'
  if (!fs.existsSync(SHORT)) execSync(`ffmpeg -y -loglevel error -f lavfi -i testsrc2=size=360x640:rate=25 -t 3 -c:v libvpx-vp9 -deadline realtime ${SHORT}`)
  await p.locator('.wallshot .snapbtns input[type=file]').last().setInputFiles(__dirname + '/chek.png')
  await p.locator('.okline').first().waitFor()
  await p.locator('.planin').fill('Роспись стены в группе')
  await p.getByRole('button', { name: 'Начать смену' }).click()
  await p.getByText('Смена идёт').waitFor()
  const w1 = p.locator('.wallshot').first()   // «после»: видео обязательно, есть «Не могу снять видео»
  await w1.locator('.vgal input[type=file]').setInputFiles(SHORT)
  await w1.locator('.why', { hasText: 'нужно не меньше' }).waitFor()
  await w1.getByText('Не могу снять видео').click()
  await w1.locator('.vwhy input').fill('Не загружается')
  await w1.locator('.vwhy').getByRole('button', { name: 'Ок' }).click()
  const why = await w1.locator('.vsnap.skip').innerText()
  assert.ok(/Не загружается · приложение: попыток 1, последняя — «Видео 3 с — нужно не меньше 8 секунд\.?»/.test(why), why)
  await w1.screenshot({ path: `${shots}/video-3-ne-mogu-dokazatelstvo.png` })
  console.log('ok video_bolshoe')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
