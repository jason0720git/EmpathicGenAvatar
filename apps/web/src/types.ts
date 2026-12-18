export type AvatarStatus = 'ready' | 'preparing' | 'failed'

export interface Avatar {
  id: string
  name: string
  persona: string
  voice: string
  status: AvatarStatus
  source_url?: string
  created_at: string
  engine: string
  quality?: {
    width: number
    height: number
    score: number
    hints: string[]
  }
}

export type LiveState =
  | 'connecting'
  | 'ready'
  | 'listening'
  | 'transcribing'
  | 'thinking'
  | 'speaking'
  | 'reconnecting'
  | 'error'

export interface LiveSession {
  mode?: 'realtime' | 'wav_test'
  id: string
  avatar_id: string
  state: 'active' | 'ended'
  created_at: string
  renderer_method: RendererMethod
  session_instruction?: string
}

export type RendererMethod = 'ditto' | 'ditto_realtime' | 'ditto_realtime_fast' | 'ditto_realtime_trt10' | 'fast'

export type ExpressionIntent = 'angry' | 'disgust' | 'fear' | 'happy' | 'neutral' | 'sad' | 'surprise' | 'contempt'

export interface AffectIntent {
  emotion: ExpressionIntent
  intensity: number
}

export interface MotionPlan {
  stance?: 'plain' | 'comfort' | 'steady' | 'encourage' | 'celebrate' | 'surprise' | null
  temporal_policy?: 'steady' | 'sobia' | 'sera'
  expression_render_mode?: 'off' | 'native' | 'legacy' | 'speech_safe'
  expression: ExpressionIntent
  intensity: number
  head: {
    yaw_deg: number
    pitch_deg: number
    roll_deg: number
  }
  gaze: {
    mode?: 'head_cue' | 'pupil'
    pattern?: 'hold' | 'avert_return'
    x: number
    y: number
  }
  nod?: {
    start_ms: number
    duration_ms: number
    amplitude_deg: number
  }
}

export interface TurnResponse {
  user_observation?: Record<string, unknown>
  turn_id: string
  assistant_text: string
  visemes: Array<{ at_ms: number; value: number }>
  renderer: {
    mode: 'preview' | 'remote'
    stream_url?: string
    audio_url?: string
    status: string
    applied_motion?: MotionPlan
  }
}

export interface TranscriptItem {
  id: string
  role: 'user' | 'assistant'
  text: string
  at: Date
}
