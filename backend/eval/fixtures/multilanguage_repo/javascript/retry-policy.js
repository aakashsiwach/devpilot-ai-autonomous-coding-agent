export function retryDelayMs(attempt, baseMs = 5000, maximumMs = 60000) {
  const safeAttempt = Math.max(0, Math.min(Number(attempt) || 0, 16));
  return Math.min(maximumMs, baseMs * (2 ** safeAttempt));
}

export function shouldRetry(attempt, maximumAttempts) {
  return Number.isInteger(attempt) && attempt < maximumAttempts;
}
