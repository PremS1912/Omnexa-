import { ImageResponse } from 'next/og';

/**
 * OMNEXA PWA icons, generated at request/build time with next/og so the
 * repository carries no binary PNG assets.
 *
 * Brand: slate-900 background (#0f172a, app dark background) with a sky
 * primary ring (#0ea5e9, tailwind primary-500) forming the "O" of OMNEXA,
 * an orbit dot in the ring's top gap, and a white growth chevron inside.
 * Artwork is drawn on a 512x512 grid and scaled to the requested size.
 */

const BG = '#0f172a'; // slate-900
const RING = '#0ea5e9'; // primary-500
const RING_LIGHT = '#7dd3fc'; // primary-300
const WHITE = '#f8fafc'; // slate-50

/** Every icon route the PWA references; manifest/layout/SW point here. */
export const PWA_ICON_ROUTES = [
  '/icons/icon-192.png',
  '/icons/icon-512.png',
  '/icons/icon-maskable-512.png',
  '/icons/apple-touch-icon.png',
] as const;

export function renderPwaIcon(size: number, maskable = false): ImageResponse {
  // Maskable icons must keep artwork inside the central 80% safe zone.
  const scale = maskable ? 0.882 : 1;
  return new ImageResponse(
    <div
      style={{
        width: '100%',
        height: '100%',
        display: 'flex',
        backgroundColor: BG,
        backgroundImage: `radial-gradient(circle at center, #1e293b 0%, ${BG} 72%)`,
      }}
    >
      <svg width={size} height={size} viewBox="0 0 512 512">
        <g transform={`translate(256 256) scale(${scale}) translate(-256 -256)`}>
          {/* Open ring: arc from 305deg clockwise to 245deg, gap at top. */}
          <path
            d="M 355.8 113.4 A 174 174 0 1 1 182.5 98.3"
            fill="none"
            stroke={RING}
            strokeWidth={44}
            strokeLinecap="round"
          />
          {/* Orbit dot in the gap. */}
          <circle cx={271.2} cy={82.7} r={27} fill={RING_LIGHT} />
          {/* Growth chevron (upward arrow) inside the O. */}
          <path
            d="M 165.5 264.7 L 256 190 L 346.5 264.7"
            fill="none"
            stroke={WHITE}
            strokeWidth={28}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d="M 256 190 L 256 329"
            fill="none"
            stroke={WHITE}
            strokeWidth={28}
            strokeLinecap="round"
          />
        </g>
      </svg>
    </div>,
    {
      width: size,
      height: size,
      headers: {
        'Cache-Control': 'public, max-age=604800, stale-while-revalidate=86400',
      },
    }
  );
}
