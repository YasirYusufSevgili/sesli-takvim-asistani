"""Sıfır dış bağımlılıklı Türkçe Akıllı Takvim Web Arayüzü ve JSON API sunucusu."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from app.cli import AppContext
from app.config import AppConfig

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#1e3a8a"/>
      <stop offset="100%" stop-color="#0b1020"/>
    </linearGradient>
  </defs>
  <rect width="128" height="128" rx="28" fill="url(#bg)"/>
  <rect x="24" y="28" width="80" height="74" rx="14" fill="#141b33" stroke="#4f8cff" stroke-width="4"/>
  <rect x="24" y="28" width="80" height="22" rx="10" fill="#4f8cff"/>
  <circle cx="44" cy="24" r="5" fill="#edf2ff"/>
  <circle cx="84" cy="24" r="5" fill="#edf2ff"/>
  <rect x="57" y="58" width="14" height="24" rx="7" fill="#22c55e"/>
  <path d="M47 72a17 17 0 0 0 34 0" fill="none" stroke="#edf2ff" stroke-width="4" stroke-linecap="round"/>
  <line x1="64" y1="89" x2="64" y2="96" stroke="#edf2ff" stroke-width="4" stroke-linecap="round"/>
</svg>
"""

PWA_MANIFEST = {
    "name": "Sesli Takvim Asistanı",
    "short_name": "Sesli Takvim",
    "start_url": "/",
    "display": "standalone",
    "background_color": "#0b1020",
    "theme_color": "#0b1020",
    "icons": [
        {
            "src": "/icon.svg",
            "sizes": "any",
            "type": "image/svg+xml",
            "purpose": "any",
        }
    ],
}

