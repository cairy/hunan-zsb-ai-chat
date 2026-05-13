const tokenInput = document.getElementById("token");
const authTip = document.getElementById("authTip");
const datasetsWrap = document.getElementById("datasetsWrap");
const editCard = document.getElementById("editCard");
const editKey = document.getElementById("editKey");
const editKeyDisplay = document.getElementById("editKeyDisplay");
const editTitle = document.getElementById("editTitle");
const editUrl = document.getElementById("editUrl");
const editHowto = document.getElementById("editHowto");
const editShort = document.getElementById("editShort");
const saveEdit = document.getElementById("saveEdit");
const editTip = document.getElementById("editTip");
const syncBtn = document.getElementById("syncBtn");
const syncTip = document.getElementById("syncTip");
const runsBody = document.getElementById("runsBody");
/** @type {Array<any> | null} */
let _datasetCache = null;

const saved = sessionStorage.getItem("kb_admin_token") || "";
if (saved) tokenInput.value = saved;

function getTokenHeader() {
  const t = sessionStorage.getItem("kb_admin_token") || "";
  return { Authorization: `Bearer ${t}` };
}

function setTip(el, text, isError) {
  el.textContent = text;
  el.className = isError ? "danger" : "";
}

async function requestJson(url, options) {
  const r = await fetch(url, { ...options, headers: { ...options?.headers, ...getTokenHeader() } });
  const data = await r.json().catch(() => ({}));
  if (r.status === 202) return { status: 202, _raw: data };
  if (!r.ok) {
    const msg = (data && data.detail && data.detail.message) || data.detail || JSON.stringify(data) || r.status;
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data;
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderDatasets(data) {
  _datasetCache = data || [];
  if (!data || !data.length) {
    datasetsWrap.innerHTML = "<p class='muted'>暂无；请先跑 ingest 或建库。</p>";
    return;
  }
  const rows = data
    .map(
      (d) => `<tr>
      <td><code>${escapeHtml(d.dataset_key)}</code></td>
      <td>${escapeHtml(d.title || "")}</td>
      <td style="max-width: 320px; font-size: 12px;">${d.user_self_service_url
        ? escapeHtml(d.user_self_service_url.slice(0, 80)) + "…"
        : "—"
      }</td>
      <td>${d.updated_at ? String(d.updated_at) : "—"}</td>
      <td><button type="button" class="btn-edit" data-key="${escapeHtml(
        d.dataset_key
      )}">编辑</button></td>
    </tr>`
    )
    .join("");
  datasetsWrap.innerHTML = `<table>
    <thead><tr><th>key</th><th>title</th><th>url</th><th>updated</th><th>操作</th></tr></thead>
    <tbody>${rows}</tbody>
  </table>`;

  datasetsWrap.querySelectorAll(".btn-edit").forEach((btn) => {
    btn.addEventListener("click", () => {
      const k = (btn.getAttribute("data-key") || "").trim();
      const d = (_datasetCache || []).find((x) => x.dataset_key === k);
      if (!d) return;
      editKey.value = d.dataset_key;
      editKeyDisplay.textContent = d.dataset_key;
      editTitle.value = d.title || "";
      editUrl.value = d.user_self_service_url || "";
      editHowto.value = d.user_howto_steps || "";
      editShort.value = d.short_hint || "";
      editCard.style.display = "block";
    });
  });
}

async function loadDatasets() {
  try {
    const res = await requestJson("/admin/zsb/datasets", { method: "GET" });
    renderDatasets(res.data || []);
    setTip(authTip, "已加载数据集 " + (res.data || []).length + " 条", false);
  } catch (e) {
    setTip(authTip, e.message, true);
  }
}

async function loadRuns() {
  const f = (document.getElementById("runFilter").value || "").trim();
  const q = f ? `&dataset_key=${encodeURIComponent(f)}` : "";
  try {
    const res = await requestJson("/admin/zsb/ingest-runs?limit=100" + q, { method: "GET" });
    const items = res.data || [];
    runsBody.innerHTML = items
      .map(
        (r) => `<tr>
        <td>${escapeHtml(r.fetched_at != null ? String(r.fetched_at) : "—")}</td>
        <td><code>${escapeHtml(r.dataset_key)}</code></td>
        <td>${escapeHtml(r.ingest_status)}</td>
        <td>${r.row_count != null ? r.row_count : "—"}</td>
        <td style="max-width: 240px; font-size: 12px;">${escapeHtml(
          (r.internal_ingest_source_note || "").slice(0, 120) || "—"
        )}</td>
      </tr>`
      )
      .join("");
  } catch (e) {
    setTip(authTip, e.message, true);
  }
}

document.getElementById("saveToken").addEventListener("click", () => {
  sessionStorage.setItem("kb_admin_token", tokenInput.value.trim());
  setTip(authTip, "Token 已保存");
});

document.getElementById("loadAll").addEventListener("click", () => {
  loadDatasets();
  loadRuns();
});

saveEdit.addEventListener("click", async () => {
  const key = (editKey.value || "").trim();
  if (!key) return;
  setTip(editTip, "保存中…");
  const body = {
    title: editTitle.value,
    user_self_service_url: editUrl.value,
    user_howto_steps: editHowto.value,
    short_hint: editShort.value
  };
  try {
    await requestJson("/admin/zsb/datasets/" + encodeURIComponent(key), {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    setTip(editTip, "已保存", false);
    await loadDatasets();
  } catch (e) {
    setTip(editTip, e.message, true);
  }
});

syncBtn.addEventListener("click", async () => {
  if (!window.confirm("将调用省平台接口并全量覆盖对应事实表。确定继续？")) return;
  setTip(syncTip, "提交中…");
  const target = document.getElementById("syncTarget").value;
  const verify = document.getElementById("verifySsl").checked;
  try {
    const r = await fetch("/admin/zsb/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...getTokenHeader() },
      body: JSON.stringify({ target, verify_ssl: verify })
    });
    if (r.status === 202) {
      setTip(
        syncTip,
        "已入队。请稍后点击「最近同步记录」的刷新，或到服务器日志中查看。",
        false
      );
      return;
    }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      setTip(
        syncTip,
        (data && data.detail && data.detail.message) || "失败",
        true
      );
      return;
    }
  } catch (e) {
    setTip(syncTip, e.message, true);
  }
});

document.getElementById("loadRuns").addEventListener("click", loadRuns);

loadDatasets();
loadRuns();
