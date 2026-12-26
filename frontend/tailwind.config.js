/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#0b0d10',
        surface: '#12151a',
        raised: '#181c22',
        overlay: '#1d222a',
        line: '#232832',
        'line-strong': '#333b49',
        ink: '#eaedf2',
        subtle: '#b4bcc9',
        muted: '#929baa',
        faint: '#7a8494',
        accent: {
          DEFAULT: '#8492f7',
          hover: '#98a4fa',
          bright: '#b1bcff',
          soft: 'rgba(132, 146, 247, 0.12)',
          ink: '#090b12',
        },
        success: {
          DEFAULT: '#56c79b',
          bright: '#7bd9b4',
          soft: 'rgba(86, 199, 155, 0.12)',
        },
        warning: {
          DEFAULT: '#e0b25a',
          bright: '#efc77b',
          soft: 'rgba(224, 178, 90, 0.12)',
        },
        danger: {
          DEFAULT: '#e76a6a',
          bright: '#f59a9a',
          soft: 'rgba(231, 106, 106, 0.12)',
        },
      },
      fontFamily: {
        sans: ['"Inter Variable"', 'Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono Variable"', '"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      boxShadow: {
        popover: '0 18px 48px rgba(0, 0, 0, 0.48)',
      },
    },
  },
  plugins: [],
};
