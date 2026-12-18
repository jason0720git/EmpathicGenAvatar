// SERA Companion NoddingPolicy. Accumulate only captured voice, never transcripts.
export const LISTENING_POLICY_VERSION = 'sera-listening-20261218'
export type ListeningCue = 'nod' | 'continuer' | 'glance'
export const cueVariants: Record<ListeningCue, number> = {nod: 3, continuer: 5, glance: 4}
export const cueLabels: Record<ListeningCue, string> = {nod: '한 번 끄덕임', continuer: '두 번 끄덕임', glance: '시선 이탈·복귀'}
export interface ListeningDecision {
  kind: ListeningCue
  trigger: 'short_pause' | 'speech_continuer' | 'sustained_listening'
  gate: 'allow' | 'head_busy'
  voiced_ms: number
  pause_ms: number
}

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
  private lastNod = -Infinity

  markNod(now: number) {
    this.lastNod = now
    this.lastCue = now
  }

  recentNodMs(now: number) {
    const age = Math.round((now - this.lastNod) * 1000)
    return age >= 0 && age < 2200 ? age : undefined
  }

  reset() {
    this.previous = -1
    this.speech = new CapturedSpeech()
    this.elapsed = 0
    // Reset the speech detector, preserving reservations across turn boundaries.
    this.glanced = false
  }
  observe(now: number, rms: number): ListeningCue | null {
    return this.decide(now, rms)?.kind ?? null
  }
  decide(now: number, rms: number, busy = false): ListeningDecision | null {
    if (!Number.isFinite(now) || !Number.isFinite(rms)) { this.reset(); return null }
    const dt = now - this.previous
    if (this.previous < 0 || dt <= 0 || dt > .25) { this.reset(); this.previous = now; return null }
    this.previous = now
    this.elapsed += dt
    const speaking = rms >= .018
    const paused = this.speech.pause
    const candidate = this.speech.observe(dt, speaking)
    const decision = (kind: ListeningCue, trigger: ListeningDecision['trigger']): ListeningDecision => ({
      kind, trigger, gate: busy ? 'head_busy' : 'allow',
      voiced_ms: Math.round(this.speech.voiced * 1000),
      pause_ms: Math.round((speaking ? paused : this.speech.pause) * 1000),
    })
    // Ditto plays finite clips up to three seconds. Do not queue stale gestures.
    if (now - this.lastCue < 3.2) return null
    if (candidate) {
      this.speech.granted(candidate)
      this.lastCue = now
      return decision(candidate === 'short_pause' ? 'nod' : 'continuer', candidate)
    }
    if (speaking && !this.glanced && this.speech.voiced >= 4 && this.elapsed >= 5) {
      this.glanced = true
      this.lastCue = now
      return decision('glance', 'sustained_listening')
    }
    return null
  }
}
