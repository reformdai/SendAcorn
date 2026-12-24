"""Self-contained bilingual (EN / ZH) responsive web UI for SendAcorn (zero CDN dependencies)."""
from __future__ import annotations

import html
import json
from base64 import b64encode
from importlib.resources import files


def _svg_uri(name: str) -> str:
    data = files(__package__).joinpath(name).read_bytes()
    return "data:image/svg+xml;base64," + b64encode(data).decode("ascii")


_ICON_URI = _svg_uri("icon.svg")
_FAVICON_URI = _svg_uri("favicon.svg")

_HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>SendAcorn · Wi-Fi File Transfer &amp; Shared Clipboard</title>
<link rel="icon" type="image/svg+xml" sizes="any" href="__FAVICON_URI__">
<style>
:root {
  --bg: #f6f6f3;
  --surface: #ffffff;
  --subtle: #f1f1ed;
  --hover: #f7f7f4;
  --ink: #141413;
  --ink-2: #4a4a46;
  --muted: #6b6b64;
  --line: rgba(20, 20, 19, 0.09);
  --line-strong: rgba(20, 20, 19, 0.16);
  --accent: #2457f5;
  --accent-soft: rgba(36, 87, 245, 0.08);
  --primary-bg: #141413;
  --primary-hover: #2c2c29;
  --primary-ink: #ffffff;
  --ok: #137a55;
  --ok-soft: rgba(19, 122, 85, 0.1);
  --warn: #a15c07;
  --warn-soft: rgba(161, 92, 7, 0.09);
  --err: #c42323;
  --err-soft: rgba(196, 35, 35, 0.09);
  --shadow: 0 1px 2px rgba(20, 20, 19, 0.04), 0 10px 28px -16px rgba(20, 20, 19, 0.1);
  --shadow-lg: 0 24px 60px -18px rgba(20, 20, 19, 0.24), 0 0 0 1px var(--line);
  --radius: 12px;
  --radius-sm: 8px;
  --font-sans: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  --font-mono: "SF Mono", ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  --text-head: 15px;
  --text-body: 14px;
  --text-sm: 13px;
  --ease: cubic-bezier(0.22, 1, 0.36, 1);
}

[data-theme="dark"] {
  --bg: #0d0e10;
  --surface: #141619;
  --subtle: #1b1e22;
  --hover: #191c20;
  --ink: #f0f0ed;
  --ink-2: #b9bcc2;
  --muted: #8b9099;
  --line: rgba(255, 255, 255, 0.085);
  --line-strong: rgba(255, 255, 255, 0.16);
  --accent: #5e8bff;
  --accent-soft: rgba(94, 139, 255, 0.13);
  --primary-bg: #f0f0ed;
  --primary-hover: #dcdcd7;
  --primary-ink: #111214;
  --ok: #34d399;
  --ok-soft: rgba(52, 211, 153, 0.12);
  --warn: #f5b942;
  --warn-soft: rgba(245, 185, 66, 0.12);
  --err: #f87171;
  --err-soft: rgba(248, 113, 113, 0.12);
  --shadow: 0 1px 2px rgba(0, 0, 0, 0.3), 0 12px 28px -16px rgba(0, 0, 0, 0.55);
  --shadow-lg: 0 28px 70px -16px rgba(0, 0, 0, 0.72), 0 0 0 1px var(--line-strong);
}

* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body {
  background: var(--bg);
  color: var(--ink);
  font-family: var(--font-sans);
  font-size: var(--text-body);
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
  font-variant-numeric: tabular-nums;
}
button, input, textarea { font: inherit; color: inherit; }
button { cursor: pointer; }
[hidden] { display: none !important; }
svg.ic { width: 16px; height: 16px; flex-shrink: 0; display: block; }

/* Top bar */
.topbar {
  position: sticky; top: 0; z-index: 30;
  height: 58px;
  background: color-mix(in srgb, var(--bg) 86%, transparent);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  border-bottom: 1px solid var(--line);
}
.topbar-in {
  max-width: 1180px; height: 100%; margin: 0 auto; padding: 0 20px;
  display: grid; grid-template-columns: minmax(max-content, 1fr) auto 1fr; align-items: center; gap: 16px;
}
.brand-group { display: flex; align-items: center; gap: 10px; min-width: 0; }
.brand { display: inline-flex; align-items: center; gap: 9px; text-decoration: none; color: var(--ink); }
.mark { flex-shrink: 0; }
.wordmark { font-size: 16px; font-weight: 700; letter-spacing: -0.025em; }
.ver-tag { font-size: var(--text-sm); color: var(--muted); font-weight: 500; }
.vdiv { width: 1px; height: 16px; background: var(--line-strong); flex-shrink: 0; }

.conn-btn {
  display: inline-flex; align-items: center; gap: 7px;
  border: 0; background: transparent; padding: 5px 8px; border-radius: 7px;
  font-size: var(--text-sm); color: var(--muted); white-space: nowrap;
  transition: background-color 160ms var(--ease), color 160ms var(--ease);
}
.conn-btn:hover { background: var(--subtle); color: var(--ink); }
.conn-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--ok); flex-shrink: 0; }
.conn-btn.warn { color: var(--warn); }
.conn-btn.warn .conn-dot { background: var(--warn); }
.conn-btn.err { color: var(--err); }
.conn-btn.err .conn-dot { background: var(--err); }

/* Segmented nav */
.nav {
  display: inline-flex; align-items: center; gap: 2px;
  background: var(--subtle); border: 1px solid var(--line);
  padding: 3px; border-radius: 9px;
}
.nav button {
  border: 0; background: transparent; color: var(--muted);
  height: 30px; padding: 0 13px; border-radius: 6px;
  font-size: var(--text-sm); font-weight: 500;
  display: inline-flex; align-items: center; gap: 6px;
  transition: background-color 160ms var(--ease), color 160ms var(--ease), box-shadow 160ms var(--ease);
}
.nav button:hover { color: var(--ink); }
.nav button.on {
  background: var(--surface); color: var(--ink); font-weight: 600;
  box-shadow: 0 1px 2px rgba(20, 20, 19, 0.08);
}
.nav .num { color: var(--muted); font-weight: 500; }
.nav .m-only { display: none; }

.tools { display: flex; align-items: center; justify-content: flex-end; gap: 6px; }

/* Buttons */
.btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  height: 32px; padding: 0 12px; border-radius: var(--radius-sm);
  border: 1px solid var(--line-strong); background: var(--surface); color: var(--ink);
  font-size: var(--text-sm); font-weight: 500; white-space: nowrap; text-decoration: none;
  transition: background-color 150ms var(--ease), border-color 150ms var(--ease), color 150ms var(--ease), transform 140ms var(--ease);
}
.btn:hover { background: var(--hover); border-color: color-mix(in srgb, var(--ink) 24%, transparent); }
.btn:active { transform: translateY(0.5px); }
.btn:disabled { opacity: 0.42; cursor: not-allowed; transform: none; }
.btn.pri {
  background: var(--primary-bg); border-color: var(--primary-bg); color: var(--primary-ink);
  font-weight: 600;
}
.btn.pri:hover { background: var(--primary-hover); border-color: var(--primary-hover); }
.btn.quiet { border-color: transparent; background: transparent; color: var(--muted); }
.btn.quiet:hover { background: var(--subtle); color: var(--ink); border-color: transparent; }
.btn.danger:hover { background: var(--err-soft); color: var(--err); border-color: transparent; }
.btn.ok { background: var(--ok-soft) !important; border-color: color-mix(in srgb, var(--ok) 35%, transparent) !important; color: var(--ok) !important; }
.btn.icon { width: 32px; padding: 0; }
.btn.sm { height: 28px; padding: 0 9px; border-radius: 7px; }
.btn.sm.icon { width: 28px; padding: 0; }

/* Main container */
.shell { max-width: 1180px; margin: 0 auto; padding: 20px 20px 44px; }

/* Banners */
.banner {
  display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap;
  padding: 11px 14px; border-radius: var(--radius); margin-bottom: 16px;
  font-size: var(--text-sm); border: 1px solid var(--line);
}
.banner.warn { background: var(--warn-soft); border-color: color-mix(in srgb, var(--warn) 26%, transparent); }
.banner.err { background: var(--err-soft); border-color: color-mix(in srgb, var(--err) 28%, transparent); }
.banner-main { display: flex; align-items: center; gap: 10px; min-width: 0; flex: 1; }
.banner-main b { font-weight: 600; color: var(--ink); }
.banner-main span { color: var(--ink-2); }
.banner code { font-family: var(--font-mono); font-size: 13px; background: color-mix(in srgb, var(--ink) 7%, transparent); padding: 1px 5px; border-radius: 5px; }

/* Workbench 2-column grid */
.desk {
  display: grid;
  grid-template-columns: minmax(0, 1.18fr) minmax(340px, 0.88fr);
  gap: 18px;
  align-items: start;
}

.pane {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
  overflow: hidden;
  display: flex; flex-direction: column;
}
.pane-head {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--line);
}
.pane-title { display: flex; align-items: baseline; gap: 8px; min-width: 0; flex-wrap: wrap; }
.pane-title h2 { margin: 0; font-size: var(--text-head); font-weight: 600; letter-spacing: -0.015em; }
.pane-meta { font-size: var(--text-sm); color: var(--muted); }

