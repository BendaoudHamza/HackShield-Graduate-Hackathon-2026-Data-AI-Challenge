/**
 * The voice statement as a 16 kHz mono WAV file: what the speech model on the server reads. Browsers record WebM,
 * Ogg or MP4 depending on the browser; the browser decodes its own recording here, so the server needs no audio
 * decoder. 16 kHz mono, 16-bit: about 32 KB a second (under 6 MB for 3 minutes).
 */

export const WAV_RATE = 16_000;

/** Decode a recording and resample it to 16 kHz mono. */
async function decode16k(blob: Blob): Promise<Float32Array> {
  const context = new AudioContext();
  try {
    const decoded = await context.decodeAudioData(await blob.arrayBuffer());
    const length = Math.max(1, Math.ceil(decoded.duration * WAV_RATE));
    const offline = new OfflineAudioContext(1, length, WAV_RATE);
    const source = offline.createBufferSource();
    source.buffer = decoded; // the channels are mixed down to the one output channel
    source.connect(offline.destination);
    source.start();
    return (await offline.startRendering()).getChannelData(0);
  } finally {
    void context.close();
  }
}

/** Samples in [-1, 1] as a 16-bit PCM WAV file. */
export function encodeWav(samples: Float32Array, rate = WAV_RATE): Blob {
  const data = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const text = (at: number, s: string) => [...s].forEach((c, i) => data.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF");
  data.setUint32(4, 36 + samples.length * 2, true);
  text(8, "WAVE");
  text(12, "fmt ");
  data.setUint32(16, 16, true); // size of the format block
  data.setUint16(20, 1, true); // PCM
  data.setUint16(22, 1, true); // mono
  data.setUint32(24, rate, true);
  data.setUint32(28, rate * 2, true); // bytes per second
  data.setUint16(32, 2, true); // bytes per sample
  data.setUint16(34, 16, true); // bits per sample
  text(36, "data");
  data.setUint32(40, samples.length * 2, true);
  samples.forEach((v, i) => {
    const s = Math.max(-1, Math.min(1, v));
    data.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  });
  return new Blob([data.buffer], { type: "audio/wav" });
}

/** The recording as WAV, or null when this browser cannot decode it (the original is then sent as it is). */
export async function toWav(blob: Blob): Promise<Blob | null> {
  try {
    return encodeWav(await decode16k(blob));
  } catch {
    return null;
  }
}
