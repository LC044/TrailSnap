import { onUnmounted, ref } from 'vue'

/**
 * Pure Web Audio API ambient cinema soundscape synthesizer.
 * Creates a gentle, warm nostalgic chord progression (Fmaj7 -> Cmaj9 -> Dm9 -> Bbmaj7)
 * with soft bell harmonics—zero external MP3 dependency, works offline on any NAS/device.
 */
export function useAnnualSoundscape() {
  const isPlaying = ref(false)
  let ctx: AudioContext | null = null
  let masterGain: GainNode | null = null
  let timerId: number | null = null
  let stepIndex = 0
  let wasPlayingBeforeHide = false

  // Warm cinema voicings in Hz
  const chords: number[][] = [
    [174.61, 261.63, 329.63, 440.0, 523.25], // Fmaj9
    [130.81, 261.63, 329.63, 392.0, 587.33], // Cmaj9
    [146.83, 261.63, 349.23, 440.0, 659.25], // Dm9
    [116.54, 233.08, 293.66, 440.0, 523.25], // Bbmaj7
  ]

  const melodyNotes = [659.25, 587.33, 523.25, 440.0, 523.25, 698.46, 587.33, 523.25]

  function ensureContext() {
    if (!ctx) {
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
      ctx = new AudioCtx()
      masterGain = ctx.createGain()
      masterGain.gain.setValueAtTime(0.0001, ctx.currentTime)
      masterGain.connect(ctx.destination)
    }
    if (ctx.state === 'suspended') {
      ctx.resume().catch(() => {})
    }
  }

  function playWarmChord(freqs: number[], melodyFreq: number) {
    if (!ctx || !masterGain || !isPlaying.value) return
    const now = ctx.currentTime

    const filter = ctx.createBiquadFilter()
    filter.type = 'lowpass'
    filter.frequency.setValueAtTime(920, now)
    filter.frequency.exponentialRampToValueAtTime(420, now + 4.2)
    filter.connect(masterGain)

    freqs.forEach((freq, idx) => {
      if (!ctx) return
      const osc = ctx.createOscillator()
      const noteGain = ctx.createGain()
      osc.type = idx === 0 ? 'sine' : 'triangle'
      osc.frequency.setValueAtTime(freq, now + idx * 0.06)

      const peak = idx === 0 ? 0.11 : 0.045
      noteGain.gain.setValueAtTime(0.0001, now + idx * 0.06)
      noteGain.gain.linearRampToValueAtTime(peak, now + idx * 0.06 + 0.85)
      noteGain.gain.exponentialRampToValueAtTime(0.0001, now + 4.6)

      osc.connect(noteGain)
      noteGain.connect(filter)
      osc.start(now + idx * 0.06)
      osc.stop(now + 4.7)
    })

    // Delicate music-box bell overtone
    const bellOsc = ctx.createOscillator()
    const bellGain = ctx.createGain()
    bellOsc.type = 'sine'
    bellOsc.frequency.setValueAtTime(melodyFreq, now + 0.45)
    bellGain.gain.setValueAtTime(0.0001, now + 0.45)
    bellGain.gain.linearRampToValueAtTime(0.038, now + 0.56)
    bellGain.gain.exponentialRampToValueAtTime(0.0001, now + 3.4)
    bellOsc.connect(bellGain)
    bellGain.connect(filter)
    bellOsc.start(now + 0.45)
    bellOsc.stop(now + 3.5)
  }

  function scheduleLoop() {
    if (!isPlaying.value) return
    const chord = chords[stepIndex % chords.length]
    const bell = melodyNotes[stepIndex % melodyNotes.length]
    playWarmChord(chord, bell)
    stepIndex += 1
    timerId = window.setTimeout(scheduleLoop, 4300)
  }

  function start() {
    try {
      ensureContext()
      if (!ctx || !masterGain) return
      isPlaying.value = true
      const now = ctx.currentTime
      masterGain.gain.cancelScheduledValues(now)
      masterGain.gain.setValueAtTime(Math.max(0.0001, masterGain.gain.value), now)
      masterGain.gain.linearRampToValueAtTime(0.45, now + 0.8)
      if (timerId !== null) window.clearTimeout(timerId)
      scheduleLoop()
    } catch {
      isPlaying.value = false
    }
  }

  function stop() {
    isPlaying.value = false
    if (timerId !== null) {
      window.clearTimeout(timerId)
      timerId = null
    }
    if (ctx && masterGain) {
      const now = ctx.currentTime
      masterGain.gain.cancelScheduledValues(now)
      masterGain.gain.setValueAtTime(Math.max(0.0001, masterGain.gain.value), now)
      masterGain.gain.exponentialRampToValueAtTime(0.0001, now + 0.4)
    }
  }

  function toggle() {
    if (isPlaying.value) stop()
    else start()
  }

  function handleVisibility() {
    if (document.hidden) {
      wasPlayingBeforeHide = isPlaying.value
      if (isPlaying.value) stop()
    } else if (wasPlayingBeforeHide) {
      wasPlayingBeforeHide = false
      start()
    }
  }

  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', handleVisibility)
  }

  onUnmounted(() => {
    stop()
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', handleVisibility)
    }
    if (ctx) {
      ctx.close().catch(() => {})
      ctx = null
    }
  })

  return {
    isPlaying,
    start,
    stop,
    toggle,
  }
}