/* Composer */
.composer-wrap { padding: 12px 14px; border-bottom: 1px solid var(--line); background: var(--surface); }
.composer {
  display: flex; flex-direction: column; gap: 8px;
  background: var(--subtle);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 10px 12px 8px;
  transition: border-color 160ms var(--ease), background-color 160ms var(--ease), box-shadow 160ms var(--ease);
}
.composer:focus-within {
  background: var(--surface);
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.composer textarea {
  width: 100%; min-width: 0; border: 0; outline: 0; resize: none; background: transparent;
  font-family: var(--font-mono); font-size: var(--text-body); line-height: 1.55;
  min-height: 46px; max-height: 200px; color: var(--ink);
}
.composer textarea::placeholder { font-family: var(--font-sans); color: var(--muted); }
.composer-foot { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.composer-hint { font-size: var(--text-sm); color: var(--muted); }
.kbd {
  display: inline-block; font-family: var(--font-mono); font-size: 13px;
  color: var(--ink-2); background: var(--surface); border: 1px solid var(--line-strong);
  border-radius: 5px; padding: 0 5px; line-height: 1.45;
}

/* Stream list */
.list { list-style: none; margin: 0; padding: 0; }
.clip-row {
  padding: 14px 16px;
  border-bottom: 1px solid var(--line);
  transition: background-color 180ms var(--ease);
}
.clip-row:last-child { border-bottom: 0; }
.clip-row:hover { background: var(--hover); }
.clip-row.fresh { background: var(--accent-soft); }

.item-head {
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  margin-bottom: 8px;
}
.item-meta {
  display: flex; align-items: center; gap: 7px; min-width: 0; flex-wrap: wrap;
  font-size: var(--text-sm); color: var(--muted);
}
.item-from { color: var(--ink); font-weight: 500; white-space: nowrap; }
.item-state { color: var(--warn); font-weight: 500; }
.item-ops { display: flex; align-items: center; gap: 4px; flex-shrink: 0; }

.code-block {
  margin: 0;
  background: var(--subtle);
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  padding: 10px 12px;
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  line-height: 1.6;
  color: var(--ink);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.code-block.clamp {
  max-height: calc(1.6em * 5 + 20px);
  overflow: hidden;
  -webkit-mask-image: linear-gradient(180deg, #000 68%, transparent 100%);
  mask-image: linear-gradient(180deg, #000 68%, transparent 100%);
}
.expand-link {
  margin-top: 6px; padding: 0; border: 0; background: transparent;
  font-size: var(--text-sm); color: var(--muted); font-weight: 500;
  transition: color 140ms var(--ease);
}
.expand-link:hover { color: var(--ink); }

/* Dropzone */
.dropzone {
  margin: 14px 16px;
  padding: 18px 16px;
  border: 1.5px dashed var(--line-strong);
  border-radius: 10px;
  background: var(--subtle);
  display: flex; align-items: center; gap: 13px;
  cursor: pointer;
  transition: border-color 160ms var(--ease), background-color 160ms var(--ease);
}
.dropzone:hover, .dropzone.over {
  border-color: var(--accent);
  background: var(--accent-soft);
}
.drop-ic {
  width: 38px; height: 38px; border-radius: 9px;
  background: var(--surface); border: 1px solid var(--line);
  display: grid; place-items: center; color: var(--ink); flex-shrink: 0;
}
.drop-copy { min-width: 0; flex: 1; }
.drop-copy b { display: block; font-size: var(--text-body); font-weight: 600; color: var(--ink); }
.drop-copy span { display: block; font-size: var(--text-sm); color: var(--muted); margin-top: 1px; }

/* File rows */
.file-row {
  display: flex; align-items: center; gap: 12px;
  padding: 11px 16px;
  border-top: 1px solid var(--line);
  transition: background-color 160ms var(--ease);
}
.file-row:hover { background: var(--hover); }
.ftype {
  width: 36px; height: 36px; border-radius: 9px;
  background: var(--subtle); border: 1px solid var(--line);
  display: grid; place-items: center; color: var(--ink-2); flex-shrink: 0;
}
.finfo { min-width: 0; flex: 1; }
.fname {
  font-size: var(--text-body); font-weight: 500; color: var(--ink);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.fmeta {
  display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
  font-size: var(--text-sm); color: var(--muted); margin-top: 1px;
}
.fmeta .note { color: var(--accent); font-weight: 500; }
.prog {
  height: 3px; border-radius: 99px; background: var(--line); overflow: hidden; margin-top: 7px;
}
.prog i {
  display: block; height: 100%; background: var(--accent);
  transition: width 180ms linear;
}
.fops { display: flex; align-items: center; gap: 4px; flex-shrink: 0; }

.empty {
  padding: 36px 20px; text-align: center; color: var(--muted); font-size: var(--text-body);
}

/* Snippets view */
.lib-bar {
  display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  margin-bottom: 14px;
}
.search-wrap { position: relative; flex: 1; min-width: 220px; max-width: 380px; }
.search-wrap svg {
  position: absolute; left: 11px; top: 50%; transform: translateY(-50%); color: var(--muted); pointer-events: none;
}
.field {
  width: 100%; height: 36px; padding: 0 12px;
  border: 1px solid var(--line-strong); border-radius: var(--radius-sm);
  background: var(--surface); color: var(--ink); font-size: var(--text-body);
  outline: none;
  transition: border-color 150ms var(--ease), box-shadow 150ms var(--ease);
}
.field:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.search-wrap .field { padding-left: 34px; }
textarea.field {
  height: auto; min-height: 150px; padding: 10px 12px;
  font-family: var(--font-mono); font-size: var(--text-sm); line-height: 1.6; resize: vertical;
}

.filter-tabs {
  display: flex; align-items: center; gap: 18px;
  border-bottom: 1px solid var(--line); margin-bottom: 16px; overflow-x: auto;
}
.filter-tabs button {
  position: relative; border: 0; background: transparent; padding: 9px 2px;
  font-size: var(--text-sm); font-weight: 500; color: var(--muted); white-space: nowrap;
  transition: color 150ms var(--ease);
}
.filter-tabs button:hover { color: var(--ink); }
.filter-tabs button.on { color: var(--ink); font-weight: 600; }
.filter-tabs button.on::after {
  content: ""; position: absolute; left: 0; right: 0; bottom: -1px;
  height: 2px; background: var(--ink); border-radius: 2px;
}

.snip-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.snip-card {
  background: var(--surface); border: 1px solid var(--line);
  border-radius: var(--radius); padding: 14px 16px;
  box-shadow: var(--shadow);
  display: flex; flex-direction: column; gap: 10px;
}
.snip-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; }
.snip-title { font-size: var(--text-body); font-weight: 600; color: var(--ink); line-height: 1.4; overflow-wrap: anywhere; }
.snip-cat { font-size: var(--text-sm); color: var(--muted); font-weight: 500; }

/* Dialogs */
.scrim {
  position: fixed; inset: 0; z-index: 60;
  background: rgba(13, 14, 16, 0.46);
  backdrop-filter: blur(4px);
  display: flex; align-items: center; justify-content: center; padding: 20px;
}
.dialog {
  width: 100%; max-width: 440px; max-height: 90vh; overflow: auto;
  background: var(--surface); border-radius: 16px; padding: 20px 22px;
  box-shadow: var(--shadow-lg);
}
.dialog-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px; }
.dialog-head h3 { margin: 0; font-size: var(--text-head); font-weight: 600; }
.qr-frame {
  background: #ffffff; border: 1px solid rgba(20, 20, 19, 0.1);
  border-radius: 12px; padding: 10px; width: 204px; min-height: 120px;
  margin: 0 auto 14px; display: grid; place-items: center;
}
.qr-frame img { display: block; width: 184px; height: 184px; }
.qr-err { font-size: var(--text-sm); color: #52525b; text-align: center; padding: 12px; }
.url-row {
  display: flex; align-items: center; gap: 8px;
  background: var(--subtle); border: 1px solid var(--line);
  border-radius: var(--radius-sm); padding: 6px 6px 6px 11px; margin-bottom: 16px;
}
.url-row code {
  flex: 1; min-width: 0; font-family: var(--font-mono); font-size: var(--text-sm);
  color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.dev-list { border-top: 1px solid var(--line); padding-top: 12px; margin-top: 4px; }
.dev-list-title { font-size: var(--text-sm); font-weight: 600; color: var(--muted); margin-bottom: 6px; }
.dev-row {
  display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 6px 0;
  font-size: var(--text-sm);
}
.dev-status { display: inline-flex; align-items: center; gap: 6px; font-size: var(--text-sm); color: var(--muted); }
.dev-status i { width: 7px; height: 7px; border-radius: 50%; background: var(--ok); }
.dev-status.idle i { background: var(--line-strong); }

details.help { border-top: 1px solid var(--line); margin-top: 12px; padding-top: 10px; font-size: var(--text-sm); color: var(--muted); }
details.help summary { cursor: pointer; font-weight: 500; color: var(--ink-2); }
details.help ol { margin: 8px 0 0; padding-left: 18px; display: flex; flex-direction: column; gap: 4px; }

.form-stack { display: flex; flex-direction: column; gap: 12px; }
.form-grid { display: grid; grid-template-columns: 140px 1fr; gap: 10px; }
.label { display: block; font-size: var(--text-sm); font-weight: 500; color: var(--ink-2); margin-bottom: 5px; }

/* Global drag overlay */
.drop-mask {
  position: fixed; inset: 12px; z-index: 70; pointer-events: none;
  border: 2px dashed var(--accent); border-radius: 16px;
  background: color-mix(in srgb, var(--surface) 88%, transparent);
  backdrop-filter: blur(8px);
  display: grid; place-items: center;
}
.drop-mask-box { text-align: center; color: var(--ink); }
.drop-mask-box b { display: block; font-size: 18px; margin-top: 8px; }
.drop-mask-box span { font-size: var(--text-body); color: var(--muted); }

/* Toast */
.toast {
  position: fixed; left: 50%; bottom: 22px; z-index: 80;
  transform: translate(-50%, 14px); opacity: 0; pointer-events: none;
  background: var(--primary-bg); color: var(--primary-ink);
  border-radius: 10px; padding: 9px 14px; font-size: var(--text-sm); font-weight: 500;
  display: inline-flex; align-items: center; gap: 12px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.24);
  max-width: calc(100vw - 28px);
  transition: transform 200ms var(--ease), opacity 200ms var(--ease);
}
.toast.show { transform: translate(-50%, 0); opacity: 1; pointer-events: auto; }
.toast button {
  border: 0; background: transparent; color: #7aa2ff; font-weight: 600; padding: 2px 4px;
}
[data-theme="dark"] .toast button { color: #2457f5; }

/* Mobile */
@media (max-width: 1000px) {
  .ver-tag, .vdiv { display: none; }
}
@media (max-width: 840px) {
  .topbar { height: auto; }
  .topbar-in {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    row-gap: 10px; padding: 10px 14px;
  }
  .brand-group { order: 1; }
  .tools { order: 2; }
  .nav { order: 3; flex: 1 0 100%; width: 100%; }
  .nav button { flex: 1; justify-content: center; height: 34px; }
  .nav .d-only { display: none; }
  .nav .m-only { display: inline-flex; }
  .hide-sm { display: none; }
  .composer-hint { display: none; }
  .composer-foot { justify-content: flex-end; }
  .shell { padding: 14px 14px 36px; }
  .desk { grid-template-columns: minmax(0, 1fr); }
  .desk[data-m="clip"] #pane-files { display: none; }
  .desk[data-m="files"] #pane-clip { display: none; }
  .snip-grid { grid-template-columns: minmax(0, 1fr); }
  .form-grid { grid-template-columns: 1fr; }
  .composer textarea, .field { font-size: 16px; }
  .btn { height: 38px; }
  .btn.sm { height: 34px; }
}

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { transition-duration: 0.01ms !important; }
}
</style>
</head>
<body>

<header class="topbar">
  <div class="topbar-in">
    <div class="brand-group">
      <a class="brand" href="#top" id="brandLink">
        <img class="mark" src="__ICON_URI__" width="28" height="28" alt="">
        <span class="wordmark">SendAcorn</span>
        <span class="ver-tag">v__VERSION__</span>
      </a>
      <span class="vdiv"></span>
      <button class="conn-btn" id="connBtn" type="button">
        <i class="conn-dot"></i>
        <span id="connText">Connected</span>
      </button>
    </div>

    <nav class="nav" role="tablist" aria-label="Workspace">
      <button role="tab" type="button" class="on d-only" data-view="desk" data-i18n="navDesk">Workbench</button>
      <button role="tab" type="button" class="on m-only" data-view="clip" data-i18n="navClip">Clipboard</button>
      <button role="tab" type="button" class="m-only" data-view="files"><span data-i18n="navFiles">Files</span> <span class="num" id="mFileCount">0</span></button>
      <button role="tab" type="button" data-view="snippets"><span data-i18n="navSnippets">Snippets</span> <span class="num" id="snipCount">0</span></button>
    </nav>

    <div class="tools">
      <button class="btn" id="qrOpenBtn" type="button">
        <svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/>
          <rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM20 14v3h-3M14 20h7"/>
        </svg>
        <span class="hide-sm" data-i18n="qrBtn">QR Connect</span>
      </button>
      <button class="btn quiet sm" id="langBtn" type="button">中文</button>
      <button class="btn quiet icon" id="themeBtn" type="button" aria-label="Toggle theme">
        <svg class="ic" id="themeIc" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <path d="M21 12.79A9 9 0 1 1 11.21 3a7 7 0 0 0 9.79 9.79z"/>
        </svg>
      </button>
    </div>
  </div>
</header>

<main class="shell">
  <div id="bannerHost"></div>

  <section id="view-desk" class="desk" data-m="clip">
    <!-- Left: Live Clip Stream -->
    <div class="pane" id="pane-clip">
      <div class="pane-head">
        <div class="pane-title">
          <h2 data-i18n="clipTitle">Live Clipboard</h2>
          <span class="pane-meta" id="clipMeta">RAM-only</span>
        </div>
        <button class="btn quiet sm" id="clearClipsBtn" type="button" data-i18n="clearBtn">Clear</button>
      </div>

      <div class="composer-wrap">
        <div class="composer">
          <textarea id="draft" rows="2" data-i18n-ph="clipPh" placeholder="Paste commands, links, or logs and press Enter to share across devices (paste screenshots to upload)"></textarea>
          <div class="composer-foot">
            <span class="composer-hint" id="composerHint"></span>
            <button class="btn pri sm" id="sendBtn" type="button" disabled>
              <svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4Z"/>
              </svg>
              <span data-i18n="sendBtn">Send</span>
            </button>
          </div>
        </div>
      </div>

      <ol class="list" id="clipList"></ol>
    </div>

    <!-- Right: File Drop -->
    <div class="pane" id="pane-files">
      <div class="pane-head">
        <div class="pane-title">
          <h2 data-i18n="filesTitle">File Drop</h2>
          <span class="pane-meta" id="fileMeta">0 files</span>
        </div>
        <button class="btn sm" id="pickFileBtn" type="button">
          <svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>
          </svg>
          <span data-i18n="uploadBtn">Upload</span>
        </button>
        <input type="file" id="fileInput" multiple hidden>
      </div>

      <div class="dropzone" id="dropzone" role="button" tabindex="0">
        <div class="drop-ic" aria-hidden="true">
          <svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M20 16.5v2.5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-2.5"/>
          </svg>
        </div>
        <div class="drop-copy">
          <b data-i18n="dropTitle">Drop files here or anywhere on the page</b>
          <span id="dropSub" data-i18n="dropHint">Streamed directly to disk · Auto-renames conflicts</span>
        </div>
      </div>

      <ol class="list" id="fileList"></ol>
    </div>
  </section>

  <!-- Snippets View -->
  <section id="view-snippets" hidden>
    <div class="banner warn" id="persistBanner" hidden>
      <div class="banner-main">
        <svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>
        </svg>
        <div><b data-i18n="memSnipTitle">Snippets are in RAM only</b> <span data-i18n="memSnipSub">Export to back up, or start with --snippets file.json to persist.</span></div>
      </div>
      <button class="btn sm" id="exportBannerBtn" type="button" data-i18n="exportBtn">Export</button>
    </div>

    <div class="lib-bar">
      <div class="search-wrap">
        <svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>
        </svg>
        <input class="field" id="snipSearch" type="text" data-i18n-ph="searchPh" placeholder="Search commands, titles, or tags">
      </div>
      <div style="display:flex;gap:8px;align-items:center">
        <button class="btn" id="importBtn" type="button" data-i18n="importBtn">Import</button>
        <input type="file" id="snipImportInput" accept=".json,application/json" hidden>
        <button class="btn" id="exportBtn" type="button" data-i18n="exportBtn">Export</button>
        <button class="btn pri" id="newSnipBtn" type="button">
          <svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>
          </svg>
          <span data-i18n="newSnipBtn">New Snippet</span>
        </button>
      </div>
    </div>

    <div class="filter-tabs" id="tagTabs"></div>
    <div class="snip-grid" id="snipGrid"></div>
  </section>
</main>

<!-- Pairing & Devices Dialog -->
<div class="scrim" id="qrDialog" hidden>
  <div class="dialog" role="dialog" aria-modal="true" aria-labelledby="qrHeading">
    <div class="dialog-head">
      <h3 id="qrHeading" data-i18n="qrTitle">Connect to SendAcorn</h3>
      <button class="btn quiet icon sm" data-close type="button" aria-label="Close">
        <svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>
      </button>
    </div>
    <div class="qr-frame" id="qrFrame">
      <img id="qrImg" alt="QR Code">
      <div class="qr-err" id="qrErr" hidden></div>
    </div>
    <div class="url-row">
      <code id="lanUrl">__LAN_URL__</code>
      <button class="btn sm" id="copyUrlBtn" type="button" data-i18n="copyBtn">Copy</button>
    </div>
    <div class="dev-list">
      <div class="dev-list-title" data-i18n="devicesTitle">LAN Devices</div>
      <div id="deviceRows"></div>
    </div>
    <details class="help">
      <summary data-i18n="helpTitle">Can't open on phone? Troubleshooting</summary>
      <ol id="helpList"></ol>
    </details>
  </div>
</div>

<!-- Snippet Editor Dialog -->
<div class="scrim" id="editDialog" hidden>
  <div class="dialog" role="dialog" aria-modal="true" aria-labelledby="editHeading">
    <div class="dialog-head">
      <h3 id="editHeading">New Snippet</h3>
      <button class="btn quiet icon sm" data-close type="button" aria-label="Close">
        <svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>
      </button>
    </div>
    <div class="form-stack">
      <div class="form-grid">
        <div>
          <label class="label" for="fTag" data-i18n="tagLabel">Tag</label>
          <input class="field" id="fTag" type="text" data-i18n-ph="tagPh" placeholder="e.g. Docker">
        </div>
        <div>
          <label class="label" for="fTitle" data-i18n="titleLabel">Title</label>
          <input class="field" id="fTitle" type="text" data-i18n-ph="titlePh" placeholder="Short description">
        </div>
      </div>
      <div>
        <label class="label" for="fBody" data-i18n="contentLabel">Command or content</label>
        <textarea class="field" id="fBody" data-i18n-ph="contentPh" placeholder="Command or reusable text..."></textarea>
      </div>
      <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:4px">
        <button class="btn" data-close type="button" data-i18n="cancelBtn">Cancel</button>
        <button class="btn pri" id="saveSnipBtn" type="button" data-i18n="saveBtn">Save</button>
      </div>
    </div>
  </div>
</div>

<!-- Global Drag Overlay -->
<div class="drop-mask" id="dropMask" hidden>
  <div class="drop-mask-box">
    <svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" style="margin:0 auto;display:block;color:var(--accent)">
      <path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M20 16.5v2.5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-2.5"/>
    </svg>
    <b data-i18n="dropMaskTitle">Release to upload to File Drop</b>
    <span data-i18n="dropMaskSub">Multi-file queue · Auto-renames conflicts without overwriting</span>
  </div>
</div>

<div class="toast" id="toast" role="status" aria-live="polite"><span id="toastMsg"></span><button id="toastUndo" type="button" hidden></button></div>

<script>
"use strict";
const PREFIX = __PREFIX__;
const API_STATE = PREFIX + "/api/state";
const API_CLIP = PREFIX + "/api/clip";
const API_FILES = PREFIX + "/api/files";
const API_SNIPS = PREFIX + "/api/snippets";
const API_QR = PREFIX + "/api/qr.svg";

const I18N = {
  en: {
    navDesk: "Workbench",
    navClip: "Clipboard",
    navFiles: "Files",
    navSnippets: "Snippets",
    qrBtn: "QR Connect",
    clipTitle: "Live Clipboard",
    clearBtn: "Clear",
    clipPh: "Paste commands, links, or logs and press Enter to share across devices (paste screenshots to upload)",
    sendBtn: "Send",
    hintEnter: "Enter to send · Shift+Enter for newline",
    filesTitle: "File Drop",
    uploadBtn: "Upload",
    dropTitle: "Drop files here or anywhere on the page",
    dropHint: "Streamed directly to disk · Auto-renames conflicts",
    dropLimitPrefix: "Max per file: ",
    dropMaskTitle: "Release to upload to File Drop",
    dropMaskSub: "Multi-file queue · Auto-renames conflicts without overwriting",
    memSnipTitle: "Snippets are in RAM only.",
    memSnipSub: "Export to back up, or start with --snippets file.json to persist.",
    searchPh: "Search commands, titles, or tags",
    importBtn: "Import",
    exportBtn: "Export",
    newSnipBtn: "New Snippet",
    editSnipTitle: "Edit Snippet",
    qrTitle: "Connect to SendAcorn",
    copyBtn: "Copy",
    copiedBtn: "Copied",
    downloadBtn: "Download",
    cancelBtn: "Cancel",
    saveBtn: "Save",
    allTag: "All",
    tagLabel: "Tag",
    titleLabel: "Title",
    contentLabel: "Command or content",
    tagPh: "e.g. Docker",
    titlePh: "Short description",
    contentPh: "Command or reusable text...",
    devicesTitle: "LAN Devices",
    helpTitle: "Can't open on phone? Troubleshooting",
    helpSteps: [
      "Ensure phone and host are on the same Wi-Fi (guest Wi-Fi often enables AP isolation).",
      "If a VPN/TUN proxy is active, override the IP with: sendacorn --lan-ip <your-wifi-ip>",
      "On Windows, allow Python on Private networks in the Firewall prompt.",
      "On WSL2, default NAT is unreachable from phones; use mirrored networking or run on Windows."
    ],
    connectedOne: "Connected · Local only",
    connectedMany: "Connected · {n} devices",
    reconnecting: "Reconnecting...",
    expired: "Session expired",
    expiredBannerTitle: "SendAcorn restarted and rotated its access token.",
    expiredBannerSub: "Scan the new QR code in your terminal to reconnect (use --token to keep a fixed URL).",
    reconnectBannerTitle: "Connection interrupted.",
    reconnectBannerSub: "Retrying automatically. Your local content will not be overwritten.",
    reconnectPendingSub: "{n} pending item(s) saved locally and will auto-send when back online.",
    ramMeta: "RAM-only · {n} items",
    filesMeta: "{n} files · {s}",
    emptyClips: "No clipboard items yet. Paste text above to share with other devices.",
    emptyFiles: "Drop box is empty. Drag files or paste screenshots to share across devices.",
    emptySnips: "No matching snippets.",
    justNow: "just now",
    secAgo: "{n}s ago",
    minAgo: "{n}m ago",
    hrAgo: "{n}h ago",
    pendingTag: "Pending",
    renamedTag: "Auto-renamed",
    queuedTag: "Queued...",
    expandMore: "Show all ({n} chars)",
    collapse: "Show less",
    online: "Online",
    idle: "Idle",
    hostTag: "Host",
    undo: "Undo",
    removedClip: "Clip removed",
    clearedClips: "Clipboard cleared",
    restoredClip: "Restored",
    copyManual: "Auto-copy blocked over HTTP. Text selected — press Cmd/Ctrl+C.",
    emptyVal: "Nothing to copy",
    uploaded: "Uploaded: ",
    uploadedRenamed: "Uploaded (renamed): ",
    uploadCanceled: "Upload canceled",
    uploadTooLarge: "Exceeds max file size: ",
    clipTooLarge: "Text exceeds 2 MB clipboard limit",
    confirmDelFile: "Delete this file from SendAcorn?",
    deleted: "Deleted: ",
    deleteFailed: "Delete failed",
    confirmDelSnip: "Delete snippet: ",
    discardConfirm: "Discard unsaved changes?",
    titleRequired: "Please enter a title",
    saved: "Snippet saved",
    saveFailed: "Failed to save snippet",
    imported: "Imported snippets: ",
    importFailed: "Import failed: ",
    qrTooLong: "LAN URL is too long for QR (max 134 bytes). Copy the link below instead.",
    thisDevice: "This device",
    deviceFallback: "Device",
    reloadBtn: "Reload",
    staleSessionBannerTitle: "Server restarted (new session).",
    staleSessionBannerSub: "{n} unsent item(s) from the previous session were paused so they won't auto-send here. Copy or remove them below.",
    dismissHeldBtn: "Dismiss",
    staleTag: "Prev session · Not sent",
    tooLargeTag: "Not sent · Too large",
    confirmReplaceSnips: "This file requests replacing all existing snippets. Continue?",
    deleteClipLabel: "Delete clip",
    deleteFileLabel: "Delete file",
    editSnipLabel: "Edit snippet",
    deleteSnipLabel: "Delete snippet",
    closeDialogLabel: "Close",
    toggleThemeLabel: "Toggle theme"
  },
  zh: {
    navDesk: "工作台",
    navClip: "剪贴流",
    navFiles: "文件",
    navSnippets: "片段库",
    qrBtn: "扫码连接",
    clipTitle: "实时剪贴流",
    clearBtn: "清空",
    clipPh: "输入或粘贴命令、链接、日志，按 Enter 投递到所有设备（支持直接粘贴截图上传）",
    sendBtn: "发送",
    hintEnter: "Enter 发送 · Shift+Enter 换行 · 输入法组字不误发",
    filesTitle: "文件互传箱",
    uploadBtn: "上传文件",
    dropTitle: "拖入文件到此处或页面任意位置",
    dropHint: "1 MiB 分块直写磁盘 · 同名自动重命名",
    dropLimitPrefix: "单文件上限：",
    dropMaskTitle: "松手立即上传到文件互传箱",
    dropMaskSub: "支持多文件队列 · 同名自动重命名不覆盖",
    memSnipTitle: "当前片段仅保存在内存中。",
    memSnipSub: "停止服务后会清空，可先导出备份，或用 --snippets file.json 启动自动持久化。",
    searchPh: "搜索命令、标题或标签",
    importBtn: "导入",
    exportBtn: "导出",
    newSnipBtn: "新建片段",
    editSnipTitle: "编辑片段",
    qrTitle: "扫码连接 SendAcorn",
    copyBtn: "复制",
    copiedBtn: "已复制",
    downloadBtn: "下载",
    cancelBtn: "取消",
    saveBtn: "保存",
    allTag: "全部",
    tagLabel: "标签",
    titleLabel: "标题",
    contentLabel: "命令或文本内容",
    tagPh: "如 Docker",
    titlePh: "简短描述用途",
    contentPh: "输入常用命令或配置片段...",
    devicesTitle: "局域网设备",
    helpTitle: "手机扫完打不开？查看排查",
    helpSteps: [
      "确认手机与主机连在同一 Wi-Fi，且路由器未开启 AP 隔离。",
      "若开启 VPN/代理 TUN 模式导致 IP 识别有误，可用 sendacorn --lan-ip <局域网IP> 指定。",
      "Windows 首次启动请在防火墙弹窗勾选允许专用网络访问。",
      "WSL2 默认 NAT 手机不可直达，建议改用 mirrored 网络或在 Windows 侧运行。"
    ],
    connectedOne: "已连接 · 仅本机",
    connectedMany: "已连接 · {n} 台设备",
    reconnecting: "连接中断，重试中...",
    expired: "会话已失效",
    expiredBannerTitle: "SendAcorn 服务已重启，访问 Token 已更新。",
    expiredBannerSub: "请重新扫描主机终端里的二维码（如需固定地址，启动时传 --token）。",
    reconnectBannerTitle: "与主机连接暂时中断。",
    reconnectBannerSub: "正在自动重连，当前页面内容不会被覆盖。",
    reconnectPendingSub: "{n} 条内容已暂存在本机，恢复连接后自动补发。",
    ramMeta: "仅驻留内存 · {n} 条",
    filesMeta: "{n} 个文件 · {s}",
    emptyClips: "暂无剪贴记录，在上方输入或粘贴即可同步给其他设备。",
    emptyFiles: "文件箱为空，拖拽文件或直接粘贴截图即可跨设备传输。",
    emptySnips: "没有匹配的常用片段。",
    justNow: "刚刚",
    secAgo: "{n} 秒前",
    minAgo: "{n} 分钟前",
    hrAgo: "{n} 小时前",
    pendingTag: "待发送",
    renamedTag: "同名已重命名",
    queuedTag: "等待上传...",
    expandMore: "展开全文（{n} 字符）",
    collapse: "收起",
    online: "在线",
    idle: "空闲",
    hostTag: "主机",
    undo: "撤销",
    removedClip: "已删除该条剪贴",
    clearedClips: "剪贴流已清空",
    restoredClip: "已恢复",
    copyManual: "浏览器限制自动复制（非 HTTPS），已为你选中全文，请按 Cmd/Ctrl+C。",
    emptyVal: "内容为空",
    uploaded: "已上传：",
    uploadedRenamed: "已上传（同名重命名）：",
    uploadCanceled: "已取消上传",
    uploadTooLarge: "超出单文件上传限制：",
    clipTooLarge: "文本超出 2 MB 剪贴板限制",
    confirmDelFile: "确定从中转箱删除该文件？",
    deleted: "已删除：",
    deleteFailed: "删除失败",
    confirmDelSnip: "确定删除片段：",
    discardConfirm: "放弃尚未保存的修改？",
    titleRequired: "请填写片段标题",
    saved: "片段已保存",
    saveFailed: "保存失败",
    imported: "已导入片段数：",
    importFailed: "导入失败：",
    qrTooLong: "当前访问地址超过二维码长度上限（134 字节），请直接复制下方链接。",
    thisDevice: "本机",
    deviceFallback: "设备",
    reloadBtn: "刷新页面",
    staleSessionBannerTitle: "服务已重启为新会话。",
    staleSessionBannerSub: "{n} 条旧会话未发送内容已暂停自动发送，保留在下方供手动复制或删除；当前可继续使用新会话。",
    dismissHeldBtn: "忽略",
    staleTag: "旧会话未发送",
    tooLargeTag: "未发送 · 超出限制",
    confirmReplaceSnips: "该导入文件将覆盖清空当前全部片段，确定继续？",
    deleteClipLabel: "删除剪贴",
    deleteFileLabel: "删除文件",
    editSnipLabel: "编辑片段",
    deleteSnipLabel: "删除片段",
    closeDialogLabel: "关闭",
    toggleThemeLabel: "切换主题"
  }
};

const $ = (s) => document.querySelector(s);
const el = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
};
const svg = (paths) => {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("fill", "none");
  s.setAttribute("stroke", "currentColor"); s.setAttribute("stroke-width", "1.8");
  s.setAttribute("stroke-linecap", "round"); s.setAttribute("stroke-linejoin", "round");
  s.setAttribute("class", "ic"); s.innerHTML = paths; return s;
};
const IC = {
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  check: '<polyline points="20 6 9 17 4 12"/>',
  dl: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
  img: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>',
  pkg: '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><polyline points="14 2 14 8 20 8"/>',
  moon: '<path d="M21 12.79A9 9 0 1 1 11.21 3a7 7 0 0 0 9.79 9.79z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>'
};

const isCoarse = matchMedia("(pointer: coarse)").matches;
function safeStoreGet(k) { try { return localStorage.getItem(k); } catch (_) { return null; } }
function safeStoreSet(k, v) { try { localStorage.setItem(k, v); } catch (_) {} }

// Read old preferences on the same origin without changing the old keys.
function readPreference(name) {
  return safeStoreGet("sendacorn_" + name) || safeStoreGet("landesk_" + name);
}

let clientId = readPreference("cid");
if (!clientId || !/^[A-Za-z0-9_-]{4,32}$/.test(clientId)) {
  clientId = "c" + Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
}
safeStoreSet("sendacorn_cid", clientId);

let lang = readPreference("lang") || ((navigator.language || "").toLowerCase().startsWith("zh") ? "zh" : "en");
const t = (k, vars) => {
  let s = (I18N[lang] && I18N[lang][k]) || I18N.en[k] || k;
  if (vars && typeof s === "string") {
    Object.keys(vars).forEach((vk) => { s = s.replace("{" + vk + "}", String(vars[vk])); });
  }
  return s;
};

let theme = readPreference("theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
function applyTheme(next) {
  theme = next;
  document.documentElement.dataset.theme = next;
  $("#themeIc").innerHTML = next === "dark" ? IC.sun : IC.moon;
  safeStoreSet("sendacorn_theme", next);
}

function fmtSize(n) {
  let v = Number(n) || 0;
  for (const u of ["B", "KB", "MB", "GB"]) {
    if (v < 1024) return (u === "B" ? v : v.toFixed(1)) + " " + u;
    v /= 1024;
  }
  return v.toFixed(2) + " TB";
}
function fmtAgo(unixSec) {
  if (!unixSec) return "";
  const s = Math.max(0, Math.round(Date.now() / 1000 - unixSec));
  if (s < 10) return t("justNow");
  if (s < 60) return t("secAgo", { n: s });
  if (s < 3600) return t("minAgo", { n: Math.floor(s / 60) });
  return t("hrAgo", { n: Math.floor(s / 3600) });
}
function fileGlyph(name) {
  const ext = (name.split(".").pop() || "").toLowerCase();
  if (["png", "jpg", "jpeg", "heic", "webp", "gif", "svg", "bmp"].includes(ext)) return IC.img;
  if (["zip", "tar", "gz", "tgz", "dmg", "exe", "pkg", "iso", "7z", "rar", "xz"].includes(ext)) return IC.pkg;
  return IC.file;
}

// Runtime state
let netState = "ok"; // ok | reconnecting | expired
let sessionId = null;
let lastClipSeq = -1;
let lastSnipSeq = -1;
let maxUploadBytes = null;
let maxClipboardBytes = 2 * 1024 * 1024;
let snippetsPersisted = true;
let serverClips = [];
let pendingClips = [];
let heldClips = [];
let staleBannerDismissed = false;
let expandedClips = new Set();
let filesCache = [];
let uploadQueue = [];
let activeUpload = null;
let snippetsCache = [];
let devicesCache = [];
let activeTag = "";
let editingId = null;
let editSnapshot = "";
let qrOpener = null;
let editOpener = null;
let isPolling = false;
let isFlushingClips = false;
let currentView = "desk";

async function apiFetch(url, opts, timeoutMs) {
  const ctrl = new AbortController();
  const tid = setTimeout(() => ctrl.abort(), timeoutMs || 5000);
  const headers = Object.assign({ "X-SendAcorn-Client": clientId }, (opts && opts.headers) || {});
  try {
    return await fetch(url, Object.assign({}, opts || {}, { headers, signal: ctrl.signal }));
  } finally {
    clearTimeout(tid);
  }
}

// Toast with optional Undo
let toastTimer = null;
function toast(msg, undoFn) {
  $("#toastMsg").textContent = msg;
  const u = $("#toastUndo");
  u.textContent = t("undo");
  u.hidden = !undoFn;
  u.onclick = undoFn ? () => { undoFn(); $("#toast").classList.remove("show"); } : null;
  $("#toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("#toast").classList.remove("show"), undoFn ? 5000 : 2400);
}

// Honest copy
function copyText(text, btn, fallbackNode) {
  if (!text) { toast(t("emptyVal")); return; }
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(() => flashCopied(btn), () => fallbackCopy(text, btn, fallbackNode));
  } else {
    fallbackCopy(text, btn, fallbackNode);
  }
}
function fallbackCopy(text, btn, fallbackNode) {
  const ta = el("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.cssText = "position:fixed;top:0;left:0;opacity:0;font-size:16px;pointer-events:none";
  document.body.append(ta);
  ta.focus();
  ta.setSelectionRange(0, text.length);
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (_) { ok = false; }
  ta.remove();
  if (ok) {
    flashCopied(btn);
  } else {
    if (fallbackNode) {
      const range = document.createRange();
      range.selectNodeContents(fallbackNode);
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
    }
    toast(t("copyManual"));
  }
}
function flashCopied(btn) {
  if (!btn || btn.dataset.busy) return;
  btn.dataset.busy = "1";
  const origHtml = btn.innerHTML;
  btn.classList.add("ok");
  btn.replaceChildren(svg(IC.check), el("span", null, t("copiedBtn")));
  setTimeout(() => {
    btn.classList.remove("ok");
    btn.innerHTML = origHtml;
    delete btn.dataset.busy;
  }, 1300);
}

// Render Status & Banners
function renderStatus() {
  const btn = $("#connBtn"), txt = $("#connText"), host = $("#bannerHost");
  btn.className = "conn-btn" + (netState === "reconnecting" ? " warn" : netState === "expired" ? " err" : "");
  const onlineCount = devicesCache.filter((d) => d.online).length;
  if (netState === "ok") {
    txt.textContent = onlineCount > 1 ? t("connectedMany", { n: onlineCount }) : t("connectedOne");
  } else if (netState === "reconnecting") {
    txt.textContent = t("reconnecting");
  } else {
    txt.textContent = t("expired");
  }

  host.replaceChildren();
  if (netState === "expired") {
    const b = el("div", "banner err");
    const m = el("div", "banner-main");
    const wrap = el("div");
    wrap.append(el("b", null, t("expiredBannerTitle")), document.createTextNode(" "), el("span", null, t("expiredBannerSub")));
    m.append(wrap);
    const reload = el("button", "btn sm", t("reloadBtn"));
    reload.type = "button";
    reload.onclick = () => location.reload();
    b.append(m, reload);
    host.append(b);
  } else if (netState === "reconnecting") {
    const b = el("div", "banner warn");
    const m = el("div", "banner-main");
    const wrap = el("div");
    const sub = pendingClips.length
      ? t("reconnectPendingSub", { n: pendingClips.length })
      : t("reconnectBannerSub");
    wrap.append(el("b", null, t("reconnectBannerTitle")), document.createTextNode(" "), el("span", null, sub));
    m.append(wrap);
    b.append(m);
    host.append(b);
  }

  const staleCount = heldClips.filter((c) => c.reason === "session").length;
  if (netState !== "expired" && staleCount && !staleBannerDismissed) {
    const b = el("div", "banner warn");
    const m = el("div", "banner-main");
    const wrap = el("div");
    wrap.append(
      el("b", null, t("staleSessionBannerTitle")),
      document.createTextNode(" "),
      el("span", null, t("staleSessionBannerSub", { n: staleCount }))
    );
    m.append(wrap);
    const dismiss = el("button", "btn sm", t("dismissHeldBtn"));
    dismiss.type = "button";
    dismiss.onclick = () => {
      staleBannerDismissed = true;
      renderStatus();
    };
    b.append(m, dismiss);
    host.append(b);
  }

  $("#draft").disabled = netState === "expired";
  updateSendBtn();
}

function handleSessionChange(nextSessionId) {
  if (!nextSessionId) return false;
  if (!sessionId) {
    sessionId = nextSessionId;
    return false;
  }
  if (sessionId === nextSessionId) return false;
  sessionId = nextSessionId;
  lastClipSeq = -1;
  lastSnipSeq = -1;
  serverClips = [];
  expandedClips.clear();
  if (pendingClips.length) {
    heldClips = [
      ...pendingClips.map((p) => ({ id: p.id, text: p.text, created_at: p.created_at, reason: "session" })),
      ...heldClips
    ];
    pendingClips = [];
    staleBannerDismissed = false;
  }
  return true;
}

// Render Clip Stream
function renderClips() {
  const combined = [
    ...pendingClips.map((p) => ({ id: p.id, text: p.text, device: t("thisDevice"), created_at: p.created_at, kind: "pending" })),
    ...heldClips.map((h) => ({ id: h.id, text: h.text, device: t("thisDevice"), created_at: h.created_at, kind: "held", reason: h.reason })),
    ...serverClips.map((c) => ({ id: c.id, text: c.text, device: c.device || t("deviceFallback"), created_at: c.created_at, kind: "server" }))
  ];
  $("#clipMeta").textContent = t("ramMeta", { n: combined.length });
  const list = $("#clipList");
  if (!combined.length) {
    list.replaceChildren(el("li", "empty", t("emptyClips")));
    return;
  }
  list.replaceChildren(...combined.map((c) => {
    const li = el("li", "clip-row");
    li.dataset.id = c.id;
    li.dataset.pending = c.kind === "pending" ? "1" : (c.kind === "held" ? "held" : "0");
    const head = el("div", "item-head");
    const meta = el("div", "item-meta");
    meta.append(el("span", "item-from", c.device));
    const agoStr = fmtAgo(c.created_at);
    if (agoStr) meta.append(el("span", null, "·"), el("span", null, agoStr));
    if (c.kind === "pending") meta.append(el("span", "item-state", "· " + t("pendingTag")));
    else if (c.kind === "held") meta.append(el("span", "item-state", "· " + (c.reason === "tooLarge" ? t("tooLargeTag") : t("staleTag"))));

    const ops = el("div", "item-ops");
    const copyBtn = el("button", "btn sm"); copyBtn.type = "button"; copyBtn.dataset.act = "copy";
    copyBtn.append(svg(IC.copy), el("span", null, t("copyBtn")));
    const delBtn = el("button", "btn sm quiet icon danger"); delBtn.type = "button"; delBtn.dataset.act = "del";
    delBtn.setAttribute("aria-label", t("deleteClipLabel"));
    delBtn.title = t("deleteClipLabel");
    delBtn.append(svg(IC.x));
    ops.append(copyBtn, delBtn);
    head.append(meta, ops);

    const pre = el("pre", "code-block", c.text);
    const isLong = c.text.split("\n").length > 5 || c.text.length > 280;
    const isExp = expandedClips.has(c.id);
    if (isLong && !isExp) pre.classList.add("clamp");
    li.append(head, pre);
    if (isLong) {
      const expBtn = el("button", "expand-link", isExp ? t("collapse") : t("expandMore", { n: c.text.length }));
      expBtn.type = "button"; expBtn.dataset.act = "expand";
      li.append(expBtn);
    }
    return li;
  }));
}

$("#clipList").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  const row = b.closest("[data-id]");
  const id = row.dataset.id;
  const kind = row.dataset.pending;
  const item = kind === "1"
    ? pendingClips.find((c) => c.id === id)
    : kind === "held"
      ? heldClips.find((c) => c.id === id)
      : serverClips.find((c) => c.id === id);
  if (!item) return;

  if (b.dataset.act === "copy") {
    copyText(item.text, b, row.querySelector("pre"));
  } else if (b.dataset.act === "expand") {
    if (expandedClips.has(id)) expandedClips.delete(id); else expandedClips.add(id);
    renderClips();
  } else if (b.dataset.act === "del") {
    const savedText = item.text;
    if (kind === "1") {
      pendingClips = pendingClips.filter((c) => c.id !== id);
      expandedClips.delete(id);
      renderClips(); renderStatus();
      toast(t("removedClip"));
      return;
    }
    if (kind === "held") {
      heldClips = heldClips.filter((c) => c.id !== id);
      expandedClips.delete(id);
      renderClips(); renderStatus();
      toast(t("removedClip"));
      return;
    }
    try {
      const res = await apiFetch(API_CLIP + "/" + encodeURIComponent(id), { method: "DELETE" }, 5000);
      if (res.status === 404) {
        serverClips = serverClips.filter((c) => c.id !== id);
        expandedClips.delete(id);
        renderClips();
        pollState();
        return;
      }
      if (!res.ok) { toast(t("deleteFailed")); return; }
      const data = await res.json();
      expandedClips.delete(id);
      if (handleSessionChange(data.session_id)) {
        renderClips(); renderStatus();
        pollState();
        return;
      }
      serverClips = serverClips.filter((c) => c.id !== id);
      if (typeof data.seq === "number" && data.seq === lastClipSeq + 1) {
        lastClipSeq = data.seq;
      } else {
        pollState();
      }
      renderClips();
      toast(t("removedClip"), () => {
        sendClipText(savedText).then(() => toast(t("restoredClip")));
      });
    } catch (_) {
      toast(t("deleteFailed"));
    }
  }
});

$("#clearClipsBtn").addEventListener("click", async () => {
  if (!serverClips.length && !pendingClips.length && !heldClips.length) return;
  const backup = serverClips.length ? serverClips[0].text : null;
  const reqSessionId = sessionId;
  const pendingIds = new Set(pendingClips.map((c) => c.id));
  const heldIds = new Set(heldClips.map((c) => c.id));
  try {
    const res = await apiFetch(API_CLIP, { method: "DELETE" }, 5000);
    if (res.status === 404) {
      netState = "expired";
      renderStatus();
      return;
    }
    if (!res.ok) {
      toast(t("deleteFailed"));
      return;
    }
    const data = await res.json();
    if (reqSessionId && sessionId && reqSessionId !== sessionId) {
      return;
    }
    if (handleSessionChange(data.session_id)) {
      renderClips(); renderStatus();
      pollState();
      return;
    }
    if (reqSessionId && data.session_id && reqSessionId !== data.session_id) {
      renderClips(); renderStatus();
      pollState();
      return;
    }
    pendingClips = pendingClips.filter((c) => !pendingIds.has(c.id));
    heldClips = heldClips.filter((c) => !heldIds.has(c.id));
    pendingIds.forEach((id) => expandedClips.delete(id));
    heldIds.forEach((id) => expandedClips.delete(id));
    if (typeof data.seq === "number" && data.seq >= lastClipSeq) {
      lastClipSeq = data.seq;
      serverClips.forEach((c) => expandedClips.delete(c.id));
      serverClips = [];
      renderClips(); renderStatus();
      toast(t("clearedClips"), backup ? () => sendClipText(backup) : null);
    } else {
      renderClips(); renderStatus();
      pollState();
    }
  } catch (_) {
    toast(t("reconnecting"));
  }
});

// Composer & Pending Flush
const draft = $("#draft");
function updateSendBtn() { $("#sendBtn").disabled = !draft.value.trim() || netState === "expired"; }
function resizeDraft() { draft.style.height = "auto"; draft.style.height = Math.min(draft.scrollHeight, 200) + "px"; }

draft.addEventListener("input", () => { resizeDraft(); updateSendBtn(); });
draft.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229 && !isCoarse) {
    e.preventDefault();
    submitDraft();
  }
});
draft.addEventListener("paste", (e) => {
  const fl = e.clipboardData && e.clipboardData.files;
  if (fl && fl.length) {
    e.preventDefault();
    const stamped = Array.from(fl).map((f) => {
      if (!f.name || f.name === "image.png") {
        const d = new Date();
        const pad = (x) => String(x).padStart(2, "0");
        const ts = `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`;
        return new File([f], `screenshot-${ts}.png`, { type: f.type || "image/png" });
      }
      return f;
    });
    enqueueFiles(stamped);
  }
});
$("#sendBtn").addEventListener("click", submitDraft);

function submitDraft() {
  const text = draft.value;
  if (!text.trim() || netState === "expired") return;
  if (new TextEncoder().encode(JSON.stringify({ text })).length > maxClipboardBytes) {
    toast(t("clipTooLarge"));
    return;
  }
  draft.value = ""; resizeDraft(); updateSendBtn();
  sendClipText(text);
}

async function sendClipText(text) {
  const pid = "p-" + Math.random().toString(36).slice(2, 10);
  pendingClips.unshift({ id: pid, text, created_at: Math.floor(Date.now() / 1000) });
  renderClips(); renderStatus();
  if (netState === "reconnecting") {
    await pollState();
    return;
  }
  await flushPendingClips();
}

async function flushPendingClips() {
  if (isFlushingClips || !pendingClips.length || netState === "expired") return;
  isFlushingClips = true;
  try {
    while (pendingClips.length) {
      const next = pendingClips[pendingClips.length - 1];
      const sentSessionId = sessionId;
      const res = await apiFetch(API_CLIP, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: next.text })
      }, 6000);
      if (res.status === 404) {
        netState = "expired";
        renderStatus();
        break;
      }
      if (res.status === 413) {
        const stillPending = pendingClips.some((c) => c.id === next.id);
        pendingClips = pendingClips.filter((c) => c.id !== next.id);
        if (stillPending) {
          if (!draft.value) {
            draft.value = next.text;
            resizeDraft();
            updateSendBtn();
          } else {
            heldClips.unshift({ id: next.id, text: next.text, created_at: next.created_at, reason: "tooLarge" });
          }
        }
        toast(t("clipTooLarge"));
        renderClips(); renderStatus();
        continue;
      }
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      pendingClips = pendingClips.filter((c) => c.id !== next.id);
      netState = "ok";
      if (sentSessionId && data.session_id && sentSessionId !== data.session_id) {
        handleSessionChange(data.session_id);
        if (typeof data.seq === "number") lastClipSeq = data.seq;
        if (Array.isArray(data.items)) serverClips = data.items;
        renderClips(); renderStatus();
        pollState();
        break;
      }
      if (!sessionId && data.session_id) sessionId = data.session_id;
      if (typeof data.seq === "number" && data.seq >= lastClipSeq) {
        lastClipSeq = data.seq;
        if (Array.isArray(data.items)) serverClips = data.items;
      }
      renderClips(); renderStatus();
    }
  } catch (_) {
    if (netState !== "expired") {
      netState = "reconnecting";
      renderStatus();
    }
  } finally {
    isFlushingClips = false;
  }
}

