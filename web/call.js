// 학생 데모 통화 페이지 — 전화 대신 텍스트로 봇과 대화한다.
const $ = (id) => document.getElementById(id);
const CLASS_LABEL = { notice: "공지형", procedure: "절차형", judgment: "판단형", sensitive: "민감" };
const STATUS_LABEL = { open: "진행 중", answered: "답변함", ready: "정보 수집 끝", done: "끝" };
const SAMPLES = {
  ko: [
    "휴학 신청 언제까지 할 수 있어요?",
    "교육과정이 바뀌어서 전공필수가 없어졌는데 어떻게 해요?",
    "저 이번 학기 끝나면 학교 다 끝나는 건지 궁금해서요",
    "휴학하려는데 장학금은 어떻게 되는지도 궁금해요",
    "성적이 좀 이상하게 나온 것 같아서요",
    "그냥 선생님이랑 직접 통화하고 싶어요",
  ],
  en: [
    "When is the deadline to apply for a leave of absence?",
    "I'm a computer engineering student, class of 2022. Operating Systems was removed from the required courses. Can another course count instead?",
    "My scholarship from last semester hasn't been paid yet.",
    "I think my grade is wrong.",
    "I'd like to speak to a staff member directly.",
  ],
  zh: [
    "休学申请到什么时候截止？",
    "我是计算机工程专业22级的，数据结构这门必修课被取消了，可以用别的课代替吗？",
    "上学期的奖学金还没到账。",
    "我觉得我的成绩好像有问题。",
    "我想直接跟老师通话。",
  ],
};

