const tokenInput = document.getElementById("token");
const authTip = document.getElementById("authTip");
const uploadTip = document.getElementById("uploadTip");
const vectorResetTip = document.getElementById("vectorResetTip");
const docTableBody = document.getElementById("docTableBody");
const listPollHint = document.getElementById("listPollHint");

let listPollTimer = null;

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatIndexProgressHtml(item) {
  const ip = item.index_progress;
  const active = item.status === "processing" || item.status === "pending";
  if (!ip || !active) return "";
  const pct = typeof ip.percent === "number" ? Math.max(0, Math.min(100, ip.percent)) : 0;
  const msg = escapeHtml(ip.message || ip.phase || "");
  const phase = escapeHtml(ip.phase || "");
  return `<div class="progress-wrap">
    <div class="progress-bar"><div class="progress-fill" style="width:${pct}%"></div></div>
    <div class="progress-text">${pct}% · ${phase}${msg && msg !== phase ? ` — ${msg}` : ""}${
    ip.chunks_total != null
      ? `<br><span style="color:#777;">片段 ${ip.chunks_done ?? 0}/${ip.chunks_total}</span>`
      : ""
  }</div>
  </div>`;
}

function syncListPolling(items) {
  const needsPoll = (items || []).some((i) => i.status === "processing" || i.status === "pending");
  if (needsPoll) {
    listPollHint.textContent = "存在索引中的文档，每 3 秒自动刷新列表以更新进度。";
    if (!listPollTimer) {
      listPollTimer = setInterval(() => {
        refreshDocuments({ silent: true });
      }, 3000);
    }
  } else {
    listPollHint.textContent = "";
    if (listPollTimer) {
      clearInterval(listPollTimer);
      listPollTimer = null;
    }
  }
}

const savedToken = sessionStorage.getItem("kb_admin_token") || "";
if (savedToken) tokenInput.value = savedToken;

function getTokenHeader() {
  const token = sessionStorage.getItem("kb_admin_token") || "";
  return { Authorization: `Bearer ${token}` };
}

function setTip(el, text, isError = false) {
  el.textContent = text;
  el.className = isError ? "danger" : "";
}

async function requestJson(url, options = {}) {
  const headers = options.headers || {};
  const response = await fetch(url, { ...options, headers });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || JSON.stringify(data) || `请求失败: ${response.status}`);
  }
  return data;
}

function renderRows(items) {
  docTableBody.innerHTML = "";
  items.forEach((item) => {
    const tr = document.createElement("tr");

    const meta = item.metadata || {};
    const sourceUrl = meta.source_url;
    const traceability = sourceUrl
      ? `<div style="font-size: 12px; max-width: 220px; word-break: break-all;" title="${escapeHtml(
          sourceUrl
        )}">${escapeHtml(sourceUrl)}</div>`
      : `<div style="font-size: 12px; color: #666;">无来源链接</div>`;

    const statusCell = `${item.status}${
      item.error_message ? `<br><span class="danger">${escapeHtml(item.error_message)}</span>` : ""
    }${formatIndexProgressHtml(item)}`;

    const publishDateCell = item.publish_date
      ? escapeHtml(item.publish_date)
      : `<span style="color:#777;">-</span>`;

    tr.innerHTML = `
      <td>${item.document_id}</td>
      <td>${item.title || meta.title || ""}</td>
      <td>${traceability}</td>
      <td>${publishDateCell}</td>
      <td>${statusCell}</td>
      <td>${item.chunk_count}</td>
      <td>${item.updated_at || "-"}</td>
      <td>
        <button data-action="status" data-id="${item.document_id}">状态</button>
        <button data-action="reindex" data-id="${item.document_id}">重建</button>
        <button data-action="delete" data-id="${item.document_id}">删除</button>
      </td>
    `;
    docTableBody.appendChild(tr);
  });
}

async function refreshDocuments(options = {}) {
  const silent = options.silent === true;
  try {
    const data = await requestJson("/knowledge/documents?page=1&page_size=100", {
      headers: getTokenHeader(),
    });
    const items = data.data.items || [];
    renderRows(items);
    syncListPolling(items);
    if (!silent) {
      setTip(authTip, `已加载 ${items.length} 条文档`);
    }
  } catch (e) {
    if (!silent) setTip(authTip, e.message, true);
  }
}

