/**
 * Cal-style light; dark mode uses a deep navy palette (Crypto.com–adjacent blues).
 */

export const lightTradingColors = {
  bg: '#FFFFFF',
  surface: '#FAFAFA',
  surface2: '#F5F5F5',
  border: '#E8E8E8',
  borderHairline: '#F0F0F0',
  text: '#0A0A0A',
  textSecondary: '#404040',
  muted: '#737373',
  mutedLight: '#A3A3A3',
  inverseBg: '#000000',
  inverseText: '#FFFFFF',
  accent: '#000000',
  accent2: '#000000',
  positive: '#0A0A0A',
  negative: '#737373',
  warning: '#525252',
  profit: '#15803d',
  loss: '#b91c1c',
} as const;

export const darkTradingColors = {
  bg: '#0B1426',
  surface: '#121F33',
  surface2: '#162238',
  border: '#243352',
  borderHairline: '#1A2740',
  text: '#F4F6FB',
  textSecondary: '#A7B4CC',
  muted: '#8896B0',
  mutedLight: '#6B7A95',
  inverseBg: '#E8EEF9',
  inverseText: '#0B1426',
  accent: '#1E88FF',
  accent2: '#64B5FF',
  positive: '#90CAF9',
  negative: '#90A4AE',
  warning: '#B0BEC5',
  profit: '#26D0A8',
  loss: '#FF6B7A',
} as const;

export type TradingPalette = {
  bg: string;
  surface: string;
  surface2: string;
  border: string;
  borderHairline: string;
  text: string;
  textSecondary: string;
  muted: string;
  mutedLight: string;
  inverseBg: string;
  inverseText: string;
  accent: string;
  accent2: string;
  positive: string;
  negative: string;
  warning: string;
  profit: string;
  loss: string;
};

/** @deprecated Use useTradingTheme().colors */
export const TradingColors: TradingPalette = { ...lightTradingColors };

export const TradingRadii = {
  card: 16,
  pill: 999,
  input: 12,
};
