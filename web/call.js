// 학생 데모 통화 페이지 — 전화 대신 텍스트로, 또는 음성(브라우저 마이크, voice.js)으로 봇과 대화한다.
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
let callLang = "ko";
let closed = false;
let busy = false;
let cfg = null;
let mic = null; // 음성을 켜면 Mic
let fillerBlob = null; // "네, 잠시만요" 미리 만든 소리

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
    closed = true;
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
  stopPlaying();
  mic?.pause();
  $("messages").innerHTML = "";
  const lang = $("lang").value;
  const reply = await api("/api/calls", { lang });
  callId = reply.call_id;
  callLang = lang;
  closed = false;
  addMsg("system", `통화 시작 (call ${callId} · ${$("lang").selectedOptions[0].textContent})`);
  renderSamples(lang);
  render(reply);
  setEnabled(true);
  if (!mic) return $("input").focus();
  await loadFiller();
  await speak(reply.say);
  listen();
}

async function send(text) {
  if (!callId || busy || !text.trim()) return;
  busy = true;
  setEnabled(false);
  mic?.pause();
  addMsg("student", text, nextTurnId("student"));
  $("input").value = "";
  $("typing").textContent = "봇이 생각하는 중…";
  const t0 = performance.now();
  try {
    const reply = await api(`/api/calls/${callId}/turn`, { text });
    $("typing").textContent = `응답 ${Math.round(performance.now() - t0)} ms`;
    render(reply);
    await speak(reply.say);
  } catch (e) {
    $("typing").textContent = "";
    addMsg("system callback", `오류: ${e.message}`);
  } finally {
    busy = false;
    if (!closed) setEnabled(true);
    listen();
    $("input").focus();
  }
}

// ---- 음성 (서버가 VOICE=on일 때) ---------------------------------------------
function voiceStatus(text) { $("voice-status").textContent = text; }

async function tts(text) {
  const res = await fetch("/api/tts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, lang: callLang }),
  });
  if (!res.ok) throw new Error(`TTS ${res.status} ${await res.text()}`);
  return { blob: await res.blob(), ms: Number(res.headers.get("X-TTS-ms")) };
}

async function loadFiller() {
  fillerBlob = (await tts(cfg.filler[callLang])).blob;
}

async function speak(text) {
  if (!mic || !text) return;
  mic.pause();
  voiceStatus("봇이 말하는 중…");
  await playWav((await tts(text)).blob);
}

function listen() {
  if (!mic) return;
  if (!callId || closed) return voiceStatus(closed ? "통화가 끝났습니다" : "새 통화를 누르면 봇이 먼저 말합니다");
  mic.resume();
  voiceStatus("듣는 중… 말씀하세요");
}

// 학생 한 마디(말 끝 감지 후)를 보내고, 답이 1초 안에 소리로 준비되지 않으면 "잠시만요"를 먼저 들려준다.
async function voiceTurn(wav) {
  if (!callId || closed || busy) return listen();
  busy = true;
  setEnabled(false);
  voiceStatus("받아쓰고 생각하는 중…");
  const t0 = performance.now();
  let filler = null;
  const timer = setTimeout(() => { if (fillerBlob) filler = playWav(fillerBlob); }, 1000);
  try {
    const res = await fetch(`/api/calls/${callId}/voice`, { method: "POST", headers: { "Content-Type": "audio/wav" }, body: wav });
    if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
    const r = await res.json();
    if (!r.heard) {
      clearTimeout(timer);
      $("typing").textContent = `말소리를 못 알아들었어요 (받아쓰기 ${r.stt_ms} ms)`;
      return;
    }
    addMsg("student", r.heard, nextTurnId("student"));
    render(r);
    const audio = await tts(r.say);
    clearTimeout(timer);
    if (filler) await filler;
    voiceStatus("봇이 말하는 중…");
    await playWav(audio.blob, () => {
      $("typing").textContent = `받아쓰기 ${r.stt_ms} ms · 두뇌 ${r.brain_ms} ms · 음성 합성 ${audio.ms} ms`
        + ` → 말 끝에서 봇 목소리까지 ${Math.round(performance.now() - t0)} ms (+ 말 끝 판단 ${VAD.endSilenceMs} ms)`
        + (filler ? " · '잠시만요' 먼저 재생" : "");
    });
  } catch (e) {
    clearTimeout(timer);
    addMsg("system callback", `오류: ${e.message}`);
  } finally {
    busy = false;
    if (!closed) setEnabled(true);
    listen();
  }
}

async function startVoice() {
  const m = new Mic(voiceTurn, (rms, paused) => {
    $("mic-level").style.width = `${Math.min(100, rms * 400)}%`;
    $("mic-level").parentElement.classList.toggle("off", paused);
  });
  try {
    await m.start();
    mic = m; // 마이크가 실제로 켜진 뒤에만 음성 모드
  } catch (e) {
    $("voice").checked = false;
    addMsg("system callback", `마이크를 쓸 수 없어요: ${e.message} (주소가 http://localhost 인지 확인)`);
    return;
  }
  $("voice-bar").hidden = false;
  if (callId && !closed) await loadFiller();
  listen();
}

function stopVoice() {
  stopPlaying();
  mic?.stop();
  mic = null;
  $("voice-bar").hidden = true;
}

$("voice").addEventListener("change", () => ($("voice").checked ? startVoice() : stopVoice()));

$("composer").addEventListener("submit", (e) => { e.preventDefault(); send($("input").value); });
$("btn-new").addEventListener("click", () => newCall().catch((e) => addMsg("system callback", `오류: ${e.message}`)));
$("btn-end").addEventListener("click", async () => {
  if (!callId) return;
  stopPlaying();
  mic?.pause();
  const r = await api(`/api/calls/${callId}/end`, {});
  closed = true;
  addMsg("system", `통화 종료 (결과: ${r.outcome})`);
  setEnabled(false);
  listen();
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
  cfg = c;
  $("voice-wrap").hidden = !c.voice;
  $("cfg").textContent = `LLM: ${c.backend} / ${c.model} · 질문 정책: ${c.slot_policy} (최대 ${c.max_questions}) · 지금 ${c.now.replace("T", " ")} ${c.in_business_hours ? "업무시간" : "업무시간 외"}`;
});