HTML_PAGE = """<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="theme-color" content="#0b1020" />
  <link rel="manifest" href="/manifest.json" />
  <link rel="icon" type="image/svg+xml" href="/icon.svg" />
  <title>Türkçe Akıllı Takvim ve Sesli Asistan</title>
  <style>
    :root {
      --bg: #0b1020;
      --card: #141b33;
      --card-2: #1a2342;
      --border: #2a355c;
      --text: #edf2ff;
      --muted: #98a4c7;
      --accent: #4f8cff;
      --accent-2: #22c55e;
      --warn: #f59e0b;
      --danger: #ef4444;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: radial-gradient(circle at top right, #162146, var(--bg) 55%);
      color: var(--text);
      min-height: 100vh;
    }
    .container { max-width: 1120px; margin: 0 auto; padding: 24px 16px 48px; }
    header {
      display: flex; flex-wrap: wrap; gap: 12px; justify-content: space-between; align-items: center;
      margin-bottom: 20px; padding-bottom: 16px; border-bottom: 1px solid var(--border);
    }
    h1 { margin: 0; font-size: 1.5rem; letter-spacing: -0.02em; }
    .clock-pill {
      background: var(--card-2); border: 1px solid var(--border); border-radius: 999px;
      padding: 8px 14px; font-size: 0.9rem; display: flex; gap: 10px; align-items: center;
    }
    .badge {
      font-size: 0.75rem; padding: 2px 8px; border-radius: 999px; font-weight: 600;
    }
    .badge-live { background: rgba(34, 197, 94, 0.2); color: #86efac; }
    .badge-sim { background: rgba(245, 158, 11, 0.2); color: #fde68a; }
    .badge-wait { background: rgba(79, 140, 255, 0.2); color: #bfdbfe; }
    .badge-done { background: rgba(34, 197, 94, 0.2); color: #86efac; }
    .grid { display: grid; grid-template-columns: 1.35fr 1fr; gap: 16px; }
    @media (max-width: 860px) { .grid { grid-template-columns: 1fr; } }
    .card {
      background: var(--card); border: 1px solid var(--border); border-radius: 14px;
      padding: 18px; margin-bottom: 16px;
    }
    .card h2 { margin: 0 0 12px; font-size: 1.05rem; color: #dbe5ff; }
    .cmd-row { display: flex; gap: 8px; flex-wrap: wrap; }
    input[type="text"], input[type="time"], input[type="number"], input[type="datetime-local"] {
      background: #0d1429; color: var(--text); border: 1px solid var(--border);
      border-radius: 10px; padding: 10px 12px; font-size: 0.95rem;
    }
    input[type="text"] { flex: 1; min-width: 220px; }
    button {
      background: var(--accent); color: white; border: none; border-radius: 10px;
      padding: 10px 14px; font-size: 0.9rem; font-weight: 600; cursor: pointer;
    }
    button:hover { filter: brightness(1.08); }
    button.secondary { background: var(--card-2); border: 1px solid var(--border); color: var(--text); }
    button.success { background: var(--accent-2); color: #052e16; }
    button.danger { background: rgba(239, 68, 68, 0.18); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.35); }
    .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
    .chip {
      background: var(--card-2); border: 1px solid var(--border); color: var(--muted);
      border-radius: 999px; padding: 6px 11px; font-size: 0.8rem; cursor: pointer;
    }
    .chip:hover { color: var(--text); border-color: var(--accent); }
    .reply-box {
      margin-top: 12px; padding: 12px 14px; border-radius: 10px;
      background: #0f1730; border-left: 3px solid var(--accent); font-size: 0.95rem; line-height: 1.45;
    }
    .predict-box {
      margin-top: 10px; padding: 10px 12px; border-radius: 10px;
      background: #0d152b; border: 1px dashed var(--border); font-size: 0.84rem; color: var(--muted);
    }
    .predict-box strong { color: #dbe5ff; }
    .event-list { display: flex; flex-direction: column; gap: 10px; }
    .event-item {
      display: flex; justify-content: space-between; align-items: center; gap: 12px;
      padding: 12px; border-radius: 10px; background: var(--card-2); border: 1px solid var(--border);
    }
    .event-title { font-weight: 600; font-size: 0.98rem; }
    .event-meta { font-size: 0.83rem; color: var(--muted); margin-top: 3px; }
    .event-actions { display: flex; gap: 6px; align-items: center; }
    .notif-item {
      padding: 10px 12px; border-radius: 10px; background: #0f1730; border: 1px solid var(--border);
      font-size: 0.88rem; margin-bottom: 8px;
    }
    .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    label { display: flex; flex-direction: column; gap: 5px; font-size: 0.82rem; color: var(--muted); }
    .row-wrap { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 10px; }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>Türkçe Akıllı Takvim ve Sesli Asistan</h1>
        <div style="color: var(--muted); font-size: 0.88rem; margin-top: 4px;">
          Sesli/yazılı komut, otomatik hatırlatma ve sabah brifingi
        </div>
      </div>
      <div class="clock-pill">
        <span id="clockText">--:--</span>
        <span id="clockMode" class="badge badge-live">Canlı</span>
      </div>
    </header>

    <div class="grid">
      <div>
        <div class="card">
          <h2>Sesli veya Yazılı Komut</h2>
          <div class="cmd-row">
            <input id="cmdInput" type="text" placeholder="Örn: Takvim saat 8 9 arası maçım var 7 de bana hatırlat" />
            <button id="sendBtn" type="button">Gönder</button>
            <button id="micBtn" type="button" class="secondary">Mikrofon</button>
            <button id="briefingBtn" type="button" class="success">Sabah Brifingi</button>
          </div>
          <div class="row-wrap" style="font-size: 0.84rem; color: var(--muted);">
            <label style="flex-direction: row; align-items: center; gap: 6px; cursor: pointer;">
              <input id="speakToggle" type="checkbox" checked /> Tarayıcıda sesli yanıt oku
            </label>
            <span id="micStatus"></span>
          </div>
          <div class="chips">
            <span class="chip" data-cmd="Takvim saat 8 9 arası maçım var 7 de bana hatırlat">Maç + 7'de hatırlat</span>
            <span class="chip" data-cmd="Yarın 14 15 arası proje toplantısı ekle yarım saat önce uyar">Yarın toplantı + 30 dk</span>
            <span class="chip" data-cmd="Bugünkü programımı söyle">Bugünkü program</span>
            <span class="chip" data-cmd="Yarınki etkinlikleri göster">Yarınki etkinlikler</span>
            <span class="chip" data-cmd="Maçı iptal et">Maçı iptal et</span>
          </div>
          <div id="predictBox" class="predict-box" style="display: none;">
            <div id="predictSummary"></div>
            <div id="predictCompletions" class="chips" style="margin-top: 6px;"></div>
          </div>
          <div id="replyBox" class="reply-box">Komutunuzu yazın veya mikrofona konuşun.</div>
          <div id="clarifyRow" class="chips" style="display: none;"></div>
        </div>

        <div class="card">
          <h2>Bugünkü Etkinlikler</h2>
          <div id="todayEvents" class="event-list"></div>
        </div>

        <div class="card">
          <h2>Yaklaşan Etkinlikler</h2>
          <div id="upcomingEvents" class="event-list"></div>
        </div>
      </div>

      <div>
        <div class="card">
          <h2>Zaman Simülasyonu ve Zamanlayıcı</h2>
          <div class="row-wrap" style="margin-top: 0;">
            <input id="simInput" type="datetime-local" style="flex: 1;" />
            <button id="simBtn" type="button">Saate Git</button>
          </div>
          <div class="row-wrap">
            <button id="adv15Btn" type="button" class="secondary">+15 dk</button>
            <button id="adv60Btn" type="button" class="secondary">+1 saat</button>
            <button id="tickBtn" type="button" class="secondary">Tetikle (Tick)</button>
            <button id="realBtn" type="button" class="secondary">Gerçek Zaman</button>
          </div>
        </div>

        <div class="card">
          <h2>Bildirimler ve Hatırlatmalar</h2>
          <div id="notificationsList"></div>
        </div>

        <div class="card">
          <h2>Asistan Ayarları</h2>
          <div class="form-grid">
            <label>
              Sabah Brifingi Saati
              <input id="briefingTimeInput" type="time" value="08:00" />
            </label>
            <label>
              Varsayılan Hatırlatma (dk)
              <input id="defaultReminderInput" type="number" min="1" max="240" value="30" />
            </label>
          </div>
          <div class="row-wrap">
            <label style="flex-direction: row; align-items: center; gap: 6px; cursor: pointer;">
              <input id="autoBriefingInput" type="checkbox" checked /> Açılışta sabah brifingini otomatik oku
            </label>
          </div>
          <div class="row-wrap">
            <button id="saveSettingsBtn" type="button">Ayarları Kaydet</button>
          </div>
        </div>
      </div>
    </div>
  </div>

  <script>
    const $ = (id) => document.getElementById(id);

    async function api(path, method = "GET", body = null) {
      const opts = { method, headers: { "Content-Type": "application/json" } };
      if (body !== null) opts.body = JSON.stringify(body);
      const res = await fetch(path, opts);
      return await res.json();
    }

    function speakTurkish(text) {
      if (!$("speakToggle").checked || !("speechSynthesis" in window)) return;
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = "tr-TR";
      window.speechSynthesis.speak(u);
    }

    function renderEventItem(ev) {
      const span = ev.end_time ? `${ev.start_time} - ${ev.end_time}` : ev.start_time;
      const remBadge = ev.reminder_time
        ? (ev.reminded
            ? `<span class="badge badge-done">Hatırlatıldı (${ev.reminder_time})</span>`
            : `<span class="badge badge-wait">Hatırlatma ${ev.reminder_time}</span>`)
        : "";
      return `
        <div class="event-item">
          <div>
            <div class="event-title">${ev.title} ${remBadge}</div>
            <div class="event-meta">${ev.event_date} • ${span}</div>
          </div>
          <div class="event-actions">
            <button type="button" class="secondary" onclick="quickEdit(${ev.id}, '${ev.start_time}')">Saat</button>
            <button type="button" class="danger" onclick="deleteEvent(${ev.id})">Sil</button>
          </div>
        </div>
      `;
    }

    function renderState(data) {
      $("clockText").textContent = data.now_display;
      $("clockMode").textContent = data.is_simulated ? "Simülasyon" : "Canlı";
      $("clockMode").className = "badge " + (data.is_simulated ? "badge-sim" : "badge-live");
      if (!$("simInput").value) $("simInput").value = data.now_iso.slice(0, 16);

      const todayEl = $("todayEvents");
      todayEl.innerHTML = data.today_events.length
        ? data.today_events.map(renderEventItem).join("")
        : '<div style="color: var(--muted); font-size: 0.9rem;">Bugün için kayıtlı etkinlik yok.</div>';

      const upEl = $("upcomingEvents");
      upEl.innerHTML = data.upcoming_events.length
        ? data.upcoming_events.map(renderEventItem).join("")
        : '<div style="color: var(--muted); font-size: 0.9rem;">Yaklaşan başka etkinlik yok.</div>';

      const notifEl = $("notificationsList");
      notifEl.innerHTML = data.notifications.length
        ? data.notifications.map((n) => `
            <div class="notif-item">
              <div style="font-size: 0.76rem; color: var(--muted); margin-bottom: 3px;">
                ${n.kind === "reminder" ? "Hatırlatma" : "Sabah Brifingi"} • ${n.triggered_at}
              </div>
              <div>${n.message}</div>
            </div>`).join("")
        : '<div style="color: var(--muted); font-size: 0.9rem;">Henüz tetiklenen bildirim yok.</div>';

      if (data.settings) {
        $("briefingTimeInput").value = data.settings.morning_briefing_time || "08:00";
        $("defaultReminderInput").value = data.settings.default_reminder_minutes || "30";
        $("autoBriefingInput").checked = (data.settings.auto_briefing_on_startup || "true") === "true";
      }
    }

    async function refreshState() {
      const data = await api("/api/state");
      renderState(data);
    }

    const INTENT_TR = {
      add_event_with_reminder: "Hatırlatmalı Etkinlik Ekle",
      add_event: "Etkinlik Ekle",
      morning_briefing: "Sabah Brifingi",
      list_events: "Etkinlikleri Listele",
      delete_event: "Etkinlik Sil",
      update_event: "Etkinlik Güncelle",
    };
    let predictTimer = null;

    async function updateLivePrediction(text) {
      const box = $("predictBox");
      if (!text.trim()) {
        box.style.display = "none";
        return;
      }
      const p = await api("/api/predict", "POST", { text });
      const label = INTENT_TR[p.intent] || p.intent;
      const pct = Math.round((p.confidence || 0) * 100);
      const parts = [
        `<strong>Model Tahmini:</strong> ${label} (%${pct})`,
        p.predicted_category ? `Kategori: <strong>${p.predicted_category}</strong>` : "",
        p.title ? `Başlık: <strong>${p.title}</strong>` : "",
        p.start_time ? `Saat: <strong>${p.start_time}${p.end_time ? "-" + p.end_time : (p.suggested_end_time ? " (tahmini bitiş " + p.suggested_end_time + ")" : "")}</strong>` : "",
        p.reminder_time ? `Hatırlatma: <strong>${p.reminder_time}</strong>` : (p.suggested_reminder_time ? `Önerilen Hatırlatma: <strong>${p.suggested_reminder_time}</strong>` : ""),
      ].filter(Boolean);
      $("predictSummary").innerHTML = parts.join(" • ");
      const compEl = $("predictCompletions");
      if (p.suggested_completions && p.suggested_completions.length) {
        compEl.innerHTML = p.suggested_completions
          .map((c) => `<span class="chip" onclick="appendCompletion('${c.replace(/'/g, "\\'")}')">+ ${c}</span>`)
          .join("");
      } else {
        compEl.innerHTML = "";
      }
      box.style.display = "block";
    }

    window.appendCompletion = (phrase) => {
      const inp = $("cmdInput");
      const cur = inp.value.trim();
      inp.value = cur ? `${cur} ${phrase}` : phrase;
      inp.focus();
      updateLivePrediction(inp.value);
    };

    async function sendCommand(text) {
      if (!text.trim()) return;
      const res = await api("/api/command", "POST", { text });
      $("replyBox").textContent = res.reply_text;
      speakTurkish(res.reply_text);
      const clarRow = $("clarifyRow");
      if (res.needs_clarification && res.clarification_options && res.clarification_options.length) {
        clarRow.style.display = "flex";
        clarRow.innerHTML = res.clarification_options
          .map((opt) => `<span class="chip" onclick="sendCommand('${opt}')">${opt}</span>`)
          .join("");
      } else {
        clarRow.style.display = "none";
        clarRow.innerHTML = "";
      }
      $("cmdInput").value = "";
      $("predictBox").style.display = "none";
      await refreshState();
    }

    window.deleteEvent = async (id) => {
      await api(`/api/events/${id}/delete`, "POST", {});
      await refreshState();
    };

    window.quickEdit = async (id, currentStart) => {
      const next = prompt("Yeni başlangıç saati (SS:DD):", currentStart);
      if (!next) return;
      await api(`/api/events/${id}/update`, "POST", { start_time: next.trim() });
      await refreshState();
    };

    $("sendBtn").addEventListener("click", () => sendCommand($("cmdInput").value));
    $("cmdInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") sendCommand($("cmdInput").value);
    });
    $("cmdInput").addEventListener("input", (e) => {
      clearTimeout(predictTimer);
      predictTimer = setTimeout(() => updateLivePrediction(e.target.value), 220);
    });
    document.querySelectorAll(".chip[data-cmd]").forEach((el) => {
      el.addEventListener("click", () => sendCommand(el.getAttribute("data-cmd")));
    });

    $("briefingBtn").addEventListener("click", async () => {
      const res = await api("/api/briefing", "POST", {});
      $("replyBox").textContent = res.reply_text;
      speakTurkish(res.reply_text);
      await refreshState();
    });

    $("simBtn").addEventListener("click", async () => {
      const val = $("simInput").value;
      if (!val) return;
      await api("/api/clock/simulate", "POST", { datetime: val });
      await refreshState();
    });

    $("adv15Btn").addEventListener("click", async () => {
      await api("/api/clock/advance", "POST", { minutes: 15 });
      await refreshState();
    });

    $("adv60Btn").addEventListener("click", async () => {
      await api("/api/clock/advance", "POST", { minutes: 60 });
      await refreshState();
    });

    $("tickBtn").addEventListener("click", async () => {
      const res = await api("/api/scheduler/tick", "POST", {});
      if (res.notifications && res.notifications.length) {
        speakTurkish(res.notifications[0].message);
      }
      await refreshState();
    });

    $("realBtn").addEventListener("click", async () => {
      await api("/api/clock/realtime", "POST", {});
      $("simInput").value = "";
      await refreshState();
    });

    $("saveSettingsBtn").addEventListener("click", async () => {
      await api("/api/settings", "POST", {
        morning_briefing_time: $("briefingTimeInput").value,
        default_reminder_minutes: $("defaultReminderInput").value,
        auto_briefing_on_startup: $("autoBriefingInput").checked ? "true" : "false",
      });
      $("replyBox").textContent = "Ayarlar kaydedildi.";
      await refreshState();
    });

    $("micBtn").addEventListener("click", () => {
      const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SpeechRec) {
        $("micStatus").textContent = "Bu tarayıcıda Web Speech API yok; metin girişini kullanın.";
        return;
      }
      const rec = new SpeechRec();
      rec.lang = "tr-TR";
      rec.interimResults = false;
      $("micStatus").textContent = "Dinleniyor...";
      rec.onresult = (event) => {
        const transcript = event.results[0][0].transcript;
        $("micStatus").textContent = `Algılandı: "${transcript}"`;
        sendCommand(transcript);
      };
      rec.onerror = (event) => {
        $("micStatus").textContent = `Mikrofon hatası: ${event.error}`;
      };
      rec.start();
    });

    refreshState();
    setInterval(refreshState, 5000);
  </script>
</body>
</html>
"""


