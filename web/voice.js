// 음성 데모: 마이크 → 말 끝 감지(소리 크기) → 16kHz WAV, 그리고 봇 목소리 재생.
// 모델은 전부 서버(이 PC)에서 돈다. 브라우저 내장 음성 인식은 소리를 밖으로 보내서 쓰지 않는다.

const VAD = {
  endSilenceMs: 600, // 이만큼 조용하면 말이 끝난 것으로 본다
  prerollMs: 300, // 말 시작 직전 소리도 붙여 보낸다 (첫 음절이 잘리지 않게)
  startMs: 60, // 이만큼 연속으로 크면 말 시작
  minSpeechMs: 200, // 이보다 짧으면 기침·잡음으로 보고 버린다
  maxMs: 15000, // 한 번에 최대 길이
  minLevel: 0.01, // 문턱의 최솟값 (RMS). 실제 문턱은 주변 소음 × 3
};

class Mic {
  constructor(onUtterance, onLevel) {
    this.onUtterance = onUtterance; // (wavBlob) => void. 부른 뒤에는 resume() 전까지 듣지 않는다
    this.onLevel = onLevel;
    this.paused = true;
    this.noise = VAD.minLevel / 3;
    this.reset();
  }

  async start() {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    this.ctx = new AudioContext();
    await this.ctx.audioWorklet.addModule("/static/vad-worklet.js");
    const node = new AudioWorkletNode(this.ctx, "capture");
    node.port.onmessage = (e) => this.frame(e.data);
    const mute = this.ctx.createGain();
    mute.gain.value = 0; // 그래프가 돌도록 출력에 잇되 소리는 내지 않는다
    this.ctx.createMediaStreamSource(this.stream).connect(node);
    node.connect(mute).connect(this.ctx.destination);
  }

  stop() {
    this.paused = true;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close();
  }

  pause() { this.paused = true; this.reset(); }
  resume() { this.reset(); this.paused = false; }

  reset() {
    this.speaking = false;
    this.pre = [];
    this.chunks = [];
    this.loudMs = 0;
    this.speechMs = 0;
    this.silentMs = 0;
    this.totalMs = 0;
  }

  frame(x) {
    let sum = 0;
    for (const v of x) sum += v * v;
    const rms = Math.sqrt(sum / x.length);
    const ms = (x.length / this.ctx.sampleRate) * 1000;
    this.onLevel?.(rms, this.paused);
    if (this.paused) return;
    const loud = rms > Math.max(VAD.minLevel, this.noise * 3);

    if (!this.speaking) {
      this.pre.push(x);
      while (this.pre.length * ms > VAD.prerollMs) this.pre.shift();
      if (!loud) {
        this.loudMs = 0;
        this.noise = this.noise * 0.95 + rms * 0.05;
        return;
      }
      this.loudMs += ms;
      if (this.loudMs < VAD.startMs) return;
      this.speaking = true;
      this.chunks = this.pre;
      this.pre = [];
      this.speechMs = this.loudMs;
      this.totalMs = this.chunks.length * ms;
      return;
    }

    this.chunks.push(x);
    this.totalMs += ms;
    if (loud) { this.silentMs = 0; this.speechMs += ms; } else this.silentMs += ms;
    if (this.silentMs < VAD.endSilenceMs && this.totalMs < VAD.maxMs) return;
    const chunks = this.chunks;
    const enough = this.speechMs >= VAD.minSpeechMs;
    this.reset();
    if (!enough) return;
    this.paused = true;
    this.onUtterance(toWav16k(chunks, this.ctx.sampleRate));
  }
}

// 마이크 샘플레이트(보통 48kHz) → 16kHz 모노 16비트 WAV. 구간 평균으로 줄여서 높은 소리가 섞이지 않게 한다.
function toWav16k(chunks, rate) {
  const n = chunks.reduce((a, c) => a + c.length, 0);
  const all = new Float32Array(n);
  let o = 0;
  for (const c of chunks) { all.set(c, o); o += c.length; }
  const ratio = rate / 16000;
  const m = Math.floor(n / ratio);
  const view = new DataView(new ArrayBuffer(44 + m * 2));
  const str = (off, s) => { for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)); };
  str(0, "RIFF"); view.setUint32(4, 36 + m * 2, true); str(8, "WAVE");
  str(12, "fmt "); view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, 16000, true); view.setUint32(28, 32000, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  str(36, "data"); view.setUint32(40, m * 2, true);
  for (let i = 0; i < m; i++) {
    const a = Math.floor(i * ratio);
    const b = Math.min(n, Math.max(a + 1, Math.floor((i + 1) * ratio)));
    let s = 0;
    for (let k = a; k < b; k++) s += all[k];
    s /= b - a;
    view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 32767, true);
  }
  return new Blob([view.buffer], { type: "audio/wav" });
}

// 재생이 끝나면(또는 멈추면) 끝나는 Promise. onStart는 실제로 소리가 나기 시작할 때.
let playing = null;
function playWav(blob, onStart) {
  return new Promise((resolve) => {
    const a = new Audio(URL.createObjectURL(blob));
    playing = a;
    const done = () => {
      URL.revokeObjectURL(a.src);
      if (playing === a) playing = null;
      resolve();
    };
    a.onplaying = () => onStart?.();
    a.onended = done;
    a.onerror = done;
    a.onpause = done;
    a.play().catch(done);
  });
}

function stopPlaying() { playing?.pause(); }
