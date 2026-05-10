import { useTradingTheme } from '@/lib/theme-context';
import type { TradingPalette } from '@/lib/trading-theme';

const fromPalette: Record<
  'text' | 'background' | 'tint' | 'icon' | 'tabIconDefault' | 'tabIconSelected',
  (c: TradingPalette) => string
> = {
  text: (c) => c.text,
  background: (c) => c.bg,
  tint: (c) => c.accent,
  icon: (c) => c.muted,
  tabIconDefault: (c) => c.muted,
  tabIconSelected: (c) => c.accent,
};

/**
 * Resolves a semantic color from the in-app trading theme (user dark-mode toggle),
 * with optional per-mode overrides. Aligns with `ThemedView` / `ThemedText`.
 */
export function useThemeColor(
  props: { light?: string; dark?: string },
  colorName: keyof typeof fromPalette,
) {
  const { isDark, colors } = useTradingTheme();
  const colorFromProps = isDark ? props.dark : props.light;
  if (colorFromProps) {
    return colorFromProps;
  }
  return fromPalette[colorName](colors);
}