def _build_state_payload(ctx: AppContext) -> dict[str, Any]:
    now = ctx.clock.now()
    today_str = now.strftime("%Y-%m-%d")
    today_events = ctx.repository.list_events_by_date(today_str)
    upcoming_all = ctx.repository.list_upcoming_events(today_str, limit=50)
    upcoming_other = [e for e in upcoming_all if e.event_date > today_str]
    notifs = [n.to_dict() for n in ctx.scheduler.get_recent_notifications(limit=20)]

    return {
        "now_iso": now.isoformat(timespec="seconds"),
        "now_display": now.strftime("%d.%m.%Y %H:%M"),
        "is_simulated": ctx.clock.is_simulated,
        "today_events": [e.to_dict() for e in today_events],
        "upcoming_events": [e.to_dict() for e in upcoming_other],
        "notifications": notifs,
        "settings": ctx.repository.get_all_settings(),
    }


def handle_web_get(ctx: AppContext, path: str) -> tuple[int, str, bytes]:
    """GET isteklerini işler; (status, content_type, body_bytes) döndürür."""
    if path == "/":
        return HTTPStatus.OK, "text/html; charset=utf-8", HTML_PAGE.encode("utf-8")
    if path == "/manifest.json":
        body = json.dumps(PWA_MANIFEST, ensure_ascii=False).encode("utf-8")
        return HTTPStatus.OK, "application/manifest+json; charset=utf-8", body
    if path == "/icon.svg":
        return HTTPStatus.OK, "image/svg+xml; charset=utf-8", ICON_SVG.encode("utf-8")
    if path == "/api/state":
        body = json.dumps(_build_state_payload(ctx), ensure_ascii=False).encode("utf-8")
        return HTTPStatus.OK, "application/json; charset=utf-8", body
    err = json.dumps({"error": "Bulunamadı"}, ensure_ascii=False).encode("utf-8")
    return HTTPStatus.NOT_FOUND, "application/json; charset=utf-8", err


