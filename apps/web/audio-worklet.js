class PcmFramesProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._phase = 0;
    this._ring = new Int16Array(512);
    this._ringLen = 0;
    this._rmsAcc = 0;
    this._rmsCount = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) {
      return true;
    }

    const channel = input[0];
    const ratio = sampleRate / 16000;

    for (let i = 0; i < channel.length; i += 1) {
      this._rmsAcc += channel[i] * channel[i];
      this._rmsCount += 1;
    }

    while (this._phase < channel.length) {
      const lo = Math.floor(this._phase);
      const hi = Math.min(channel.length - 1, lo + 1);
      const frac = this._phase - lo;
      const sample = channel[lo] * (1 - frac) + channel[hi] * frac;
      const clamped = Math.max(-1, Math.min(1, sample));
      const int16 = clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff);

      this._ring[this._ringLen] = int16;
      this._ringLen += 1;

      if (this._ringLen === 512) {
        const frameCopy = new Int16Array(this._ring);
        const rms = Math.sqrt(this._rmsAcc / Math.max(1, this._rmsCount));
        this._rmsAcc = 0;
        this._rmsCount = 0;
        this.port.postMessage(
          { type: "frame", buffer: frameCopy.buffer, rms },
          [frameCopy.buffer],
        );
        this._ringLen = 0;
      }

      this._phase += ratio;
    }

    this._phase -= channel.length;
    return true;
  }
}

registerProcessor("pcm-frames", PcmFramesProcessor);
