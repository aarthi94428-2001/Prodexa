/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
        display: ['"Plus Jakarta Sans"', 'Inter', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
      colors: {
        navy: {
          950: '#070D19',
          900: '#0B1324',
          800: '#13203B',
          700: '#1D2F54',
          600: '#2B4270',
        },
        brand: {
          50: '#EEF4FF',
          100: '#DAE6FF',
          200: '#BDD4FF',
          400: '#6098FF',
          500: '#3B82F6',
          600: '#2563EB',
          700: '#1D4ED8',
        },
        iris: {
          500: '#6366F1',
          600: '#4F46E5',
          700: '#4338CA',
        },
      },
      boxShadow: {
        card: '0 1px 3px 0 rgba(11, 19, 36, 0.06), 0 1px 2px -1px rgba(11, 19, 36, 0.04)',
        elevated: '0 10px 30px -10px rgba(11, 19, 36, 0.14)',
      },
    },
  },
  plugins: [],
};