// Files & Serial Upload Queue
function cleanClientFilename(name) {
  let out = String(name || "file").replace(/[<>:"|?*\x00-\x1f\x7f\\/]+/g, "_").replace(/^\.+|\.+$/g, "").trim();
  if (!out) out = "upload";
  const enc = new TextEncoder();
  if (enc.encode(out).length > 180) {
    const dot = out.lastIndexOf(".");
    const ext = dot > 0 && out.length - dot <= 16 ? out.slice(dot) : "";
    const chars = Array.from(ext ? out.slice(0, dot) : out);
    while (chars.length > 1 && enc.encode(chars.join("") + ext).length > 180) chars.pop();
    out = chars.join("") + ext;
  }
  return out;
}

function renderFiles() {
  const totalBytes = filesCache.reduce((a, f) => a + (Number(f.size) || 0), 0);
  const count = filesCache.length;
  $("#fileMeta").textContent = t("filesMeta", { n: count, s: fmtSize(totalBytes) });
  $("#mFileCount").textContent = String(count);

  const dropSub = $("#dropSub");
  dropSub.textContent = maxUploadBytes
    ? t("dropHint") + " · " + t("dropLimitPrefix") + fmtSize(maxUploadBytes)
    : t("dropHint");

  const list = $("#fileList");
  const rows = [];

  const transfers = (activeUpload ? [activeUpload] : []).concat(uploadQueue);
  transfers.forEach((job) => {
    const li = el("li", "file-row");
    li.dataset.job = job.id;
    const ico = el("div", "ftype"); ico.append(svg(fileGlyph(job.name)));
    const info = el("div", "finfo");
    const nameEl = el("div", "fname", job.name); nameEl.title = job.name;
    const meta = el("div", "fmeta");
    if (job.active) {
      meta.append(el("span", null, `${job.pct}% · ${fmtSize(job.speed)}/s · ${fmtSize(job.file.size)}`));
      const prog = el("div", "prog");
      const fill = el("i"); fill.style.width = job.pct + "%";
      prog.append(fill);
      info.append(nameEl, meta, prog);
    } else {
      meta.append(el("span", null, t("queuedTag") + " · " + fmtSize(job.file.size)));
      info.append(nameEl, meta);
    }
    const ops = el("div", "fops");
    const cancel = el("button", "btn sm quiet danger", t("cancelBtn"));
    cancel.type = "button"; cancel.dataset.act = "cancel-job";
    ops.append(cancel);
    li.append(ico, info, ops);
    rows.push(li);
  });

  filesCache.forEach((f) => {
    const li = el("li", "file-row");
    li.dataset.name = f.name;
    const ico = el("div", "ftype"); ico.append(svg(fileGlyph(f.name)));
    const info = el("div", "finfo");
    const nameEl = el("div", "fname", f.name); nameEl.title = f.name;
    const meta = el("div", "fmeta");
    meta.append(el("span", null, fmtSize(f.size)));
    if (f.device) meta.append(el("span", null, "·"), el("span", null, f.device));
    meta.append(el("span", null, "·"), el("span", null, f.mtime_str));
    info.append(nameEl, meta);
    if (f.renamed) {
      const noteLine = el("div", "fmeta");
      noteLine.append(el("span", "note", t("renamedTag")));
      info.append(noteLine);
    }

    const ops = el("div", "fops");
    const dl = el("a", "btn sm");
    dl.href = API_FILES + "/" + encodeURIComponent(f.name);
    dl.setAttribute("download", f.name);
    dl.append(svg(IC.dl), el("span", null, t("downloadBtn")));

    const del = el("button", "btn sm quiet icon danger");
    del.type = "button"; del.dataset.act = "del-file";
    del.setAttribute("aria-label", t("deleteFileLabel"));
    del.title = t("deleteFileLabel");
    del.append(svg(IC.x));
    ops.append(dl, del);
    li.append(ico, info, ops);
    rows.push(li);
  });

  if (!rows.length) {
    list.replaceChildren(el("li", "empty", t("emptyFiles")));
  } else {
    list.replaceChildren(...rows);
  }
}

$("#fileList").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  const row = b.closest("li");
  if (b.dataset.act === "cancel-job") {
    const jid = row.dataset.job;
    if (activeUpload && activeUpload.id === jid) {
      activeUpload.aborted = true;
      if (activeUpload.xhr) activeUpload.xhr.abort();
    } else {
      uploadQueue = uploadQueue.filter((j) => j.id !== jid);
      renderFiles();
    }
    return;
  }
  if (b.dataset.act === "del-file") {
    const fname = row.dataset.name;
    if (!confirm(t("confirmDelFile") + "\n" + fname)) return;
    try {
      const res = await apiFetch(API_FILES + "/" + encodeURIComponent(fname), { method: "DELETE" }, 5000);
      if (res.ok) {
        filesCache = filesCache.filter((f) => f.name !== fname);
        renderFiles();
        toast(t("deleted") + fname);
      } else {
        let msg = t("deleteFailed");
        try { const d = await res.json(); if (d.error) msg = d.error; } catch (_) {}
        toast(msg);
      }
    } catch (_) {
      toast(t("deleteFailed"));
    }
  }
});

