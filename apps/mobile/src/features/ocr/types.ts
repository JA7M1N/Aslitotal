/** One OCR line with its bounding box [x, y, width, height] in image pixels. */
export type OcrBlock = { text: string; bbox: [number, number, number, number] };

export type PlatformId =
  | 'blinkit'
  | 'zepto'
  | 'instamart'
  | 'flipkart_minutes'
  | 'bb_now'
  | 'amazon_now'
  | 'jiomart'
  | 'dmart_ready';