def handle_web_post(ctx: AppContext, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """POST JSON API isteklerini işler; (status, response_dict) döndürür."""
    if path == "/api/predict":
        text = str(body.get("text", "")).strip()
        if not text:
            return HTTPStatus.OK, {"intent": "unknown", "confidence": 0.0, "suggested_completions": []}
        parsed = ctx.nlu.parse(text, reference_now=ctx.clock.now())
        return HTTPStatus.OK, parsed.to_dict()

    if path == "/api/command":
        text = str(body.get("text", "")).strip()
        resp = ctx.assistant.handle_text(text, speak=bool(body.get("speak", False)))
        return HTTPStatus.OK, resp.to_dict()

    if path == "/api/briefing":
        resp = ctx.assistant.handle_text("Bugünkü programımı söyle", speak=bool(body.get("speak", False)))
        return HTTPStatus.OK, resp.to_dict()

    if path == "/api/settings":
        for k in ("morning_briefing_time", "default_reminder_minutes", "auto_briefing_on_startup"):
            if k in body:
                ctx.repository.set_setting(k, str(body[k]), now=ctx.clock.now())
        return HTTPStatus.OK, {"ok": True, "settings": ctx.repository.get_all_settings()}

    if path == "/api/clock/simulate":
        dt_raw = str(body.get("datetime", "")).strip()
        try:
            dt = datetime.fromisoformat(dt_raw)
        except ValueError:
            return HTTPStatus.BAD_REQUEST, {"error": "Geçersiz tarih biçimi"}
        ctx.clock.enable_simulation(dt)
        notifs = [n.to_dict() for n in ctx.scheduler.tick()]
        return HTTPStatus.OK, {"ok": True, "now": ctx.clock.now().isoformat(), "notifications": notifs}

    if path == "/api/clock/advance":
        mins = int(body.get("minutes", 15))
        ctx.clock.advance(minutes=mins)
        notifs = [n.to_dict() for n in ctx.scheduler.tick()]
        return HTTPStatus.OK, {"ok": True, "now": ctx.clock.now().isoformat(), "notifications": notifs}

    if path == "/api/clock/realtime":
        ctx.clock.disable_simulation()
        return HTTPStatus.OK, {"ok": True, "now": ctx.clock.now().isoformat()}

    if path == "/api/scheduler/tick":
        notifs = [n.to_dict() for n in ctx.scheduler.tick()]
        return HTTPStatus.OK, {"ok": True, "notifications": notifs}

    m_del = re.match(r"^/api/events/(\d+)/delete$", path)
    if m_del:
        ok = ctx.repository.delete_event(int(m_del.group(1)), now=ctx.clock.now())
        return HTTPStatus.OK, {"ok": ok}

    m_upd = re.match(r"^/api/events/(\d+)/update$", path)
    if m_upd:
        ev_id = int(m_upd.group(1))
        allowed = {k: v for k, v in body.items() if k in {"title", "start_time", "end_time", "event_date", "reminder_time"}}
        updated = ctx.repository.update_event(ev_id, now=ctx.clock.now(), **allowed)
        if updated is None:
            return HTTPStatus.NOT_FOUND, {"error": "Etkinlik bulunamadı"}
        return HTTPStatus.OK, {"ok": True, "event": updated.to_dict()}

    return HTTPStatus.NOT_FOUND, {"error": "Bulunamadı"}


def build_web_server(
    ctx: AppContext,
    host: str = "127.0.0.1",
    port: int = 8080,
) -> ThreadingHTTPServer:
    """AppContext üzerinde çalışan ThreadingHTTPServer örneği oluşturur."""

    class CalendarHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", body)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            return json.loads(raw) if raw.strip() else {}

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            status, content_type, body = handle_web_get(ctx, path)
            self._send_bytes(status, content_type, body)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            try:
                body = self._read_json()
            except json.JSONDecodeError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Geçersiz JSON"})
                return
            status, payload = handle_web_post(ctx, path, body)
            self._send_json(status, payload)

    return ThreadingHTTPServer((host, port), CalendarHandler)


def run_web_server(config: AppConfig, host: str | None = None, port: int | None = None) -> int:
    """Web arayüzünü ve arka plan zamanlayıcısını başlatır."""
    ctx = AppContext(config)
    bind_host = host or config.web_host
    bind_port = port if port is not None else config.web_port
    server = build_web_server(ctx, host=bind_host, port=bind_port)

    ctx.scheduler.start()
    ctx.scheduler.run_startup_briefing_if_due()
    print(f"Web arayüzü hazır: http://{bind_host}:{server.server_address[1]}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nWeb sunucusu kapatılıyor...")
    finally:
        server.server_close()
        ctx.scheduler.stop()
    return 0
