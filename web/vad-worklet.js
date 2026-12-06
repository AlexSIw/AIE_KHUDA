// 마이크 소리를 약 20ms씩 묶어 메인 스레드(voice.js)로 넘긴다.
class Capture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.size = Math.round(sampleRate * 0.02);
    this.parts = [];
    this.n = 0;
  }

  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) {
      this.parts.push(ch.slice());
      this.n += ch.length;
      if (this.n >= this.size) {
        const out = new Float32Array(this.n);
        let o = 0;
        for (const p of this.parts) { out.set(p, o); o += p.length; }
        this.port.postMessage(out, [out.buffer]);
        this.parts = [];
        this.n = 0;
      }
    }
    return true;
  }
}
registerProcessor("capture", Capture);