document.getElementById("saveToken").addEventListener("click", () => {
  sessionStorage.setItem("kb_admin_token", tokenInput.value.trim());
  setTip(authTip, "Token 已保存");
});

document.getElementById("refresh").addEventListener("click", refreshDocuments);

document.getElementById("uploadBtn").addEventListener("click", async () => {
  const file = document.getElementById("file").files[0];
  if (!file) {
    setTip(uploadTip, "请先选择文件", true);
    return;
  }

  const sourceUrl = document.getElementById("sourceUrl").value.trim();
  if (sourceUrl && !sourceUrl.startsWith("http://") && !sourceUrl.startsWith("https://")) {
    setTip(uploadTip, "来源链接必须以 http:// 或 https:// 开头", true);
    return;
  }

  const form = new FormData();
  form.append("file", file);
  form.append("source_type", document.getElementById("sourceType").value);
  if (sourceUrl) form.append("source_url", sourceUrl);
  const title = document.getElementById("title").value.trim();
  if (title) form.append("title", title);
  const publishDate = document.getElementById("publishDate").value.trim();
  if (publishDate) form.append("publish_date", publishDate);

  try {
    const data = await requestJson("/knowledge/upload", {
      method: "POST",
      headers: getTokenHeader(),
      body: form,
    });
    setTip(uploadTip, `上传成功！文档ID：${data.document_id}`);
    await refreshDocuments();
  } catch (e) {
    setTip(uploadTip, e.message, true);
  }
});

document.getElementById("vectorResetBtn").addEventListener("click", async () => {
  const c = (document.getElementById("vectorResetConfirm").value || "").trim();
  if (c !== "RESET") {
    setTip(vectorResetTip, "请在输入框中键入大写 RESET 以确认", true);
    return;
  }
  if (!window.confirm("将清空全部向量并把所有文档标为待重建。确定继续？")) return;
  setTip(vectorResetTip, "处理中…");
  try {
    const form = new FormData();
    form.append("confirm", "RESET");
    const data = await requestJson("/knowledge/vector-store/reset", {
      method: "POST",
      headers: getTokenHeader(),
      body: form,
    });
    const n = data.data?.documents_marked_pending;
    setTip(
      vectorResetTip,
      typeof n === "number" ? `已完成。待重建文档数：${n}` : "已完成。",
      false
    );
    document.getElementById("vectorResetConfirm").value = "";
    await refreshDocuments();
  } catch (e) {
    setTip(vectorResetTip, e.message, true);
  }
});

docTableBody.addEventListener("click", async (event) => {
  const target = event.target;
  if (!(target instanceof HTMLButtonElement)) return;

  const id = target.dataset.id;
  const action = target.dataset.action;
  if (!id || !action) return;

  try {
    if (action === "status") {
      const data = await requestJson(`/knowledge/index/${id}/status`, { headers: getTokenHeader() });
      const d = data.data;
      const pg = d.index_progress;
      const pgLine =
        pg && typeof pg.percent === "number"
          ? `\n进度: ${pg.percent}% [${pg.phase}] ${pg.message || ""}` +
            (pg.chunks_total != null ? `\n片段: ${pg.chunks_done ?? 0}/${pg.chunks_total}` : "")
          : "";
      alert(`状态: ${d.status}\nchunks: ${d.chunk_count}${pgLine}\n错误: ${d.error_message || "无"}`);
    } else if (action === "reindex") {
      await requestJson(`/knowledge/index/${id}/reindex`, { method: "POST", headers: getTokenHeader() });
      await refreshDocuments();
    } else if (action === "delete") {
      if (!window.confirm(`确认删除文档 ${id} ?`)) return;
      await requestJson(`/knowledge/documents/${id}`, { method: "DELETE", headers: getTokenHeader() });
      await refreshDocuments();
    }
  } catch (e) {
    alert(e.message);
  }
});

refreshDocuments();
