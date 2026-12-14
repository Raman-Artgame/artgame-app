// HEAD 10.12 (стена 2: «Видео большое (21 МБ), а этот телефон не смог его сжать» — видео не ушло совсем).
// Телефон не сжал (на слабых телефонах сжатие падает) — берём оригинал: «до» и «после» из галереи без сжатия → «Закончить» →
// очередь шлёт оригинал прямо в Google частями по 2 МБ, одна часть обрывается (нет сети) — продолжает с места → видео в базе у стены.
// Запуск как smena_bez_seti.cjs (fake_api на пустой базе + vite preview), нужен ffmpeg (нет — тест пропускается).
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
    catch { console.log('skip video_original: нет ffmpeg'); return }
  }
  const size = fs.statSync(BIG).size
  assert.ok(size > 20 * 1048576, 'тестовое видео должно быть больше 20 МБ')
  const b = await chromium.launch()
  await call(1000, '/register', { full_name: 'HEAD' })
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 } })
  const p = await ctx.newPage()
  const d = sign(2310)
  await p.addInitScript(d => {
    window.Telegram = { WebApp: { initData: d, initDataUnsafe: { user: { first_name: 'Ерлан' } }, ready() {} } }
    HTMLCanvasElement.prototype.captureStream = () => { throw new Error('слабый телефон: не умеет') }   // сжатие падает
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
  await an.locator('input').nth(0).fill('Ерлан'); await an.locator('input').nth(1).fill('Слабыйтелефон')
  await an.locator('input[type=date]').fill('2000-05-01')
  await an.locator('input[inputmode=tel]').first().fill('+7 701 000 00 31')
  await an.getByRole('button', { name: 'Астана' }).click()
  await an.getByRole('button', { name: 'Сохранить' }).click()
  await p.getByText('Заявка у HEAD').waitFor()
  const me = +sql('SELECT id FROM people WHERE tg_id=2310')
  await call(1000, `/people/${me}`, { role_code: 'artist', zones: ['mural'] })
  sql("INSERT INTO objects (id, title, city, bitrix_stage, level, area_m2, drive_folder) VALUES (744, 'Школа e2e', 'Астана', 'UC_AV00QK', 'medium', 60, 'deal-744') ON CONFLICT (id) DO NOTHING")
  sql(`INSERT INTO object_crew (object_id, person_id) VALUES (744, ${me}) ON CONFLICT DO NOTHING`)
  await p.reload()
  const later = p.getByText('Позже — напомню завтра')
  if (await later.waitFor({ timeout: 4000 }).then(() => true, () => false)) await later.click()
  await p.getByRole('button', { name: 'Начать смену' }).waitFor()
  // «до»: видео из галереи, сжать не вышло — берём как есть, без отказа
  await p.locator('.wallshot .vgal input[type=file]').first().setInputFiles(BIG)
  const w0 = p.locator('.wallshot').first()
  await w0.getByText('телефон не сжал — уйдёт как есть').waitFor({ timeout: 30000 })
  assert.strictEqual(await w0.locator('.why').count(), 0, 'нет «не смог сжать»')
  await w0.screenshot({ path: `${shots}/vorig-1-do-bez-szhatiya.png` })
  await p.locator('.wallshot .snapbtns input[type=file]').last().setInputFiles(__dirname + '/chek.png')
  await p.locator('.okline').first().waitFor()
  await p.locator('.planin').fill('Роспись коридора')
  await p.getByRole('button', { name: 'Начать смену' }).click()
  await p.getByText('Смена идёт').waitFor()
  // «после»: тоже оригинал
  const w1 = p.locator('.wallshot').first()
  await w1.locator('.vgal input[type=file]').setInputFiles(BIG)
  await w1.getByText('телефон не сжал — уйдёт как есть').waitFor({ timeout: 30000 })
  await w1.locator('.snapbtns input[type=file]').last().setInputFiles(__dirname + '/chek.png')
  await p.locator('.okline').first().waitFor()
  await p.locator('textarea').first().fill('Фон коридора и контур')
  const area = p.locator('input[inputmode=decimal]').first()
  if (await area.count()) await area.fill('6')
  await p.screenshot({ path: `${shots}/vorig-2-posle.png`, fullPage: true })
  await p.getByRole('button', { name: /Закончить/ }).click()
  await p.getByText(/Смена (закончена|закрыта)/).first().waitFor({ timeout: 30000 })
  // ждём, пока очередь всё догрузит (оба видео — частями, с обрывом посередине)
  const sid = +sql(`SELECT id FROM shifts WHERE person_id=${me} ORDER BY id DESC LIMIT 1`)
  for (let i = 0; i < 90; i++) {
    if (+sql(`SELECT count(*) FROM shift_videos WHERE shift_id=${sid} AND file_id IS NOT NULL`) === 2) break
    await p.waitForTimeout(1000)
  }
  const rows = sql(`SELECT v.tag || ':' || f.status || ':' || f.size FROM shift_videos v JOIN files f ON f.id=v.file_id WHERE v.shift_id=${sid} ORDER BY v.tag`)
  assert.strictEqual(rows, `after:ready:${size}\nbefore:ready:${size}`, rows)
  assert.ok(broke, 'обрыв сети был')
  assert.ok(parts.every(n => n <= 2 * 1048576), 'части по 2 МБ')
  console.log(`оригинал ${(size / 1048576).toFixed(1)} МБ × 2, частей ${parts.length}, обрыв — продолжил с места`)
  await p.locator('.qstat.ok').waitFor({ timeout: 20000 }).catch(() => {})
  await p.screenshot({ path: `${shots}/vorig-3-dogruzheno.png` })
  console.log('ok video_original')
  await b.close()
})().catch(e => { console.error(e); process.exit(1) })
