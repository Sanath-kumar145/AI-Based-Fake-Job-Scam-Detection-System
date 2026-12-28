/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
      colors: {
        canvas: '#F8FAFC',
        surface: '#FFFFFF',
        borderSubtle: '#E2E8F0',
        primary: {
          DEFAULT: '#4F46E5',
          hover: '#4338CA',
          light: '#EEF2FF',
          border: '#C7D2FE',
        },
        ink: {
          DEFAULT: '#0F172A',
          secondary: '#475569',
          muted: '#64748B',
        },
        risk: {
          genuine: '#10B981',
          genuineBg: '#ECFDF5',
          genuineBorder: '#A7F3D0',
          suspicious: '#F59E0B',
          suspiciousBg: '#FFFBEB',
          suspiciousBorder: '#FDE68A',
          high: '#EF4444',
          highBg: '#FEF2F2',
          highBorder: '#FECACA',
        },
      },
      boxShadow: {
        card: '0 1px 2px 0 rgba(15, 23, 42, 0.04), 0 1px 3px 0 rgba(15, 23, 42, 0.03)',
        cardHover: '0 4px 12px -2px rgba(15, 23, 42, 0.07), 0 2px 4px -2px rgba(15, 23, 42, 0.04)',
      },
    },
  },
  plugins: [],
}
