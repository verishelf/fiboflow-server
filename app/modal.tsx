import { Link, useRouter } from 'expo-router';
import { useMemo } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, TradingSpacing, type TradingPalette } from '@/lib/trading-theme';

export default function ModalScreen() {
  const router = useRouter();
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'bottom']}>
      <View style={styles.container}>
        <Text style={styles.body}>
          Fiboflow is a self-hosted trading console: the mobile app talks to your API server, which
          connects to your broker. Nothing here runs in the cloud unless you configure it that way.
        </Text>
        <Link href="/learn" asChild>
          <Pressable
            style={({ pressed }) => [styles.linkBtn, pressed && styles.pressed]}
            accessibilityRole="button"
            accessibilityLabel="Open trading guide"
            accessibilityHint="Learn how to connect the app and use strategies">
            <Text style={styles.linkText}>Open trading guide</Text>
          </Pressable>
        </Link>
        <Pressable
          onPress={() => router.back()}
          style={({ pressed }) => [styles.secondary, pressed && styles.pressed]}
          accessibilityRole="button"
          accessibilityLabel="Close">
          <Text style={styles.secondaryText}>Close</Text>
        </Pressable>
      </View>
    </SafeAreaView>
  );
}

function createStyles(c: TradingPalette) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.bg },
    container: {
      flex: 1,
      padding: TradingSpacing.lg,
      justifyContent: 'center',
    },
    body: { fontSize: 16, lineHeight: 24, color: c.textSecondary, marginBottom: TradingSpacing.lg },
    linkBtn: {
      alignSelf: 'flex-start',
      backgroundColor: c.inverseBg,
      paddingVertical: 14,
      paddingHorizontal: 20,
      borderRadius: TradingRadii.pill,
      minHeight: TradingSpacing.minTouch,
      justifyContent: 'center',
    },
    linkText: { color: c.inverseText, fontSize: 16, fontWeight: '700' },
    secondary: {
      marginTop: TradingSpacing.lg,
      paddingVertical: 12,
      minHeight: TradingSpacing.minTouch,
      justifyContent: 'center',
    },
    secondaryText: { color: c.accent, fontSize: 16, fontWeight: '600' },
    pressed: { opacity: 0.86 },
  });
}
