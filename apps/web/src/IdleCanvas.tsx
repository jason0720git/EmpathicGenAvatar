import { useEffect, useRef, type RefObject } from 'react'
import { beginTransition, drawTransition } from './avatarTransition'
import { GeometryHandoff } from './geometryHandoff'

// Explicitly decode the same JPEGs as speech. Native <img> MJPEG presentation
// has no exposed frame clock; its canvas snapshot need not be the displayed
// frame. Here the transition source is exactly the canvas we just painted.
export class MjpegParser {
  private buffer = new Uint8Array(0)
  push(chunk: Uint8Array): Uint8Array[] {
    const joined = new Uint8Array(this.buffer.length + chunk.length)
    joined.set(this.buffer); joined.set(chunk, this.buffer.length)
    this.buffer = joined
    const frames: Uint8Array[] = []
    while (this.buffer.length) {
      let end = -1
      for (let i = 0; i + 3 < this.buffer.length; i++) {
        if (this.buffer[i] === 13 && this.buffer[i+1] === 10 && this.buffer[i+2] === 13 && this.buffer[i+3] === 10) { end = i; break }
      }
      if (end < 0) {
        if (this.buffer.length > 4096) throw new Error('Invalid idle frame header')
        break
      }
      const header = new TextDecoder().decode(this.buffer.subarray(0, end))
      const length = Number(/Content-Length:\s*(\d+)/i.exec(header)?.[1])
      if (!Number.isInteger(length) || length <= 0 || length > 4_000_000) throw new Error('Invalid idle frame size')
      const start = end + 4
      if (this.buffer.length < start + length) break
      frames.push(this.buffer.slice(start, start + length))
      this.buffer = this.buffer.slice(start + length)
    }
    return frames
  }
}

export type CueProgress = (phase: 'painted' | 'completed' | 'failed' | 'cancelled', frames: number) => void

export function IdleCanvas({ source, avatarId, canvasRef, className, label, onReady, parked=false, onComplete, onCueProgress, expectedFrames }: {
  source: string; canvasRef: RefObject<HTMLCanvasElement | null>; className: string
  label: string; onReady: (ready: boolean) => void; parked?: boolean
  avatarId?: string
  onComplete?: () => void
  onCueProgress?: CueProgress
  expectedFrames?: number
}) {
  const callbacks = useRef({onComplete, onCueProgress})
  callbacks.current = {onComplete, onCueProgress}
  useEffect(() => {
    // Bind these callbacks to this stream, including on cancellation.
    const {onComplete: complete, onCueProgress: progress} = callbacks.current
    let paintedFrames = 0
    let receivedFrames = 0
    let finished = false
    const finish = (phase: 'completed' | 'failed' | 'cancelled') => {
      if (finished) return
      finished = true
      progress?.(phase, paintedFrames)
      if (phase !== 'cancelled') complete?.()
    }
    const finishStream = () => {
      const completeBody = expectedFrames === undefined || receivedFrames === expectedFrames
      finish(paintedFrames > 0 && completeBody ? 'completed' : 'failed')
    }
    const controller = new AbortController()
    let pending: ImageBitmap | null = null
    let paintId = 0
    let ready = false
    let ended = false
    const previous = canvasRef.current
    let transition = previous?.dataset.painted
      ? beginTransition(previous,previous,previous.width,previous.height,0,false) : null
    if (transition) { transition.geometry=new GeometryHandoff(avatarId); transition.mixMs=320 }
    let transitionStarted = false
    // Retain the painted image while reconnecting. During speech fetch only
    // frame zero (the shared source-pose anchor), not an arbitrary idle phase.
    if (!canvasRef.current?.dataset.painted) onReady(false)
    const paint = () => {
      paintId = 0
      const bitmap = pending; pending = null
      const canvas = canvasRef.current
      if (!bitmap) return
      if (!controller.signal.aborted && canvas) {
        if (canvas.width !== bitmap.width || canvas.height !== bitmap.height) {
          canvas.width = bitmap.width; canvas.height = bitmap.height
        }
        const ctx = canvas.getContext('2d')
        if (!ctx) { bitmap.close(); finish('failed'); return }
        if (transition) {
          if (!transitionStarted) { transition.started=performance.now(); transitionStarted=true }
          drawTransition(ctx,bitmap,transition,performance.now())
          if (performance.now()-transition.started>=320) transition=null
        } else ctx.drawImage(bitmap, 0, 0)
        paintedFrames++
        if (paintedFrames === 1) progress?.('painted', paintedFrames)
        canvas.dataset.painted = 'true'
        canvas.dataset.parked = String(parked)
        if (!ready) { ready = true; onReady(true) }
      }
      bitmap.close()
      if (ended) finishStream()
    }
    const run = async () => {
      const response = await fetch(source, { signal: controller.signal })
      if (!response.ok || !response.body) throw new Error('Idle stream unavailable')
      const reader = response.body.getReader()
      const parser = new MjpegParser()
      try {
        while (!controller.signal.aborted) {
          const { value, done } = await reader.read()
          if (done) {
            if (complete) {
              ended = true
              if (!pending) finishStream()
              break
            }
            throw new Error('Idle stream ended')
          }
          const frames = parser.push(value)
          if (!frames.length) continue
          receivedFrames += frames.length
          // Decode serially and retain only the newest frame after a network
          // burst. Never replay a backlog as a fast head movement.
          const bitmap = await createImageBitmap(new Blob([frames[parked ? 0 : frames.length-1] as BlobPart], { type: 'image/jpeg' }))
          if (controller.signal.aborted) { bitmap.close(); break }
          pending?.close(); pending = bitmap
          if (!paintId) paintId = requestAnimationFrame(paint)
          // Cancel rather than leave 16 seconds of network frames queued.
          // Unparking opens a fresh stream from frame zero at normal 25 fps.
          if (parked) break
        }
      } finally { await reader.cancel().catch(() => undefined); reader.releaseLock() }
    }
    void run().catch(() => {
      // Retain a painted frame on transient failure instead of flashing the
      // source portrait. The next preparation revision reconnects the stream.
      if (!controller.signal.aborted) {
        if(!ready && !canvasRef.current?.dataset.painted) onReady(false)
        finish('failed')
      }
    })
    return () => { controller.abort(); cancelAnimationFrame(paintId); pending?.close(); finish('cancelled') }
  }, [source, avatarId, canvasRef, onReady, parked, expectedFrames])
  return <canvas ref={canvasRef} className={className} aria-label={label} data-source={source} />
}
