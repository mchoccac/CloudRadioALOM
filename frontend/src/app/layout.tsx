import type { Metadata, Viewport } from 'next'
import { SettingsProvider } from '@/lib/SettingsContext'
import { I18nProvider } from '@/lib/I18nContext'
import { ToastProvider } from '@/lib/ToastContext'
import { AuthProvider } from '@/lib/AuthContext'
import { StationProvider } from '@/lib/StationContext'
import { ErrorBoundary } from '@/components/ui/ErrorBoundary'
import './globals.css'

export const metadata: Metadata = {
  title: 'Cloud Radio ALOM',
  description: 'Web-based radio automation software',
}

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="en" className="dark">
      <body>
        <AuthProvider>
          <StationProvider>
            <SettingsProvider>
              <I18nProvider>
                <ToastProvider>
                  <ErrorBoundary fallbackTitle="Cloud Radio Console Error">
                    {children}
                  </ErrorBoundary>
                </ToastProvider>
              </I18nProvider>
            </SettingsProvider>
          </StationProvider>
        </AuthProvider>
      </body>
    </html>
  )
}
