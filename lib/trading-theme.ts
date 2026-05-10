/**
 * Cal-style light; dark mode: Crypto.com–inspired navy surfaces and saturated blue accents
 * (aesthetic reference only — not affiliated). P/L greens/reds stay distinct from primary blue.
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
  /** Signed semantics / icons — green/red for WCAG legibility, not color-only P/L. */
  positive: '#15803d',
  negative: '#b91c1c',
  warning: '#a16207',
  profit: '#15803d',
  loss: '#b91c1c',
} as const;

export const darkTradingColors = {
  bg: '#0B0E14',
  surface: '#121A26',
  surface2: '#1A2433',
  border: '#2A3545',
  borderHairline: '#1F2836',
  text: '#F4F6F9',
  textSecondary: '#8B9CB3',
  muted: '#62708A',
  mutedLight: '#4F5C72',
  /** Primary blue: CTAs, selected tabs, notifications */
  inverseBg: '#1199FA',
  inverseText: '#0B0E14',
  accent: '#1199FA',
  accent2: '#5EB1FF',
  positive: '#30D158',
  negative: '#FF5757',
  warning: '#F0B429',
  profit: '#30D158',
  loss: '#FF5757',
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

/** 4px grid; use for padding/margins on trading screens. */
export const TradingSpacing = {
  xxs: 4,
  xs: 8,
  sm: 12,
  md: 16,
  lg: 20,
  xl: 24,
  xxl: 32,
  /** Minimum touch target (iOS HIG / Material). */
  minTouch: 44,
} as const;

/**
 * Type scale in px — pair with `allowFontScaling` on dense tables where needed.
 * @see Text default uses React Native; map these in StyleSheet when matching Dashboard cards.
 */
export const TradingType = {
  /** Screen titles */
  title: 22,
  titleLine: 28,
  /** Section headers */
  section: 15,
  sectionLine: 20,
  /** Body / rows */
  body: 15,
  bodyLine: 22,
  /** Muted / captions */
  caption: 13,
  captionLine: 18,
  /** Large equity / stats */
  stat: 28,
  statLine: 34,
} as const;
