// SERA Companion NoddingPolicy. Accumulate only captured voice, never transcripts.
export type ListeningCue = 'nod' | 'glance' | 'continuer'
export class CapturedSpeech {
  voiced = 0
  pause = 0
  private sinceCandidate = 0
  private hadCandidate = false
  private pauseConsumed = false

  observe(dt: number, talking: boolean) {
    this.sinceCandidate += dt
    const resumed = talking && !this.pauseConsumed && this.pause >= .15 && this.pause < .35 && this.voiced >= .65
    if (talking) {
      this.voiced += dt
      this.pause = 0
      this.pauseConsumed = false
    } else this.pause += dt
    if (resumed) return 'short_pause'
    if (!talking && !this.pauseConsumed && this.voiced >= .65 && this.pause >= .35 && this.pause <= 2.0001) return 'short_pause'
    if (talking && this.voiced >= 1.6 && (!this.hadCandidate || this.sinceCandidate >= 6)) return 'speech_continuer'
    return null
  }

  granted(cue: 'short_pause' | 'speech_continuer') {
    this.pauseConsumed = cue === 'short_pause'
    this.hadCandidate = true
    this.sinceCandidate = 0
  }
}

export class ListeningPolicy {
  private previous = -1
  private speech = new CapturedSpeech()
  private elapsed = 0
  private lastCue = -Infinity
  private glanced = false
  reset() {
    this.previous = -1
    this.speech = new CapturedSpeech()
    this.elapsed = 0
    this.lastCue = -Infinity
    this.glanced = false
  }
  observe(now: number, rms: number): ListeningCue | null {
    if (!Number.isFinite(now) || !Number.isFinite(rms)) { this.reset(); return null }
    const dt = now - this.previous
    if (this.previous < 0 || dt <= 0 || dt > .25) { this.reset(); this.previous = now; return null }
    this.previous = now
    this.elapsed += dt
    const speaking = rms >= .018
    const candidate = this.speech.observe(dt, speaking)
    // Ditto plays finite clips up to three seconds. Do not queue stale gestures.
    if (now - this.lastCue < 3.2) return null
    if (candidate) {
      this.speech.granted(candidate)
      this.lastCue = now
      return candidate === 'short_pause' ? 'nod' : 'continuer'
    }
    if (speaking && !this.glanced && this.speech.voiced >= 4 && this.elapsed >= 5) {
      this.glanced = true
      this.lastCue = now
      return 'glance'
    }
    return null
  }
}
