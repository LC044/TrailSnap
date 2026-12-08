import type { OCRRecord } from '@/api/ocr'

export interface ContainedImageRect {
  x: number
  y: number
  width: number
  height: number
}

export interface OCRBoxBounds {
  left: number
  top: number
  right: number
  bottom: number
  width: number
  height: number
}

export interface OCRPositionedBox {
  id: number
  record: OCRRecord
  text: string
  x: number
  y: number
  width: number
  height: number
  angleDeg: number
  vertical: boolean
  fontSize: number
  rawSize: number
  scaleFactor: number
  centerX: number
  centerY: number
  bounds: OCRBoxBounds
  svgPoints: string
  lineIndex: number
  sameLineNext: boolean
}

export type TextWidthMeasurer = (text: string, fontSize: number, fontFamily?: string) => number

const DEFAULT_OCR_FONT_FAMILY =
  '-apple-system, BlinkMacSystemFont, Inter, ui-sans-serif, system-ui, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif'

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value))

/**
 * Compute the rendered bitmap box inside an `object-contain` container,
 * excluding letterbox / pillarbox margins.
 */
export function containImageRect(
  containerWidth: number,
  containerHeight: number,
  naturalWidth: number,
  naturalHeight: number,
): ContainedImageRect | null {
  if (
    ![containerWidth, containerHeight, naturalWidth, naturalHeight].every(Number.isFinite)
    || Math.min(containerWidth, containerHeight, naturalWidth, naturalHeight) <= 0
  ) {
    return null
  }

  const ratio = Math.min(containerWidth / naturalWidth, containerHeight / naturalHeight)
  const width = naturalWidth * ratio
  const height = naturalHeight * ratio
  return {
    x: (containerWidth - width) / 2,
    y: (containerHeight - height) / 2,
    width,
    height,
  }
}

/**
 * Deterministic fallback character width estimator for SSR / Node unit tests.
 */
export function estimateOCRTextWidth(text: string, fontSize: number): number {
  if (!text || !Number.isFinite(fontSize) || fontSize <= 0) return 0
  let units = 0
  for (const ch of text) {
    const code = ch.codePointAt(0) ?? 0
    if (ch === ' ') {
      units += 0.33
    } else if (
      (code >= 0x2e80 && code <= 0x9fff)
      || (code >= 0xac00 && code <= 0xd7af)
      || (code >= 0xf900 && code <= 0xfaff)
      || (code >= 0xfe30 && code <= 0xfe4f)
      || (code >= 0xff01 && code <= 0xff60)
      || code >= 0x20000
    ) {
      units += 1
    } else {
      units += 0.58
    }
  }
  return units * fontSize
}

let measureContext: CanvasRenderingContext2D | null | undefined

export function measureOCRTextWidth(
  text: string,
  fontSize: number,
  fontFamily = DEFAULT_OCR_FONT_FAMILY,
): number {
  if (!text || !Number.isFinite(fontSize) || fontSize <= 0) return 0
  if (measureContext === undefined) {
    if (typeof document !== 'undefined' && typeof document.createElement === 'function') {
      try {
        measureContext = document.createElement('canvas').getContext('2d')
      } catch {
        measureContext = null
      }
    } else {
      measureContext = null
    }
  }

  if (measureContext) {
    measureContext.font = `400 ${fontSize}px ${fontFamily}`
    const width = measureContext.measureText(text).width
    if (Number.isFinite(width) && width > 0) return width
  }
  return estimateOCRTextWidth(text, fontSize)
}

/**
 * Project a single normalized OCR polygon onto the `object-contain` image area.
 */
