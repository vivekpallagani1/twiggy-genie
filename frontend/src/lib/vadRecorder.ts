/**
 * Local Web Audio API Voice Activity Detection (VAD) with noise-floor estimation,
 * pre-roll ring buffer, natural-pause hangover, and 16kHz mono PCM WAV encoding.
 * All audio stays ephemeral in memory and is never persisted to disk.
 */

export function encodeWav16kMono(samples: Float32Array, sourceSampleRate: number): Blob {
  const targetRate = 16000;
  const ratio = sourceSampleRate > 0 ? sourceSampleRate / targetRate : 1;
  const outLength = Math.max(1, Math.floor(samples.length / ratio));
  const buffer = new ArrayBuffer(44 + outLength * 2);
  const view = new DataView(buffer);

  const writeAscii = (offset: number, str: string) => {
    for (let i = 0; i < str.length; i += 1) {
      view.setUint8(offset + i, str.charCodeAt(i));
    }
  };

  writeAscii(0, "RIFF");
  view.setUint32(4, 36 + outLength * 2, true);
  writeAscii(8, "WAVE");
  writeAscii(12, "fmt ");
  view.setUint32(16, 16, true); // PCM chunk size
  view.setUint16(20, 1, true); // PCM format
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, targetRate, true);
  view.setUint32(28, targetRate * 2, true); // byte rate
  view.setUint16(32, 2, true); // block align
  view.setUint16(34, 16, true); // bits per sample
  writeAscii(36, "data");
  view.setUint32(40, outLength * 2, true);

  let offset = 44;
  for (let i = 0; i < outLength; i += 1) {
    const srcIdx = Math.min(samples.length - 1, Math.floor(i * ratio));
    const s = Math.max(-1, Math.min(1, samples[srcIdx]));
    view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    offset += 2;
  }

  return new Blob([buffer], { type: "audio/wav" });
}

export interface VadCallbacks {
  onSpeechStart?: () => void;
  onSpeechEnd: (samples: Float32Array, sampleRate: number) => void;
}

export class AdaptiveVadTracker {
  private readonly sampleRate: number;
  private readonly preRollMaxSamples: number;
  private readonly minSpeechMs: number;
  private readonly maxSpeechMs: number;
  private readonly silenceHangoverMs: number;
  private readonly startConfirmMs: number;
  private readonly callbacks: VadCallbacks;

  private preRollChunks: Float32Array[] = [];
  private preRollSamples = 0;
  private activeChunks: Float32Array[] = [];
  private activeSamples = 0;

  private noiseFloorRms = 0.008;
  private inSpeech = false;
  private paused = false;
  private bargeInMode = false;
  private aboveThresholdMs = 0;
  private silenceMs = 0;
  private speechMs = 0;

  constructor(
    sampleRate: number,
    callbacks: VadCallbacks,
    opts?: {
      preRollMs?: number;
      minSpeechMs?: number;
      maxSpeechMs?: number;
      silenceHangoverMs?: number;
      startConfirmMs?: number;
    },
  ) {
    this.sampleRate = sampleRate > 0 ? sampleRate : 16000;
    this.callbacks = callbacks;
    this.preRollMaxSamples = Math.round(((opts?.preRollMs ?? 550) / 1000) * this.sampleRate);
    this.minSpeechMs = opts?.minSpeechMs ?? 320;
    this.maxSpeechMs = opts?.maxSpeechMs ?? 14000;
    this.silenceHangoverMs = opts?.silenceHangoverMs ?? 1300;
    this.startConfirmMs = opts?.startConfirmMs ?? 130;
  }

  public getNoiseFloor(): number {
    return this.noiseFloorRms;
  }

  public isRecordingSpeech(): boolean {
    return this.inSpeech;
  }

  public setBargeInMode(enabled: boolean): void {
    this.bargeInMode = enabled;
    this.resetBuffers();
  }

  public pause(): void {
    this.paused = true;
    this.resetBuffers();
  }

  public resume(): void {
    this.paused = false;
    this.resetBuffers();
  }

  public resetBuffers(): void {
    this.inSpeech = false;
    this.aboveThresholdMs = 0;
    this.silenceMs = 0;
    this.speechMs = 0;
    this.preRollChunks = [];
    this.preRollSamples = 0;
    this.activeChunks = [];
    this.activeSamples = 0;
  }

  public pushFrame(frame: Float32Array): void {
    if (this.paused || frame.length === 0) return;

    let sumSq = 0;
    for (let i = 0; i < frame.length; i += 1) {
      sumSq += frame[i] * frame[i];
    }
    const rms = Math.sqrt(sumSq / frame.length);
    const frameMs = (frame.length / this.sampleRate) * 1000;

    const startThreshold = this.bargeInMode
      ? Math.max(0.036, this.noiseFloorRms * 3.8)
      : Math.max(0.018, this.noiseFloorRms * 2.6);
    const continueThreshold = this.bargeInMode
      ? Math.max(0.022, this.noiseFloorRms * 2.4)
      : Math.max(0.012, this.noiseFloorRms * 1.9);
    const confirmMs = this.bargeInMode ? 160 : this.startConfirmMs;
    const hangoverMs = this.bargeInMode ? 650 : this.silenceHangoverMs;
    const copy = new Float32Array(frame);

    if (!this.inSpeech) {
      // Maintain bounded pre-roll ring buffer
      this.preRollChunks.push(copy);
      this.preRollSamples += copy.length;
      while (this.preRollSamples > this.preRollMaxSamples && this.preRollChunks.length > 1) {
        const dropped = this.preRollChunks.shift();
        if (dropped) this.preRollSamples -= dropped.length;
      }

      if (rms >= startThreshold) {
        this.aboveThresholdMs += frameMs;
        if (this.aboveThresholdMs >= confirmMs) {
          this.inSpeech = true;
          this.silenceMs = 0;
          this.speechMs = this.aboveThresholdMs;
          this.activeChunks = [...this.preRollChunks];
          this.activeSamples = this.preRollSamples;
          this.preRollChunks = [];
          this.preRollSamples = 0;
          this.callbacks.onSpeechStart?.();
        }
      } else {
        this.aboveThresholdMs = 0;
        // Slowly adapt noise floor only during quiet frames
        this.noiseFloorRms = Math.min(0.04, Math.max(0.004, this.noiseFloorRms * 0.94 + rms * 0.06));
      }
      return;
    }

    // Currently capturing speech
    this.activeChunks.push(copy);
    this.activeSamples += copy.length;
    this.speechMs += frameMs;

    if (rms >= continueThreshold) {
      this.silenceMs = 0;
    } else {
      this.silenceMs += frameMs;
    }

    if (this.silenceMs >= hangoverMs || this.speechMs >= this.maxSpeechMs) {
      const totalSpeechMs = this.speechMs - (this.silenceMs >= hangoverMs ? this.silenceMs * 0.6 : 0);
      const chunks = this.activeChunks;
      const totalLen = this.activeSamples;
      this.resetBuffers();

      if (totalSpeechMs >= this.minSpeechMs && totalLen > 0) {
        const merged = new Float32Array(totalLen);
        let pos = 0;
        for (const c of chunks) {
          merged.set(c, pos);
          pos += c.length;
        }
        this.callbacks.onSpeechEnd(merged, this.sampleRate);
      }
    }
  }
}
