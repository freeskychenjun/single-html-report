  /* 修水水系成果示例 —— 业务段（由 make_template.py 拼进骨架的 BUSINESS 区）。
     外壳已提供：$ $$ esc fmt nfmt b64blob bytes wgs2gcj toGCJ P HOOKS isMobile openDrawer closeDrawer。
     这里只写：VIEWS / MEDIA_SRC 配置、数据处理、各视图的 HOOKS。ES2017：不用 ?. ?? #私有字段 lookbehind */
  var VIEWS = [{ id: 'overview', label: '总览' }, { id: 'map', label: '地图' }, { id: 'chart', label: '图表' }, { id: 'data', label: '数据' }, { id: 'media', label: '媒体' }, { id: 'calc', label: '计算' }];
  var MEDIA_SRC = { 'v-demo': { sel: '#v', type: 'video/mp4' }, 'a-demo': { sel: '#a', type: 'audio/mpeg' } };

  /* ---------- 数据 ---------- */
  var S = P.series, byDate = {};
  (S['虬津'].wl).forEach(function (r) { byDate[r.d] = byDate[r.d] || {}; byDate[r.d].wl = r.v; });
  (S['虬津'].q).forEach(function (r) { byDate[r.d] = byDate[r.d] || {}; byDate[r.d].q = r.v; });
  var rainBy = {}; (S['永修雨'].rain).forEach(function (r) { rainBy[r.d] = r.v; });
  function extreme(arr, key, pick) {
    var best = null; arr.forEach(function (r) { var v = r[key]; if (v == null) return; if (!best || (pick === 'max' ? v > best.v : v < best.v)) best = { v: v, d: r.d }; }); return best;
  }
  var maxWl = extreme(S['虬津'].wl, 'v', 'max'), maxQ = extreme(S['虬津'].q, 'v', 'max');
  var rainTot = 0; S['永修雨'].rain.forEach(function (r) { rainTot += (r.v || 0); });
  var totalKm = 0; P.geo.features.forEach(function (f) { totalKm += f.properties.len_km; });
  function days() { var a = [], d0 = new Date(2024, 5, 1); for (var i = 0; i < 61; i++) { var d = new Date(d0.getTime() + i * 86400000); a.push(d.getFullYear() + '-' + ('0' + (d.getMonth() + 1)).slice(-2) + '-' + ('0' + d.getDate()).slice(-2)); } return a; }
  var jf = S['靖安'].flood.filter(function (r) { return r.wl != null; }), jmax = jf.reduce(function (a, r) { return r.wl > a.wl ? r : a; }, jf[0]);
  var jq = jf.filter(function (r) { return r.q != null; }), jqmax = jq.length ? jq.reduce(function (a, r) { return r.q > a.q ? r : a; }, jq[0]) : null;

  /* ---------- 配色（河流按长度排序取色） ---------- */
  var PAL = ['#1565c0', '#1e88e5', '#a5b8d0', '#fb8c00', '#f9a825', '#e53935', '#8e24aa', '#00897b', '#9ccc65', '#ba68c8', '#8d6e63', '#d81b60', '#5e35b1', '#00acc1', '#c0ca33'];
  var RCOL = {};
  P.geo.features.slice().sort(function (a, b) { return b.properties.len_km - a.properties.len_km; }).forEach(function (f, i) { RCOL[f.properties.name] = PAL[i % PAL.length]; });
  function riverColor(n) { return RCOL[n] || '#1565c0'; }
  function riversByLen() { return P.geo.features.slice().sort(function (a, b) { return b.properties.len_km - a.properties.len_km; }); }

  /* ---------- 总览 ---------- */
  HOOKS.overview = function () {
    $('#kpis').innerHTML = [
      ['河道', P.geo.features.length + ' <small>条</small>', '总长 ' + totalKm.toFixed(0) + ' km'],
      ['测站', P.stations.length + ' <small>处</small>', '水文 ' + P.stations.filter(function (s) { return s.type === '水文'; }).length + ' · 水位 ' + P.stations.filter(function (s) { return s.type === '水位'; }).length + ' · 降水 ' + P.stations.filter(function (s) { return s.type === '降水'; }).length],
      ['虬津 最高水位', fmt(maxWl && maxWl.v) + ' <small>m</small>', maxWl ? maxWl.d : ''],
      ['虬津 最大流量', nfmt(maxQ && maxQ.v) + ' <small>m³/s</small>', maxQ ? maxQ.d : ''],
      ['永修 汛期降水', rainTot.toFixed(0) + ' <small>mm</small>', S['永修雨'].rain.length + ' 个雨日'],
      ['靖安 洪水要素', S['靖安'].flood.length + ' <small>条</small>', '小时级摘录']
    ].map(function (k) { return '<div class="kpi"><div class="l">' + k[0] + '</div><div class="v">' + k[1] + '</div><div class="l">' + k[2] + '</div></div>'; }).join('');
    $('#fig').src = b64blob('img-map', 'image/webp');
    $('#t-rivers').innerHTML = '<thead><tr><th>河流</th><th class="n">长度 km</th><th>示意</th></tr></thead><tbody>' +
      riversByLen().map(function (f) {
        var c = riverColor(f.properties.name);
        return '<tr><td>' + esc(f.properties.name) + '</td><td class="n">' + f.properties.len_km.toFixed(1) + '</td><td><span style="display:inline-block;width:' + Math.max(12, f.properties.len_km / 4) + 'px;height:6px;background:' + c + ';border-radius:3px;vertical-align:middle"></span></td></tr>';
      }).join('') + '</tbody>';
  };

  /* ---------- 地图（高德，GCJ-02：矢量与站点经 toGCJ / wgs2gcj 转换） ---------- */
  var map = null;
  var TYPE = { '水文': { c: '#d32f2f', r: 10 }, '水位': { c: '#1565c0', r: 9 }, '降水': { c: '#2e7d32', r: 8 } };
  function stationHtml(s) {
    var info = P.info[s.name] || {}, h = '<h3>' + esc(s.name) + '站</h3><div><span class="tag">' + esc(s.type) + '站</span><span class="tag">' + esc(s.mon) + '</span></div>';
    h += '<dl><dt>河流</dt><dd>' + esc(info.river || '—') + '</dd><dt>站码</dt><dd>' + esc(info.code || '—') + '</dd><dt>经纬度</dt><dd>' + s.lon.toFixed(5) + '°E, ' + s.lat.toFixed(5) + '°N</dd>';
    var ser = S[s.name];
    if (ser && ser.wl) { var mx = extreme(ser.wl, 'v', 'max'), mn = extreme(ser.wl, 'v', 'min'); h += '<dt>汛期最高</dt><dd>' + fmt(mx && mx.v) + ' m（' + (mx && mx.d) + '）</dd><dt>汛期最低</dt><dd>' + fmt(mn && mn.v) + ' m（' + (mn && mn.d) + '）</dd>'; }
    if (ser && ser.q) { var mq = extreme(ser.q, 'v', 'max'); h += '<dt>最大流量</dt><dd>' + nfmt(mq && mq.v) + ' m³/s（' + (mq && mq.d) + '）</dd>'; }
    if (ser && ser.flood) { var f = ser.flood.filter(function (r) { return r.wl != null; }); var fw = f.reduce(function (a, r) { return r.wl > a.wl ? r : a; }, f[0]); h += '<dt>摘录最高</dt><dd>' + fmt(fw.wl) + ' m（' + esc(fw.t) + '）</dd><dt>摘录条数</dt><dd>' + f.length + '</dd>'; }
    if (s.name === '永修') { h += '<dt>汛期降水</dt><dd>' + rainTot.toFixed(0) + ' mm（永修雨量站 ' + S['永修雨'].rain.length + ' 个雨日）</dd>'; }
    h += '</dl><p class="note">数据：合成示意（2024-06-01 — 07-31）。</p><p><button class="btn sm" id="d-chart">查看图表</button></p>';
    setTimeout(function () { var b = $('#d-chart'); if (b) b.addEventListener('click', function () { closeDrawer(); __report.showView('chart'); }); }, 0);
    return h;
  }
  HOOKS.map = function () {
    map = L.map('map', { preferCanvas: true, tap: true, zoomControl: false, attributionControl: false });
    L.control.zoom({ position: 'topright' }).addTo(map);
    var bases = {
      '高德卫星': L.layerGroup([
        L.tileLayer('https://webst0{s}.is.autonavi.com/appmaptile?style=6&x={x}&y={y}&z={z}', { subdomains: '1234', maxZoom: 18 }),
        L.tileLayer('https://webst0{s}.is.autonavi.com/appmaptile?style=8&x={x}&y={y}&z={z}', { subdomains: '1234', maxZoom: 18 })]),
      '高德街道': L.tileLayer('https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}', { subdomains: '1234', maxZoom: 18 })
    };
    var errShown = false, onTileErr = function () { if (!errShown) { errShown = true; $('#offline').hidden = false; } };
    Object.keys(bases).forEach(function (k) { if (bases[k].eachLayer) bases[k].eachLayer(function (l) { l.on('tileerror', onTileErr); }); else bases[k].on('tileerror', onTileErr); });
    var cur = '高德卫星'; bases[cur].addTo(map);
    var vectors = L.layerGroup().addTo(map);
    var rivers = L.geoJSON(toGCJ(P.geo), {
      style: function (f) { return { color: riverColor(f.properties.name), weight: 1 + 2.4 * (f.properties.len_km / 400), opacity: 0.95 }; },
      onEachFeature: function (f, l) { l.bindTooltip(esc(f.properties.name) + ' · ' + f.properties.len_km + ' km', { sticky: true }); }
    }).addTo(vectors);
    P.stations.forEach(function (s) {
      var t = TYPE[s.type] || TYPE['水位']; var ll = wgs2gcj(s.lon, s.lat); var latlng = [ll[1], ll[0]];
      var hit = L.circleMarker(latlng, { radius: Math.max(22, t.r * 2.2), opacity: 0, fillOpacity: 0, interactive: true });
      var dot = L.circleMarker(latlng, { radius: t.r, color: '#fff', weight: 2, fillColor: t.c, fillOpacity: 1 });
      var show = function () { openDrawer(stationHtml(s)); map.setView(latlng, Math.max(map.getZoom(), 11)); };
      hit.on('click', show); dot.on('click', show);
      dot.bindTooltip(esc(s.name) + '（' + esc(s.type) + '站）');
      vectors.addLayer(hit); vectors.addLayer(dot);
    });
    L.control.layers(bases, { '河道与测站': vectors }, { position: 'topleft', collapsed: true }).addTo(map);
    map.fitBounds(rivers.getBounds().pad(0.08));
    $('#fitAll').addEventListener('click', function () { map.fitBounds(rivers.getBounds().pad(0.08)); });
    $$('.mapbar [data-base]').forEach(function (b) {
      b.addEventListener('click', function () {
        $$('.mapbar [data-base]').forEach(function (x) { x.classList.toggle('pri', x === b); });
        bases[cur].remove(); cur = b.getAttribute('data-base'); bases[cur].addTo(map);
      });
    });
    $('#legend').innerHTML = '<b style="background:#d32f2f"></b>水文站 &nbsp;<b style="background:#1565c0"></b>水位站 &nbsp;<b style="background:#2e7d32"></b>降水站<br>' +
      riversByLen().slice(0, isMobile ? 4 : 6).map(function (f) { return '<i style="background:' + riverColor(f.properties.name) + '"></i>' + esc(f.properties.name); }).join(' ') + '<br><span class="note">底图 © 高德</span>';
    __report.openStation = function (n) { var s = P.stations.filter(function (x) { return x.name === n; })[0] || P.stations[0]; if (s) openDrawer(stationHtml(s)); };
  };
  HOOKS.resize = function () { if (map) map.invalidateSize(false); charts.forEach(function (c) { c.resize(); }); };

  /* ---------- 图表 ---------- */
  var charts = [];
  function theme() {
    var cs = getComputedStyle(document.documentElement);
    return { ink: cs.getPropertyValue('--ink').trim(), ink2: cs.getPropertyValue('--ink2').trim(), ink3: cs.getPropertyValue('--ink3').trim(), line: cs.getPropertyValue('--line').trim() };
  }
  function buildCharts() {
    charts.forEach(function (c) { c.dispose(); }); charts = [];
    var T = theme(), days_ = days();
    var lab = { color: T.ink2, fontSize: isMobile ? 10 : 11, formatter: function (v) { return v.slice(5); } };
    var axisName = { color: T.ink3, fontSize: isMobile ? 10 : 11 };
    var legend = { top: 0, left: 'center', itemWidth: 14, itemHeight: 8, textStyle: { color: T.ink2, fontSize: isMobile ? 10 : 12 } };
    var G = isMobile ? 64 : 34, LR = isMobile ? 44 : 52;
    var o1 = {
      animation: false, tooltip: { trigger: 'axis', axisPointer: { type: 'line' }, confine: true }, legend: legend,
      axisPointer: { link: [{ xAxisIndex: 'all' }] },
      grid: [{ left: LR, right: LR, top: G, height: '44%' }, { left: LR, right: LR, top: '70%', height: '16%' }],
      xAxis: [{ type: 'category', gridIndex: 0, data: days_, boundaryGap: false, axisLabel: lab, axisLine: { lineStyle: { color: T.line } } },
              { type: 'category', gridIndex: 1, data: days_, boundaryGap: true, axisLabel: { color: T.ink2, fontSize: isMobile ? 10 : 11, interval: 'auto', hideOverlap: true, formatter: function (v) { return v.slice(5); } }, axisLine: { lineStyle: { color: T.line } } }],
      yAxis: [{ type: 'value', name: '水位 m', gridIndex: 0, nameTextStyle: axisName, axisLabel: { color: T.ink2 }, splitLine: { lineStyle: { color: T.line } } },
              { type: 'value', name: '流量 m³/s', gridIndex: 0, nameTextStyle: axisName, axisLabel: { color: T.ink2 }, splitLine: { show: false } },
              { type: 'value', name: '降水 mm', gridIndex: 1, max: 90, inverse: true, nameLocation: 'middle', nameGap: 26, nameTextStyle: axisName, axisLabel: { color: T.ink2 }, splitLine: { lineStyle: { color: T.line } } }],
      series: [
        { name: '虬津 水位', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: days_.map(function (d) { return byDate[d] ? byDate[d].wl : null; }), showSymbol: false, lineStyle: { width: 2.5, color: '#1565c0' }, itemStyle: { color: '#1565c0' } },
        { name: '虬津 流量', type: 'line', xAxisIndex: 0, yAxisIndex: 1, data: days_.map(function (d) { return byDate[d] ? byDate[d].q : null; }), showSymbol: false, lineStyle: { width: 2, color: '#e8590c' }, itemStyle: { color: '#e8590c' }, areaStyle: { opacity: 0.08 } },
        { name: '永修 降水', type: 'bar', xAxisIndex: 1, yAxisIndex: 2, data: days_.map(function (d) { return rainBy[d] || 0; }), itemStyle: { color: '#2e7d32' }, barMaxWidth: 8 }
      ]
    };
    charts.push(echarts.init($('#c1'), null, { renderer: 'canvas' })); charts[0].setOption(o1);
    var F = S['靖安'].flood;
    var o2 = {
      animation: false, tooltip: { trigger: 'axis', confine: true }, legend: legend,
      grid: { left: LR, right: LR, top: G, bottom: isMobile ? 64 : 48 },
      xAxis: { type: 'category', data: F.map(function (r) { return r.t; }), axisLabel: { color: T.ink2, fontSize: 10, hideOverlap: true, formatter: function (v) { return v.slice(5, 10); } }, axisLine: { lineStyle: { color: T.line } } },
      yAxis: [{ type: 'value', name: '水位 m', scale: true, nameTextStyle: axisName, axisLabel: { color: T.ink2 }, splitLine: { lineStyle: { color: T.line } } },
              { type: 'value', name: '流量 m³/s', nameTextStyle: axisName, axisLabel: { color: T.ink2 }, splitLine: { show: false } }],
      dataZoom: [{ type: 'inside', xAxisIndex: 0 }, { type: 'slider', xAxisIndex: 0, height: 22, bottom: 8 }],
      series: [{ name: '靖安 水位', type: 'line', data: F.map(function (r) { return r.wl; }), showSymbol: false, lineStyle: { width: 2.5, color: '#1565c0' }, itemStyle: { color: '#1565c0' } },
               { name: '靖安 流量', type: 'line', yAxisIndex: 1, data: F.map(function (r) { return r.q; }), showSymbol: false, lineStyle: { width: 2, color: '#e8590c' }, itemStyle: { color: '#e8590c' } }]
    };
    charts.push(echarts.init($('#c2'), null, { renderer: 'canvas' })); charts[1].setOption(o2);
  }
  HOOKS.chart = function () {
    buildCharts();
    var mq = window.matchMedia('(prefers-color-scheme: dark)');
    if (mq.addEventListener) mq.addEventListener('change', buildCharts); else mq.addListener(buildCharts);
  };

  /* ---------- 数据表（只展示，不做导出） ---------- */
  HOOKS.data = function () {
    $('#t-stations').innerHTML = '<thead><tr><th>站名</th><th>类型</th><th>河流</th><th>站码</th><th class="n">经度</th><th class="n">纬度</th><th>监测项目</th></tr></thead><tbody>' +
      P.stations.map(function (s) { var i = P.info[s.name] || {}; return '<tr><td>' + esc(s.name) + '</td><td>' + esc(s.type) + '</td><td>' + esc(i.river || '—') + '</td><td>' + esc(i.code || '—') + '</td><td class="n">' + s.lon.toFixed(5) + '</td><td class="n">' + s.lat.toFixed(5) + '</td><td>' + esc(s.mon) + '</td></tr>'; }).join('') + '</tbody>';
    $('#t-daily').innerHTML = '<thead><tr><th>日期</th><th class="n">水位 m</th><th class="n">流量 m³/s</th></tr></thead><tbody>' +
      days().map(function (d) { var r = byDate[d]; return '<tr><td>' + d + '</td><td class="n">' + fmt(r ? r.wl : null) + '</td><td class="n">' + fmt(r ? r.q : null, 1) + '</td></tr>'; }).join('') + '</tbody>';
    $('#t-stats').innerHTML = '<thead><tr><th>项目</th><th class="n">数值</th><th>出现日期/时间</th></tr></thead><tbody>' +
      '<tr><td>虬津 最高水位 m</td><td class="n">' + fmt(maxWl && maxWl.v) + '</td><td>' + (maxWl && maxWl.d) + '</td></tr>' +
      '<tr><td>虬津 最大流量 m³/s</td><td class="n">' + fmt(maxQ && maxQ.v, 1) + '</td><td>' + (maxQ && maxQ.d) + '</td></tr>' +
      '<tr><td>靖安 摘录最高水位 m</td><td class="n">' + fmt(jmax && jmax.wl) + '</td><td>' + esc(jmax && jmax.t) + '</td></tr>' +
      '<tr><td>靖安 摘录最大流量 m³/s</td><td class="n">' + fmt(jqmax && jqmax.q, 1) + '</td><td>' + esc(jqmax && jqmax.t) + '</td></tr>' +
      '<tr><td>永修 汛期降水合计 mm</td><td class="n">' + rainTot.toFixed(1) + '</td><td>' + S['永修雨'].rain.length + ' 个雨日</td></tr></tbody>';
  };

  /* ---------- 计算 ---------- */
  /* 结果区：未输入时给灰色提示文字，输入后才用大字数值（避免页面上一条绿色横杠看着像渲染错误） */
  function setRes(id, text, ok) {
    var el = $(id); if (!el) return;
    el.textContent = text;
    if (ok) { el.style.fontSize = ''; el.style.fontWeight = ''; el.style.color = ''; }
    else { el.style.fontSize = '14px'; el.style.fontWeight = '400'; el.style.color = 'var(--ink3)'; }
  }
  function calc() {
    var q1 = parseFloat($('#q1').value), f1 = parseFloat($('#f1').value);
    if (q1 > 0 && f1 > 0) setRes('#r1', (q1 / f1).toFixed(4) + ' m³/s·km⁻²  ≈  ' + (q1 / f1 * 1000).toFixed(2) + ' L/(s·km²)', true);
    else setRes('#r1', '输入数值后显示结果', false);
    var q2 = parseFloat($('#q2').value), t2 = parseFloat($('#t2').value);
    if (q2 > 0 && t2 > 0) setRes('#r2', (q2 * t2 * 0.36).toLocaleString('zh-CN', { maximumFractionDigits: 1 }) + ' 万 m³', true);
    else setRes('#r2', '输入数值后显示结果', false);
  }
  HOOKS.calc = function () {
    ['q1', 'f1', 'q2', 't2'].forEach(function (id) { document.getElementById(id).addEventListener('input', calc); });
    $$('[data-q],[data-f],[data-t]').forEach(function (b) {
      b.addEventListener('click', function () {
        if (b.hasAttribute('data-q')) $('#q1').value = b.getAttribute('data-q');
        if (b.hasAttribute('data-f')) $('#f1').value = b.getAttribute('data-f');
        if (b.hasAttribute('data-t')) $('#t2').value = b.getAttribute('data-t');
        calc();
      });
    });
  };
