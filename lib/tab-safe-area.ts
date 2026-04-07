import { useSafeAreaInsets } from 'react-native-safe-area-context';

/**
 * Extra space below scroll/list content so the last row clears the native tab bar.
 * (Home indicator is included via `insets.bottom` in the hook below.)
 */
export const TAB_BAR_CLEARANCE = 72;

/** ScrollView / FlatList `contentContainerStyle.paddingBottom` for tab-root screens. */
export function useTabScreenBottomPadding(): number {
  const insets = useSafeAreaInsets();
  return TAB_BAR_CLEARANCE + insets.bottom;
}

/** FAB / floating controls on the dashboard (same clearance as tab screens). */
export function useTabBarFabOffset(): number {
  return useTabScreenBottomPadding();
}
