/**
 * Cal-style palettes: light (white canvas) and dark (near-black canvas).
 * Profit/loss use accent greens and reds in both modes.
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
  bg: '#0A0A0A',
  surface: '#141414',
  surface2: '#1C1C1C',
  border: '#2E2E2E',
  borderHairline: '#242424',
  text: '#FAFAFA',
  textSecondary: '#C4C4C4',
  muted: '#9CA3AF',
  mutedLight: '#6B7280',
  inverseBg: '#F5F5F5',
  inverseText: '#0A0A0A',
  accent: '#FAFAFA',
  accent2: '#E5E5E5',
  positive: '#E5E5E5',
  negative: '#9CA3AF',
  warning: '#A3A3A3',
  profit: '#4ade80',
  loss: '#f87171',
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
