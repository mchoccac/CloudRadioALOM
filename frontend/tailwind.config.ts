import type { Config } from 'tailwindcss'

const config: Config = {
  darkMode: 'class',
  content: [
    './src/pages/**/*.{js,ts,jsx,tsx,mdx}',
    './src/components/**/*.{js,ts,jsx,tsx,mdx}',
    './src/app/**/*.{js,ts,jsx,tsx,mdx}',
  ],
  theme: {
    extend: {
      colors: {
        // Studio theme colors (RGB variables support Tailwind opacity modifiers)
        'studio': {
          'bg': 'rgb(var(--studio-bg-rgb) / <alpha-value>)',
          'surface': 'rgb(var(--studio-surface-rgb) / <alpha-value>)',
          'surface-2': 'rgb(var(--studio-surface-2-rgb) / <alpha-value>)',
          'border': 'rgb(var(--studio-border-rgb) / <alpha-value>)',
          'text': 'rgb(var(--studio-text-rgb) / <alpha-value>)',
          'text-dim': 'rgb(var(--studio-text-dim-rgb) / <alpha-value>)',
          'deck-bg': 'rgb(var(--studio-deck-bg-rgb) / <alpha-value>)',
          'deck-header': 'rgb(var(--studio-deck-header-rgb) / <alpha-value>)',
          'waveform-bg': 'rgb(var(--studio-waveform-bg-rgb) / <alpha-value>)',
          'accent': 'rgb(var(--studio-accent-rgb) / <alpha-value>)',
          'accent-hover': 'rgb(var(--studio-accent-hover-rgb) / <alpha-value>)',
          'danger': 'rgb(var(--studio-danger-rgb) / <alpha-value>)',
          'warning': 'rgb(var(--studio-warning-rgb) / <alpha-value>)',
          'info': 'rgb(var(--studio-info-rgb) / <alpha-value>)',
          'success': 'rgb(var(--studio-success-rgb) / <alpha-value>)',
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