let callId = null;
let busy = false;

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function addMsg(kind, text, tid) {
  const el = document.createElement("div");
  el.className = `msg ${kind}`;
  el.innerHTML = (tid ? `<span class="tid">${esc(tid)}</span>` : "") + esc(text);
  $("messages").appendChild(el);
  $("messages").scrollTop = $("messages").scrollHeight;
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

function setEnabled(on) {
  $("input").disabled = !on;
  $("btn-send").disabled = !on;
  document.querySelectorAll("#samples button").forEach((b) => (b.disabled = !on));
}

function nextTurnId(kind) {
  // 서버와 같은 규칙: 학생 s1, s2 … / 봇 b1, b2 …
  const n = document.querySelectorAll(`.msg.${kind}`).length + 1;
  return `${kind === "student" ? "s" : "b"}${n}`;
}

function render(reply) {
  if (reply.say) addMsg("bot", reply.say, nextTurnId("bot"));
  for (const card of reply.new_handoffs || []) {
    const who = `${card.to.duty_name} · ${card.to.name} 선생님 (내선 ${card.to.extension})`;
    const text = card.mode === "connect"
      ? `[모의 연결] ${who}께 연결됨 — 실제 전화는 연결되지 않습니다. 카드가 선생님 화면에 떴어요.`
      : `[콜백 접수] ${who} 대기함에 카드가 들어갔어요.`;
    addMsg(`system ${card.mode}`, text);
  }
  if (reply.closed) {
    addMsg("system", "통화가 끝났습니다. '새 통화'로 다시 시작하세요.");
    setEnabled(false);
  }
  renderDebug(reply.debug, reply.expecting);
}

function renderDebug(d, expecting) {
  if (!d) return;
  $("dbg-intents").innerHTML = d.intents.length
    ? d.intents.map((i) => `
      <div class="intent-row">
        <strong>${esc(i.name)}</strong>
        <span class="badge ${esc(i.answer_class)}">${CLASS_LABEL[i.answer_class] || i.answer_class}</span>
        <span class="badge">${STATUS_LABEL[i.status] || i.status}</span>
        ${i.asked_slots.length ? `<span class="muted">질문 ${i.asked_slots.length}개</span>` : ""}
      </div>`).join("")
    : `<span class="muted">아직 파악 못 함</span>`;

  const slots = Object.entries(d.slots);
  $("dbg-slots").innerHTML = slots.length
    ? slots.map(([k, v]) => `<tr><td>${esc(v.label)}</td><td>${v.status === "unknown"
        ? `<span class="badge unknown">학생이 모름</span>`
        : esc(v.value)} ${v.evidence.map((e) => `<span class="chip">${esc(e)}</span>`).join("")}</td></tr>`).join("")
      + (d.callback ? `<tr><td>콜백 번호</td><td>${esc(d.callback)}</td></tr>` : "")
    : `<tr><td class="muted" colspan="2">없음</td></tr>`;

  const kindLabel = { none: "-", slot: "빈칸 답", offer: "예/아니오", choice: "선택지", callback: "연락처", clarify: "문의 내용 설명" };
  $("dbg-pending").textContent = expecting
    ? `${kindLabel[expecting.kind] || expecting.kind}${expecting.slot ? ` (${expecting.slot})` : ""}${expecting.options?.length ? `: ${expecting.options.join(" / ")}` : ""}`
    : "-";

  const routed = d.intents.filter((i) => i.routing);
  $("dbg-routing").innerHTML = routed.length
    ? routed.map((i) => `<div><strong>${esc(i.name)}</strong> · ${esc(i.routing.method)}${i.routing.ambiguous ? ' · <span class="badge judgment">애매함</span>' : ""}
        <ol>${i.routing.candidates.map((c) => `<li>${esc(c.duty_id)} / ${esc(c.staff_id)} — ${c.score.toFixed(2)} <span class="muted">${esc(c.reason)}</span></li>`).join("")}</ol></div>`).join("")
    : "-";

  $("dbg-llm").innerHTML = d.llm_calls.length
    ? d.llm_calls.map((c) => `<tr><td>${esc(c.task)}</td><td>${c.ms} ms ${c.ok ? "" : `<span class="badge sensitive">실패</span> ${esc(c.error || "")}`}${c.attempts > 1 ? ` · 재시도 ${c.attempts - 1}` : ""}</td></tr>`).join("")
    : `<tr><td class="muted" colspan="2">없음</td></tr>`;

  $("dbg-understanding").textContent = d.understanding ? JSON.stringify(d.understanding, null, 1) : "-";
}

async function newCall() {
  $("messages").innerHTML = "";
  const lang = $("lang").value;
  const reply = await api("/api/calls", { lang });
  callId = reply.call_id;
  addMsg("system", `통화 시작 (call ${callId} · ${$("lang").selectedOptions[0].textContent})`);
  renderSamples(lang);
  render(reply);
  setEnabled(true);
  $("input").focus();
}

async function send(text) {
  if (!callId || busy || !text.trim()) return;
  busy = true;
  setEnabled(false);
  addMsg("student", text, nextTurnId("student"));
  $("input").value = "";
  $("typing").textContent = "봇이 생각하는 중…";
  const t0 = performance.now();
  try {
    const reply = await api(`/api/calls/${callId}/turn`, { text });
    $("typing").textContent = `응답 ${Math.round(performance.now() - t0)} ms`;
    render(reply);
    if (!reply.closed) setEnabled(true);
  } catch (e) {
    $("typing").textContent = "";
    addMsg("system callback", `오류: ${e.message}`);
    setEnabled(true);
  } finally {
    busy = false;
    $("input").focus();
  }
}

$("composer").addEventListener("submit", (e) => { e.preventDefault(); send($("input").value); });
$("btn-new").addEventListener("click", newCall);
$("btn-end").addEventListener("click", async () => {
  if (!callId) return;
  const r = await api(`/api/calls/${callId}/end`, {});
  addMsg("system", `통화 종료 (결과: ${r.outcome})`);
  setEnabled(false);
});
function renderSamples(lang) {
  $("samples").innerHTML = "";
  for (const s of SAMPLES[lang]) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = s;
    b.disabled = $("input").disabled;
    b.addEventListener("click", () => send(s));
    $("samples").appendChild(b);
  }
}
renderSamples("ko");
api("/api/config").then((c) => {
  $("cfg").textContent = `LLM: ${c.backend} / ${c.model} · 질문 정책: ${c.slot_policy} (최대 ${c.max_questions}) · 지금 ${c.now.replace("T", " ")} ${c.in_business_hours ? "업무시간" : "업무시간 외"}`;
});
