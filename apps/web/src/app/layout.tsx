import type { Metadata, Viewport } from 'next';
import { Inter } from 'next/font/google';

import { ServiceWorkerRegister } from '@/components/ServiceWorkerRegister';
import { AuthProvider } from '@/lib/auth-context';

import './globals.css';

const inter = Inter({
  subsets: ['latin'],
  variable: '--font-inter',
  display: 'swap',
});

/**
 * Public site URL for metadata. NEXT_PUBLIC_SITE_URL wins, then the
 * platform-provided external URL (Render), then localhost for dev —
 * never a hardcoded localhost in production metadata.
 */
function metadataBase(): URL {
  const candidate =
    [process.env.NEXT_PUBLIC_SITE_URL, process.env.RENDER_EXTERNAL_URL].find(
      (value) => value && value.trim().length > 0
    ) ?? 'http://localhost:3000';
  try {
    return new URL(candidate);
  } catch {
    return new URL('http://localhost:3000');
  }
}

export const metadata: Metadata = {
  title: {
    default: 'OMNEXA',
    template: '%s · OMNEXA',
  },
  description: 'AI-powered growth operating system',
  metadataBase: metadataBase(),
  manifest: '/manifest.webmanifest',
  applicationName: 'OMNEXA',
  appleWebApp: {
    capable: true,
    title: 'OMNEXA',
    statusBarStyle: 'black-translucent',
  },
  icons: {
    icon: [
      { url: '/icons/icon-192.png', sizes: '192x192', type: 'image/png' },
      { url: '/icons/icon-512.png', sizes: '512x512', type: 'image/png' },
    ],
    apple: [{ url: '/icons/apple-touch-icon.png', sizes: '180x180', type: 'image/png' }],
  },
};

export const viewport: Viewport = {
  themeColor: '#0f172a',
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={inter.variable}>
      <body className="min-h-screen bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-50 antialiased">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:px-4 focus:py-2.5 focus:min-h-[40px] focus:inline-flex focus:items-center focus:rounded-lg focus:bg-primary-600 focus:text-white focus:text-sm focus:font-medium"
        >
          Skip to main content
        </a>
        <AuthProvider>{children}</AuthProvider>
        <ServiceWorkerRegister />
      </body>
    </html>
  );
}