function enqueueFiles(fileList) {
  const arr = Array.from(fileList || []);
  for (const file of arr) {
    if (maxUploadBytes !== null && file.size > maxUploadBytes) {
      toast(t("uploadTooLarge") + file.name + " (" + fmtSize(maxUploadBytes) + ")");
      continue;
    }
    uploadQueue.push({
      id: "u-" + Math.random().toString(36).slice(2, 10),
      file,
      name: cleanClientFilename(file.name),
      pct: 0,
      speed: 0,
      active: false,
      aborted: false,
      xhr: null
    });
  }
  renderFiles();
  drainUploadQueue();
}

function runSingleUpload(job) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    job.xhr = xhr;
    job.active = true;
    const startTs = Date.now();
    renderFiles();

    xhr.open("PUT", API_FILES + "/" + encodeURIComponent(job.name), true);
    xhr.setRequestHeader("X-SendAcorn-Client", clientId);
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable && ev.total > 0) {
        job.pct = Math.min(100, Math.round((ev.loaded / ev.total) * 100));
        const elapsed = Math.max((Date.now() - startTs) / 1000, 0.1);
        job.speed = ev.loaded / elapsed;
        renderFiles();
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        let data = {};
        try { data = JSON.parse(xhr.responseText || "{}"); } catch (_) {}
        resolve(data);
      } else {
        let msg = "HTTP " + xhr.status;
        try { const d = JSON.parse(xhr.responseText || "{}"); if (d.error) msg = d.error; } catch (_) {}
        reject(new Error(msg));
      }
    };
    xhr.onabort = () => reject(new Error("ABORTED"));
    xhr.onerror = () => reject(new Error("Network error"));
    xhr.send(job.file);
  });
}

