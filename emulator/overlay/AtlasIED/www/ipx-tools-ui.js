/* Add-on cards for the actual AtlasIED IPX web UI.
 * All controls live inside the real Angular pages and use the device API on
 * port 7436 (the same raw WebSocket API as the stock UI) or local CGI tools. */
(function () {
  "use strict";
  if (window.__ipxToolsUi) return;
  window.__ipxToolsUi = true;

  var MODELS = [
    { value: "IP-SDMF", label: "IP-SDMF - 8 inch, LCD, mic, RGB strobe" },
    { value: "IP-SDM", label: "IP-SDM - 8 inch, LCD, mic" },
    { value: "IP-SDMF-72", label: "IP-SDMF-72" },
    { value: "IP-SDM-72", label: "IP-SDM-72" },
    { value: "IP-SDH", label: "IP-SDH" },
    { value: "IP-SDMFLED", label: "IP-SDMFLED" },
    { value: "IP-SM", label: "IP-SM" },
    { value: "IP-HVP", label: "IP-HVP" },
    { value: "IP-DDS", label: "IP-DDS" }
  ];

  var IC_BOOL = [
    ["Enable", "Enable InformaCast"],
    ["RTPFastJoin", "RTP fast join"],
    ["ActivateLogicOutput", "Activate logic output"],
    ["OverrideSIPVolume", "Override SIP volume"]
  ];
  var IC_TEXT_MAIN = [
    ["InformacaststaticserverURL", "Primary server URL", "https://informacast.example.com"],
    ["Informacaststaticserver2URL", "Server 2 URL", ""],
    ["Informacaststaticserver3URL", "Server 3 URL", ""],
    ["Informacaststaticserver4URL", "Server 4 URL", ""],
    ["Informacaststaticserver5URL", "Server 5 URL", ""]
  ];
  var IC_NUM_MAIN = [
    ["Informacastregistrationinterval", "Registration interval (s)", 1, 86400],
    ["Informacastkeepaliveperiod", "Keep-alive period (s)", 1, 3600],
    ["Priority", "Priority", 0, 100],
    ["Informacastmicrophonegain", "Microphone gain", 0, 100]
  ];
  var IC_ADV_TEXT = [
    ["RTPReceiveStartAddress", "RTP receive start address", ""],
    ["RTPReceiveEndAddress", "RTP receive end address", ""],
    ["InformacasteventserverURL", "Event server URL", ""],
    ["Informacastbackgroundmusicaddress", "Background music address", ""],
    ["Informacastbackgroundmusicformat", "Background music format", ""],
    ["Informacastloggeraddress", "Logger address", ""]
  ];
  var IC_ADV_NUM = [
    ["Informacaststreamtimetolive", "Stream time to live (s)", 1, 3600],
    ["Informacaststreamtrafficclass", "Stream traffic class", 0, 255],
    ["RTPFastJoincommandresponsedelay", "Fast join delay (ms)", 0, 60000],
    ["LogicOutputPriority", "Logic output priority", 0, 100],
    ["RedFlasherPriority", "Red flasher priority", 0, 100],
    ["GreenFlasherPriority", "Green flasher priority", 0, 100],
    ["BlueFlasherPriority", "Blue flasher priority", 0, 100],
    ["Informacastbackgroundmusicport", "Background music port", 0, 65535],
    ["Informacastbackgroundmusicvolume", "Background music volume", 0, 100],
    ["Informacastloggerport", "Logger port", 0, 65535]
  ];

  function addStyle() {
    if (document.getElementById("ipx-tools-style")) return;
    var s = document.createElement("style");
    s.id = "ipx-tools-style";
    s.textContent =
      ".ipx-ui-card{box-sizing:border-box;grid-column:1/-1;width:100%;max-width:1172px;" +
      "margin:0 0 2em 0;background:#fff;border:1px solid #d9e2ec;border-radius:8px;" +
      "box-shadow:0 2px 10px rgba(16,42,67,.08);color:#2d3748;" +
      "font-family:'Open Sans',Arial,Helvetica,sans-serif;font-size:14px;" +
      "line-height:1.45;clear:both;overflow:hidden}" +
      ".ipx-ui-card *{box-sizing:border-box}" +
      ".ipx-ui-card .ipx-head{display:flex;flex-wrap:wrap;align-items:flex-start;" +
      "justify-content:space-between;gap:8px 16px;padding:16px 20px 12px;" +
      "background:linear-gradient(180deg,#f7fbff 0%,#fff 100%);border-bottom:1px solid #e6edf3}" +
      ".ipx-ui-card .ipx-head-main{min-width:220px;flex:1}" +
      ".ipx-ui-card h2{color:#1f5f99;font-size:1.32em;font-weight:600;margin:0;padding:0;line-height:1.25}" +
      ".ipx-ui-card h3{font-size:1em;font-weight:600;color:#3d4d61;margin:0 0 8px;padding:0}" +
      ".ipx-ui-card .ipx-sub{color:#607086;margin:4px 0 0;font-size:13px}" +
      ".ipx-ui-card .ipx-body{padding:16px 20px 18px}" +
      ".ipx-ui-card .ipx-section{border:1px solid #e2eaf2;border-radius:6px;background:#f8fafc;" +
      "padding:12px 14px;margin-top:12px}" +
      ".ipx-ui-card .ipx-head+.ipx-body>.ipx-section:first-child{margin-top:0}" +
      ".ipx-ui-card .ipx-section-title{font-size:11px;font-weight:700;text-transform:uppercase;" +
      "letter-spacing:.06em;color:#5a7189;margin:0 0 8px}" +
      ".ipx-ui-card .ipx-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));" +
      "gap:10px 16px}" +
      ".ipx-ui-card .ipx-field{display:flex;flex-direction:column;gap:3px;font-size:13px;color:#4a5a6e;margin:0}" +
      ".ipx-ui-card .ipx-field>span{font-weight:600;color:#4a5a6e}" +
      ".ipx-ui-card input[type=text],.ipx-ui-card input[type=number],.ipx-ui-card input[type=password]," +
      ".ipx-ui-card select{width:100%;min-width:0;padding:7px 9px;border:1px solid #c3d0de;" +
      "border-radius:4px;background:#fff;color:#2d3748;font-size:13px}" +
      ".ipx-ui-card input:focus,.ipx-ui-card select:focus{outline:none;border-color:#5096cc;" +
      "box-shadow:0 0 0 2px rgba(80,150,204,.18)}" +
      ".ipx-ui-card input[type=checkbox]{width:auto;margin:0;accent-color:#0568b6}" +
      ".ipx-ui-card .ipx-checks{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));" +
      "gap:8px 16px;margin:0}" +
      ".ipx-ui-card .ipx-check{display:flex;align-items:center;gap:7px;font-size:13px;cursor:pointer;" +
      "padding:6px 9px;border:1px solid #e2eaf2;border-radius:4px;background:#fff}" +
      ".ipx-ui-card .ipx-actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px;align-items:center}" +
      ".ipx-ui-card .ipx-section .ipx-actions{margin-top:0}" +
      ".ipx-ui-card button{padding:7px 14px;border:1px solid #b9c7d6;border-radius:4px;" +
      "background:#fff;color:#2d3748;cursor:pointer;font-size:13px;font-weight:600;" +
      "transition:background .12s ease,border-color .12s ease}" +
      ".ipx-ui-card button:hover{background:#eef4fa;border-color:#9db3c9}" +
      ".ipx-ui-card button:disabled{opacity:.55;cursor:default}" +
      ".ipx-ui-card button.ipx-primary{background:#0568b6;border-color:#0568b6;color:#fff}" +
      ".ipx-ui-card button.ipx-primary:hover{background:#045a9e;border-color:#045a9e}" +
      ".ipx-ui-card button.ipx-danger{background:#fff;border-color:#d99a9a;color:#b02a2a}" +
      ".ipx-ui-card button.ipx-danger:hover{background:#fdf2f2;border-color:#c97d7d}" +
      ".ipx-ui-card .ipx-msg{min-height:18px;margin:10px 0 0;font-size:13px;color:#0568b6;" +
      "white-space:pre-wrap}" +
      ".ipx-ui-card .ipx-msg.ipx-ok{color:#1e7a3c}" +
      ".ipx-ui-card .ipx-msg.ipx-err{color:#b02a2a}" +
      ".ipx-ui-card .ipx-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));" +
      "gap:10px;margin:0}" +
      ".ipx-ui-card .ipx-tile{background:#fff;border:1px solid #e2eaf2;border-radius:5px;padding:9px 11px}" +
      ".ipx-ui-card .ipx-tile b{display:block;font-size:10px;text-transform:uppercase;" +
      "color:#7b8da3;letter-spacing:.05em;margin-bottom:2px}" +
      ".ipx-ui-card .ipx-tile span{font-size:14px;color:#263445;word-break:break-word}" +
      ".ipx-ui-card .ipx-inline{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0}" +
      ".ipx-ui-card .ipx-inline input,.ipx-ui-card .ipx-inline select{flex:1;min-width:170px;max-width:460px}" +
      ".ipx-ui-card .ipx-status-line{font-size:13px;margin:0;color:#3d4d61;padding:8px 10px;" +
      "background:#fff;border:1px solid #e2eaf2;border-radius:4px;word-break:break-word}" +
      ".ipx-ui-card .ipx-details{margin-top:12px;border:1px solid #e2eaf2;border-radius:6px;" +
      "background:#f8fafc;padding:0}" +
      ".ipx-ui-card summary{cursor:pointer;font-weight:600;color:#3d4d61;padding:10px 14px;" +
      "font-size:13px;border-radius:6px}" +
      ".ipx-ui-card summary:hover{background:#eef4fa}" +
      ".ipx-ui-card .ipx-details-body{padding:0 14px 14px}" +
      ".ipx-ui-card pre{background:#1e2733;color:#dbe7f3;padding:10px 12px;border-radius:4px;" +
      "max-height:230px;overflow:auto;font-size:12px;white-space:pre-wrap;margin:10px 0 0}" +
      "@media(max-width:640px){.ipx-ui-card .ipx-head{padding:14px 14px 10px}" +
      ".ipx-ui-card .ipx-body{padding:14px 14px 16px}.ipx-ui-card .ipx-grid{" +
      "grid-template-columns:1fr}.ipx-ui-card .ipx-checks{grid-template-columns:1fr}}";
    document.head.appendChild(s);
  }

  function escapeHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function setMsg(el, text, kind) {
    if (!el) return;
    el.textContent = text || "";
    el.className = "ipx-msg" + (kind ? " ipx-" + kind : "");
  }

  function withBusy(btn, promise) {
    if (btn) btn.disabled = true;
    return promise.then(function (v) {
      if (btn) btn.disabled = false;
      return v;
    }, function (e) {
      if (btn) btn.disabled = false;
      throw e;
    });
  }

  function formatBytes(n) {
    n = Number(n) || 0;
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
    if (n < 1073741824) return (n / 1048576).toFixed(2) + " MB";
    return (n / 1073741824).toFixed(2) + " GB";
  }

  function formatUptime(sec) {
    sec = Math.max(0, Math.floor(Number(sec) || 0));
    var d = Math.floor(sec / 86400);
    var h = Math.floor((sec % 86400) / 3600);
    var m = Math.floor((sec % 3600) / 60);
    var s = sec % 60;
    if (d > 0) return d + "d " + h + "h " + m + "m";
    if (h > 0) return h + "h " + m + "m " + s + "s";
    return m + "m " + s + "s";
  }

  function renderTiles(host, items) {
    host.innerHTML = "";
    items.forEach(function (it) {
      var tile = document.createElement("div");
      tile.className = "ipx-tile";
      var b = document.createElement("b");
      b.textContent = it[0];
      var span = document.createElement("span");
      span.textContent = it[1];
      tile.appendChild(b);
      tile.appendChild(span);
      host.appendChild(tile);
    });
  }

  /* ------------------------------------------------------------------ API */
  var api = (function () {
    var sock = null;
    var sockToken = null;
    var connecting = null;
    var seq = 0;
    var pending = {};

    function parseResponse(text) {
      var idx = text.indexOf("\n\n");
      var head = idx >= 0 ? text.slice(0, idx) : text;
      var body = idx >= 0 ? text.slice(idx + 2) : "";
      var lines = head.split(/\r?\n/);
      var m = /^HTTP\/1\.1\s+(\d+)/.exec(lines[0] || "");
      var status = m ? parseInt(m[1], 10) : 0;
      var id = null;
      for (var i = 1; i < lines.length; i++) {
        var hm = /^X-Request-ID:\s*(.+)$/i.exec(lines[i].trim());
        if (hm) id = hm[1].trim();
      }
      var payload = null;
      if (body && body.trim()) {
        try { payload = JSON.parse(body); } catch (e) { payload = body; }
      }
      return { status: status, payload: payload, id: id };
    }

    function dropSocket(ws, err) {
      if (sock === ws) {
        sock = null;
        sockToken = null;
        connecting = null;
      }
      Object.keys(pending).forEach(function (id) {
        var p = pending[id];
        if (!p || p.ws !== ws) return;
        delete pending[id];
        clearTimeout(p.timer);
        p.reject(err || new Error("API connection closed"));
      });
    }

    function connect() {
      var token = sessionStorage.getItem("token");
      if (!token) return Promise.reject(new Error("Log in to use these controls."));
      if (sock && sockToken !== token) {
        var old = sock;
        dropSocket(old, new Error("Session changed."));
        try { old.close(); } catch (e) {}
      }
      if (sock && sock.readyState === 1) return Promise.resolve(sock);
      if (connecting) return connecting;
      if (sock) {
        var stale = sock;
        sock = null; sockToken = null;
        try { stale.close(); } catch (e) {}
      }
      var proto = location.protocol === "https:" ? "wss://" : "ws://";
      var ws = new WebSocket(proto + location.hostname + ":7436/");
      sock = ws;
      sockToken = token;
      connecting = new Promise(function (resolve, reject) {
        var done = false;
        var timer = setTimeout(function () {
          if (done) return;
          done = true;
          dropSocket(ws, new Error("API connection timed out."));
          reject(new Error("API connection timed out."));
        }, 6000);
        ws.onopen = function () {
          if (done) return;
          done = true;
          clearTimeout(timer);
          resolve(ws);
        };
        ws.onerror = function () {
          if (done) return;
          done = true;
          clearTimeout(timer);
          dropSocket(ws, new Error("Cannot connect to the device API."));
          reject(new Error("Cannot connect to the device API."));
        };
        ws.onclose = function () {
          clearTimeout(timer);
          dropSocket(ws, new Error("API connection closed."));
          if (!done) { done = true; reject(new Error("API connection closed.")); }
        };
        ws.onmessage = function (ev) {
          var r = parseResponse(String(ev.data || ""));
          if (!r.id || !pending[r.id]) return;
          var p = pending[r.id];
          if (p.ws !== ws) return;
          delete pending[r.id];
          clearTimeout(p.timer);
          p.resolve(r);
        };
      });
      connecting.catch(function () {});
      return connecting;
    }

    function request(line, headers, body) {
      return connect().then(function (ws) {
        return new Promise(function (resolve, reject) {
          var id = "ipxtools-" + (++seq);
          var token = sessionStorage.getItem("token");
          var lines = ["HTTP/1.1"];
          if (token) lines.push("Authorization : Bearer " + token);
          lines.push("X-Request-ID: " + id);
          (headers || []).forEach(function (h) { lines.push(h); });
          var raw = line + " " + lines.join("\n") + "\n\n" +
            (body !== undefined ? JSON.stringify(body) : "");
          var timer = setTimeout(function () {
            if (pending[id]) {
              delete pending[id];
              reject(new Error("Request timed out."));
            }
          }, 15000);
          pending[id] = { resolve: resolve, reject: reject, timer: timer, ws: ws };
          try {
            ws.send(raw);
          } catch (e) {
            delete pending[id];
            clearTimeout(timer);
            reject(e);
          }
        });
      }).then(function (r) {
        if (r.status >= 200 && r.status < 300) return r.payload;
        var detail = r.payload && r.payload.message ? ": " + r.payload.message : "";
        throw new Error("Device returned HTTP " + r.status + detail);
      });
    }

    return {
      get: function (path) { return request("GET " + path); },
      post: function (path, body) {
        var headers = body !== undefined ? ["Content-Type: application/json"] : [];
        return request("POST " + path, headers, body);
      }
    };
  })();

  /* --------------------------------------------------------- page helper */
  function pageName() {
    var loc = (location.pathname + location.search + location.hash).toLowerCase();
    var m = /\/(status|network|hardware|services|admin|debug)(?:\/|$|\?|#)/.exec(loc);
    return m ? m[1] : "";
  }

  function mountCard(id, html) {
    if (document.getElementById(id)) return null;
    var page = document.querySelector("app-page");
    if (!page) return null;
    var card = document.createElement("div");
    card.id = id;
    card.className = "ipx-ui-card";
    card.innerHTML = html;
    page.appendChild(card);
    return card;
  }

  function addInterval(fn, ms, cardId) {
    var timer = setInterval(function () {
      if (!document.getElementById(cardId)) {
        clearInterval(timer);
        return;
      }
      if (document.visibilityState !== "hidden") fn();
    }, ms);
  }

  /* -------------------------------------------------- InformaCast (services) */
  function icFieldHtml(def) {
    return '<label class="ipx-field"><span>' + escapeHtml(def[1]) + '</span>' +
      '<input type="text" id="ix-ic-' + def[0] + '" autocomplete="off"></label>';
  }
  function icNumHtml(def) {
    return '<label class="ipx-field"><span>' + escapeHtml(def[1]) + '</span>' +
      '<input type="number" id="ix-ic-' + def[0] + '" min="' + def[2] +
      '" max="' + def[3] + '" step="1"></label>';
  }

  function buildInformacastCard() {
    if (pageName() !== "services") return;
    var html =
      '<div class="ipx-head"><div class="ipx-head-main">' +
      '<h2>InformaCast</h2>' +
      '<div class="ipx-sub">Server registration, service switches, and timing for this speaker.</div>' +
      '</div></div>' +
      '<div class="ipx-body">' +
      '<div class="ipx-section"><div class="ipx-section-title">Registration status</div>' +
      '<div id="ix-ic-status" class="ipx-status-line">Loading registration status...</div></div>' +
      '<div class="ipx-section"><div class="ipx-section-title">Service</div>' +
      '<div class="ipx-checks">';
    IC_BOOL.forEach(function (def) {
      html += '<label class="ipx-check"><input type="checkbox" id="ix-ic-' + def[0] + '">' +
        escapeHtml(def[1]) + '</label>';
    });
    html += '</div></div>' +
      '<div class="ipx-section"><div class="ipx-section-title">Server URLs</div>' +
      '<div class="ipx-grid">';
    IC_TEXT_MAIN.forEach(function (def) { html += icFieldHtml(def); });
    html += '</div></div>' +
      '<div class="ipx-section"><div class="ipx-section-title">Registration &amp; timing</div>' +
      '<div class="ipx-grid">';
    IC_NUM_MAIN.forEach(function (def) { html += icNumHtml(def); });
    html += '</div></div>' +
      '<details class="ipx-details"><summary>Advanced network, audio and output options</summary>' +
      '<div class="ipx-details-body"><div class="ipx-grid">';
    IC_ADV_TEXT.forEach(function (def) { html += icFieldHtml(def); });
    IC_ADV_NUM.forEach(function (def) { html += icNumHtml(def); });
    html += '</div></div></details>' +
      '<div class="ipx-actions">' +
      '<button type="button" class="ipx-primary" id="ix-ic-save">Save InformaCast</button>' +
      '<button type="button" id="ix-ic-reload">Reload settings</button>' +
      '<button type="button" id="ix-ic-refresh">Refresh registration</button>' +
      '</div><div id="ix-ic-msg" class="ipx-msg"></div></div>';
    var card = mountCard("ipx-informacast-card", html);
    if (!card) return;

    var icData = null;
    var msgEl = card.querySelector("#ix-ic-msg");
    var statusEl = card.querySelector("#ix-ic-status");
    var allText = IC_TEXT_MAIN.concat(IC_ADV_TEXT);
    var allNum = IC_NUM_MAIN.concat(IC_ADV_NUM);

    function fillForm(data) {
      IC_BOOL.forEach(function (def) {
        var el = card.querySelector("#ix-ic-" + def[0]);
        if (el) el.checked = !!data[def[0]];
      });
      allText.forEach(function (def) {
        var el = card.querySelector("#ix-ic-" + def[0]);
        if (el) el.value = data[def[0]] != null ? String(data[def[0]]) : "";
      });
      allNum.forEach(function (def) {
        var el = card.querySelector("#ix-ic-" + def[0]);
        if (el) el.value = data[def[0]] != null ? String(data[def[0]]) : "0";
      });
    }

    function readForm(base) {
      var out = JSON.parse(JSON.stringify(base || {}));
      IC_BOOL.forEach(function (def) {
        var el = card.querySelector("#ix-ic-" + def[0]);
        if (el) out[def[0]] = !!el.checked;
      });
      allText.forEach(function (def) {
        var el = card.querySelector("#ix-ic-" + def[0]);
        if (el) out[def[0]] = el.value.trim();
      });
      allNum.forEach(function (def) {
        var el = card.querySelector("#ix-ic-" + def[0]);
        if (!el) return;
        var n = Number(el.value);
        if (!isFinite(n)) n = def[2];
        if (n < def[2]) n = def[2];
        if (n > def[3]) n = def[3];
        el.value = String(n);
        out[def[0]] = n;
      });
      return out;
    }

    function refreshRegistration() {
      if (!sessionStorage.getItem("token")) {
        statusEl.textContent = "Registration status: log in to view device data.";
        return;
      }
      api.get("/data/serviceregistration").then(function (data) {
        var list = (data && data.ServiceRegistrations) || [];
        var entry = null;
        for (var i = 0; i < list.length; i++) {
          if (String(list[i].Service || "").toLowerCase().indexOf("informacast") >= 0) {
            entry = list[i];
            break;
          }
        }
        if (!entry) {
          statusEl.textContent = "Registration status: not registered. " +
            "Set a server URL and Save, or check that InformaCast is enabled.";
          return;
        }
        var parts = ["InformaCast status: " + (entry.Status || "Registered")];
        if (entry.IPAddress) parts.push("server " + entry.IPAddress);
        if (entry.LastRegistrationDateTime) parts.push("last " + entry.LastRegistrationDateTime);
        statusEl.textContent = parts.join(" | ");
      }).catch(function () {
        statusEl.textContent = "Registration status is not available.";
      });
    }

    function load() {
      if (!sessionStorage.getItem("token")) {
        setMsg(msgEl, "Log in to load InformaCast settings.", "err");
        return;
      }
      setMsg(msgEl, "Loading InformaCast settings...");
      withBusy(card.querySelector("#ix-ic-reload"), api.get("/config/informacast").then(function (data) {
        icData = data || {};
        fillForm(icData);
        setMsg(msgEl, "InformaCast settings loaded.", "ok");
        refreshRegistration();
      })).catch(function (e) {
        setMsg(msgEl, "Could not load InformaCast settings: " + e.message, "err");
      });
    }

    card.querySelector("#ix-ic-save").addEventListener("click", function () {
      var btn = this;
      setMsg(msgEl, "Saving InformaCast settings...");
      withBusy(btn, api.post("/config/informacast", readForm(icData)).then(function () {
        return api.post("/command/save");
      }).then(function () {
        icData = readForm(icData);
        setMsg(msgEl, "InformaCast settings saved.", "ok");
        refreshRegistration();
      })).catch(function (e) {
        setMsg(msgEl, "Save failed: " + e.message, "err");
      });
    });
    card.querySelector("#ix-ic-reload").addEventListener("click", load);
    card.querySelector("#ix-ic-refresh").addEventListener("click", refreshRegistration);

    load();
    addInterval(refreshRegistration, 15000, "ipx-informacast-card");
  }

  /* ------------------------------------------------------ Overview (status) */
  function buildStatusCard() {
    if (pageName() !== "status") return;
    var html =
      '<div class="ipx-head"><div class="ipx-head-main">' +
      '<h2>Device Overview &amp; Quick Controls</h2>' +
      '<div class="ipx-sub">Live summary from the device API and quick service tests.</div>' +
      '</div></div>' +
      '<div class="ipx-body">' +
      '<div class="ipx-section"><div class="ipx-section-title">Device status</div>' +
      '<div class="ipx-tiles" id="ix-st-tiles"><div class="ipx-tile"><b>Status</b>' +
      '<span>Loading device data...</span></div></div></div>' +
      '<div class="ipx-section"><div class="ipx-section-title">Display banner</div>' +
      '<div class="ipx-inline">' +
      '<input type="text" id="ix-st-banner-text" value="AtlasIED IPX test banner" ' +
      'aria-label="Banner text" placeholder="Text for scrolling banner test">' +
      '<button type="button" id="ix-st-banner">Scroll test banner</button>' +
      '</div></div>' +
      '<div class="ipx-section"><div class="ipx-section-title">Service tests</div>' +
      '<div class="ipx-actions">' +
      '<button type="button" id="ix-st-audio">Play test audio</button>' +
      '<button type="button" id="ix-st-display">Test display</button>' +
      '</div></div>' +
      '<div class="ipx-section"><div class="ipx-section-title">Device actions</div>' +
      '<div class="ipx-actions">' +
      '<button type="button" id="ix-st-save">Save configuration</button>' +
      '<button type="button" id="ix-st-reboot" class="ipx-danger">Reboot device</button>' +
      '<button type="button" id="ix-st-refresh">Refresh</button>' +
      '</div></div><div id="ix-st-msg" class="ipx-msg"></div></div>';
    var card = mountCard("ipx-status-card", html);
    if (!card) return;
    var tiles = card.querySelector("#ix-st-tiles");
    var msgEl = card.querySelector("#ix-st-msg");

    function refresh() {
      if (!sessionStorage.getItem("token")) {
        renderTiles(tiles, [["Status", "Log in to view device data"]]);
        return;
      }
      setMsg(msgEl, "Refreshing device data...");
      Promise.all([
        api.get("/config/deviceinfo"),
        api.get("/config/networkinfo"),
        fetch("/cgi-bin/ipx-tools?action=health", { cache: "no-store" })
          .then(function (r) { return r.json(); })
          .catch(function () { return { ok: false }; })
      ]).then(function (res) {
        var dev = res[0] || {};
        var net = res[1] || {};
        var h = res[2] || {};
        var eth = (h.interfaces && h.interfaces.eth0) || {};
        var mem = h.mem_total_kb ? formatBytes((h.mem_total_kb - h.mem_available_kb) * 1024) +
          " used / " + formatBytes(h.mem_total_kb * 1024) : "N/A";
        renderTiles(tiles, [
          ["Model", dev.Model || "Unknown"],
          ["Firmware", (dev.FirmwareVersion || dev.ApplicationVersion || "Unknown") +
            (dev.BuildNumber ? " (build " + dev.BuildNumber + ")" : "")],
          ["IP address", net.IPv4Address || "Unknown"],
          ["MAC address", dev.MACAddress || "Unknown"],
          ["Uptime", h.uptime != null ? formatUptime(h.uptime) : (dev.UpTime || "N/A")],
          ["System load", h.load || "N/A"],
          ["Memory", mem],
          ["eth0 traffic", eth.rx_bytes != null ?
            "RX " + formatBytes(eth.rx_bytes) + " / TX " + formatBytes(eth.tx_bytes) : "N/A"]
        ]);
        setMsg(msgEl, "Device data refreshed.", "ok");
      }).catch(function (e) {
        renderTiles(tiles, [["Status", "Device data unavailable: " + e.message]]);
        setMsg(msgEl, e.message, "err");
      });
    }

    function action(btn, label, promise, okText) {
      setMsg(msgEl, label + "...");
      withBusy(btn, promise).then(function () {
        setMsg(msgEl, okText || (label + " sent."), "ok");
      }).catch(function (e) {
        setMsg(msgEl, label + " failed: " + e.message, "err");
      });
    }

    card.querySelector("#ix-st-banner").addEventListener("click", function () {
      var text = card.querySelector("#ix-st-banner-text").value.trim();
      if (!text) {
        setMsg(msgEl, "Enter banner text.", "err");
        return;
      }
      action(this, "Scroll banner test", api.post("/test/scrollBanner", {
        Method: "RepetitionScrollText", direction: 1, text: text, category: "",
        limit: 1, scrollSpeed: 5, fgColor: "0xFFFFFF", bgColor: "0x000000"
      }), "Scroll banner test sent.");
    });
    card.querySelector("#ix-st-audio").addEventListener("click", function () {
      action(this, "Test audio", api.post("/test/audio"), "Test audio started.");
    });
    card.querySelector("#ix-st-display").addEventListener("click", function () {
      action(this, "Test display", api.post("/test/display"), "Test display started.");
    });
    card.querySelector("#ix-st-save").addEventListener("click", function () {
      action(this, "Save configuration", api.post("/command/save"), "Configuration saved.");
    });
    card.querySelector("#ix-st-reboot").addEventListener("click", function () {
      if (!window.confirm("Reboot the IPX device now?")) return;
      action(this, "Reboot", api.post("/command/reboot"), "Reboot command sent.");
    });
    card.querySelector("#ix-st-refresh").addEventListener("click", refresh);

    refresh();
    addInterval(refresh, 15000, "ipx-status-card");
  }

  /* ------------------------------------------------ Model & tests (hardware) */
  function buildHardwareCard() {
    if (pageName() !== "hardware") return;
    var opts = "";
    MODELS.forEach(function (m) {
      opts += '<option value="' + escapeHtml(m.value) + '">' + escapeHtml(m.label) + '</option>';
    });
    var html =
      '<div class="ipx-head"><div class="ipx-head-main">' +
      '<h2>Model &amp; Hardware Diagnostics</h2>' +
      '<div class="ipx-sub">Change the device model used for display and audio behavior, ' +
      'or run the built-in hardware tests.</div></div></div>' +
      '<div class="ipx-body">' +
      '<div class="ipx-section"><div class="ipx-section-title">Current device</div>' +
      '<div id="ix-hw-info" class="ipx-status-line">Loading device information...</div></div>' +
      '<div class="ipx-section"><div class="ipx-section-title">Device model</div>' +
      '<div class="ipx-inline">' +
      '<label for="ix-hw-model" style="font-weight:600">Model</label>' +
      '<select id="ix-hw-model">' + opts + '</select>' +
      '<button type="button" class="ipx-primary" id="ix-hw-apply">Apply model</button>' +
      '</div></div>' +
      '<div class="ipx-section"><div class="ipx-section-title">Hardware tests</div>' +
      '<div class="ipx-actions">' +
      '<button type="button" data-hw-test="/test/audio">Test audio</button>' +
      '<button type="button" data-hw-test="/test/display">Test display</button>' +
      '<button type="button" data-hw-test="/test/microphone">Test microphone</button>' +
      '<button type="button" data-hw-test="/test/relay">Test relay</button>' +
      '<button type="button" data-hw-test="/test/sensor/1">Test sensor 1</button>' +
      '<button type="button" data-hw-test="/test/sensor/2">Test sensor 2</button>' +
      '</div></div><div id="ix-hw-msg" class="ipx-msg"></div></div>';
    var card = mountCard("ipx-hardware-card", html);
    if (!card) return;
    var infoEl = card.querySelector("#ix-hw-info");
    var msgEl = card.querySelector("#ix-hw-msg");
    var selectEl = card.querySelector("#ix-hw-model");
    var current = null;

    function refresh() {
      if (!sessionStorage.getItem("token")) {
        infoEl.textContent = "Log in to view device information.";
        return;
      }
      api.get("/config/deviceinfo").then(function (dev) {
        current = dev || {};
        var parts = [
          "Current model: " + (current.Model || "Unknown"),
          "Speaker: " + (current.SpeakerType || "Unknown"),
          "Microphone: " + (current.Microphone || "Unknown"),
          "Strobe: " + (current.StrobeType || "Unknown")
        ];
        if (current.ProductSerial) parts.push("Serial: " + current.ProductSerial);
        infoEl.textContent = parts.join(" | ");
        var found = false;
        for (var i = 0; i < selectEl.options.length; i++) {
          if (selectEl.options[i].value === current.Model) { found = true; break; }
        }
        if (!found && current.Model) {
          var op = document.createElement("option");
          op.value = current.Model;
          op.textContent = current.Model + " (current)";
          selectEl.insertBefore(op, selectEl.firstChild);
        }
        selectEl.value = current.Model || (MODELS[0] && MODELS[0].value);
      }).catch(function (e) {
        infoEl.textContent = "Could not load device info: " + e.message;
      });
    }

    card.querySelector("#ix-hw-apply").addEventListener("click", function () {
      var btn = this;
      var model = selectEl.value;
      if (!model) {
        setMsg(msgEl, "Select a model.", "err");
        return;
      }
      var logLevel = current && current.LogLevel != null ? current.LogLevel : 3;
      setMsg(msgEl, "Applying model " + model + "...");
      withBusy(btn, api.post("/config/deviceinfo", {
        Model: model, LogLevel: logLevel
      }).then(function () {
        return api.post("/command/save");
      }).then(function () {
        setMsg(msgEl, "Model changed to " + model + " and saved.", "ok");
        return refresh();
      })).catch(function (e) {
        setMsg(msgEl, "Model change failed: " + e.message, "err");
      });
    });

    Array.prototype.forEach.call(card.querySelectorAll("[data-hw-test]"), function (btn) {
      btn.addEventListener("click", function () {
        var path = btn.getAttribute("data-hw-test");
        var label = btn.textContent;
        setMsg(msgEl, label + "...");
        withBusy(btn, api.post(path)).then(function () {
          setMsg(msgEl, label + " request sent.", "ok");
        }).catch(function (e) {
          setMsg(msgEl, label + " failed: " + e.message, "err");
        });
      });
    });

    refresh();
  }

  /* ----------------------------------------------- Network tools (network) */
  function buildNetworkCard() {
    if (pageName() !== "network") return;
    var html =
      '<div class="ipx-head"><div class="ipx-head-main">' +
      '<h2>Network Tools</h2>' +
      '<div class="ipx-sub">Interface counters and connectivity checks from the device shell.</div>' +
      '</div></div>' +
      '<div class="ipx-body">' +
      '<div class="ipx-section"><div class="ipx-section-title">Interface status</div>' +
      '<div class="ipx-tiles" id="ix-net-tiles"><div class="ipx-tile"><b>Network</b>' +
      '<span>Loading network data...</span></div></div></div>' +
      '<div class="ipx-section"><div class="ipx-section-title">Connectivity tools</div>' +
      '<div class="ipx-inline">' +
      '<input type="text" id="ix-net-host" value="10.0.2.2" ' +
      'placeholder="Host name or IP address" aria-label="Host name or IP address">' +
      '<button type="button" class="ipx-primary" id="ix-net-ping">Ping</button>' +
      '<button type="button" id="ix-net-dns">DNS lookup</button>' +
      '<button type="button" id="ix-net-refresh">Refresh</button>' +
      '</div>' +
      '<pre id="ix-net-output" style="display:none"></pre></div>' +
      '<div id="ix-net-msg" class="ipx-msg"></div></div>';
    var card = mountCard("ipx-network-tools-card", html);
    if (!card) return;
    var tiles = card.querySelector("#ix-net-tiles");
    var msgEl = card.querySelector("#ix-net-msg");
    var outEl = card.querySelector("#ix-net-output");
    var hostEl = card.querySelector("#ix-net-host");

    function refresh() {
      if (!sessionStorage.getItem("token")) {
        renderTiles(tiles, [["Network", "Log in to view network data"]]);
        return;
      }
      Promise.all([
        api.get("/config/networkinfo"),
        fetch("/cgi-bin/ipx-tools?action=health", { cache: "no-store" })
          .then(function (r) { return r.json(); })
      ]).then(function (res) {
        var net = res[0] || {};
        var h = res[1] || {};
        var eth = (h.interfaces && h.interfaces.eth0) || {};
        var items = [
          ["Hostname", net.Hostname || "(none)"],
          ["IP / mask", (net.IPv4Address || "?") + " / " + (net.IPv4SubnetMask || "?")],
          ["Gateway / DNS", (net.IPv4DefaultGateway || "?") + " / " +
            (net.IPv4DNSServer1 || "?")],
          ["eth0 RX", eth.rx_bytes != null ? formatBytes(eth.rx_bytes) +
            " (" + eth.rx_packets + " pkts)" : "N/A"],
          ["eth0 TX", eth.tx_bytes != null ? formatBytes(eth.tx_bytes) +
            " (" + eth.tx_packets + " pkts)" : "N/A"]
        ];
        if (h.interfaces && h.interfaces.wlan0) {
          items.push(["wlan0 RX/TX", formatBytes(h.interfaces.wlan0.rx_bytes) +
            " / " + formatBytes(h.interfaces.wlan0.tx_bytes)]);
        }
        renderTiles(tiles, items);
        setMsg(msgEl, "Network data refreshed.", "ok");
      }).catch(function (e) {
        renderTiles(tiles, [["Network", "Network data unavailable"]]);
        setMsg(msgEl, e.message, "err");
      });
    }

    function runTool(btn, action, label) {
      var host = hostEl.value.trim();
      if (!host) {
        setMsg(msgEl, "Enter a host name or IP address.", "err");
        return;
      }
      setMsg(msgEl, label + " " + host + "...");
      withBusy(btn, fetch("/cgi-bin/ipx-tools?action=" + action +
        "&host=" + encodeURIComponent(host), { cache: "no-store" })
        .then(function (r) { return r.json(); })).then(function (data) {
        if (!data || !data.ok) {
          setMsg(msgEl, (data && data.message) || "Tool failed.", "err");
          return;
        }
        outEl.style.display = "block";
        outEl.textContent = "$ " + label.toLowerCase() + " " + host + "\n" +
          ((data.lines || []).join("\n") || "(no output)");
        setMsg(msgEl, data.success ? label + " completed: " + host + " responded." :
          label + " completed: no response from " + host + ".", data.success ? "ok" : "err");
      }).catch(function (e) {
        setMsg(msgEl, label + " failed: " + e.message, "err");
      });
    }

    card.querySelector("#ix-net-ping").addEventListener("click", function () {
      runTool(this, "ping", "Ping");
    });
    card.querySelector("#ix-net-dns").addEventListener("click", function () {
      runTool(this, "dns", "DNS lookup");
    });
    card.querySelector("#ix-net-refresh").addEventListener("click", refresh);
    refresh();
  }

  /* ------------------------------------------------ Maintenance (admin) */
  function buildAdminCard() {
    if (pageName() !== "admin") return;
    var html =
      '<div class="ipx-head"><div class="ipx-head-main">' +
      '<h2>Configuration Backup &amp; Maintenance</h2>' +
      '<div class="ipx-sub">Export the complete device configuration or save and ' +
      'restart the device from one place.</div></div></div>' +
      '<div class="ipx-body">' +
      '<div class="ipx-section"><div class="ipx-section-title">Backup &amp; summary</div>' +
      '<div class="ipx-actions">' +
      '<button type="button" class="ipx-primary" id="ix-adm-backup">Download config backup</button>' +
      '<button type="button" id="ix-adm-summary">Show config summary</button>' +
      '</div>' +
      '<div id="ix-adm-summary-text" class="ipx-status-line" style="margin-top:10px"></div></div>' +
      '<div class="ipx-section"><div class="ipx-section-title">Device actions</div>' +
      '<div class="ipx-actions">' +
      '<button type="button" id="ix-adm-save">Save configuration</button>' +
      '<button type="button" id="ix-adm-reboot" class="ipx-danger">Reboot device</button>' +
      '</div></div>' +
      '<div id="ix-adm-msg" class="ipx-msg"></div></div>';
    var card = mountCard("ipx-admin-tools-card", html);
    if (!card) return;
    var msgEl = card.querySelector("#ix-adm-msg");
    var sumEl = card.querySelector("#ix-adm-summary-text");

    function timestamp() {
      var d = new Date();
      function p(n) { return n < 10 ? "0" + n : "" + n; }
      return d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + "-" +
        p(d.getHours()) + p(d.getMinutes()) + p(d.getSeconds());
    }

    function loadConfig() {
      if (!sessionStorage.getItem("token")) {
        return Promise.reject(new Error("Log in to use these controls."));
      }
      return api.get("/config");
    }

    card.querySelector("#ix-adm-backup").addEventListener("click", function () {
      var btn = this;
      setMsg(msgEl, "Preparing configuration backup...");
      withBusy(btn, loadConfig()).then(function (cfg) {
        var text = JSON.stringify(cfg, null, 2);
        var blob = new Blob([text], { type: "application/json" });
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.href = url;
        a.download = "ipx-config-" + timestamp() + ".json";
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
        sumEl.textContent = "Backup size: " + formatBytes(blob.size) + " (" +
          Object.keys(cfg || {}).length + " sections)";
        setMsg(msgEl, "Configuration backup downloaded.", "ok");
      }).catch(function (e) {
        setMsg(msgEl, "Backup failed: " + e.message, "err");
      });
    });

    card.querySelector("#ix-adm-summary").addEventListener("click", function () {
      var btn = this;
      setMsg(msgEl, "Reading configuration...");
      withBusy(btn, loadConfig()).then(function (cfg) {
        var ic = cfg.informacast || {};
        var urls = ["InformacaststaticserverURL", "Informacaststaticserver2URL",
          "Informacaststaticserver3URL", "Informacaststaticserver4URL",
          "Informacaststaticserver5URL"].filter(function (k) { return !!ic[k]; }).length;
        var model = (cfg.deviceinfo && cfg.deviceinfo.Model) || "Unknown";
        sumEl.textContent = "Model: " + model + " | InformaCast " +
          (ic.Enable ? "enabled" : "disabled") + " | Server URLs set: " + urls +
          " | Config size: " + formatBytes(JSON.stringify(cfg).length);
        setMsg(msgEl, "Configuration summary loaded.", "ok");
      }).catch(function (e) {
        setMsg(msgEl, "Could not read configuration: " + e.message, "err");
      });
    });

    card.querySelector("#ix-adm-save").addEventListener("click", function () {
      var btn = this;
      setMsg(msgEl, "Saving configuration...");
      withBusy(btn, api.post("/command/save")).then(function () {
        setMsg(msgEl, "Configuration saved.", "ok");
      }).catch(function (e) {
        setMsg(msgEl, "Save failed: " + e.message, "err");
      });
    });

    card.querySelector("#ix-adm-reboot").addEventListener("click", function () {
      var btn = this;
      if (!window.confirm("Reboot the IPX device now?")) return;
      setMsg(msgEl, "Sending reboot command...");
      withBusy(btn, api.post("/command/reboot")).then(function () {
        setMsg(msgEl, "Reboot command sent. The device will disconnect.", "ok");
      }).catch(function (e) {
        setMsg(msgEl, "Reboot failed: " + e.message, "err");
      });
    });
  }

  /* ------------------------------------------------------------- schedule */
  var pending = false;
  function ensureCards() {
    addStyle();
    var page = pageName();
    if (!page) return;
    if (page === "services") buildInformacastCard();
    else if (page === "status") buildStatusCard();
    else if (page === "hardware") buildHardwareCard();
    else if (page === "network") buildNetworkCard();
    else if (page === "admin") buildAdminCard();
  }
  function schedule() {
    if (pending) return;
    pending = true;
    setTimeout(function () {
      pending = false;
      ensureCards();
    }, 250);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", schedule);
  } else {
    schedule();
  }
  new MutationObserver(schedule).observe(document.documentElement, {
    childList: true, subtree: true
  });
  window.addEventListener("popstate", schedule);
  window.addEventListener("hashchange", schedule);
})();
