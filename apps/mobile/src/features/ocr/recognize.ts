/** On-device OCR with Google ML Kit (needs an Expo dev build; not available in Expo Go). */
import TextRecognition from '@react-native-ml-kit/text-recognition';

import type { OcrBlock } from './types';

export async function recognizeImage(uri: string): Promise<OcrBlock[]> {
  const result = await TextRecognition.recognize(uri);
  const out: OcrBlock[] = [];
  for (const block of result.blocks) {
    for (const line of block.lines) {
      const f = line.frame ?? block.frame ?? { left: 0, top: 0, width: 0, height: 0 };
      out.push({ text: line.text, bbox: [f.left, f.top, f.width, f.height] });
    }
  }
  return out;
}
