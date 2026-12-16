"""Self-contained bilingual (EN / ZH) responsive web UI for LanDesk (zero CDN dependencies)."""
from __future__ import annotations

import html
import json


def render_index_html(prefix: str, lan_url: str, version: str) -> bytes:
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>LanDesk · LAN Workbench</title>
<style>
  :root {{
    --bg: #f4f6fb;
    --card: #ffffff;
    --ink: #0f172a;
    --muted: #64748b;
    --line: #e2e8f0;
    --primary: #2563eb;
    --primary-hover: #1d4ed8;
    --primary-soft: #eff6ff;
    --ok: #059669;
    --ok-soft: #ecfdf5;
    --warn: #d97706;
    --warn-soft: #fef3c7;
    --danger: #dc2626;
    --danger-soft: #fef2f2;
    --radius: 14px;
    --shadow: 0 1px 2px rgba(15, 23, 42, 0.04), 0 8px 24px rgba(15, 23, 42, 0.04);
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    line-height: 1.5;
  }}
  .wrap {{ max-width: 1180px; margin: 0 auto; padding: 22px 20px 64px; }}

  /* Header */
  .topbar {{
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 12px; margin-bottom: 18px;
  }}
  .brand {{ display: flex; align-items: center; gap: 12px; }}
  .logo {{
    width: 40px; height: 40px; border-radius: 11px;
    background: linear-gradient(135deg, #2563eb, #4f46e5);
    color: #fff; display: grid; place-items: center;
    font-weight: 800; font-size: 17px; box-shadow: 0 4px 12px rgba(37, 99, 235, 0.25);
  }}
  .brand h1 {{ font-size: 19px; margin: 0; letter-spacing: -0.01em; display: flex; align-items: center; gap: 8px; }}
  .ver {{ font-size: 11px; font-weight: 600; color: var(--primary); background: var(--primary-soft); padding: 2px 7px; border-radius: 999px; }}
  .brand p {{ margin: 2px 0 0; font-size: 12.5px; color: var(--muted); }}
  .pills {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
  .pill {{
    display: inline-flex; align-items: center; gap: 6px;
    background: var(--card); border: 1px solid var(--line);
    padding: 6px 11px; border-radius: 999px; font-size: 12px; color: var(--muted);
  }}
  .dot {{ width: 8px; height: 8px; border-radius: 50%; background: var(--ok); box-shadow: 0 0 0 3px var(--ok-soft); }}
  .dot.warn {{ background: var(--warn); box-shadow: 0 0 0 3px var(--warn-soft); }}
  .dot.err {{ background: var(--danger); box-shadow: 0 0 0 3px var(--danger-soft); }}

  /* Tabs */
  .tabs {{
    display: inline-flex; background: #e8edf5; padding: 4px; border-radius: 11px; margin-bottom: 18px; gap: 4px;
  }}
  .tab {{
    border: none; background: transparent; color: #475569; padding: 8px 16px;
    border-radius: 8px; font-size: 13.5px; font-weight: 600; cursor: pointer; transition: all .15s;
  }}
  .tab.active {{ background: var(--card); color: var(--ink); box-shadow: 0 1px 3px rgba(15, 23, 42, 0.08); }}
  .tab-count {{
    display: inline-block; margin-left: 6px; padding: 1px 7px; border-radius: 999px;
    font-size: 11px; background: var(--primary-soft); color: var(--primary);
  }}

  /* Layout */
  .grid {{ display: grid; grid-template-columns: 1fr 1.15fr; gap: 18px; align-items: start; }}
  @media (max-width: 900px) {{ .grid {{ grid-template-columns: 1fr; }} }}
  .hidden {{ display: none !important; }}

  /* Cards & Buttons */
  .panel {{
    background: var(--card); border: 1px solid var(--line);
    border-radius: var(--radius); padding: 18px; box-shadow: var(--shadow);
  }}
  .panel-head {{
    display: flex; align-items: center; justify-content: space-between;
    gap: 10px; margin-bottom: 12px; flex-wrap: wrap;
  }}
  .panel-title {{ font-size: 15.5px; font-weight: 700; display: flex; align-items: center; gap: 8px; }}
  .panel-sub {{ font-size: 12px; color: var(--muted); }}

  .btn {{
    border: 1px solid transparent; background: var(--primary); color: #fff;
    padding: 7px 14px; border-radius: 8px; cursor: pointer;
    font-size: 13px; font-weight: 600; transition: all .15s;
    display: inline-flex; align-items: center; gap: 6px; text-decoration: none;
  }}
  .btn:hover {{ background: var(--primary-hover); }}
  .btn.sm {{ padding: 5px 11px; font-size: 12.5px; border-radius: 7px; }}
  .btn.ghost {{ background: #f8fafc; color: #334155; border-color: var(--line); }}
  .btn.ghost:hover {{ background: #f1f5f9; }}
  .btn.danger {{ background: var(--danger-soft); color: var(--danger); border-color: #fecaca; }}
  .btn.danger:hover {{ background: #fee2e2; }}
  .btn.ok {{ background: var(--ok) !important; color: #fff !important; border-color: var(--ok) !important; }}

  /* Inputs */
  .actions {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; align-items: center; }}
  textarea, input[type="text"] {{
    width: 100%; padding: 11px 13px;
    border: 1px solid var(--line); border-radius: 10px;
    background: #f8fafc; color: var(--ink);
    font-size: 13px; transition: border-color .15s, background .15s;
  }}
  textarea {{
    min-height: 290px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    line-height: 1.6; resize: vertical;
  }}
  textarea:focus, input[type="text"]:focus {{
    outline: none; border-color: var(--primary); background: #fff; box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.1);
  }}
  .foot {{ display: flex; justify-content: space-between; align-items: center; margin-top: 8px; font-size: 12px; color: var(--muted); }}

  /* Dropzone & Progress */
  .dropzone {{
    border: 2px dashed #cbd5e1; border-radius: 12px; background: #f8fafc;
    padding: 22px 16px; text-align: center; cursor: pointer; transition: all .15s; margin-bottom: 14px;
  }}
  .dropzone:hover, .dropzone.dragover {{ border-color: var(--primary); background: var(--primary-soft); }}
  .dropzone-title {{ font-size: 14px; font-weight: 600; }}
  .dropzone-hint {{ font-size: 12px; color: var(--muted); margin-top: 4px; }}
  .progress-wrap {{ display: none; margin-bottom: 14px; background: #f8fafc; border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; }}
  .progress-meta {{ display: flex; justify-content: space-between; font-size: 12px; color: #334155; margin-bottom: 6px; }}
  .bar-bg {{ height: 7px; border-radius: 999px; background: #e2e8f0; overflow: hidden; }}
  .bar-fill {{ height: 100%; width: 0%; background: linear-gradient(90deg, #2563eb, #4f46e5); transition: width .12s linear; }}

  /* File List */
  .file-list {{ display: flex; flex-direction: column; gap: 8px; max-height: 430px; overflow-y: auto; }}
  .file-row {{
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding: 10px 12px; border: 1px solid var(--line); border-radius: 10px; background: #fcfdff;
  }}
  .file-info {{ min-width: 0; flex: 1; }}
  .file-name {{ font-size: 13.5px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .file-meta {{ font-size: 11.5px; color: var(--muted); margin-top: 2px; }}
  .file-ops {{ display: flex; gap: 6px; flex-shrink: 0; }}
  .empty {{ text-align: center; padding: 28px 12px; color: var(--muted); font-size: 13px; border: 1px dashed var(--line); border-radius: 10px; }}

  /* Snippets */
  .snip-bar {{
    display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; margin-bottom: 14px;
  }}
  .snip-search {{ flex: 1; min-width: 200px; max-width: 360px; }}
  .snip-editor {{
    background: var(--card); border: 1px solid var(--primary); border-radius: var(--radius);
    padding: 16px; margin-bottom: 16px; box-shadow: var(--shadow);
  }}
  .editor-row {{ display: grid; grid-template-columns: 160px 1fr; gap: 10px; margin-bottom: 10px; }}
  @media (max-width: 640px) {{ .editor-row {{ grid-template-columns: 1fr; }} }}
  .snip-editor textarea {{ min-height: 120px; margin-bottom: 10px; }}
  .snip-grid {{ display: grid; grid-template-columns: 1fr; gap: 12px; }}
  .snip-card {{
    background: var(--card); border: 1px solid var(--line);
    border-radius: 12px; padding: 14px 16px; box-shadow: var(--shadow);
  }}
  .snip-head {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 10px; flex-wrap: wrap; }}
  .snip-meta {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .badge {{ background: var(--primary-soft); color: var(--primary); font-size: 11.5px; font-weight: 700; padding: 2px 8px; border-radius: 6px; }}
  .snip-title {{ font-size: 14px; font-weight: 600; }}
  pre {{
    margin: 0; background: #0f172a; color: #e2e8f0; padding: 12px 14px; border-radius: 9px;
    overflow-x: auto; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12.5px; line-height: 1.55; white-space: pre-wrap; word-break: break-all;
  }}

  /* Modal */
  .modal-bg {{
    position: fixed; inset: 0; background: rgba(15, 23, 42, 0.45);
    display: flex; align-items: center; justify-content: center; padding: 20px; z-index: 50;
  }}
  .modal {{
    background: var(--card); border-radius: 16px; max-width: 400px; width: 100%;
    padding: 22px; text-align: center; box-shadow: 0 20px 50px rgba(15, 23, 42, 0.25);
  }}
  .modal h3 {{ margin: 0 0 6px; font-size: 17px; }}
  .modal p {{ margin: 0 0 14px; font-size: 12.5px; color: var(--muted); }}
  .qr-box {{ display: inline-block; padding: 10px; background: #fff; border: 1px solid var(--line); border-radius: 12px; margin-bottom: 12px; }}
  .qr-box img {{ display: block; width: 220px; height: 220px; }}
  .url-box {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px;
    background: #f8fafc; border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px;
    word-break: break-all; margin-bottom: 14px; color: #334155;
  }}

  /* Toast */
  .toast {{
    position: fixed; right: 20px; bottom: 20px; background: #0f172a; color: #fff;
    padding: 10px 16px; border-radius: 10px; font-size: 13px; font-weight: 500;
    box-shadow: 0 10px 25px rgba(15, 23, 42, 0.2); opacity: 0; transform: translateY(10px);
    pointer-events: none; transition: all .2s; z-index: 60;
  }}
  .toast.show {{ opacity: 1; transform: translateY(0); }}
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div class="brand">
      <div class="logo">⇄</div>
      <div>
        <h1>LanDesk <span class="ver">v{html.escape(version)}</span></h1>
        <p data-i18n="subtitle">RAM-only live clipboard · Streaming file drop · Reusable snippets</p>
      </div>
    </div>
    <div class="pills">
      <span class="pill"><span class="dot" id="netDot"></span><span id="statusText">Connected</span></span>
      <button class="btn sm ghost" onclick="openQrModal()" data-i18n="qrBtn">QR Connect</button>
      <button class="btn sm ghost" onclick="toggleLang()" id="langBtn">中文</button>
    </div>
  </div>

  <div class="tabs">
    <button class="tab active" id="tab-hub" onclick="switchTab('hub')">
      <span data-i18n="tabHub">Clipboard &amp; Files</span> <span class="tab-count" id="fileCount">0</span>
    </button>
    <button class="tab" id="tab-snippets" onclick="switchTab('snippets')">
      <span data-i18n="tabSnippets">Snippets</span> <span class="tab-count" id="snipCount">0</span>
    </button>
  </div>

  <!-- Tab 1 -->
  <div id="view-hub" class="grid">
    <div class="panel">
      <div class="panel-head">
        <div class="panel-title" data-i18n="clipTitle">Live Shared Clipboard</div>
        <span class="panel-sub" data-i18n="clipSub">RAM-only · 1.5s sync</span>
      </div>
      <div class="actions">
        <button class="btn sm" onclick="copyText(box.value, this)" data-i18n="copyBtn">Copy</button>
        <button class="btn sm ghost" onclick="pushNow(this)" data-i18n="syncBtn">Sync Now</button>
        <button class="btn sm danger" onclick="clearBox()" data-i18n="clearBtn">Clear</button>
      </div>
      <textarea id="clip" data-i18n-ph="clipPh" placeholder="Paste text, commands, keys, or logs on any device..."></textarea>
      <div class="foot">
        <span id="clipChars">0 chars</span>
        <span id="clipSyncInfo">Ready</span>
      </div>
    </div>

    <div class="panel">
      <div class="panel-head">
        <div class="panel-title" data-i18n="filesTitle">Two-Way File Drop</div>
        <button class="btn sm ghost" onclick="loadFiles(true)" data-i18n="refreshBtn">Refresh</button>
      </div>
      <div class="dropzone" id="dropzone" onclick="fileInput.click()">
        <div class="dropzone-title" data-i18n="dropTitle">Drop files here or click to upload</div>
        <div class="dropzone-hint" data-i18n="dropHint">Streamed directly to disk with low RAM usage — supports multi-GB files</div>
        <input type="file" id="fileInput" multiple style="display:none">
      </div>
      <div class="progress-wrap" id="progressWrap">
        <div class="progress-meta">
          <span id="progressName">Uploading...</span>
          <span id="progressStat">0%</span>
        </div>
        <div class="bar-bg"><div class="bar-fill" id="barFill"></div></div>
      </div>
      <div class="file-list" id="fileList">
        <div class="empty" data-i18n="loading">Loading...</div>
      </div>
    </div>
  </div>

  <!-- Tab 2 -->
  <div id="view-snippets" class="hidden">
    <div class="snip-bar">
      <input type="text" id="snipSearch" class="snip-search" oninput="renderSnippets()" data-i18n-ph="searchPh" placeholder="Filter snippets by tag, title, or content...">
      <div class="actions" style="margin:0">
        <button class="btn sm" onclick="openEditor(null)" data-i18n="newSnipBtn">+ New Snippet</button>
        <button class="btn sm ghost" onclick="exportSnippets()" data-i18n="exportBtn">Export JSON</button>
        <button class="btn sm ghost" onclick="snipImportInput.click()" data-i18n="importBtn">Import JSON</button>
        <input type="file" id="snipImportInput" accept=".json,application/json" style="display:none">
      </div>
    </div>

    <div id="snipEditor" class="snip-editor hidden">
      <div class="editor-row">
        <input type="text" id="editTag" data-i18n-ph="tagPh" placeholder="Tag (e.g. Setup)">
        <input type="text" id="editTitle" data-i18n-ph="titlePh" placeholder="Snippet title">
      </div>
      <textarea id="editContent" data-i18n-ph="contentPh" placeholder="Command or text content..."></textarea>
      <div class="actions" style="margin:0">
        <button class="btn sm" onclick="saveSnippet()" data-i18n="saveBtn">Save</button>
        <button class="btn sm ghost" onclick="closeEditor()" data-i18n="cancelBtn">Cancel</button>
      </div>
    </div>

    <div id="snipList" class="snip-grid"></div>
  </div>
</div>

<!-- QR Modal -->
<div id="qrModal" class="modal-bg hidden" onclick="if(event.target===this) closeQrModal()">
  <div class="modal">
    <h3 data-i18n="qrTitle">Scan to Connect</h3>
    <p data-i18n="qrSub">Open on any phone, tablet, or computer on the same Wi-Fi — zero installation.</p>
    <div class="qr-box"><img id="qrImg" alt="QR Code"></div>
    <div class="url-box" id="lanUrlBox">{html.escape(lan_url)}</div>
    <div class="actions" style="justify-content:center;margin:0">
      <button class="btn sm" onclick="copyText(document.getElementById('lanUrlBox').textContent, this)" data-i18n="copyUrlBtn">Copy URL</button>
      <button class="btn sm ghost" onclick="closeQrModal()" data-i18n="closeBtn">Close</button>
    </div>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
const PREFIX = {json.dumps(prefix)};
const API_CLIP = PREFIX + "/api/clip";
const API_FILES = PREFIX + "/api/files";
const API_SNIPS = PREFIX + "/api/snippets";
const API_QR = PREFIX + "/api/qr.svg";

const I18N = {{
  en: {{
    subtitle: "RAM-only live clipboard · Streaming file drop · Reusable snippets",
    qrBtn: "QR Connect",
    tabHub: "Clipboard & Files",
    tabSnippets: "Snippets",
    clipTitle: "Live Shared Clipboard",
    clipSub: "RAM-only · 1.5s sync",
    copyBtn: "Copy",
    syncBtn: "Sync Now",
    clearBtn: "Clear",
    clipPh: "Paste text, commands, SSH keys, or logs on any device — synced within 1.5s...",
    filesTitle: "Two-Way File Drop",
    refreshBtn: "Refresh",
    dropTitle: "Drop files here or click to upload",
    dropHint: "Streamed directly to disk with low RAM usage — supports multi-GB files",
    loading: "Loading...",
    emptyFiles: "Drop box is empty · Drag or select files above to share across devices",
    download: "Download",
    del: "Delete",
    edit: "Edit",
    searchPh: "Filter snippets by tag, title, or content...",
    newSnipBtn: "+ New Snippet",
    exportBtn: "Export JSON",
    importBtn: "Import JSON",
    tagPh: "Tag (e.g. Setup)",
    titlePh: "Snippet title",
    contentPh: "Command or text content...",
    saveBtn: "Save",
    cancelBtn: "Cancel",
    qrTitle: "Scan to Connect",
    qrSub: "Open on any phone, tablet, or computer on the same Wi-Fi — zero installation.",
    copyUrlBtn: "Copy URL",
    closeBtn: "Close",
    connected: "Connected",
    syncing: "Syncing...",
    timeout: "Timed out (check Wi-Fi/IP)",
    reconnecting: "Disconnected, retrying...",
    copied: "Copied",
    copiedBtn: "Copied ✓",
    pushedBtn: "Synced ✓",
    cleared: "Clipboard cleared",
    emptyClip: "Empty",
    chars: "chars",
    confirmDelFile: "Delete this file from LanDesk?",
    confirmDelSnip: "Delete this snippet?",
    emptySnips: "No matching snippets. Click '+ New Snippet' to create one.",
    uploaded: "Uploaded: ",
    deleted: "Deleted: ",
    saved: "Snippet saved",
    imported: "Imported snippets: ",
  }},
  zh: {{
    subtitle: "剪贴板纯内存实时同步 · 流式大文件互传 · 可自定义常用片段板",
    qrBtn: "扫码连接",
    tabHub: "剪贴板 & 文件互传",
    tabSnippets: "常用片段板",
    clipTitle: "双向实时剪贴板",
    clipSub: "仅驻留内存 · 1.5s 同步",
    copyBtn: "一键复制",
    syncBtn: "立即同步",
    clearBtn: "清空",
    clipPh: "在任意设备粘贴文本、命令、SSH 公钥或日志，另一端 1.5 秒内自动同步...",
    filesTitle: "双向文件互传箱",
    refreshBtn: "刷新列表",
    dropTitle: "拖拽文件到这里，或点击选择上传",
    dropHint: "流式直写磁盘不吃内存，支持数 GB 安装包与压缩包（传完建议及时删除）",
    loading: "加载中...",
    emptyFiles: "中转箱为空 · 拖拽或点击上方区域上传文件，其他设备 3 秒内自动看到",
    download: "下载",
    del: "删除",
    edit: "编辑",
    searchPh: "按标签、标题或内容筛选片段...",
    newSnipBtn: "+ 新建片段",
    exportBtn: "导出 JSON",
    importBtn: "导入 JSON",
    tagPh: "标签（如 Setup）",
    titlePh: "片段标题",
    contentPh: "命令或常用文本内容...",
    saveBtn: "保存",
    cancelBtn: "取消",
    qrTitle: "扫码秒连 LanDesk",
    qrSub: "同一局域网下的手机、平板或电脑扫码即用，接收端零安装。",
    copyUrlBtn: "复制链接",
    closeBtn: "关闭",
    connected: "已连接",
    syncing: "同步中...",
    timeout: "连接超时（如切换了 WiFi 请换新 IP）",
    reconnecting: "连接中断，重试中...",
    copied: "已复制到剪贴板",
    copiedBtn: "已复制 ✓",
    pushedBtn: "已同步 ✓",
    cleared: "剪贴板已清空",
    emptyClip: "剪贴板为空",
    chars: "字符",
    confirmDelFile: "确定从中转箱删除该文件？",
    confirmDelSnip: "确定删除这条片段？",
    emptySnips: "暂无匹配片段，点右上角「+ 新建片段」添加。",
    uploaded: "已上传：",
    deleted: "已删除：",
    saved: "片段已保存",
    imported: "已导入片段数：",
  }},
}};

let lang = localStorage.getItem("landesk_lang") || ((navigator.language || "").toLowerCase().startsWith("zh") ? "zh" : "en");
const t = (k) => (I18N[lang] && I18N[lang][k]) || I18N.en[k] || k;

function applyI18n() {{
  document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  document.getElementById("langBtn").textContent = lang === "zh" ? "EN" : "中文";
  document.querySelectorAll("[data-i18n]").forEach((el) => {{ el.textContent = t(el.dataset.i18n); }});
  document.querySelectorAll("[data-i18n-ph]").forEach((el) => {{ el.placeholder = t(el.dataset.i18nPh); }});
  updateCharCount();
  lastFileSig = "";
  loadFiles(false);
  renderSnippets();
}}
function toggleLang() {{
  lang = lang === "zh" ? "en" : "zh";
  localStorage.setItem("landesk_lang", lang);
  applyI18n();
}}

const box = document.getElementById("clip");
const statusText = document.getElementById("statusText");
const netDot = document.getElementById("netDot");
const clipChars = document.getElementById("clipChars");
const clipSyncInfo = document.getElementById("clipSyncInfo");
const fileListEl = document.getElementById("fileList");
const fileCountEl = document.getElementById("fileCount");
const snipCountEl = document.getElementById("snipCount");
const snipListEl = document.getElementById("snipList");
const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("fileInput");
const snipImportInput = document.getElementById("snipImportInput");
const progressWrap = document.getElementById("progressWrap");
const progressName = document.getElementById("progressName");
const progressStat = document.getElementById("progressStat");
const barFill = document.getElementById("barFill");
const toastEl = document.getElementById("toast");

let lastClipSeq = -1;
let lastSnipSeq = -1;
let snippetsCache = [];
let editingId = null;
let isDirty = false;
let debounceTimer = null;
let toastTimer = null;
let lastFileSig = "";

function toast(msg) {{
  toastEl.textContent = msg;
  toastEl.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toastEl.classList.remove("show"), 2000);
}}

function switchTab(name) {{
  document.getElementById("tab-hub").classList.toggle("active", name === "hub");
  document.getElementById("tab-snippets").classList.toggle("active", name === "snippets");
  document.getElementById("view-hub").classList.toggle("hidden", name !== "hub");
  document.getElementById("view-snippets").classList.toggle("hidden", name !== "snippets");
}}

function setNet(state, text) {{
  netDot.className = "dot" + (state === "warn" ? " warn" : state === "err" ? " err" : "");
  statusText.textContent = text;
}}

function fmtSize(n) {{
  let v = Number(n) || 0;
  for (const u of ["B", "KB", "MB", "GB"]) {{
    if (v < 1024) return (u === "B" ? v : v.toFixed(1)) + " " + u;
    v /= 1024;
  }}
  return v.toFixed(2) + " TB";
}}

function escapeHtml(s) {{
  return String(s).replace(/[&<>"']/g, (c) => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c]));
}}

function flashOk(btn, label) {{
  if (!btn) return;
  const orig = btn.textContent;
  btn.textContent = label || t("copiedBtn");
  btn.classList.add("ok");
  setTimeout(() => {{ btn.textContent = orig; btn.classList.remove("ok"); }}, 1400);
}}

function copyText(text, btn) {{
  if (navigator.clipboard && window.isSecureContext) {{
    navigator.clipboard.writeText(text)
      .then(() => {{ flashOk(btn); toast(t("copied")); }})
      .catch(() => fallbackCopy(text, btn));
  }} else {{
    fallbackCopy(text, btn);
  }}
}}

function fallbackCopy(text, btn) {{
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.top = "-9999px";
  ta.style.left = "-9999px";
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  try {{
    document.execCommand("copy");
    flashOk(btn);
    toast(t("copied"));
  }} catch (e) {{
    toast("Ctrl+C / Cmd+C");
  }}
  document.body.removeChild(ta);
}}

async function fetchWithTimeout(url, opts, ms) {{
  const ctrl = new AbortController();
  const id = setTimeout(() => ctrl.abort(), ms || 5000);
  try {{
    return await fetch(url, Object.assign({{}}, opts || {{}}, {{ signal: ctrl.signal }}));
  }} finally {{
    clearTimeout(id);
  }}
}}

// ---- QR Modal ----
function openQrModal() {{
  document.getElementById("qrImg").src = API_QR + "?t=" + Date.now();
  document.getElementById("qrModal").classList.remove("hidden");
}}
function closeQrModal() {{
  document.getElementById("qrModal").classList.add("hidden");
}}

// ---- Clipboard ----
function updateCharCount() {{
  clipChars.textContent = box.value.length + " " + t("chars");
}}

async function pushContent(text) {{
  try {{
    const res = await fetchWithTimeout(API_CLIP, {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{ text }})
    }}, 5000);
    const data = await res.json();
    lastClipSeq = data.seq;
    isDirty = false;
    setNet("ok", t("connected"));
    clipSyncInfo.textContent = new Date().toLocaleTimeString();
  }} catch (e) {{
    isDirty = false;
    setNet("err", t("timeout"));
  }}
}}

function pushNow(btn) {{
  clearTimeout(debounceTimer);
  pushContent(box.value).then(() => {{ flashOk(btn, t("pushedBtn")); }});
}}

function clearBox() {{
  box.value = "";
  updateCharCount();
  pushContent("").then(() => toast(t("cleared")));
}}

box.addEventListener("input", () => {{
  isDirty = true;
  updateCharCount();
  setNet("warn", t("syncing"));
  clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => pushContent(box.value), 300);
}});

async function pollClipboard() {{
  if (isDirty) return;
  try {{
    const res = await fetchWithTimeout(API_CLIP + "?t=" + Date.now(), {{}}, 4000);
    const data = await res.json();
    setNet("ok", t("connected"));
    if (data.seq !== lastClipSeq) {{
      lastClipSeq = data.seq;
      if (box.value !== data.text) {{
        box.value = data.text;
        updateCharCount();
      }}
      clipSyncInfo.textContent = data.updated_at ? new Date(data.updated_at * 1000).toLocaleTimeString() : t("emptyClip");
    }}
  }} catch (e) {{
    setNet("err", t("reconnecting"));
  }}
}}

// ---- Files ----
async function loadFiles(showToast) {{
  try {{
    const res = await fetchWithTimeout(API_FILES + "?t=" + Date.now(), {{}}, 4000);
    const data = await res.json();
    const files = data.files || [];
    const sig = JSON.stringify(files) + lang;
    if (sig === lastFileSig && !showToast) return;
    lastFileSig = sig;
    fileCountEl.textContent = String(files.length);
    if (!files.length) {{
      fileListEl.innerHTML = `<div class="empty">${{escapeHtml(t("emptyFiles"))}}</div>`;
    }} else {{
      fileListEl.innerHTML = files.map((f) => {{
        const enc = encodeURIComponent(f.name);
        return `
          <div class="file-row">
            <div class="file-info">
              <div class="file-name" title="${{escapeHtml(f.name)}}">${{escapeHtml(f.name)}}</div>
              <div class="file-meta">${{fmtSize(f.size)}} · ${{escapeHtml(f.mtime_str)}}</div>
            </div>
            <div class="file-ops">
              <a class="btn sm" href="${{API_FILES}}/${{enc}}">${{escapeHtml(t("download"))}}</a>
              <button class="btn sm danger" onclick="deleteFile('${{enc}}', '${{escapeHtml(f.name).replace(/'/g, "\\\\'")}}')">${{escapeHtml(t("del"))}}</button>
            </div>
          </div>`;
      }}).join("");
    }}
    if (showToast) toast(t("refreshBtn"));
  }} catch (e) {{}}
}}

function uploadOne(file) {{
  return new Promise((resolve, reject) => {{
    const xhr = new XMLHttpRequest();
    const startTs = Date.now();
    progressWrap.style.display = "block";
    progressName.textContent = file.name;
    progressStat.textContent = "0%";
    barFill.style.width = "0%";
    xhr.open("PUT", API_FILES + "/" + encodeURIComponent(file.name), true);
    xhr.upload.onprogress = (ev) => {{
      if (ev.lengthComputable && ev.total > 0) {{
        const pct = Math.round((ev.loaded / ev.total) * 100);
        const elapsed = Math.max((Date.now() - startTs) / 1000, 0.1);
        barFill.style.width = pct + "%";
        progressStat.textContent = `${{pct}}% · ${{fmtSize(ev.loaded / elapsed)}}/s`;
      }}
    }};
    xhr.onload = () => (xhr.status >= 200 && xhr.status < 300) ? resolve() : reject(new Error("HTTP " + xhr.status));
    xhr.onerror = () => reject(new Error("Network error"));
    xhr.send(file);
  }});
}}

async function handleFiles(fileList) {{
  const arr = Array.from(fileList || []);
  for (const f of arr) {{
    try {{
      await uploadOne(f);
      toast(t("uploaded") + f.name);
      await loadFiles(false);
    }} catch (e) {{
      toast(f.name + ": " + e.message);
    }}
  }}
  setTimeout(() => {{ progressWrap.style.display = "none"; }}, 1000);
}}

async function deleteFile(enc, displayName) {{
  if (!confirm(t("confirmDelFile") + "\\n" + displayName)) return;
  const res = await fetchWithTimeout(API_FILES + "/" + enc, {{ method: "DELETE" }}, 5000);
  if (res.ok) {{
    toast(t("deleted") + displayName);
    await loadFiles(false);
  }}
}}

fileInput.addEventListener("change", () => {{ handleFiles(fileInput.files); fileInput.value = ""; }});
dropzone.addEventListener("dragover", (e) => {{ e.preventDefault(); dropzone.classList.add("dragover"); }});
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
dropzone.addEventListener("drop", (e) => {{ e.preventDefault(); dropzone.classList.remove("dragover"); handleFiles(e.dataTransfer.files); }});

// ---- Snippets ----
async function loadSnippets() {{
  try {{
    const res = await fetchWithTimeout(API_SNIPS + "?t=" + Date.now(), {{}}, 4000);
    const data = await res.json();
    if (data.seq !== lastSnipSeq) {{
      lastSnipSeq = data.seq;
      snippetsCache = data.snippets || [];
      snipCountEl.textContent = String(snippetsCache.length);
      renderSnippets();
    }}
  }} catch (e) {{}}
}}

function renderSnippets() {{
  const q = (document.getElementById("snipSearch").value || "").trim().toLowerCase();
  const filtered = snippetsCache.filter((s) => !q || (s.tag + " " + s.title + " " + s.content).toLowerCase().includes(q));
  if (!filtered.length) {{
    snipListEl.innerHTML = `<div class="empty">${{escapeHtml(t("emptySnips"))}}</div>`;
    return;
  }}
  snipListEl.innerHTML = filtered.map((s) => `
    <div class="snip-card">
      <div class="snip-head">
        <div class="snip-meta">
          <span class="badge">${{escapeHtml(s.tag)}}</span>
          <span class="snip-title">${{escapeHtml(s.title)}}</span>
        </div>
        <div class="file-ops">
          <button class="btn sm" onclick="copySnippet('${{escapeHtml(s.id)}}', this)">${{escapeHtml(t("copyBtn"))}}</button>
          <button class="btn sm ghost" onclick="openEditor('${{escapeHtml(s.id)}}')">${{escapeHtml(t("edit"))}}</button>
          <button class="btn sm danger" onclick="deleteSnippet('${{escapeHtml(s.id)}}')">${{escapeHtml(t("del"))}}</button>
        </div>
      </div>
      <pre>${{escapeHtml(s.content)}}</pre>
    </div>
  `).join("");
}}

function copySnippet(id, btn) {{
  const item = snippetsCache.find((s) => s.id === id);
  if (item) copyText(item.content, btn);
}}

function openEditor(id) {{
  editingId = id;
  const item = id ? snippetsCache.find((s) => s.id === id) : null;
  document.getElementById("editTag").value = item ? item.tag : "";
  document.getElementById("editTitle").value = item ? item.title : "";
  document.getElementById("editContent").value = item ? item.content : "";
  document.getElementById("snipEditor").classList.remove("hidden");
  document.getElementById("editTitle").focus();
}}
function closeEditor() {{
  editingId = null;
  document.getElementById("snipEditor").classList.add("hidden");
}}

async function saveSnippet() {{
  const payload = {{
    tag: document.getElementById("editTag").value.trim() || "General",
    title: document.getElementById("editTitle").value.trim() || "Untitled",
    content: document.getElementById("editContent").value,
  }};
  const url = editingId ? (API_SNIPS + "/" + encodeURIComponent(editingId)) : API_SNIPS;
  const method = editingId ? "PUT" : "POST";
  const res = await fetchWithTimeout(url, {{
    method,
    headers: {{ "Content-Type": "application/json" }},
    body: JSON.stringify(payload),
  }}, 5000);
  if (res.ok) {{
    closeEditor();
    toast(t("saved"));
    lastSnipSeq = -1;
    await loadSnippets();
  }}
}}

async function deleteSnippet(id) {{
  if (!confirm(t("confirmDelSnip"))) return;
  const res = await fetchWithTimeout(API_SNIPS + "/" + encodeURIComponent(id), {{ method: "DELETE" }}, 5000);
  if (res.ok) {{
    toast(t("deleted") + id);
    lastSnipSeq = -1;
    await loadSnippets();
  }}
}}

function exportSnippets() {{
  const blob = new Blob([JSON.stringify(snippetsCache, null, 2)], {{ type: "application/json" }});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "landesk-snippets.json";
  a.click();
  URL.revokeObjectURL(a.href);
}}

snipImportInput.addEventListener("change", async () => {{
  const f = snipImportInput.files[0];
  snipImportInput.value = "";
  if (!f) return;
  try {{
    const raw = JSON.parse(await f.text());
    const res = await fetchWithTimeout(API_SNIPS + "/import", {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify(raw),
    }}, 5000);
    if (res.ok) {{
      const d = await res.json();
      toast(t("imported") + d.imported);
      lastSnipSeq = -1;
      await loadSnippets();
    }}
  }} catch (e) {{
    toast("Invalid JSON");
  }}
}});

applyI18n();
pollClipboard();
loadSnippets();
setInterval(pollClipboard, 1500);
setInterval(() => loadFiles(false), 3000);
setInterval(loadSnippets, 5000);
</script>
</body>
</html>"""
    return page.encode("utf-8")
