// 선생님 화면 — 인계 카드 팝업 · 콜백 대기함 · 피드백 (v0.2 §04 선생님 화면, §06 이벤트)
const $ = (id) => document.getElementById(id);
const MODE_LABEL = { connect: "즉시 연결 (모의)", callback: "콜백" };
const STATUS_LABEL = { new: "새 카드", opened: "열람", done: "처리 완료" };
const CLASS_LABEL = { notice: "공지형", procedure: "절차형", judgment: "판단형", sensitive: "민감" };
const LANG_LABEL = { zh: "中文 통화", en: "English 통화" };
const langBadge = (card) => (LANG_LABEL[card.lang] ? `<span class="badge lang">${LANG_LABEL[card.lang]}</span>` : "");
const ko = (x) => (x.ko ? `<div class="tr">→ ${esc(x.ko)} <span class="muted">(기계 번역)</span></div>` : "");

let me = localStorage.getItem("callbot.me") || "";
let tab = "open";
let selected = null;
let staff = [];
let slotLabels = {};
let ws = null;

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
async function api(path, body) {
  const res = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}
const hhmm = (iso) => (iso || "").slice(11, 16);
const chips = (ids) => (ids || []).map((e) => `<button class="chip" data-turn="${esc(e)}">${esc(e)}</button>`).join("");

// ---- 담당자·재실 ---------------------------------------------------------
async function loadStaff() {
  staff = await api("/api/staff");
  const sel = $("me");
  sel.innerHTML = `<option value="">전체 보기 (행정실 공용)</option>` +
    staff.map((s) => `<option value="${s.id}">${esc(s.name)} 선생님 (내선 ${esc(s.extension)})</option>`).join("");
  sel.value = me;
  renderPresence();
}
function renderPresence() {
  const s = staff.find((x) => x.id === me);
  if (!s) { $("presence").innerHTML = ""; return; }
  $("presence").innerHTML = ["재실", "통화중", "부재"].map((p) =>
    `<button data-p="${p}" class="${s.presence === p ? "on" : ""}">${p}</button>`).join(" ");
  $("presence").querySelectorAll("button").forEach((b) => b.addEventListener("click", async () => {
    await api(`/api/staff/${me}/presence`, { presence: b.dataset.p });
    s.presence = b.dataset.p;
    renderPresence();
  }));
}

// ---- 대기함 --------------------------------------------------------------
async function loadList() {
  const q = new URLSearchParams({ status: tab });
  if (me) q.set("staff_id", me);
  const items = await api(`/api/handoffs?${q}`);
  if (!items.length) { $("list").innerHTML = `<div class="empty">카드가 없습니다.</div>`; return; }
  $("list").innerHTML = items.map(({ card, status }) => `
    <div class="item ${selected === card.id ? "selected" : ""}" data-id="${esc(card.id)}">
      <div class="line1">
        <span class="badge ${card.mode}">${MODE_LABEL[card.mode]}</span>
        <span class="badge ${status}">${STATUS_LABEL[status]}</span>
        ${langBadge(card)}
        <span class="time">${hhmm(card.created_at)}</span>
      </div>
      <div class="who">${esc(card.to.name)} 선생님 · ${esc(card.to.duty_name)}${card.ambiguous ? " 외 1" : ""}</div>
      <div class="summary">${esc(card.summary)}</div>
    </div>`).join("");
  $("list").querySelectorAll(".item").forEach((el) => el.addEventListener("click", () => openCard(el.dataset.id)));
}

// ---- 카드 상세 ------------------------------------------------------------
async function openCard(id) {
  selected = id;
  await api(`/api/handoffs/${id}/open`, {});
  const h = await api(`/api/handoffs/${id}`);
  renderCard(h);
  loadList();
}

