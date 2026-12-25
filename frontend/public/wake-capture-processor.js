class JarvisWakeCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.frame = new Float32Array(1280)
    this.offset = 0
  }

  process(inputs, outputs) {
    const input = inputs[0]?.[0]
    for (const channel of outputs[0] ?? []) channel.fill(0)
    if (input) {
      for (let index = 0; index < input.length; index += 1) {
        this.frame[this.offset] = input[index]
        this.offset += 1
        if (this.offset === this.frame.length) {
          const frame = this.frame
          this.frame = new Float32Array(1280)
          this.offset = 0
          this.port.postMessage(frame.buffer, [frame.buffer])
        }
      }
    }
    return true
  }
}

registerProcessor('jarvis-wake-capture', JarvisWakeCaptureProcessor)
