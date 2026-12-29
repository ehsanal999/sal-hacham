import { useState } from "react";

/** A small product picture (Open Food Facts), or a neutral basket icon when there is none. */
export function ProductImage({ url }: { url: string | null | undefined }) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  // Decorative: the product's name is always right next to it, so the alt text is empty.
  if (url && url !== failedUrl) {
    return (
      <span className="thumb">
        <img src={url} alt="" loading="lazy" decoding="async" onError={() => setFailedUrl(url)} />
      </span>
    );
  }
  return (
    <span className="thumb thumb--empty" aria-hidden="true">
      <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.6"
        strokeLinecap="round" strokeLinejoin="round">
        <path d="M4 10h16l-1.5 9h-13L4 10Z" />
        <path d="m8 10 3-5M16 10l-3-5" />
      </svg>
    </span>
  );
}