function renderCard(h) {
  const c = h.card;
  const alt = c.alternatives?.length
    ? `<div class="banner warn" style="margin-top:8px">${c.ambiguous ? "담당이 애매해서 후보를 함께 보냈어요: " : "같은 업무 다른 담당: "}${c.alternatives.map((a) => `${esc(a.name)} 선생님(${esc(a.duty_name)}, 내선 ${esc(a.extension)})`).join(", ")}</div>`
    : "";
  const cb = c.mode === "callback"
    ? `<div class="section-title">콜백 번호</div>
       <div>${c.callback?.masked ? `<span id="cb-num">${esc(c.callback.masked)}</span> ${chips(c.callback.evidence)} <button id="btn-reveal">번호 보기</button> <span class="muted">(보기 기록이 남습니다)</span>` : `<span class="badge unknown">번호 미확인</span>`}</div>`
    : "";
  const missingChecks = [...c.confirmed, ...c.unconfirmed].map((s) => s.slot)
    .concat(Object.keys(slotLabels).filter((k) => ![...c.confirmed, ...c.unconfirmed].some((s) => s.slot === k)))
    .slice(0, 12)
    .map((k) => `<label style="display:inline-block;margin-right:10px"><input type="checkbox" value="${esc(k)}"> ${esc(slotLabels[k]?.label || k)}</label>`).join("");

  $("detail").innerHTML = `
    <div class="card-head">
      <span>인계 → ${esc(c.to.duty_name)} 담당 ${esc(c.to.name)} 선생님 · 내선 ${esc(c.to.extension)}</span>
      <span class="badge ${c.mode}">${MODE_LABEL[c.mode]}</span>
      <span class="badge ${esc(c.answer_class)}">${CLASS_LABEL[c.answer_class] || ""} · ${esc(c.intent_name)}</span>
      <span class="badge ${h.status}">${STATUS_LABEL[h.status]}</span>
      ${langBadge(c)}
    </div>
    <div class="card-summary">${esc(c.summary)}</div>
    ${c.translation_failed ? `<div class="muted">번역에 실패해서 학생 말은 원문만 보입니다.</div>` : ""}
    <div class="muted">접수 ${esc(c.created_at.replace("T", " "))} · 통화 ${esc(c.call_id)}</div>
    ${alt}

    <div class="grid2">
      <div>
        <div class="section-title">확인됨</div>
        <ul class="list-plain">${c.confirmed.length ? c.confirmed.map((s) => `<li><span class="muted">${esc(s.label)}</span> ${esc(s.value)}${s.quote ? ` <span class="muted">("${esc(s.quote)}")</span>` : ""} ${chips(s.evidence)}</li>`).join("") : `<li class="muted">없음</li>`}</ul>
        <div class="section-title">미확인</div>
        <ul class="list-plain">${c.unconfirmed.length ? c.unconfirmed.map((s) => `<li><span class="muted">${esc(s.label)}</span> ${esc(s.reason)}${s.check_first ? `<span class="check-first">← 먼저 확인</span>` : ""} ${chips(s.evidence)}</li>`).join("") : `<li class="muted">없음</li>`}</ul>
        ${cb}
      </div>
      <div>
        <div class="section-title">학생 발화</div>
        <ul class="list-plain">${c.student_utterances.map((u) => `<li>"${esc(u.text)}" <span class="muted">(${esc(u.at)})</span> ${chips([u.turn])}${ko(u)}</li>`).join("")}</ul>
        <div class="section-title">봇이 한 말</div>
        <ul class="list-plain">${c.bot_said.length ? c.bot_said.map((b) => `<li>${esc(b.text)} ${chips([b.turn])}${ko(b)}</li>`).join("") : `<li class="muted">없음</li>`}</ul>
        <div class="section-title">참고 규정</div>
        <ul class="list-plain">${c.references.length ? c.references.map((r) => `<li>${esc(r.title)} <span class="muted">· ${esc(r.source)}</span></li>`).join("") : `<li class="muted">없음</li>`}</ul>
        <div class="section-title">라우팅 근거</div>
        <div class="muted">${esc(c.routing.method)} · 점수 ${Number(c.routing.score).toFixed(2)} · ${esc(c.routing.reason)}</div>
      </div>
    </div>

    <div class="section-title">통화 자막 (칩을 누르면 해당 발화로 이동)</div>
    <div class="transcript" id="transcript">${h.transcript.map((t) => `
      <div class="row" id="turn-${esc(t.id)}"><span class="who">${esc(t.id)} ${t.speaker === "student" ? "학생" : "봇"}</span>${esc(t.text)}</div>`).join("")}</div>

    <div class="actions-box">
      <div class="panel">
        <div class="section-title" style="margin-top:0">처리 완료</div>
        <textarea id="note" rows="3" placeholder="학생에게 어떻게 답했는지 메모 (선택)">${esc(h.answer_note || "")}</textarea>
        <label><input type="checkbox" id="save-k"> 이 답변을 지식으로 저장 (다음엔 봇이 안내)</label><br>
        <button class="primary" id="btn-done" style="margin-top:8px" ${h.status === "done" ? "disabled" : ""}>처리 완료</button>
      </div>
      <div class="panel">
        <div class="section-title" style="margin-top:0">카드 피드백</div>
        <div>담당이 맞았나요?
          <label><input type="radio" name="rc" value="1"> 맞음</label>
          <label><input type="radio" name="rc" value="0"> 틀림</label>
        </div>
        <div class="muted" style="margin-top:6px">통화하며 다시 물어봐야 했던 정보</div>
        <div id="missing">${missingChecks}</div>
        <input type="text" id="fb-note" placeholder="한 줄 메모 (선택)" style="width:100%;margin-top:6px">
        <button id="btn-fb" style="margin-top:8px">피드백 보내기</button>
        <span class="muted" id="fb-done">${h.feedback.length ? `피드백 ${h.feedback.length}건 받음` : ""}</span>
      </div>
    </div>`;

  $("detail").querySelectorAll(".chip").forEach((el) => el.addEventListener("click", () => {
    document.querySelectorAll(".transcript .row").forEach((r) => r.classList.remove("hl"));
    const row = document.getElementById(`turn-${el.dataset.turn}`);
    if (!row) return;
    row.classList.add("hl");
    const box = $("transcript");
    box.scrollIntoView({ block: "nearest", behavior: "smooth" });
    box.scrollTo({ top: row.offsetTop - box.clientHeight / 2, behavior: "smooth" });
  }));
  $("btn-reveal")?.addEventListener("click", async () => {
    const r = await api(`/api/handoffs/${c.id}/reveal`, { staff_id: me || null });
    $("cb-num").textContent = r.number;
    $("btn-reveal").disabled = true;
  });
  $("btn-done").addEventListener("click", async () => {
    await api(`/api/handoffs/${c.id}/done`, { staff_id: me || null, note: $("note").value, save_as_knowledge: $("save-k").checked });
    openCard(c.id);
  });
  $("btn-fb").addEventListener("click", async () => {
    const rc = document.querySelector('input[name="rc"]:checked');
    const missing = [...document.querySelectorAll("#missing input:checked")].map((x) => x.value);
    await api(`/api/handoffs/${c.id}/feedback`, { routing_correct: rc ? rc.value === "1" : null, missing_slots: missing, note: $("fb-note").value });
    $("fb-done").textContent = "피드백 저장됨";
  });
}