async function drainUploadQueue() {
  if (activeUpload || !uploadQueue.length) return;
  while (uploadQueue.length) {
    activeUpload = uploadQueue.shift();
    try {
      const res = await runSingleUpload(activeUpload);
      const savedName = res.name || activeUpload.name;
      toast((res.renamed ? t("uploadedRenamed") : t("uploaded")) + savedName);
    } catch (err) {
      if (activeUpload.aborted || err.message === "ABORTED") {
        toast(t("uploadCanceled"));
      } else {
        toast(activeUpload.name + ": " + err.message);
      }
    } finally {
      activeUpload = null;
      renderFiles();
      await pollState();
    }
  }
}

$("#pickFileBtn").addEventListener("click", () => $("#fileInput").click());
$("#dropzone").addEventListener("click", () => $("#fileInput").click());
$("#dropzone").addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("#fileInput").click(); } });
$("#fileInput").addEventListener("change", () => { enqueueFiles($("#fileInput").files); $("#fileInput").value = ""; });

let dragDepth = 0;
window.addEventListener("dragenter", (e) => {
  if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files")) {
    e.preventDefault();
    dragDepth++;
    $("#dropMask").hidden = false;
  }
});
window.addEventListener("dragover", (e) => { if (dragDepth > 0) e.preventDefault(); });
window.addEventListener("dragleave", () => {
  if (dragDepth > 0 && --dragDepth === 0) $("#dropMask").hidden = true;
});
window.addEventListener("drop", (e) => {
  e.preventDefault();
  dragDepth = 0;
  $("#dropMask").hidden = true;
  if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
    enqueueFiles(e.dataTransfer.files);
  }
});

