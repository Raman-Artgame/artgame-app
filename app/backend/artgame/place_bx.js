/* ARTGAME: страница МОП внутри приложения (HEAD 06.11, единое рабочее место).
   Режимы (параметр ?mode= в адресе фрейма):
     study — вкладка «Учёба»: только учебник, тест, правила игры; рабочие вкладки (Расчёт, КП, Документы, Скрипты, Сделка, Клиентам) спрятаны.
     embed — панель внутри карточки сделки: без шапки, один раздел (#kp или #docs), сделка и расчёт подставлены сами.
     tools — блок «Расчёт · КП · Документы» целиком (30.11 HEAD: скрипты отсюда убраны — «Что ответить» в карточке, свод в «Учёбе») (HEAD 26.11: «все калькуляторы и генераторы КП — в одном месте»;
             30.11: вкладки разделов видны сверху, шапка без логотипа и поиска):
             из сделки — окном поверх карточки, сделка подставлена в каждый раздел; из меню «Расчёт» — без сделки.
   Данные для панели: localStorage 'artgame.bx.open' = {id, view: 'kp'|'docs', kp: позиция КП из расчёта, ds: {total, area}}.
   КП и «Документы» по-прежнему читают сделку через mcp (place_shim.js) и сообщают о скачанном файле (ARTGAME_ON_DOWNLOAD). */
