export interface StreamSmootherOptions {
  minCharsPerFrame?: number;
  divisor?: number;
}

export interface StreamSmoother {
  push: (chunk: string) => void;
  flush: () => string;
  cancel: () => void;
  getDisplayed: () => string;
}

function safeSliceLength(text: string, target: number): number {
  if (target >= text.length) return text.length;
  const code = text.charCodeAt(target - 1);
  // Keep UTF-16 surrogate pairs (e.g. emoji) together across frames.
  if (code >= 0xd800 && code <= 0xdbff && target < text.length) {
    return target + 1;
  }
  return target;
}

/**
 * Buffers bursty SSE token chunks and reveals them smoothly via requestAnimationFrame.
 */
export function createStreamSmoother(
  onUpdate: (displayed: string) => void,
  options: StreamSmootherOptions = {},
): StreamSmoother {
  const minCharsPerFrame = Math.max(1, options.minCharsPerFrame ?? 8);
  const divisor = Math.max(1, options.divisor ?? 8);

  let pending = '';
  let displayed = '';
  let frameId: number | null = null;
  let usingTimeout = false;

  const schedule = (callback: () => void) => {
    if (typeof requestAnimationFrame === 'function') {
      usingTimeout = false;
      frameId = requestAnimationFrame(callback);
    } else {
      usingTimeout = true;
      frameId = setTimeout(callback, 16) as unknown as number;
    }
  };

  const clearScheduled = () => {
    if (frameId === null) return;
    if (usingTimeout) {
      clearTimeout(frameId);
    } else if (typeof cancelAnimationFrame === 'function') {
      cancelAnimationFrame(frameId);
    }
    frameId = null;
  };

  const tick = () => {
    frameId = null;
    if (!pending) return;
    const rawStep = Math.max(minCharsPerFrame, Math.ceil(pending.length / divisor));
    const step = safeSliceLength(pending, rawStep);
    displayed += pending.slice(0, step);
    pending = pending.slice(step);
    onUpdate(displayed);
    if (pending) {
      schedule(tick);
    }
  };

  return {
    push(chunk: string) {
      if (!chunk) return;
      pending += chunk;
      if (frameId === null) {
        schedule(tick);
      }
    },
    flush() {
      clearScheduled();
      if (pending) {
        displayed += pending;
        pending = '';
        onUpdate(displayed);
      }
      return displayed;
    },
    cancel() {
      clearScheduled();
      pending = '';
    },
    getDisplayed() {
      return displayed;
    },
  };
}