// Snippets
async function loadSnippets() {
  const reqSession = sessionId;
  try {
    const res = await apiFetch(API_SNIPS + "?t=" + Date.now(), {}, 5000);
    if (!res.ok) return;
    const data = await res.json();
    if (reqSession && sessionId && reqSession !== sessionId) return;
    if (typeof data.seq === "number" && data.seq < lastSnipSeq) return;
    lastSnipSeq = data.seq;
    snippetsPersisted = !!data.persisted;
    snippetsCache = data.snippets || [];
    renderSnippets();
  } catch (_) {}
}

function renderSnippets() {
  $("#snipCount").textContent = String(snippetsCache.length);
  $("#persistBanner").hidden = snippetsPersisted;

  const uniqueTags = [...new Set(snippetsCache.map((s) => s.tag))];
  if (activeTag && !uniqueTags.includes(activeTag)) activeTag = "";
  const tabs = [{ val: "", label: t("allTag") }, ...uniqueTags.map((tg) => ({ val: tg, label: tg }))];
  $("#tagTabs").replaceChildren(...tabs.map((tb) => {
    const b = el("button", tb.val === activeTag ? "on" : "", tb.label);
    b.type = "button";
    b.onclick = () => { activeTag = tb.val; renderSnippets(); };
    return b;
  }));

  const q = ($("#snipSearch").value || "").trim().toLowerCase();
  const filtered = snippetsCache.filter((s) => {
    if (activeTag && s.tag !== activeTag) return false;
    if (!q) return true;
    return (s.tag + " " + s.title + " " + s.content).toLowerCase().includes(q);
  });

  const grid = $("#snipGrid");
  if (!filtered.length) {
    grid.replaceChildren(el("div", "empty", t("emptySnips")));
    return;
  }
  grid.replaceChildren(...filtered.map((s) => {
    const card = el("article", "snip-card");
    card.dataset.id = s.id;
    const head = el("div", "snip-head");
    const titles = el("div");
    titles.append(el("div", "snip-title", s.title), el("div", "snip-cat", s.tag));

    const ops = el("div", "item-ops");
    const cp = el("button", "btn sm"); cp.type = "button"; cp.dataset.act = "copy";
    cp.append(svg(IC.copy), el("span", null, t("copyBtn")));
    const ed = el("button", "btn sm quiet icon"); ed.type = "button"; ed.dataset.act = "edit";
    ed.setAttribute("aria-label", t("editSnipLabel"));
    ed.title = t("editSnipLabel");
    ed.append(svg(IC.edit));
    const dl = el("button", "btn sm quiet icon danger"); dl.type = "button"; dl.dataset.act = "del";
    dl.setAttribute("aria-label", t("deleteSnipLabel"));
    dl.title = t("deleteSnipLabel");
    dl.append(svg(IC.x));
    ops.append(cp, ed, dl);

    head.append(titles, ops);
    card.append(head, el("pre", "code-block", s.content));
    return card;
  }));
}

