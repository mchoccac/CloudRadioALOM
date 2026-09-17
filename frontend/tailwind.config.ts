import type { Config } from 'tailwindcss'

const config: Config = {
  content: [
    './src/pages/**/*.{js,ts,jsx,tsx,mdx}',
    './src/components/**/*.{js,ts,jsx,tsx,mdx}',
    './src/app/**/*.{js,ts,jsx,tsx,mdx}',
  ],
  theme: {
    extend: {
      colors: {
        // Premium Dark studio theme colors
        'studio': {
          'bg': '#0B0D11', // Deep almost black
          'surface': '#15181F', // Slightly raised
          'surface-2': '#1F242F', // Raised cards
          'border': '#2D323E',
          'text': '#E2E8F0',
          'text-dim': '#94A3B8',
          'accent': '#06B6D4', // Electric Cyan
          'accent-hover': '#22D3EE',
          'danger': '#EF4444', // Broadcast Red
          'warning': '#F59E0B',
          'info': '#3B82F6',
          'success': '#10B981', // Live Green
        },
        'vu': {
          'low': '#00d4aa',
          'mid': '#ffdd44',
          'high': '#ff4466',
        }
      },
      fontFamily: {
        'mono': ['JetBrains Mono', 'Fira Code', 'monospace'],
        'sans': ['Inter', 'system-ui', 'sans-serif'],
      },
      animation: {
        'pulse-slow': 'pulse 3s cubic-bezier(0.4, 0, 0.6, 1) infinite',
        'vu': 'vu 0.5s ease-in-out infinite alternate',
        'slide-up': 'slideUp 0.3s ease-out',
        'fade-in': 'fadeIn 0.2s ease-out',
      },
      keyframes: {
        vu: {
          '0%': { height: '20%' },
          '100%': { height: '100%' },
        },
        slideUp: {
          '0%': { transform: 'translateY(10px)', opacity: '0' },
          '100%': { transform: 'translateY(0)', opacity: '1' },
        },
        fadeIn: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
      },
    },
  },
  plugins: [],
}
export default config
