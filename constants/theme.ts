/**
 * Global tokens — aligned with Cal-like black & white trading UI.
 */

import { Platform } from 'react-native';

const black = '#0A0A0A';
const white = '#FFFFFF';
const gray400 = '#A3A3A3';

export const Colors = {
  light: {
    text: black,
    background: white,
    tint: black,
    icon: gray400,
    tabIconDefault: gray400,
    tabIconSelected: black,
  },
  dark: {
    text: white,
    background: black,
    tint: white,
    icon: gray400,
    tabIconDefault: gray400,
    tabIconSelected: white,
  },
};

export const Fonts = Platform.select({
  ios: {
    sans: 'system-ui',
    serif: 'ui-serif',
    rounded: 'ui-rounded',
    mono: 'ui-monospace',
  },
  default: {
    sans: 'normal',
    serif: 'serif',
    rounded: 'normal',
    mono: 'monospace',
  },
  web: {
    sans: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif",
    serif: "Georgia, 'Times New Roman', serif",
    rounded: "'SF Pro Rounded', 'Hiragino Maru Gothic ProN', Meiryo, 'MS PGothic', sans-serif",
    mono: "SFMono-Regular, Menlo, Monaco, Consolas, 'Liberation Mono', 'Courier New', monospace",
  },
});
