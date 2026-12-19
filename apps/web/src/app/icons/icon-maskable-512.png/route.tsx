import { renderPwaIcon } from '@/lib/pwa-icon';

// Generated at build time; no binary icon assets in the repo.
export const dynamic = 'force-static';

export function GET() {
  return renderPwaIcon(512, true);
}