$("#snipSearch").addEventListener("input", renderSnippets);
$("#snipGrid").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  const card = b.closest("[data-id]");
  const id = card.dataset.id;
  const item = snippetsCache.find((s) => s.id === id);
  if (!item) return;

  if (b.dataset.act === "copy") {
    copyText(item.content, b, card.querySelector("pre"));
  } else if (b.dataset.act === "edit") {
    openEditor(item, b);
  } else if (b.dataset.act === "del") {
    if (!confirm(t("confirmDelSnip") + item.title + "?")) return;
    try {
      const res = await apiFetch(API_SNIPS + "/" + encodeURIComponent(id), { method: "DELETE" }, 5000);
      if (res.ok) {
        toast(t("deleted") + item.title);
        lastSnipSeq = -1;
        await loadSnippets();
      } else {
        toast(t("deleteFailed"));
      }
    } catch (_) {
      toast(t("deleteFailed"));
    }
  }
});

function getFocusable(container) {
  return Array.from(
    container.querySelectorAll(
      'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'
    )
  ).filter((node) => !node.hidden && node.offsetParent !== null);
}

function trapDialogFocus(e, scrim) {
  if (e.key !== "Tab" || scrim.hidden) return;
  const focusables = getFocusable(scrim);
  if (!focusables.length) return;
  const first = focusables[0];
  const last = focusables[focusables.length - 1];
  const active = document.activeElement;
  if (e.shiftKey) {
    if (active === first || !scrim.contains(active)) {
      e.preventDefault();
      last.focus();
    }
  } else {
    if (active === last || !scrim.contains(active)) {
      e.preventDefault();
      first.focus();
    }
  }
}

