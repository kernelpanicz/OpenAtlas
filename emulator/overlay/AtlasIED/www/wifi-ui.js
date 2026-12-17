/* Wi-Fi setup card for the actual IPX web UI Network page. */
(function () {
  if (window.__ipxWifiUi) return;
  window.__ipxWifiUi = true;
  var CARD_ID = "ipx-wifi-card";

  function api(action, options) {
    return fetch("/cgi-bin/wifi?action=" + action, options).then(function (r) {
      return r.json();
    });
  }

  function addStyle() {
    if (document.getElementById("ipx-wifi-style")) return;
    var s = document.createElement("style");
    s.id = "ipx-wifi-style";
    s.textContent =
      "#" + CARD_ID + "{grid-column:1/-1;width:100%;box-sizing:border-box;" +
      "margin:0 0 16px 0;padding:14px 18px;background:#fff;" +
      "border:1px solid #d0d0d0;border-radius:4px;" +
      "font-family:'Open Sans',Arial,sans-serif;color:#333}" +
      "#" + CARD_ID + " h2{margin:0 0 8px 0;font-size:20px;font-weight:700}" +
      "#" + CARD_ID + " .ipx-row{display:flex;flex-wrap:wrap;gap:8px;" +
      "align-items:center;margin:6px 0}" +
      "#" + CARD_ID + " label{min-width:90px;font-size:14px}" +
      "#" + CARD_ID + " input{flex:1;min-width:160px;padding:5px 8px;" +
      "border:1px solid #bbb;border-radius:3px;font-size:14px}" +
      "#" + CARD_ID + " button{padding:5px 12px;border:1px solid #999;" +
      "border-radius:3px;background:#f2f2f2;cursor:pointer;font-size:14px}" +
      "#" + CARD_ID + " button.ipx-primary{background:#0a6ebd;color:#fff;" +
      "border-color:#0a6ebd}" +
      "#" + CARD_ID + " #ipx-wifi-msg{margin:6px 0;font-size:14px;color:#0a6ebd}" +
      "#" + CARD_ID + " #ipx-wifi-status{font-size:14px;margin:4px 0}" +
      "#" + CARD_ID + " #ipx-wifi-list{display:flex;flex-wrap:wrap;gap:6px;" +
      "margin-top:6px}";
    document.head.appendChild(s);
  }

  function makeCard() {
    addStyle();
    var card = document.createElement("div");
    card.id = CARD_ID;
    card.innerHTML =
      '<h2>Wi-Fi Setup</h2>' +
      '<div id="ipx-wifi-status">Checking Wi-Fi...</div>' +
      '<div class="ipx-row"><label for="ipx-wifi-ssid">Network name</label>' +
      '<input id="ipx-wifi-ssid" type="text" autocomplete="off" placeholder="Wi-Fi SSID"></div>' +
      '<div class="ipx-row"><label for="ipx-wifi-pass">Password</label>' +
      '<input id="ipx-wifi-pass" type="password" autocomplete="off" placeholder="Wi-Fi password"></div>' +
      '<div class="ipx-row"><label for="ipx-wifi-country">Country</label>' +
      '<input id="ipx-wifi-country" type="text" maxlength="2" value="US" style="max-width:70px;min-width:70px"></div>' +
      '<div class="ipx-row"><button id="ipx-wifi-save" class="ipx-primary" type="button">Save &amp; Connect</button>' +
      '<button id="ipx-wifi-scan" type="button">Scan networks</button>' +
      '<button id="ipx-wifi-refresh" type="button">Refresh status</button></div>' +
      '<div id="ipx-wifi-msg"></div><div id="ipx-wifi-list"></div>';
    var ssidEl = card.querySelector("#ipx-wifi-ssid");
    var passEl = card.querySelector("#ipx-wifi-pass");
    var countryEl = card.querySelector("#ipx-wifi-country");
    var statusEl = card.querySelector("#ipx-wifi-status");
    var msgEl = card.querySelector("#ipx-wifi-msg");
    var listEl = card.querySelector("#ipx-wifi-list");

    function refreshStatus() {
      api("status").then(function (d) {
        if (!d || !d.ok) {
          statusEl.textContent = "Wi-Fi status is not available.";
          return;
        }
        if (!d.pi) {
          statusEl.textContent = "Wi-Fi is only available on the Pi image.";
        } else if (d.state === "COMPLETED") {
          statusEl.textContent = "Connected to " + (d.ssid || "(hidden network)") +
            (d.ip ? " at " + d.ip : "") + ".";
        } else if (d.configured) {
          statusEl.textContent = "Saved network: " + d.ssid +
            " (state: " + (d.state || "starting") + ").";
        } else {
          statusEl.textContent = "No Wi-Fi network saved.";
        }
        if (d.ssid && !ssidEl.value) ssidEl.value = d.ssid;
      }).catch(function () {
        statusEl.textContent = "Wi-Fi status is not available.";
      });
    }

    card.querySelector("#ipx-wifi-save").addEventListener("click", function () {
      var ssid = ssidEl.value.trim();
      if (!ssid) {
        msgEl.textContent = "Enter the Wi-Fi network name.";
        return;
      }
      msgEl.textContent = "Saving...";
      var body = new URLSearchParams();
      body.set("ssid", ssid);
      body.set("password", passEl.value);
      body.set("country", (countryEl.value || "US").toUpperCase());
      api("save", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: body.toString()
      }).then(function (d) {
        msgEl.textContent = (d && d.message) || "Saved.";
        setTimeout(refreshStatus, 4000);
      }).catch(function () {
        msgEl.textContent = "Save failed.";
      });
    });

    card.querySelector("#ipx-wifi-scan").addEventListener("click", function () {
      msgEl.textContent = "Scanning...";
      listEl.innerHTML = "";
      api("scan").then(function (d) {
        msgEl.textContent = "";
        var nets = (d && d.networks) || [];
        if (!nets.length) {
          msgEl.textContent = "No Wi-Fi networks found.";
          return;
        }
        var seen = {};
        nets.forEach(function (n) {
          if (!n.ssid || seen[n.ssid]) return;
          seen[n.ssid] = true;
          var b = document.createElement("button");
          b.type = "button";
          b.textContent = n.ssid + (n.signal ? " (" + n.signal + " dBm)" : "");
          b.addEventListener("click", function () {
            ssidEl.value = n.ssid;
            passEl.focus();
          });
          listEl.appendChild(b);
        });
      }).catch(function () {
        msgEl.textContent = "Scan failed.";
      });
    });

    card.querySelector("#ipx-wifi-refresh").addEventListener("click", refreshStatus);
    refreshStatus();
    return card;
  }

  function isNetworkPage() {
    return /\/network(\/|$|\?|#)/.test(location.pathname + location.search + location.hash);
  }

  function ensureCard() {
    v = document.getElementById(CARD_ID);
    if (!isNetworkPage()) return;
    if (v) return;
    var page = document.querySelector("app-page");
    if (!page) return;
    var card = makeCard();
    page.insertBefore(card, page.firstChild);
    var statusTimer = setInterval(function () {
      if (!document.getElementById(CARD_ID)) {
        clearInterval(statusTimer);
        return;
      }
      var btn = document.querySelector("#ipx-wifi-refresh");
      if (btn && document.visibilityState === "visible") btn.click();
    }, 10000);
  }
  var v;

  var pending = false;
  function schedule() {
    if (pending) return;
    pending = true;
    setTimeout(function () {
      pending = false;
      ensureCard();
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