(function () {
  var BX = window.ARTGAME_BX
  if (!BX) return
  var Q = {}
  location.search.replace(/[?&]([^=&]+)=([^&]*)/g, function (_, k, v) { Q[k] = decodeURIComponent(v) })
  var MODE = Q.mode || ''
  var deals = null, loading = null

  var css = document.createElement('style')
  css.textContent = '#kpgen fieldset:has(#dealId){display:block!important}' +
    '.agbx{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0 4px}' +
    '.agbx select{flex:1 1 240px;min-width:0;max-width:100%;padding:8px;font:inherit;border-radius:8px}' +
    '.agbx button{padding:8px 12px;font:inherit;border-radius:8px;cursor:pointer}' +
    '.agbx-st{font-size:.9em;opacity:.85;flex-basis:100%}' +
    '.agcheck{margin:8px 0;padding:10px 12px;border-radius:10px;font-size:.92em;line-height:1.4;border:1px solid}' +
    '.agcheck b{display:block;margin-bottom:4px}.agcheck.ok{border-color:#3DDC97;color:#3DDC97}' +
    '.agcheck.bad{border-color:#FF5C72;color:#FF5C72;background:rgba(255,92,114,.08)}.agcheck.wait{opacity:.8;border-color:currentColor}' +
    (MODE === 'study' ? '#tabs .tab[data-v=calc],#tabs .tab[data-v=kp],#tabs .tab[data-v=docs],#tabs .tab[data-v=scripts],#tabs .tab[data-v=a],#tabs .tab[data-v=mat]{display:none!important}' +
      '.btns a[href="#calc"],.btns a[href="#kp"],.btns a[href="#docs"],.btns a[href="#scripts"],.btns a[href="#algo"],.btns a[href="#mat"]{display:none!important}' : '') +
    // HEAD 30.11 «я же сказал сделать это полноценным блоком»: вкладки Расчёт · КП · Документы на виду (раньше прятались
    // вместе с шапкой — была видна только первая); из шапки убраны логотип и поиск по учебнику
    (MODE === 'tools' ? 'header.top>.wrap>a[href="#home"],header.top #qs,#vals-foot{display:none!important}header.top .wrap{padding-block:8px}' +
      '#tabs .tab:not([data-v=calc]):not([data-v=kp]):not([data-v=docs]){display:none!important}' +
      '.agdeal .agbx,.agdeal #tokp{display:none!important}#agsave{font-weight:700}#agsavest{margin-top:8px}#agsavest.ok{color:#3DDC97}#agsavest.err{color:#FF5C72}' : '') +
    (MODE === 'embed' ? 'header.top,#vals-foot,#tabs{display:none!important}body{padding-top:0!important}.agbx{display:none!important}' +
      '#tokp{display:none!important}#agsave{font-weight:700}#agsavest{margin-top:8px}#agsavest.ok{color:#3DDC97}#agsavest.err{color:#FF5C72}' : '')
  document.head.appendChild(css)

  // «Учёба»: рабочие разделы живут в карточке сделки — любой переход к ним ведёт в учебник
  var WORK = /^#?(calc|kp|docs|scripts|sc-.*|algo|amain|a\d\d|mat|search|q=.*)$/
  function guard() { if (MODE === 'study' && WORK.test(location.hash)) location.replace('#ucheb') }
  if (MODE === 'study') { window.addEventListener('hashchange', guard); if (!location.hash || location.hash === '#home') location.replace('#ucheb'); guard() }
  // «Расчёт»: только рабочие разделы — всё остальное (учебник, тест) ведёт в расчёт
  var TOOLS = /^#?(calc|kp|docs)$/   // 30.11: «Скрипты» — в карточке («Что ответить») и в «Учёбе»
  function guardT() { if (MODE === 'tools' && !TOOLS.test(location.hash)) location.replace('#calc') }
  if (MODE === 'tools') { window.addEventListener('hashchange', guardT); guardT() }
  // суммы не рвутся на две строки (узкий экран): «1 000 ₸» — неразрывные пробелы внутри числа и перед ₸
  if (MODE === 'tools' || MODE === 'embed') {
    var NUM = /(\d) (?=\d{3}(?!\d))|(\d) (?=₸)/g, nbT = 0
    var nbsp = function () {
      nbT = 0
      var w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
      for (var n = w.nextNode(); n; n = w.nextNode()) {
        if (n.parentElement && /^(SCRIPT|STYLE|TEXTAREA)$/.test(n.parentElement.tagName)) continue
        var t = n.data.replace(NUM, '$1$2 ')
        if (t !== n.data) n.data = t
      }
    }
    new MutationObserver(function () { if (!nbT) nbT = (window.requestAnimationFrame || setTimeout)(nbsp) })   // до отрисовки — перенос не мелькает
      .observe(document.documentElement, { childList: true, subtree: true, characterData: true })
    document.addEventListener('DOMContentLoaded', nbsp)
  }

  function money(n) { return n ? Math.round(n).toLocaleString('ru-RU') + ' ₸' : '' }
  function label(d) { return '№ ' + d.id + ' · ' + (d.title || '').slice(0, 60) + ' · ' + d.stage_name + (d.sum ? ' · ' + money(d.sum) : '') }
  function load(fresh) {
    if (!fresh && deals) return Promise.resolve(deals)
    if (!fresh && loading) return loading
    loading = BX('my_deals', { fresh: !!fresh }).then(function (r) { deals = r.deals || []; loading = null; return deals },
      function (e) { loading = null; throw e })
    return loading
  }
  function picker(onPick) {
    var box = document.createElement('div'); box.className = 'agbx'
    var sel = document.createElement('select')
    var upd = document.createElement('button'); upd.type = 'button'; upd.textContent = 'Обновить'; upd.className = 'btn ghost'
    var st = document.createElement('div'); st.className = 'agbx-st'
    box.appendChild(sel); box.appendChild(upd); box.appendChild(st)
    function fill(fresh) {
      sel.innerHTML = '<option value="">Мои сделки — загрузка…</option>'
      load(fresh).then(function (list) {
        sel.innerHTML = '<option value="">Мои сделки в Битриксе (' + list.length + ') — выберите</option>' +
          list.map(function (d) { return '<option value="' + d.id + '">' + label(d).replace(/</g, '&lt;') + '</option>' }).join('')
        if (!list.length) st.textContent = 'Открытых сделок, где вы ответственный, нет.'
      }, function (e) { sel.innerHTML = '<option value="">Сделки не загрузились</option>'; st.textContent = e.message })
    }
    sel.onchange = function () { if (sel.value) onPick(+sel.value, st) }
    upd.onclick = function () { fill(true) }
    fill(false)
    return box
  }

  /* ---- КП ---- */
  function kpPick(id) {
    var inp = document.getElementById('dealId'), btn = document.getElementById('loadBtn')
    if (!inp || !btn) return false
    inp.value = id; btn.click(); return true
  }
  // позиция из расчёта карточки → в КП, когда сделка подтянулась (генератор очищает список при загрузке клиента)
  function kpAdd(kp) {
    var tries = 0
    var t = setInterval(function () {
      var st = document.getElementById('crmStatus')
      if (!window.KPGEN || !st || !/загружена|не найден|ошибк/i.test(st.textContent || '')) { if (++tries > 80) clearInterval(t); return }
      clearInterval(t)
      try { if (!KPGEN.count()) KPGEN.add(kp, { service: kp.service, vat: kp.vat !== false }) } catch (e) { /* генератор другой версии */ }
    }, 250)
  }
  function mountKp() {
    var crm = document.querySelector('#kpgen .crm')
    if (!crm || crm.parentNode.querySelector('.agbx')) return
    crm.parentNode.insertBefore(picker(function (id) { kpPick(id) }), crm)
  }

  /* ---- Документы ---- */
  function docsFill(id, st, ds) {
    if (typeof DS === 'undefined') return
    st.textContent = 'Загружаю сделку ' + id + '…'
    BX('deal_card', { id: id }).then(function (c) {
      var got = []
      function put(k, v, what) { if (v !== undefined && v !== null && v !== '' && v !== 0) { DS[k] = v; if (what) got.push(what) } }
      put('num', String(c.id), 'номер')
      put('ctype', c.client.type)
      put('cname', c.client.name, 'клиент')
      put('ctel', c.client.phone, 'телефон')
      put('cmail', c.client.email, 'e-mail')
      if (c.client.type === 'Физлицо') put('signer', '')
      put('contact', c.contact)
      put('objAddr', [c.city, c.address].filter(Boolean).join(', '), 'адрес объекта')
      put('objName', c.object)
      if (!DS.area) put('area', c.area, 'площадь')
      if (!DS.total) put('total', c.sum, 'сумма')
      if (ds) {   // расчёт из карточки — источник цифр для договора и счёта
        if (ds.area) { DS.area = ds.area; got.push('площадь из расчёта') }
        if (ds.total) { DS.total = ds.total; DS.invSum = ds.prepay || ''; got.push('сумма из расчёта') }
        if (ds.adv) DS.adv = ds.adv
        if (ds.days && !DS.days) DS.days = ds.days
      }
      var rq = c.requisites || {}
      Object.keys(rq).forEach(function (k) { put(k, rq[k]) })
      if (Object.keys(rq).length) got.push('реквизиты')
      if (typeof dsSave === 'function') dsSave()
      if (typeof dsRerender === 'function') dsRerender()
      mountDocs()
      var miss = c.requisites === null && c.client.type !== 'Физлицо' ? ' Реквизиты (БИН, банк) вставьте из карточки клиента или анкеты.' : ''
      // анкета/переписка, вставленная в карточке сделки («Заполнить карточку») — разбираем тем же «Заполнить из текста»
      var ta = document.getElementById('ds-paste'), pb = document.getElementById('ds-parse')
      if (ds && ds.anketa && ta && pb) { ta.value = ds.anketa; ta.dispatchEvent(new Event('input', { bubbles: true })); pb.click(); got.push('анкета'); miss = '' }
      // «Заполнить из текста» перерисовывает форму — строку сделки и статус ставим заново
      var say = function () { mountDocs(); var s2 = document.querySelector('#app .agbx-st')
        if (s2) s2.textContent = 'Сделка ' + c.id + ' (' + c.stage_name + '): заполнено — ' + (got.join(', ') || 'ничего') + '. Проверьте поля.' + miss }
      say(); setTimeout(say, 400)
    }, function (e) { st.textContent = e.message })
  }
  function mountDocs() {
    var num = document.getElementById('ds-num')
    if (!num) return
    var row = num.closest('.frow')
    if (!row || (row.previousElementSibling && row.previousElementSibling.classList.contains('agbx'))) return
    row.parentNode.insertBefore(picker(docsFill), row)
  }

  /* ---- расчёт в карточке сделки (HEAD 26.11: «есть полноценный блок — его и в сделку»): данные сделки → калькулятор,
     «Записать в сделку» → приложение (сервер пересчитывает по «Значениям» и пишет в Битрикс) ---- */
  var CALC_DEAL = 0
  function calcPrefill(o) {   // true — подставлено и форма перерисована
    if (typeof S === 'undefined' || typeof renderCForm !== 'function' || !document.getElementById('cform')) return false
    var c = o.calc || {}
    try {
      if (c.tab) S.tab = c.tab
      ;['paint', 'print', 'bulk', 'fix', 'canvas', 'ex', 'dx'].forEach(function (k) { if (c[k]) S[k] = Object.assign({}, S[k] || {}, c[k]) })
      if (c.place) S.place = c.place
      if (c.cash != null) S.cash = c.cash
      if (typeof saveS === 'function') saveS()
      Array.prototype.forEach.call(document.querySelectorAll('#ctabs button'), function (x) { x.classList.toggle('on', x.dataset.t === S.tab) })
      renderCForm()
    } catch (e) { /* калькулятор другой версии */ }
    return true
  }
  function mountCalc() {
    if ((MODE !== 'embed' && MODE !== 'tools') || !CALC_DEAL) return
    var tokp = document.getElementById('tokp')
    if (!tokp || document.getElementById('agsave')) return
    var b = document.createElement('button'); b.type = 'button'; b.id = 'agsave'; b.className = 'btn'; b.textContent = 'Записать в сделку № ' + CALC_DEAL
    tokp.parentNode.insertBefore(b, tokp)
    var st = document.createElement('div'); st.id = 'agsavest'; st.className = 'small'
    tokp.parentNode.parentNode.insertBefore(st, tokp.parentNode.nextSibling)
    b.onclick = function () {
      var r = compute(S)
      if (r.none || !r.total) { st.className = 'small err'; st.textContent = r.none ? 'Такой расчёт делает HEAD.' : 'Нечего записывать: укажите площадь, размер или количество.'; return }
      b.disabled = true; st.className = 'small'; st.textContent = 'Записываю в сделку…'
      window.parent.postMessage({ type: 'artgame:calc', deal: CALC_DEAL, state: JSON.parse(JSON.stringify(S)), total: r.total, tab: r.tab }, location.origin)
    }
  }
  window.addEventListener('message', function (e) {
    if (e.origin !== location.origin || !e.data || e.data.type !== 'artgame:calc-done') return
    var b = document.getElementById('agsave'), st = document.getElementById('agsavest')
    if (b) b.disabled = false
    if (st) { st.className = 'small ' + (e.data.ok ? 'ok' : 'err'); st.textContent = e.data.text || '' }
  })

  /* ---- открыть сделку из карточки приложения ---- */
  function setupCalc(o) {
    // скрипт моста может загрузиться раньше калькулятора: подставляем, как только появится его форма
    var tries = 0, filled = false
    var t3 = setInterval(function () {
      if (!filled && (filled = calcPrefill(o))) CALC_DEAL = o.id   // «Записать в сделку» — только после подстановки
      if (filled) mountCalc()
      if ((filled && document.getElementById('agsave')) || ++tries > 80) clearInterval(t3)
    }, 150)
  }
  function setupKp(o) {
    var tries = 0
    var t = setInterval(function () { if (kpPick(o.id) || ++tries > 40) { clearInterval(t); if (o.kp) kpAdd(o.kp) } }, 250)
  }
  function setupDocs(o) {
    var tries = 0
    var t2 = setInterval(function () {
      if (typeof DS === 'undefined') { if (++tries > 40) clearInterval(t2); return }
      if (!DS.doc) { DS.doc = 'dogovor'; if (typeof dsSave === 'function') dsSave(); if (typeof dsRerender === 'function') dsRerender() }
      mountDocs()
      var st = document.querySelector('#app .agbx-st')
      if (st || ++tries > 40) { clearInterval(t2); if (st) docsFill(o.id, st, o.ds) }
    }, 250)
  }
  function pending() {
    var o = null
    try { o = JSON.parse(localStorage.getItem('artgame.bx.open') || 'null'); localStorage.removeItem('artgame.bx.open') } catch (e) {}
    if (!o || !o.id || Date.now() - (o.t || 0) > 60000) return
    if (o.view === 'hash' && o.hash) {
      if (location.hash !== o.hash) location.hash = o.hash
    } else if (o.view === 'deal') {
      // блок целиком из сделки: сделка подставляется в каждый раздел, когда его впервые открыли
      document.documentElement.classList.add('agdeal')
      var done = {}
      var go = function () {
        var h = (location.hash || '').slice(1)
        if (done[h]) return
        if (h === 'calc') { done[h] = 1; setupCalc(o) } else if (h === 'kp') { done[h] = 1; setupKp(o) } else if (h === 'docs') { done[h] = 1; setupDocs(o) }
      }
      window.addEventListener('hashchange', go)
      // расчёт записан, пока окно открыто: сделка присылает свежую позицию КП и сумму — их возьмут КП и договор, когда их откроют
      window.addEventListener('message', function (e) {
        if (e.origin !== location.origin || !e.data || e.data.type !== 'artgame:deal-data' || e.data.id !== o.id) return
        if (e.data.kp) o.kp = e.data.kp
        if (e.data.ds) o.ds = e.data.ds
      })
      go()
    } else if (o.view === 'calc') {
      if (location.hash !== '#calc') location.hash = '#calc'
      setupCalc(o)
    } else if (o.view === 'kp') {
      if (location.hash !== '#kp') location.hash = '#kp'
      setupKp(o)
    } else {
      if (location.hash !== '#docs') location.hash = '#docs'
      setupDocs(o)
    }
  }

  /* ---- документ скачан → запись в сделку Битрикса (сервер, от имени МОП) ---- */
  function kpFields() {
    // позиции КП: массив генератора, если он его отдаёт, иначе — поля формы (#items — это div, не массив)
    var its = (typeof items !== 'undefined' && Array.isArray(items)) ? items : []
    if (!its.length) {
      var by = {}
      Array.prototype.forEach.call(document.querySelectorAll('#items [data-f][data-i]'), function (e) { (by[e.dataset.i] = by[e.dataset.i] || {})[e.dataset.f] = e.value })
      its = Object.keys(by).map(function (k) { return by[k] })
    }
    var total = 0, area = 0
    var level = '', service = 'mural', height = false
    its.forEach(function (i) { var q = +String(i.qty).replace(',', '.') || 0, pr = +String(i.price).replace(/\s/g, '') || 0; total += q * pr; if (!area) area = q
      var m = /(Лёгкий|Средний|Сложный|Авторский)/.exec(i.name || '') || /(Лёгкий|Средний|Сложный|Авторский)/.exec(i.sub || ''); if (m && !level) level = m[1]
      if (/печат/i.test(i.name || '')) service = 'print' })
    try { if (typeof S !== 'undefined' && S && S.paint) { level = level || S.paint.level; height = !!(S.ex && S.ex.height); if (S.tab === 'print') service = 'print' } } catch (e) { /* нет калькулятора */ }
    return { total: total, area: area, level: level, service: service, height: height }
  }
  window.ARTGAME_ON_DOWNLOAD = function (f) {
    var n = f.name || '', deal = 0, fields = {}, st = null
    if (/^КП /i.test(n)) {
      var el = document.getElementById('num'); deal = parseInt(el && el.value, 10) || 0; fields = kpFields(); st = document.getElementById('pdfStatus')
    } else if (/^ARTGAME_(Dogovor|Schet|AVR)/i.test(n) && typeof DS !== 'undefined') {
      deal = parseInt(DS.num, 10) || 0
      fields = { total: DS.total, area: DS.area, adv: DS.adv, days: DS.days, warr: DS.warr, objAddr: DS.objAddr, invSum: DS.invSum || DS.total }
      st = document.getElementById('dsst')
    }
    if (!deal) return
    BX('doc_saved', { deal: deal, name: n, fid: f.fid, fields: fields }).then(function (r) {
      try { if (window.parent !== window) window.parent.postMessage({ type: 'artgame:doc', deal: deal, name: n, bx: r.bx, stage: r.stage || null, held: r.held || null }, location.origin) } catch (e) {}
      if (!st) return
      var msg = r.hold ? ' Договор — черновиком у сделки № ' + deal + ': в приложении «Документы» → «Помощник по договору» допишите условия и нажмите «На утверждение HEAD». Клиенту — после «Утвердить».'
        : r.bx === 'ok' ? ' Записано в сделку № ' + deal + (r.stage ? ', стадия обновлена.' : '.')
        : r.bx === 'off' ? ' В Битрикс не записано: ключ записи ещё не задан.' : r.bx === 'error' ? ' В Битрикс не записалось: ' + (r.error || '') : ''
      st.textContent = (st.textContent || '') + msg
    }, function (e) { if (st) st.textContent = (st.textContent || '') + ' В Битрикс не записалось: ' + e.message })
    checkDoc(deal, n, f.fid, fields, st)
  }

  /* ---- проверка документа перед отправкой клиенту (HEAD 03.12): итог, НДС, исполнитель, БИН клиента ---- */
  function checkDoc(deal, n, fid, fields, st) {
    if (!st || !fid) return
    var box = document.getElementById('agDocCheck')
    if (!box) { box = document.createElement('div'); box.id = 'agDocCheck'; st.parentNode.insertBefore(box, st.nextSibling) }
    box.className = 'agcheck wait'; box.textContent = 'Проверяю документ перед отправкой…'
    BX('doc_check', { deal: deal, name: n, fid: fid, fields: fields }).then(function (r) {
      if (r.skip) { box.remove(); return }
      try { if (window.parent !== window) window.parent.postMessage({ type: 'artgame:doccheck', deal: deal, name: n, ok: r.ok, bad: r.bad || [] }, location.origin) } catch (e) {}
      box.className = 'agcheck ' + (r.ok ? 'ok' : r.ok === false ? 'bad' : 'wait')
      box.innerHTML = ''
      var h = document.createElement('b')
      h.textContent = r.ok ? '✓ Проверено — можно отправлять клиенту' : r.ok === false ? '⚠ Не отправляйте клиенту — исправьте:' : 'Не проверено: ' + (r.note || '')
      box.appendChild(h)
      ;(r.items || []).forEach(function (x) { if (r.ok && x.ok) return; var li = document.createElement('div'); li.textContent = (x.ok ? '✓ ' : '✗ ') + x.text; box.appendChild(li) })
    }, function (e) { box.className = 'agcheck wait'; box.textContent = 'Проверка не прошла: ' + e.message })
  }

  new MutationObserver(function () { mountKp(); mountDocs(); mountCalc() }).observe(document.documentElement, { childList: true, subtree: true })
  mountKp(); mountDocs(); pending()
})()
