export const TARGET_SAMPLE_RATE = 16000;
export const MAX_RECORD_MS = 25000;
export const MIN_RECORD_MS = 500;

export function downsampleTo16k(
  samples: Float32Array,
  inputSampleRate: number,
  targetRate = TARGET_SAMPLE_RATE,
): Float32Array {
  if (inputSampleRate === targetRate || samples.length === 0) {
    return samples;
  }
  const ratio = inputSampleRate / targetRate;
  const outLength = Math.max(1, Math.round(samples.length / ratio));
  const out = new Float32Array(outLength);

  for (let i = 0; i < outLength; i += 1) {
    const srcIdx = i * ratio;
    const low = Math.floor(srcIdx);
    const high = Math.min(samples.length - 1, low + 1);
    const frac = srcIdx - low;
    out[i] = samples[low] * (1 - frac) + samples[high] * frac;
  }
  return out;
}

export function encodeWavPcm16(
  samples: Float32Array,
  inputSampleRate: number,
  targetSampleRate = TARGET_SAMPLE_RATE,
): Uint8Array {
  const resampled = downsampleTo16k(samples, inputSampleRate, targetSampleRate);
  const dataBytes = resampled.length * 2;
  const buffer = new ArrayBuffer(44 + dataBytes);
  const view = new DataView(buffer);

  const writeAscii = (offset: number, text: string) => {
    for (let i = 0; i < text.length; i += 1) {
      view.setUint8(offset + i, text.charCodeAt(i));
    }
  };

  writeAscii(0, "RIFF");
  view.setUint32(4, 36 + dataBytes, true);
  writeAscii(8, "WAVE");
  writeAscii(12, "fmt ");
  view.setUint32(16, 16, true); // PCM fmt chunk size
  view.setUint16(20, 1, true); // PCM format = 1
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, targetSampleRate, true);
  view.setUint32(28, targetSampleRate * 2, true); // byte rate
  view.setUint16(32, 2, true); // block align
  view.setUint16(34, 16, true); // bits per sample
  writeAscii(36, "data");
  view.setUint32(40, dataBytes, true);

  let offset = 44;
  for (let i = 0; i < resampled.length; i += 1) {
    const clamped = Math.max(-1, Math.min(1, resampled[i]));
    const pcm = clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff);
    view.setInt16(offset, pcm, true);
    offset += 2;
  }

  return new Uint8Array(buffer);
}

export function mergeFloat32Chunks(chunks: Float32Array[]): Float32Array {
  const total = chunks.reduce((acc, c) => acc + c.length, 0);
  const merged = new Float32Array(total);
  let pos = 0;
  for (const chunk of chunks) {
    merged.set(chunk, pos);
    pos += chunk.length;
  }
  return merged;
}

export interface MicRecordingSession {
  stop: () => Promise<{ wav: Blob; durationMs: number }>;
  cancel: () => void;
}

export async function startWavMicRecording(
  onAutoStop?: () => void,
): Promise<MicRecordingSession> {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error("Microphone API is unavailable in this browser context.");
  }

  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      channelCount: 1,
      echoCancellation: true,
      noiseSuppression: true,
    },
  });

  const ctx = new AudioContext();
  const source = ctx.createMediaStreamSource(stream);
  const chunks: Float32Array[] = [];
  const startedAt = performance.now();
  let stopped = false;

  let cleanupAudio: () => void = () => {};

  if (ctx.audioWorklet) {
    try {
      await ctx.audioWorklet.addModule("/worklets/pcm-recorder.js");
      const workletNode = new AudioWorkletNode(ctx, "pcm-recorder");
      workletNode.port.onmessage = (evt: MessageEvent<Float32Array>) => {
        if (!stopped && evt.data) {
          chunks.push(evt.data);
        }
      };
      source.connect(workletNode);
      workletNode.connect(ctx.destination);
      cleanupAudio = () => {
        workletNode.disconnect();
      };
    } catch {
      const processor = ctx.createScriptProcessor(4096, 1, 1);
      processor.onaudioprocess = (evt) => {
        if (!stopped) {
          chunks.push(new Float32Array(evt.inputBuffer.getChannelData(0)));
        }
      };
      source.connect(processor);
      processor.connect(ctx.destination);
      cleanupAudio = () => {
        processor.disconnect();
      };
    }
  } else {
    const processor = ctx.createScriptProcessor(4096, 1, 1);
    processor.onaudioprocess = (evt) => {
      if (!stopped) {
        chunks.push(new Float32Array(evt.inputBuffer.getChannelData(0)));
      }
    };
    source.connect(processor);
    processor.connect(ctx.destination);
    cleanupAudio = () => {
      processor.disconnect();
    };
  }

  let autoStopTimer: number | undefined;

  const tearDown = () => {
    if (autoStopTimer !== undefined) {
      window.clearTimeout(autoStopTimer);
    }
    cleanupAudio();
    source.disconnect();
    for (const track of stream.getTracks()) {
      track.stop();
    }
    void ctx.close();
  };

  if (onAutoStop) {
    autoStopTimer = window.setTimeout(() => {
      if (!stopped) {
        onAutoStop();
      }
    }, MAX_RECORD_MS);
  }

  return {
    stop: async () => {
      if (stopped) {
        return { wav: new Blob([], { type: "audio/wav" }), durationMs: 0 };
      }
      stopped = true;
      const durationMs = performance.now() - startedAt;
      const sampleRate = ctx.sampleRate;
      tearDown();

      const merged = mergeFloat32Chunks(chunks);
      const bytes = encodeWavPcm16(merged, sampleRate, TARGET_SAMPLE_RATE);
      const wavCopy = new Uint8Array(bytes.byteLength);
      wavCopy.set(bytes);
      return {
        wav: new Blob([wavCopy.buffer], { type: "audio/wav" }),
        durationMs,
      };
    },
    cancel: () => {
      if (!stopped) {
        stopped = true;
        tearDown();
      }
    },
  };
}
