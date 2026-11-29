/** Format a media duration supplied in seconds. */
export function formatVideoDuration(duration: number | null | undefined): string {
  const total = duration != null && Number.isFinite(duration) ? Math.max(0, Math.floor(duration)) : 0
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const seconds = total % 60
  const minutesAndSeconds = `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
  return hours ? `${hours}:${minutesAndSeconds}` : minutesAndSeconds
}
