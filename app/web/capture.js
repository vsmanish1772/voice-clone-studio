// Send mono PCM in blocks. Leave the audio output silent to avoid feedback.
class VoiceCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Float32Array(1024);
    this.used = 0;
  }
  process(inputs) {
    const mono = inputs[0]?.[0];
    if (mono)
      for (const sample of mono) {
        this.block[this.used++] = sample;
        if (this.used === this.block.length) {
          this.port.postMessage(this.block);
          this.used = 0;
        }
      }
    return true;
  }
}
registerProcessor('voice-capture', VoiceCapture);