const snapForm = () => [$("#fTag").value, $("#fTitle").value, $("#fBody").value].join("\u0000");
function openEditor(item, trigger) {
  editOpener = trigger || document.activeElement;
  editingId = item ? item.id : null;
  $("#editHeading").textContent = item ? t("editSnipTitle") : t("newSnipBtn");
  $("#fTag").value = item ? item.tag : "";
  $("#fTitle").value = item ? item.title : "";
  $("#fBody").value = item ? item.content : "";
  editSnapshot = snapForm();
  $("#editDialog").hidden = false;
  $("#fTitle").focus();
}
function closeEditor(force) {
  if ($("#editDialog").hidden) return;
  if (!force && snapForm() !== editSnapshot && !confirm(t("discardConfirm"))) return;
  editingId = null;
  $("#editDialog").hidden = true;
  const opener = editOpener;
  editOpener = null;
  if (opener && typeof opener.focus === "function" && opener.isConnected) opener.focus();
}

$("#newSnipBtn").addEventListener("click", (e) => openEditor(null, e.currentTarget));
$("#saveSnipBtn").addEventListener("click", async () => {
  const title = $("#fTitle").value.trim();
  const content = $("#fBody").value;
  if (!title && !content.trim()) { $("#fTitle").focus(); toast(t("titleRequired")); return; }
  const btn = $("#saveSnipBtn");
  btn.disabled = true;
  try {
    const payload = {
      tag: $("#fTag").value.trim() || "General",
      title: title || "Untitled",
      content
    };
    const url = editingId ? (API_SNIPS + "/" + encodeURIComponent(editingId)) : API_SNIPS;
    const method = editingId ? "PUT" : "POST";
    const res = await apiFetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }, 5000);
    if (!res.ok) {
      let msg = t("saveFailed");
      try { const d = await res.json(); if (d.error) msg = d.error; } catch (_) {}
      toast(msg);
      return;
    }
    closeEditor(true);
    toast(t("saved"));
    lastSnipSeq = -1;
    await loadSnippets();
  } catch (_) {
    toast(t("saveFailed"));
  } finally {
    btn.disabled = false;
  }
});

function exportSnippets() {
  const blob = new Blob([JSON.stringify(snippetsCache, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "sendacorn-snippets.json";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}
$("#exportBtn").addEventListener("click", exportSnippets);
$("#exportBannerBtn").addEventListener("click", exportSnippets);
$("#importBtn").addEventListener("click", () => $("#snipImportInput").click());
$("#snipImportInput").addEventListener("change", async () => {
  const input = $("#snipImportInput");
  const f = input.files[0];
  input.value = "";
  if (!f) return;
  try {
    const raw = JSON.parse(await f.text());
    if (raw && typeof raw === "object" && !Array.isArray(raw) && raw.replace === true) {
      if (!confirm(t("confirmReplaceSnips"))) return;
    }
    const res = await apiFetch(API_SNIPS + "/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(raw)
    }, 5000);
    if (!res.ok) {
      let msg = "HTTP " + res.status;
      try { const d = await res.json(); if (d.error) msg = d.error; } catch (_) {}
      toast(t("importFailed") + msg);
      return;
    }
    const d = await res.json();
    toast(t("imported") + d.imported);
    lastSnipSeq = -1;
    await loadSnippets();
  } catch (err) {
    toast(t("importFailed") + (err && err.message ? err.message : "Invalid JSON"));
  }
});

// QR & Devices Modal
function renderDevices() {
  const host = $("#deviceRows");
  if (!devicesCache.length) {
    host.replaceChildren(el("div", "dev-row", t("connectedOne")));
    return;
  }
  host.replaceChildren(...devicesCache.map((d) => {
    const row = el("div", "dev-row");
    const left = el("div");
    left.append(el("strong", null, d.label));
    if (d.is_host) left.append(document.createTextNode(" · " + t("hostTag")));
    const st = el("span", "dev-status" + (d.online ? "" : " idle"));
    st.append(el("i"), el("span", null, d.online ? t("online") : t("idle")));
    row.append(left, st);
    return row;
  }));
}

function openQrDialog(trigger) {
  qrOpener = trigger || document.activeElement;
  const img = $("#qrImg");
  const errBox = $("#qrErr");
  img.hidden = false;
  errBox.hidden = true;
  img.onerror = () => {
    img.hidden = true;
    errBox.textContent = t("qrTooLong");
    errBox.hidden = false;
  };
  img.src = API_QR + "?t=" + Date.now();
  renderDevices();
  $("#qrDialog").hidden = false;
  const focusables = getFocusable($("#qrDialog"));
  if ($("#copyUrlBtn") && !$("#copyUrlBtn").disabled) $("#copyUrlBtn").focus();
  else if (focusables.length) focusables[0].focus();
}
function closeQrDialog() {
  if ($("#qrDialog").hidden) return;
  $("#qrDialog").hidden = true;
  const opener = qrOpener;
  qrOpener = null;
  if (opener && typeof opener.focus === "function" && opener.isConnected) opener.focus();
}
$("#qrOpenBtn").addEventListener("click", (e) => openQrDialog(e.currentTarget));
$("#connBtn").addEventListener("click", (e) => openQrDialog(e.currentTarget));
$("#copyUrlBtn").addEventListener("click", (e) => copyText($("#lanUrl").textContent, e.currentTarget));
$("#brandLink").addEventListener("click", (e) => { e.preventDefault(); switchView("desk"); });

document.addEventListener("click", (e) => {
  if (e.target.closest("#qrDialog [data-close]") || e.target === $("#qrDialog")) closeQrDialog();
  if (e.target.closest("#editDialog [data-close]") || e.target === $("#editDialog")) closeEditor(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    closeQrDialog();
    if (!$("#editDialog").hidden) closeEditor(false);
    return;
  }
  if (!$("#editDialog").hidden) trapDialogFocus(e, $("#editDialog"));
  else if (!$("#qrDialog").hidden) trapDialogFocus(e, $("#qrDialog"));
});

// Navigation
function switchView(next) {
  currentView = next;
  const isSnip = next === "snippets";
  $("#view-desk").hidden = isSnip;
  $("#view-snippets").hidden = !isSnip;
  if (next === "clip" || next === "files") $("#view-desk").dataset.m = next;
  document.querySelectorAll(".nav button").forEach((b) => {
    const v = b.dataset.view;
    b.classList.toggle(
      "on",
      v === next || (next === "desk" && v === "clip") || ((next === "clip" || next === "files") && v === "desk")
    );
  });
}
document.querySelectorAll(".nav button").forEach((b) => b.addEventListener("click", () => switchView(b.dataset.view)));

// I18n
function applyI18n() {
  document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  $("#langBtn").textContent = lang === "zh" ? "EN" : "中文";
  document.querySelectorAll("[data-i18n]").forEach((node) => { node.textContent = t(node.dataset.i18n); });
  document.querySelectorAll("[data-i18n-ph]").forEach((node) => { node.placeholder = t(node.dataset.i18nPh); });
  $("#themeBtn").setAttribute("aria-label", t("toggleThemeLabel"));
  document.querySelectorAll(".dialog-head [data-close]").forEach((node) => {
    node.setAttribute("aria-label", t("closeDialogLabel"));
  });
  $("#composerHint").textContent = t("hintEnter");
  const helpList = $("#helpList");
  helpList.replaceChildren(...t("helpSteps").map((step) => el("li", null, step)));
  renderStatus();
  renderClips();
  renderFiles();
  renderSnippets();
  renderDevices();
}
$("#langBtn").addEventListener("click", () => {
  lang = lang === "zh" ? "en" : "zh";
  safeStoreSet("sendacorn_lang", lang);
  applyI18n();
});
$("#themeBtn").addEventListener("click", () => applyTheme(theme === "dark" ? "light" : "dark"));

// Unified state poller
async function pollState() {
  if (isPolling || netState === "expired") return;
  isPolling = true;
  try {
    const params = new URLSearchParams();
    if (sessionId && lastClipSeq >= 0) {
      params.set("session_id", sessionId);
      params.set("clip_seq", String(lastClipSeq));
    }
    params.set("t", String(Date.now()));
    const res = await apiFetch(API_STATE + "?" + params.toString(), {}, 4000);
    if (res.status === 404) {
      netState = "expired";
      renderStatus();
      return;
    }
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();

    const wasReconnecting = netState !== "ok";
    netState = "ok";
    if (data.max_upload_bytes !== undefined) maxUploadBytes = data.max_upload_bytes;
    if (data.max_clipboard_bytes) maxClipboardBytes = data.max_clipboard_bytes;
    if (data.lan_url) $("#lanUrl").textContent = data.lan_url;

    const restarted = handleSessionChange(data.session_id);

    if (data.clip) {
      const clipSeq = typeof data.clip.seq === "number" ? data.clip.seq : -1;
      if (restarted || (!data.clip.unchanged && clipSeq >= lastClipSeq)) {
        lastClipSeq = clipSeq;
        if (Array.isArray(data.clip.items)) serverClips = data.clip.items;
        renderClips();
      }
    } else if (restarted) {
      renderClips();
    }

    if (Array.isArray(data.files)) {
      filesCache = data.files;
      renderFiles();
    }

    if (Array.isArray(data.devices)) {
      devicesCache = data.devices;
      if (!$("#qrDialog").hidden) renderDevices();
    }

    if (data.snippets) {
      snippetsPersisted = !!data.snippets.persisted;
      if (restarted || data.snippets.seq !== lastSnipSeq) {
        await loadSnippets();
      } else {
        $("#persistBanner").hidden = snippetsPersisted;
      }
    }

    renderStatus();
    if (wasReconnecting && !restarted && pendingClips.length) {
      flushPendingClips();
    }
  } catch (_) {
    if (netState !== "expired") {
      netState = "reconnecting";
      renderStatus();
    }
  } finally {
    isPolling = false;
  }
}

document.addEventListener("visibilitychange", () => {
  if (!document.hidden && netState !== "expired") pollState();
});

applyTheme(theme);
applyI18n();
pollState();
loadSnippets();
setInterval(() => { if (!document.hidden && netState !== "expired") pollState(); }, 1500);
setInterval(() => { if (!document.hidden && serverClips.length) renderClips(); }, 30000);
</script>
</body>
</html>"""


def render_index_html(prefix: str, lan_url: str, version: str) -> bytes:
    """Render the self-contained single-page workbench HTML."""
    safe_prefix_js = json.dumps(prefix).replace("</", "<\\/")
    page = (
        _HTML_TEMPLATE
        .replace("__ICON_URI__", _ICON_URI)
        .replace("__FAVICON_URI__", _FAVICON_URI)
        .replace("__PREFIX__", safe_prefix_js)
        .replace("__LAN_URL__", html.escape(lan_url, quote=True))
        .replace("__VERSION__", html.escape(version, quote=True))
    )
    return page.encode("utf-8")
