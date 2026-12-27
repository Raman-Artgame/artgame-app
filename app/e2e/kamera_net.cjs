// HEAD 13.12 (Елизавета 12.12: «Нет доступа к камере», попытка 1): Telegram без разрешения камеры — приложение сразу пишет,
// как включить, и даёт выбрать видео из галереи прямо в подсказке. Запуск как smena_bez_seti.cjs, нужен ffmpeg.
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
const BIG = '/tmp/e2e-cam-video-v.webm'

;(async () => {
  if (!fs.existsSync(BIG)) {
    try { execSync(`ffmpeg -y -loglevel error -f lavfi -i "testsrc2=size=720x1280:rate=25" -t 10 -c:v libvpx-vp9 -b:v 1M -deadline realtime -cpu-used 8 ${BIG}`) }
    catch { console.log('skip kamera_net: нет ffmpeg'); return }
  }
  const size = fs.statSync(BIG).size
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 } })
  const p = await ctx.newPage()
  const d = sign(2320)
  await p.addInitScript(d => {
    window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Лиза' } }, ready() {} } }
    window.MediaRecorder = window.MediaRecorder || function () {}; navigator.mediaDevices.getUserMedia = () => Promise.reject(new Error('NotAllowedError'))   // Telegram без разрешения камеры
  }, d)
  await p.route('https://telegram.org/**', r => r.fulfill({ body: '' }))
  await p.route('**/api/shifts/frame-check', r => r.fulfill({ json: { wide: true, checked: true } }))
  // «Google»: принимает части с Content-Range, отвечает 308 + Range; одна часть обрывается; запрос статуса — сколько принято
  const got = {}, parts = []
  let broke = false, ids = 0
  await p.route('https://upload.example/**', async r => {
    const cr = r.request().headers()['content-range'] || '', u = r.request().url()
    const m = /bytes (\d+)-(\d+)\/(\d+)/.exec(cr), st = /bytes \*\/(\d+)/.exec(cr)
    const have = got[u] || 0
    if (st) return have >= +st[1] ? r.fulfill({ json: { id: 'drvBIGORIG' + ids } }) : r.fulfill({ status: 308, headers: have ? { Range: `bytes=0-${have - 1}` } : {} })
    if (!m) return r.fulfill({ json: { id: 'drvBIGORIG' + (++ids) } })
    if (+m[1] > 0 && !broke) { broke = true; return r.abort('internetdisconnected') }
    parts.push(+m[2] - +m[1] + 1)
    got[u] = Math.max(have, +m[2] + 1)
    if (got[u] >= +m[3]) return r.fulfill({ json: { id: 'drvBIGORIG' + (++ids) } })
    return r.fulfill({ status: 308, headers: { Range: `bytes=0-${got[u] - 1}` } })
  })
  await p.goto('http://127.0.0.1:4173/')
  const an = p.locator('.card.profile')
  await an.getByRole('button', { name: 'Сохранить' }).waitFor()
  await an.locator('input').nth(0).fill('Лиза'); await an.locator('input').nth(1).fill('Безкамеры')
  await an.locator('input[type=date]').fill('2000-05-01')
  await an.locator('input[inputmode=tel]').first().fill('+7 701 000 00 32')
  await an.getByRole('button', { name: 'Астана' }).click()
  await an.getByRole('button', { name: 'Сохранить' }).click()
  await p.getByText('Заявка у HEAD').waitFor()
  const me = +sql('SELECT id FROM people WHERE tg_id=2320')
  await call(1000, `/people/${me}`, { role_code: 'artist', zones: ['mural'] })
  sql("INSERT INTO objects (id, title, city, bitrix_stage, level, area_m2, drive_folder) VALUES (745, 'Косшы e2e', 'Астана', 'UC_AV00QK', 'medium', 60, 'deal-745') ON CONFLICT (id) DO NOTHING")
  sql(`INSERT INTO object_crew (object_id, person_id) VALUES (745, ${me}) ON CONFLICT DO NOTHING`)
  await p.reload()
  const later = p.getByText('Позже — напомню завтра')
  if (await later.waitFor({ timeout: 4000 }).then(() => true, () => false)) await later.click()
  await p.getByRole('button', { name: 'Начать смену' }).waitFor()
  const w0 = p.locator('.wallshot').first()
  await w0.getByRole('button', { name: /Снять видео «до»/ }).click()
  await w0.locator('.camhelp').waitFor()
  await w0.locator('.camhelp').getByText(/Настройки/).waitFor()
  await w0.screenshot({ path: `${shots}/kamera-net-1-podskazka.png` })
  // HEAD 27.12: горизонтальное видео принимаем с ⚠ и просим переснять
  const WIDE = '/tmp/e2e-cam-video-wide.webm'
  if (!fs.existsSync(WIDE)) execSync(`ffmpeg -y -loglevel error -f lavfi -i testsrc2=size=640x360:rate=25 -t 9 -c:v libvpx-vp9 -deadline realtime ${WIDE}`)
  await w0.locator('.camhelp input[type=file]').setInputFiles(WIDE)
  await w0.locator('.vsnap.done .vwide', { hasText: 'Видео горизонтальное' }).waitFor()
  await w0.screenshot({ path: `${shots}/vertikal-1-gorizontalnoe.png` })
  await w0.getByText('Переснять', { exact: true }).last().click()
  await w0.locator('.vgal input[type=file]').setInputFiles(BIG)
  await w0.locator('.vsnap.done video').waitFor({ timeout: 30000 })
  assert.strictEqual(await w0.locator('.vwide').count(), 0)   // вертикальное — без ⚠
  await w0.screenshot({ path: `${shots}/kamera-net-2-iz-galerei.png` })
  console.log('ok kamera_net')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