// ---- 실시간 이벤트 ---------------------------------------------------------
function toast(card) {
  const t = $("toast");
  t.innerHTML = `<div class="t1">새 인계 카드 · ${MODE_LABEL[card.mode]} ${langBadge(card)}</div>
    <div>${esc(card.to.name)} 선생님 · ${esc(card.to.duty_name)}</div>
    <div class="muted">${esc(card.summary)}</div>`;
  t.hidden = false;
  t.onclick = () => { t.hidden = true; tab = "open"; syncTabs(); openCard(card.id); };
  clearTimeout(t._timer);
  t._timer = setTimeout(() => (t.hidden = true), 12000);
}
function connectWs() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/teacher${me ? `?staff_id=${me}` : ""}`);
  ws.onopen = () => ($("ws-state").textContent = "실시간 연결됨");
  ws.onclose = () => { $("ws-state").textContent = "연결 끊김 — 다시 연결 중"; setTimeout(connectWs, 2000); };
  ws.onmessage = (m) => {
    const ev = JSON.parse(m.data);
    if (ev.type === "handoff.incoming") { toast(ev.card); loadList(); }
    else if (ev.type === "handoff.done" || ev.type === "handoff.opened") loadList();
    else if (ev.type === "presence.update") {
      const s = staff.find((x) => x.id === ev.staff_id);
      if (s) { s.presence = ev.presence; renderPresence(); }
    }
  };
}

function syncTabs() {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.status === tab));
  loadList();
}
document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => { tab = b.dataset.status; syncTabs(); }));
$("me").addEventListener("change", () => {
  me = $("me").value;
  localStorage.setItem("callbot.me", me);
  renderPresence();
  if (ws) { ws.onclose = null; ws.close(); }
  connectWs();
  loadList();
});

(async () => {
  slotLabels = await api("/api/slots");
  await loadStaff();
  await loadList();
  connectWs();
})();
