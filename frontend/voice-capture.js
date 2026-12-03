// Runs on the Web Audio rendering thread. Send small PCM blocks, not one message per sample.
// Output is silent; the microphone is never routed back to the speakers.
class RGVoiceCapture extends AudioWorkletProcessor {
 constructor(){super();this.buffer=new Float32Array(1024);this.offset=0}
 process(inputs){
  const samples=inputs[0]?.[0];
  if(samples)for(let i=0;i<samples.length;i++){
   this.buffer[this.offset++]=samples[i];
   if(this.offset===this.buffer.length){this.port.postMessage(this.buffer,[this.buffer.buffer]);this.buffer=new Float32Array(1024);this.offset=0}
  }
  return true
 }
}
registerProcessor('rg-voice-capture',RGVoiceCapture);