export function containOCRBox(
  record: OCRRecord | null | undefined,
  containerWidth: number,
  containerHeight: number,
  naturalWidth: number,
  naturalHeight: number,
  measureWidth: TextWidthMeasurer = measureOCRTextWidth,
): Omit<OCRPositionedBox, 'lineIndex' | 'sameLineNext'> | null {
  if (!record || typeof record.text !== 'string') return null
  const cleanText = record.text.replace(/[\r\n]+/g, ' ').trim()
  if (!cleanText) return null

  const polygon = record.polygon
  if (!Array.isArray(polygon) || polygon.length < 3) return null

  const imageRect = containImageRect(containerWidth, containerHeight, naturalWidth, naturalHeight)
  if (!imageRect) return null

  const pts: { x: number; y: number }[] = []
  let left = Infinity
  let top = Infinity
  let right = -Infinity
  let bottom = -Infinity

  for (const point of polygon) {
    if (!Array.isArray(point) || point.length < 2) return null
    const [nx, ny] = point
    // Allow tiny rotated-detector overhang near borders while rejecting corrupt coordinates.
    if (!Number.isFinite(nx) || !Number.isFinite(ny) || nx < -0.1 || ny < -0.1 || nx > 1.1 || ny > 1.1) {
      return null
    }
    const px = imageRect.x + clamp(nx, 0, 1) * imageRect.width
    const py = imageRect.y + clamp(ny, 0, 1) * imageRect.height
    pts.push({ x: px, y: py })
    if (px < left) left = px
    if (py < top) top = py
    if (px > right) right = px
    if (py > bottom) bottom = py
  }

  const boundsWidth = right - left
  const boundsHeight = bottom - top
  if (boundsWidth < 1 || boundsHeight < 1) return null

  const charCount = [...cleanText].length
  let x = left
  let y = top
  let width = boundsWidth
  let height = boundsHeight
  let angleDeg = 0
  let vertical = false

  if (pts.length === 4) {
    const [p0, p1, p2, p3] = pts
    const wTop = Math.hypot(p1.x - p0.x, p1.y - p0.y)
    const wBottom = Math.hypot(p2.x - p3.x, p2.y - p3.y)
    const hLeft = Math.hypot(p3.x - p0.x, p3.y - p0.y)
    const hRight = Math.hypot(p2.x - p1.x, p2.y - p1.y)
    const quadWidth = (wTop + wBottom) / 2
    const quadHeight = (hLeft + hRight) / 2
    if (quadWidth < 1 || quadHeight < 1) return null

    const rawAngle = (Math.atan2(p1.y - p0.y, p1.x - p0.x) * 180) / Math.PI
    vertical = Math.abs(rawAngle) < 20 && quadHeight > quadWidth * 1.6 && charCount >= 2

    if (Math.abs(rawAngle) >= 1.2 && !vertical) {
      x = p0.x
      y = p0.y
      width = quadWidth
      height = quadHeight
      angleDeg = rawAngle
    }
  } else {
    vertical = boundsHeight > boundsWidth * 1.6 && charCount >= 2
  }

  const fontSize = vertical
    ? Math.max(6, width * 0.86)
    : Math.max(6, height * 0.86)

  const rawSize = vertical
    ? Math.max(fontSize, charCount * fontSize)
    : Math.max(1, measureWidth(cleanText, fontSize, DEFAULT_OCR_FONT_FAMILY) || width)

  const scaleFactor = vertical
    ? clamp(height / rawSize, 0.2, 5)
    : clamp(width / rawSize, 0.2, 5)

  return {
    id: record.id,
    record,
    text: cleanText,
    x,
    y,
    width,
    height,
    angleDeg,
    vertical,
    fontSize,
    rawSize,
    scaleFactor,
    centerX: (left + right) / 2,
    centerY: (top + bottom) / 2,
    bounds: {
      left,
      top,
      right,
      bottom,
      width: boundsWidth,
      height: boundsHeight,
    },
    svgPoints: pts.map(p => `${p.x.toFixed(2)},${p.y.toFixed(2)}`).join(' '),
  }
}

/**
 * Convert OCR records into positioned boxes sorted in natural reading order
 * (top-to-bottom rows, left-to-right within each row).
 */
export function layoutOCRRecords(
  records: readonly OCRRecord[],
  containerWidth: number,
  containerHeight: number,
  naturalWidth: number,
  naturalHeight: number,
  measureWidth: TextWidthMeasurer = measureOCRTextWidth,
): OCRPositionedBox[] {
  if (!Array.isArray(records) || records.length === 0) return []

  const rawBoxes = records
    .map(rec => containOCRBox(rec, containerWidth, containerHeight, naturalWidth, naturalHeight, measureWidth))
    .filter((box): box is NonNullable<typeof box> => box !== null)

  if (rawBoxes.length === 0) return []

  const verticalSorted = [...rawBoxes].sort((a, b) => a.centerY - b.centerY || a.bounds.left - b.bounds.left)

  interface ReadingLine {
    centerY: number
    avgHeight: number
    vertical: boolean
    items: Omit<OCRPositionedBox, 'lineIndex' | 'sameLineNext'>[]
  }

  const lines: ReadingLine[] = []
  for (const box of verticalSorted) {
    const current = lines[lines.length - 1]
    const tolerance = current ? Math.min(box.bounds.height, current.avgHeight) * 0.55 : 0
    if (
      current
      && !box.vertical
      && !current.vertical
      && Math.abs(box.centerY - current.centerY) <= tolerance
    ) {
      const count = current.items.length
      current.centerY = (current.centerY * count + box.centerY) / (count + 1)
      current.avgHeight = (current.avgHeight * count + box.bounds.height) / (count + 1)
      current.items.push(box)
    } else {
      lines.push({
        centerY: box.centerY,
        avgHeight: box.bounds.height,
        vertical: box.vertical,
        items: [box],
      })
    }
  }

  const ordered: OCRPositionedBox[] = []
  lines.forEach((line, lineIndex) => {
    line.items.sort((a, b) => a.bounds.left - b.bounds.left)
    for (const item of line.items) {
      ordered.push({
        ...item,
        lineIndex,
        sameLineNext: false,
      })
    }
  })

  for (let i = 0; i < ordered.length - 1; i++) {
    ordered[i].sameLineNext = ordered[i].lineIndex === ordered[i + 1].lineIndex
  }

  return ordered
}

export function formatOCRRecordsText(
  boxes: readonly Pick<OCRPositionedBox, 'text' | 'sameLineNext'>[],
): string {
  if (!boxes.length) return ''
  let out = ''
  for (let i = 0; i < boxes.length; i++) {
    out += boxes[i].text
    if (i < boxes.length - 1) {
      out += boxes[i].sameLineNext ? ' ' : '\n'
    }
  }
  return out
}

export function normalizeSelectedOCRText(raw: string): string {
  return raw
    .replace(/\r\n/g, '\n')
    .replace(/[ \t]+\n/g, '\n')
    .replace(/\n[ \t]+/g, '\n')
    .trim()
}
