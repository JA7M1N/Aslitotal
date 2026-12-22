/** Classify what another app shared with us (images or text/URLs only). */
import type { ShareIntent } from 'expo-share-intent';

export type SharedItem =
  | { kind: 'image'; uri: string; mimeType: string }
  | { kind: 'text'; text: string }
  | null;

const MAX_TEXT = 2000;

export function classifyShare(intent: ShareIntent | null | undefined): SharedItem {
  if (!intent) return null;
  const image = intent.files?.find((f) => f.mimeType?.startsWith('image/'));
  if (image) {
    const uri =
      image.path.startsWith('file://') || image.path.startsWith('content://')
        ? image.path
        : `file://${image.path}`;
    return { kind: 'image', uri, mimeType: image.mimeType };
  }
  const body = intent.text?.trim() ?? '';
  const url = intent.webUrl?.trim() ?? '';
  // Android usually puts the link inside the text already.
  const text = url && !body.includes(url) ? `${body} ${url}`.trim() : body;
  if (text) return { kind: 'text', text: text.slice(0, MAX_TEXT) };
  return null;
}
